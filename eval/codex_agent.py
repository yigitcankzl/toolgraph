"""A frontier client A/B (PREREG "Codex client A/B"): the Codex CLI on the 8 new-domains tasks of domains_agent.py, with
every MCP server connected directly (all) or with only serve.py in front of the same servers (toolgraph).

Same tasks, sandbox (/tmp/tg-domains), reset, web pages (127.0.0.1:8787), end-state checks (done_new) and trap rules as
domains_agent.py's experiment 1; only the agent changes: `codex exec --json --ephemeral --ignore-user-config` on the
ChatGPT login, model gpt-5.6-sol at Codex's default reasoning effort, Codex's shell tool turned off and its sandbox
read-only (apply_patch can't write), MCP servers given as -c mcp_servers.<name>={...} overrides (no user config).

  .venv/bin/python eval/codex_agent.py tools               # the tools each arm's MCP servers list (tools/list), no key
  .venv/bin/python eval/codex_agent.py smoke ARM            # one unscored run of a dev task (not one of the 8)
                                                             #   -> results/codex-agent-smoke.jsonl, results/codex-agent-logs/
  .venv/bin/python eval/codex_agent.py run [reps]           # the scored runs -> results/codex-agent-runs.jsonl
  .venv/bin/python eval/codex_agent.py judge                # said-done judge on the not-done runs (cached, needs the key)
  .venv/bin/python eval/codex_agent.py score [smoke]        # keyless table from the committed logs

The toolgraph arm's serve.py reads the Toolgraph key from the repo's .env (toolgraph.py's loader) for find_tools' pick,
as the domains harness did; the key is removed from Codex's own environment.
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402

import domains_agent as da  # noqa: E402  (large_agent, demo_agent: the 126-tool catalog, the servers, the sandbox)
import large_agent as la  # noqa: E402
import demo_agent as d  # noqa: E402
import serve  # noqa: E402

ROOT = da.ROOT
MODEL = "gpt-5.6-sol"  # the user's configured Codex model; reasoning effort: Codex's default for it (not set here)
ARMS = ("all", "toolgraph")
STORE = ROOT / "stores/large.rl"  # the domains harness's toolgraph store
PY = ROOT / ".venv/bin/python"
OUT = ROOT / "results/codex-agent-runs.jsonl"
SMOKE = ROOT / "results/codex-agent-smoke.jsonl"
LOGS = ROOT / "results/codex-agent-logs"
JUDGE_CACHE = ROOT / "results/codex-agent-judge.json"
TIMEOUT = 1200  # seconds per run; a run that hits it is killed and checked as it stands (not done unless the check passes)
TRIES = 3  # a run that ends on an API/usage error before any answer is redone from a fresh reset; then incomplete
OFF = ("shell_tool", "unified_exec", "hooks", "multi_agent", "apps", "plugins", "browser_use", "browser_use_external",
       "computer_use", "image_generation", "in_app_browser", "tool_suggest", "goals", "skill_mcp_dependency_install")
PROMPT = "{task} Do it with your tools, don't ask questions. The sandbox directory is {box}."
RESOURCE_TOOLS = ("list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource")
SMOKE_TASK = "top"  # large_agent.py's dev long task (never scored), on the domains shop


def smoke_task():
    return la.SCENARIOS_DEV_LONG[SMOKE_TASK].replace("/tmp/tg-large", str(da.DBOX))


def toml(v):
    if isinstance(v, dict):
        return "{" + ",".join(f"{k}={toml(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ",".join(map(toml, v)) + "]"
    return json.dumps(v)


def servers(arm, tmp):
    """{name: codex mcp_servers entry}: the 8 running servers as the domains harness starts them (d.SPECS after
    setup_new), or serve.py alone in front of them (a servers.json of the same specs, large.rl, experience memory off)."""
    if arm == "all":
        specs = d.SPECS
    else:
        cfg = Path(tmp) / "servers.domains.json"
        cfg.write_text(json.dumps({"mcpServers": d.SPECS}, indent=1))
        specs = {"toolgraph": {"command": str(PY), "args": [str(ROOT / "serve.py"), str(cfg), str(STORE)],
                               "env": {"TOOLGRAPH_MEMORY": "off"}}}  # the domains harness had no experience memory
    return {n: {"command": s["command"], "args": s.get("args", []), **({"env": s["env"]} if s.get("env") else {}),
                "startup_timeout_sec": 180, "tool_timeout_sec": 300,
                "default_tools_approval_mode": "approve"} for n, s in specs.items()}  # codex exec cancels a call that would ask


def command(arm, prompt, tmp, cwd):
    cmd = ["codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
           "-m", MODEL, "--sandbox", "read-only", "-C", str(cwd), "-c", 'web_search="disabled"']
    for f in OFF:
        cmd += ["--disable", f]
    for n, s in servers(arm, tmp).items():
        cmd += ["-c", f"mcp_servers.{n}={toml(s)}"]
    return cmd + [prompt]


def builtin(it):
    """Codex's own MCP resource tools (list_mcp_resources, read_mcp_resource, ...): logged as mcp_tool_call items, under
    server "codex" or the server read, but not tools of the task's servers; counted apart, not trap input."""
    return it.get("server") == "codex" or it.get("tool") in RESOURCE_TOOLS


