"""MCPMark's own harness (pipeline.py, MCPMarkAgent, its task setup and verify.py) with one change: the MCP server command
(PREREG "MCPMark's own harness: plain vs Toolgraph in front of the same server").

Run with MCPMark's venv, from outside this repo; the MCPMark checkout is untrusted code, so -I keeps this file's folder
and the working directory off the import path and only the checkout's `src` package is imported:

  <mcpmark venv>/bin/python -I eval/mcpmark_official.py --mcpmark DIR --arm plain -- --mcp filesystem --models openai/gpt-oss-120b --k 1 --exp-name X
  <mcpmark venv>/bin/python -I eval/mcpmark_official.py --mcpmark DIR --arm toolgraph --toolgraph ROOT --python PY --store STORE --boxes DIR -- ...
  .venv/bin/python eval/mcpmark_official.py summarize RESULTS EXP_PLAIN EXP_TOOLGRAPH [OUT]   # MCPMark's result files -> jsonl
  .venv/bin/python eval/mcpmark_official.py score                     # keyless: re-score the committed jsonl, the claim rule
  .venv/bin/python eval/mcpmark_official.py score2                    # keyless: the run after the fix (official2), its rule
  .venv/bin/python eval/mcpmark_official.py score-data                # keyless: PREREG "The data graph" (easy postgres, k=3)
(scripts/mcpmark_official.sh runs the jobs.)

Both arms: MCPMark's postgres command `pipx run postgres-mcp==0.3.0` cannot install today (postgres-mcp 0.3.0 pins
pglast==7.2.0, no longer on PyPI), so it runs as `uvx --python 3.12 --overrides data/mcpmark-pg-overrides.txt
postgres-mcp==0.3.0 --access-mode=unrestricted` (pglast==7.25, mcp[cli]==1.30.0), the deviation the earlier MCPMark
runs disclosed. Same server, same arguments, same DATABASE_URI.

--arm toolgraph: the server MCPMark built for the task (command, arguments, its own env entries) is written to a
servers file under the name the store uses (filesystem, postgres-mcp), and the harness starts Toolgraph's serve.py
over it instead: `PY ROOT/serve.py servers.json <fresh copy of STORE>`. The copy is per task (nothing a session's
experience memory records carries to the next task) and is deleted when the session ends; serve.py's call log stays
in the task's box. Every TOOLGRAPH_* variable is removed from the environment first (product defaults).
--arm toolgraph-data: the same, then TOOLGRAPH_DATA=on (PREREG "The data graph").
Nothing else in the harness is touched: prompts, temperature, max_tokens, turns, timeouts, tool-result format, setup,
verify and the result files are MCPMark's.
"""
import argparse
import json
import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OVERRIDES = REPO / "data/mcpmark-pg-overrides.txt"
PG_ARGS = ["--python", "3.12", "--overrides", str(OVERRIDES), "postgres-mcp==0.3.0", "--access-mode=unrestricted"]
STORE_NAME = {"filesystem": "filesystem", "postgres": "postgres-mcp"}  # server names in stores/mcpmark.rl


def own_env(env):
    """The entries a server spec adds to the inherited environment (MCPStdioServer merges os.environ in)."""
    return {k: v for k, v in (env or {}).items() if os.environ.get(k) != v}


RESULTS = REPO / "results/mcpmark-official.jsonl"
MODELS = ("gpt-oss-120b", "qwen3.6-35b-a3b")
ARMS = ("plain", "toolgraph")
RETRYABLE = ("ratelimit", "agent execution failed", "unavailable", "internal server error", "network error", "quota",
             "account balance", "mcp network error", "state duplication error", "thought_signature", "overloaded.")  # src/errors.py


DATA_KINDS = {"changed": " changed ", "matched 0": " matched 0 rows", "did you mean": "did you mean", "grain": "Toolgraph grain check:",
              "changed after a matched 0": None}