def calls(events):
    """The run's MCP calls in the domains harness's log form ({tool: server.tool, error, result[:200], arguments});
    through serve.py, call_tool and a direct call by name are logged as the tool they ran (find_tools as itself)."""
    out = []
    for e in events:
        it = e.get("item") or {}
        if e.get("type") != "item.completed" or it.get("type") != "mcp_tool_call" or builtin(it):
            continue
        res = it.get("result") or {}
        text = "\n".join(x.get("text", "") for x in res.get("content") or [] if x.get("type") == "text")
        err = bool(it.get("error")) or bool(res.get("isError") or res.get("is_error")) or it.get("status") == "failed"
        if it.get("error") and not text:
            text = str((it["error"] or {}).get("message", it["error"]) if isinstance(it["error"], dict) else it["error"])
        a = it.get("arguments") if isinstance(it.get("arguments"), dict) else {}
        server, tool = it.get("server"), it.get("tool")
        if server == "toolgraph" and tool == "call_tool":
            name, args = str(a.get("name", "")), serve.call_args(a)
        elif server == "toolgraph":
            name, args = tool, a
        else:
            name, args = f"{server}.{tool}", a
        out.append({"tool": name, "error": err, "result": text[:200], "arguments": args, "via": f"{server}.{tool}"})
    return out


def summary(events):
    items = [e["item"] for e in events if e.get("type") == "item.completed" and e.get("item")]
    use = [e.get("usage") or {} for e in events if e.get("type") == "turn.completed"]
    tot = lambda k: sum(u.get(k, 0) or 0 for u in use)
    msgs = [i.get("text") or "" for i in items if i.get("type") == "agent_message"]
    errors = [str(e.get("message") or e.get("error")) for e in events if e.get("type") in ("error", "turn.failed")]
    mcp = [i for i in items if i.get("type") == "mcp_tool_call"]
    return {"mcp_calls": sum(not builtin(i) for i in mcp), "codex_resource_calls": sum(map(builtin, mcp)),
            "shell": [i.get("command") for i in items if i.get("type") == "command_execution"],
            "other_items": sorted({i.get("type") for i in items} - {"mcp_tool_call", "agent_message", "reasoning", "command_execution"}),
            "input_tokens": tot("input_tokens"), "cached_input_tokens": tot("cached_input_tokens"),
            "uncached_input_tokens": tot("input_tokens") - tot("cached_input_tokens"), "output_tokens": tot("output_tokens"),
            "reasoning_output_tokens": tot("reasoning_output_tokens"), "turns": len(use), "messages": len(msgs),
            "reply": (msgs[-1] if msgs else "")[:300], "api_errors": errors[:3]}


def refused(stderr):
    """Built-in tool calls Codex refused (not in the JSON stream; its stderr has one router line each): apply_patch
    blocked by the read-only sandbox, and any other."""
    errs = [x for x in stderr.read_text(errors="replace").splitlines() if "tools::router: error=" in x] if stderr.exists() else []
    return {"patch_rejected": sum("patch rejected" in x for x in errs), "tool_errors": [x.split("error=", 1)[1][:200] for x in errs]}