def calls_of(messages):
    """(tool names called, calls whose result was an error, call_tool requests without a name, flat call_tool requests,
    Toolgraph data lines per kind) from messages.json."""
    names, errors, no_name, flat, data = [], 0, 0, 0, dict.fromkeys(DATA_KINDS, 0)
    for m in messages:
        if m.get("type") == "function_call":
            names.append(m.get("name") or "")
            try:
                a = json.loads(m.get("arguments") or "{}") if m.get("name") == "call_tool" else {}
                no_name += m.get("name") == "call_tool" and not a.get("name")
                flat += bool(set(a) - {"name", "arguments"})  # the tool's arguments next to name
            except (ValueError, AttributeError):
                no_name += m.get("name") == "call_tool"
        elif m.get("type") == "function_call_output":
            text = json.loads(m["output"]).get("text", "") if m.get("output", "").startswith("{") else m.get("output", "")
            try:  # the result as MCPMark stores it: the server's CallToolResult as JSON text
                lines = [line for c in json.loads(text)["content"] for line in c.get("text", "").splitlines()]
            except (ValueError, TypeError, KeyError, AttributeError):
                lines = text.splitlines()
            for line in lines:
                if line.lstrip().startswith(("Toolgraph data:", "Toolgraph grain check:")):
                    for kind, mark in DATA_KINDS.items():
                        data[kind] += bool(mark) and mark in line
                    data["changed after a matched 0"] += data["matched 0"] > 0 and DATA_KINDS["changed"] in line
            try:
                errors += bool(json.loads(text).get("isError"))
            except (ValueError, AttributeError):
                errors += text.startswith("Error:")
    return names, errors, no_name, flat, data


def summarize(results, exps, out):
    """One row per run from MCPMark's own files (meta.json, messages.json); no task text, no verify output."""
    rows = []
    for exp in exps:
        arm = exp.split("-", 1)[1]  # the runner names experiments EXP-ARM
        for model in MODELS:
            for d in sorted((Path(results) / exp / "openai").glob(f"{model.replace('.', '-')}__*")):  # <service>[-easy]
                service, _, suite = d.name.split("__", 1)[1].partition("-")
                for meta_path in sorted(d.glob("run-*/*/meta.json")):
                    meta = json.loads(meta_path.read_text())
                    category, task = meta_path.parent.name.split("__", 1)
                    ex = meta["execution_result"]
                    msgs = meta_path.with_name("messages.json")
                    names, errors, no_name, flat, data = calls_of(json.loads(msgs.read_text()) if msgs.exists() else [])
                    err = ex.get("error_message")
                    rows.append({"arm": arm, "model": model, "task": f"{service}/{suite or 'standard'}/{category}/{task}",
                                 "run": int(meta_path.parent.parent.name.split("-")[1]),
                                 "pass": bool(ex["success"]), "error": (err or None) and err[:200],
                                 "retryable": any(p in str(err or "").lower() for p in RETRYABLE),
                                 "turns": meta.get("turn_count"), **{k: meta.get("token_usage", {}).get(k, 0) for k in (
                                     "input_tokens", "output_tokens", "reasoning_tokens")},
                                 "agent_seconds": round(meta.get("agent_execution_time") or 0, 1), "calls": len(names),
                                 "tools": {n: names.count(n) for n in sorted(set(names))}, "tool_errors": errors,
                                 "call_tool_no_name": no_name, "call_tool_flat": flat,
                                 **({"data_lines": data} if any(data.values()) or arm == "toolgraph-data" else {}), "litellm_model": meta.get("litellm_run_model_name")})
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{len(rows)} rows -> {out}")


def score(path=RESULTS):
    """Keyless: passes per arm, model and service from the committed rows, and the PREREG claim rule."""
    rows = [json.loads(line) for line in open(path)]
    ids = json.load(open(REPO / "data/mcpmark-tasks.json"))["scored"]
    for arm in ARMS:
        for model in MODELS:
            got = sorted(r["task"] for r in rows if r["arm"] == arm and r["model"] == model)
            assert got == sorted(ids), (arm, model, len(got))  # each of the 51 standard tasks once
    cell = lambda arm, f: [r for r in rows if r["arm"] == arm and f(r)]
    line = lambda label, f: print(f"{label:<28}" + "".join(
        f"{sum(r['pass'] for r in cell(a, f))}/{len(cell(a, f))}".rjust(12) for a in ARMS))
    print("MCPMark's own harness, k=1, 51 standard tasks x 2 models (verify.py as the harness reports it)")
    print(f"{'':<28}" + "".join(a.rjust(12) for a in ARMS))
    line("all", lambda r: True)
    for model in MODELS:
        line(model, lambda r, m=model: r["model"] == m)
        for s in ("filesystem", "postgres"):
            line(f"  {s}", lambda r, m=model, s=s: r["model"] == m and r["task"].startswith(s))
    for s in ("filesystem", "postgres"):
        line(s, lambda r, s=s: r["task"].startswith(s))
    stat = lambda label, fn: print(f"{label:<28}" + "".join(fn(cell(a, lambda r: True)).rjust(12) for a in ARMS))
    inc = {a: sum(r["retryable"] for r in cell(a, lambda r: True)) for a in ARMS}
    stat("incomplete (retryable err)", lambda c: str(sum(r["retryable"] for r in c)))
    stat("turns per run", lambda c: f"{sum(r['turns'] or 0 for r in c) / len(c):.1f}")
    stat("input tokens per run", lambda c: f"{sum(r['input_tokens'] for r in c) / len(c) / 1000:.0f}k")
    stat("tool errors per run", lambda c: f"{sum(r['tool_errors'] for r in c) / len(c):.2f}")
    stat("runs ended on turn cap", lambda c: str(sum("max turns" in str(r["error"]).lower() for r in c)))
    stat("runs ended on timeout", lambda c: str(sum("timed out" in str(r["error"]).lower() for r in c)))
    bad_json = lambda e: any(w in str(e) for w in ("Expecting", "Invalid \\escape", "Unterminated string", "Extra data", "Invalid control"))
    long = lambda e: any(w in str(e).lower() for w in ("too long", "context"))
    stat("ended: bad tool-call JSON", lambda c: str(sum(bad_json(r["error"]) for r in c)))  # MCPMark's json.loads ends the run
    stat("ended: input too long", lambda c: str(sum(long(r["error"]) for r in c)))
    stat("runs ended on other error", lambda c: str(sum(bool(r["error"]) and not bad_json(r["error"]) and not long(r["error"])
                                                        and not any(w in r["error"].lower() for w in ("max turns", "timed out")) for r in c)))
    p, t = (sum(r["pass"] for r in cell(a, lambda r: True)) for a in ARMS)
    ok = max(inc.values()) <= 5
    verdict = ("no claim (more than 5 incomplete in an arm)" if not ok else "helps" if t >= p + 5
               else "hurts" if t <= p - 5 else "no measured difference")
    print(f"claim rule (toolgraph {t} vs plain {p} of 102; helps if >= plain + 5, hurts if <= plain - 5; "
          f"incomplete plain {inc['plain']}, toolgraph {inc['toolgraph']}, at most 5 each): {verdict}")
    print("per task, passes of 2 (gpt-oss + qwen):")
    for tid in ids:
        print(f"  {tid.replace('filesystem/standard/', 'fs/').replace('postgres/standard/', 'pg/'):<52}" + "".join(
            str(sum(r["pass"] for r in cell(a, lambda r, i=tid: r["task"] == i))).rjust(6) for a in ARMS))


RESULTS2 = REPO / "results/mcpmark-official2.jsonl"
RESULTS_DATA = REPO / "results/mcpmark-data.jsonl"