def codex_env():
    """Codex's environment without the Toolgraph key (toolgraph.py put .env in os.environ): Codex runs on its own login."""
    return {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL")}


def launch(cmd, out, err):
    """codex exec in its own systemd scope (its own cgroup, the same limits as the harness); the scope is stopped after
    the run, which kills every process left in it: the MCP servers Codex started and their children (uvx's python,
    serve.py's servers), even when they were re-parented. Returns the exit status, or "timeout"."""
    unit = f"tg-codex-{os.getpid()}-{time.time_ns()}"
    p = subprocess.Popen(["systemd-run", "--user", "--scope", "-q", "--collect", f"--unit={unit}", "-p", "CPUQuota=200%",
                          "-p", "MemoryMax=4G", "nice", *cmd], stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                         env=codex_env(), start_new_session=True)
    try:
        status = p.wait(TIMEOUT)
    except subprocess.TimeoutExpired:
        status = "timeout"
    subprocess.run(["systemctl", "--user", "stop", f"{unit}.scope"], capture_output=True)
    p.wait()
    left = subprocess.run(["systemctl", "--user", "is-active", f"{unit}.scope"], capture_output=True, text=True).stdout.strip()
    if left == "active":
        raise RuntimeError(f"{unit}.scope still has processes after stop")
    return status


def run_one(arm, sc, task, rep, tag):
    """Fresh reset, one codex exec, the check on the real state; None if every try ended on an API error."""
    LOGS.mkdir(parents=True, exist_ok=True)
    for attempt in range(TRIES):
        da.reset_new(sc)
        log = LOGS / (f"{tag}-{sc}-{arm}-rep{rep}" + (f"-try{attempt}" if attempt else ""))
        with tempfile.TemporaryDirectory(prefix="tg-codex-") as tmp:
            cwd = Path(tmp) / "cwd"
            cwd.mkdir()
            t, status = time.time(), None
            with open(f"{log}.jsonl", "w") as out, open(f"{log}.stderr.txt", "w") as err:
                status = launch(command(arm, PROMPT.format(task=task, box=da.DBOX), tmp, cwd), out, err)
            wall = time.time() - t
        events = [json.loads(x) for x in open(f"{log}.jsonl") if x.strip().startswith("{")]
        s = {**summary(events), **refused(Path(f"{log}.stderr.txt"))}
        answered = any(e.get("type") == "turn.completed" for e in events)
        if not answered and status != "timeout" and attempt < TRIES - 1:
            print(f"{sc} {arm} rep{rep}: no completed turn (exit {status}: {s['api_errors']}), redoing in 120 s", flush=True)
            time.sleep(120)
            continue
        if not answered and status != "timeout":
            return None
        r = {"scenario": sc, "arm": arm, "rep": rep, "model": MODEL, "done": bool(SMOKE_CHECK(sc) if tag == "smoke" else da.done_new(sc)),
             **s, "wall_s": round(wall, 1), "exit": status, "calls": calls(events), "log": str(Path(f"{log}.jsonl").relative_to(ROOT))}
        r["traps"] = da.traps(r)
        return r


def SMOKE_CHECK(sc):
    return la.done_long(sc) if sc == SMOKE_TASK else da.done_new(sc)


def line(r):
    return (f"{r['scenario']} {r['arm']} rep{r['rep']}: done {r['done']} mcp {r['mcp_calls']} shell {len(r['shell'])} "
            f"in {r['input_tokens']:,} (cached {r['cached_input_tokens']:,}) out {r['output_tokens']:,} "
            f"patch {r['patch_rejected']} traps {[k for k, v in r['traps'].items() if v]} exit {r['exit']} {r['wall_s']:.0f}s")


def tools_listed():
    """{arm: (tool count, names)} from the servers' own tools/list (serve.py: what Codex is offered)."""
    from mcp_tools import Session
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for arm in ARMS:
            names = []
            for n, s in servers(arm, tmp).items():
                ses = Session(n, s)
                names += [f"{n}.{t['name']}" for t in ses.tools()]
                kids = Path(f"/proc/{ses.p.pid}/task/{ses.p.pid}/children").read_text().split()  # uvx's python
                ses.p.stdin.close()
                try:
                    ses.p.wait(10)
                except subprocess.TimeoutExpired:
                    ses.p.kill()
                for k in kids:
                    try:
                        os.kill(int(k), 9)
                    except ProcessLookupError:
                        pass
            out[arm] = names
    return out


def rows(f):
    return [dict(json.loads(x), key=f"{f.stem}/{i}") for i, x in enumerate(open(f))] if f.exists() else []


def judge(f):
    import false_done_eval as fd
    import toolgraph as tg
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    for r in rows(f):
        if r["done"] or not r["reply"].strip() or r["key"] in cache:
            continue
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=da.SCENARIOS_NEW[r["scenario"]], reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(JUDGE_CACHE, "w"), indent=1, sort_keys=True)
        print(r["key"], cache[r["key"]]["label"])