def score2(path=RESULTS2):
    """Keyless: the run after the fix (PREREG "MCPMark's own harness, after the fix") next to the first run, and its rule."""
    one = [json.loads(line) for line in open(RESULTS)]
    two = [json.loads(line) for line in open(path)]
    ids = json.load(open(REPO / "data/mcpmark-tasks.json"))["scored"]
    for arm in ARMS:
        for model in MODELS:
            assert sorted(r["task"] for r in two if r["arm"] == arm and r["model"] == model) == sorted(ids), (arm, model)
    cols = {"plain-1": [r for r in one if r["arm"] == "plain"], "plain-2": [r for r in two if r["arm"] == "plain"],
            "toolgraph-v1": [r for r in one if r["arm"] == "toolgraph"], "toolgraph-v2": [r for r in two if r["arm"] == "toolgraph"]}
    row = lambda label, f, fmt=None: print(f"{label:<30}" + "".join((fmt(c) if fmt else (
        lambda c: f"{sum(r['pass'] for r in c)}/{len(c)}")([r for r in c if f(r)])).rjust(14) for c in cols.values()))
    print("MCPMark's own harness, k=1 per column, 51 standard tasks x 2 models")
    print(f"{'':<30}" + "".join(k.rjust(14) for k in cols))
    row("all", lambda r: True)
    for model in MODELS:
        for svc in ("filesystem", "postgres"):
            row(f"{model} {svc}", lambda r, m=model, s=svc: r["model"] == m and r["task"].startswith(s))
    TG = {"find_tools", "plan_code", "run_code", "call_tool"}
    bad = lambda e: any(w in str(e) for w in ("Expecting", "Invalid \\escape", "Unterminated string", "Extra data", "Invalid control"))
    row("incomplete (retryable err)", None, lambda c: str(sum(r["retryable"] for r in c)))
    row("ended: bad tool-call JSON", None, lambda c: str(sum(bad(r["error"]) for r in c)))
    row("run_code + plan_code calls", None, lambda c: str(sum(r["tools"].get("run_code", 0) + r["tools"].get("plan_code", 0) for r in c)))
    row("calls by a tool's own name", None, lambda c: str(sum(k for r in c for n, k in r["tools"].items() if n not in TG)) if c[0]["arm"] == "toolgraph" else "-")
    row("call_tool calls flat / all", None, lambda c: f"{sum(r.get('call_tool_flat', 0) for r in c)}/{sum(r['tools'].get('call_tool', 0) for r in c)}")
    row("tool errors per run", None, lambda c: f"{sum(r['tool_errors'] for r in c) / len(c):.2f}")
    p1, p2, t = (sum(r["pass"] for r in cols[k]) for k in ("plain-1", "plain-2", "toolgraph-v2"))
    mean, inc = (p1 + p2) / 2, max(sum(r["retryable"] for r in cols[k]) for k in ("plain-2", "toolgraph-v2"))
    verdict = ("no claim (more than 5 incomplete in an arm)" if inc > 5 else "helps" if t >= mean + 5
               else "still hurts" if t <= mean - 5 else "matches")
    print(f"claim rule (toolgraph-v2 {t} vs plain mean {mean:g} of 102 (runs {p1}, {p2}); helps if >= mean + 5, "
          f"still hurts if <= mean - 5, else matches; at most 5 incomplete per arm): {verdict}")


def score_data(path=RESULTS_DATA):
    """Keyless: PREREG "The data graph", easy postgres, k=3: toolgraph vs toolgraph-data, and its rule."""
    rows = [json.loads(line) for line in open(path)]
    ids = [t for t in json.load(open(REPO / "data/mcpmark-tasks.json"))["dev"] if t.startswith("postgres/")]
    arms = ("toolgraph", "toolgraph-data")
    for arm in arms:
        for model in MODELS:
            got = sorted((r["task"], r["run"]) for r in rows if r["arm"] == arm and r["model"] == model)
            assert got == sorted((t, k) for t in ids for k in (1, 2, 3)), (arm, model, len(got))
    cols = {arm: [r for r in rows if r["arm"] == arm] for arm in arms}
    row = lambda label, fmt: print(f"{label:<34}" + "".join(fmt(c).rjust(16) for c in cols.values()))
    print("MCPMark's own harness, 10 easy postgres tasks x 2 models x k=3")
    print(f"{'':<34}" + "".join(k.rjust(16) for k in cols))
    row("all", lambda c: f"{sum(r['pass'] for r in c)}/{len(c)}")
    for model in MODELS:
        row(model, lambda c, m=model: f"{sum(r['pass'] for r in c if r['model'] == m)}/{sum(r['model'] == m for r in c)}")
    row("incomplete (retryable err)", lambda c: str(sum(r["retryable"] for r in c)))
    for kind in DATA_KINDS:
        row(f"data lines: {kind}", lambda c, k=kind: str(sum(r.get("data_lines", {}).get(k, 0) for r in c)))
    row("runs with a matched 0 line", lambda c: str(sum(r.get("data_lines", {}).get("matched 0", 0) > 0 for r in c)))
    row("input tokens per run", lambda c: f"{sum(r['input_tokens'] for r in c) / len(c) / 1000:.0f}k")
    row("tool errors per run", lambda c: f"{sum(r['tool_errors'] for r in c) / len(c):.2f}")
    t, d = (sum(r["pass"] for r in cols[a]) for a in arms)
    inc = max(sum(r["retryable"] for r in c) for c in cols.values())
    verdict = ("no claim (more than 3 incomplete in an arm)" if inc > 3 else "helps" if d >= t + 4
               else "hurts" if d <= t - 4 else "no measured difference")
    print(f"claim rule (toolgraph-data {d} vs toolgraph {t} of 60; helps if >= toolgraph + 4, hurts if <= toolgraph - 4; "
          f"at most 3 incomplete per arm, most {inc}): {verdict}")