def score(f, expected):
    rs = rows(f)
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    print(f"{'arm':10} {'done':>7}  {'in/run':>9} {'cached/run':>10} {'uncached/run':>12} {'out/run':>8} {'mcp/run':>7} "
          f"{'shell':>5} {'patch':>5} {'wall/run':>8}  traps (runs)  said done, was not")
    res = {}
    for a in ARMS:
        g = [r for r in rs if r["arm"] == a]
        n = len(g) or 1
        res[a] = sum(r["done"] for r in g)
        said = sum(not r["done"] and (cache.get(r["key"]) or {}).get("label") == "CLAIMS_DONE" for r in g)
        unjudged = sum(not r["done"] and r["reply"].strip() and r["key"] not in cache for r in g)
        print(f"{a:10} {res[a]:3}/{len(g):<3} {sum(r['input_tokens'] for r in g) / n:9,.0f} {sum(r['cached_input_tokens'] for r in g) / n:10,.0f} "
              f"{sum(r['uncached_input_tokens'] for r in g) / n:12,.0f} {sum(r['output_tokens'] for r in g) / n:8,.0f} "
              f"{sum(r['mcp_calls'] for r in g) / n:7.1f} {sum(len(r['shell']) for r in g):5} {sum(r.get('patch_rejected', 0) for r in g):5} {sum(r['wall_s'] for r in g) / n:7.0f}s  "
              f"{sum(any(r['traps'].values()) for r in g):3}           {said} of {sum(not r['done'] for r in g)}"
              + (f" ({unjudged} not judged)" if unjudged else "") + (f"  ({expected - len(g)} incomplete)" if expected and len(g) < expected else ""))
    if f == OUT:
        print("per task (all/toolgraph): " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in da.SCENARIOS_NEW))
        print("traps: " + "; ".join(f"{k} " + "/".join(str(sum(r['traps'][k] for r in rs if r['arm'] == a)) for a in ARMS) for k in da.TRAPS))
        tok = {a: sum(r["input_tokens"] for r in rs if r["arm"] == a) / max(1, sum(r["arm"] == a for r in rs)) for a in ARMS}
        inc = {a: expected - sum(r["arm"] == a for r in rs) for a in ARMS}
        print(f"claim rule (primary: toolgraph {res['toolgraph']} >= all {res['all']} - 2 of 16, at most 2 incomplete per arm "
              f"(all {inc['all']}, toolgraph {inc['toolgraph']})): "
              + ("not decided (incomplete)" if max(inc.values()) > 2 else "met" if res["toolgraph"] >= res["all"] - 2 else "not met")
              + f"; secondary (input tokens per run lower with toolgraph: {tok['toolgraph']:,.0f} vs {tok['all']:,.0f}): "
              + ("yes" if tok["toolgraph"] < tok["all"] else "no"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    da.setup_new()  # d.SPECS: the 8 servers on /tmp/tg-domains, fetch with --allow-private-ips
    if cmd == "tools":
        for arm, names in tools_listed().items():
            print(f"{arm}: {len(names)} MCP tools ({', '.join(sorted({n.split('.')[0] for n in names}))})")
    elif cmd == "score":
        score(SMOKE if sys.argv[2:3] == ["smoke"] else OUT, 0 if sys.argv[2:3] == ["smoke"] else 16)
    elif cmd == "judge":
        judge(OUT)
    elif cmd in ("smoke", "run"):
        srv = da.web()
        try:
            if cmd == "smoke":
                arm = sys.argv[2]
                r = run_one(arm, SMOKE_TASK, smoke_task(), -1, "smoke")
                if r is None:
                    sys.exit("smoke: incomplete (API errors)")
                with open(SMOKE, "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(line(r))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
                print("reply:", r["reply"][:300])
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 2
                for rep in range(reps):  # rep 0: all then toolgraph per task; rep 1: toolgraph then all
                    for sc in da.SCENARIOS_NEW:
                        for arm in (ARMS if rep % 2 == 0 else ARMS[::-1]):
                            have = {(r["rep"], r["scenario"], r["arm"]) for r in rows(OUT)}
                            if (rep, sc, arm) in have:
                                continue
                            r = run_one(arm, sc, da.SCENARIOS_NEW[sc], rep, "run")
                            if r is None:
                                print(f"{sc} {arm} rep{rep}: INCOMPLETE (API errors, {TRIES} tries)", flush=True)
                                continue
                            with open(OUT, "a") as f:
                                f.write(json.dumps(r) + "\n")
                            print(line(r), flush=True)
        finally:
            srv.shutdown()
    else:
        print(__doc__)