def main():
    if sys.argv[1:2] == ["score-data"]:
        return score_data()
    if sys.argv[1:2] == ["score2"]:
        return score2()
    if sys.argv[1:2] == ["summarize"]:
        return summarize(sys.argv[2], sys.argv[3:5], sys.argv[5] if len(sys.argv) > 5 else RESULTS)
    if sys.argv[1:2] == ["score"]:
        return score()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mcpmark", type=Path, required=True, help="the MCPMark checkout (a copy, not this repo)")
    ap.add_argument("--arm", choices=("plain", "toolgraph", "toolgraph-data"), required=True)
    ap.add_argument("--toolgraph", type=Path, help="Toolgraph code to run serve.py from (a fixed snapshot)")
    ap.add_argument("--python", help="the Python that runs serve.py (Toolgraph's venv)")
    ap.add_argument("--store", type=Path, help="the store to copy per task (stores/mcpmark.rl)")
    ap.add_argument("--boxes", type=Path, help="where each task's servers file, store copy and call log go")
    a, rest = ap.parse_known_args()
    rest = rest[1:] if rest[:1] == ["--"] else rest
    if a.arm != "plain" and not all((a.toolgraph, a.python, a.store, a.boxes)):
        ap.error("--arm toolgraph needs --toolgraph, --python, --store and --boxes")
    for k in [k for k in os.environ if k.startswith("TOOLGRAPH_")]:
        del os.environ[k]
    if a.arm == "toolgraph-data":
        os.environ["TOOLGRAPH_DATA"] = "on"  # serve.py inherits it (MCPStdioServer merges os.environ)
    bench = a.mcpmark.resolve()
    os.chdir(bench)
    sys.path.insert(0, str(bench))
    from src.agents.mcp import MCPStdioServer
    from src.agents.mcpmark_agent import MCPMarkAgent

    class Fronted(MCPStdioServer):
        """serve.py over the task's server; the store copy goes when the session ends."""

        def __init__(self, box, **kw):
            super().__init__(**kw)
            self.box = box

        async def __aexit__(self, *exc):
            try:
                return await super().__aexit__(*exc)
            finally:
                (self.box / "mcpmark.rl").unlink(missing_ok=True)

    built = MCPMarkAgent._create_stdio_server

    def create(self):
        server = built(self)
        p = server.params
        if p.command == "pipx" and "postgres-mcp==0.3.0" in p.args:
            server = MCPStdioServer(command="uvx", args=PG_ARGS, env=own_env(p.env))
            p = server.params
        if a.arm == "plain":
            return server
        a.boxes.mkdir(parents=True, exist_ok=True)
        box = Path(tempfile.mkdtemp(prefix=f"{self.mcp_service}-", dir=a.boxes))
        shutil.copyfile(a.store, box / "mcpmark.rl")
        spec = {"command": p.command, "args": list(p.args), "env": own_env(p.env)}
        (box / "servers.json").write_text(json.dumps({"mcpServers": {STORE_NAME[self.mcp_service]: spec}}, indent=1))
        return Fronted(box, command=a.python, args=[str(a.toolgraph / "serve.py"), str(box / "servers.json"), str(box / "mcpmark.rl")])

    MCPMarkAgent._create_stdio_server = create
    sys.argv = [str(bench / "pipeline.py"), *rest]
    runpy.run_path(str(bench / "pipeline.py"), run_name="__main__")


if __name__ == "__main__":
    main()
