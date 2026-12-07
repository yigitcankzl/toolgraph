"""Codex client A/B, second run (PREREG "Codex client A/B, 506 tools"): the Codex CLI on the 8 held-out tasks of the
catalog-size experiment (domains_agent.py SCENARIOS_CAT, sandbox /tmp/tg-catsize, la.reset, la.done_v3) at 506 tools.

  all        Codex connected to the 8 running servers plus one stub MCP server ("x") that lists the other 440 tools of
             the 506-tool catalog (domains_agent.catalogs()[506]) with their real definitions, as server__tool; a call
             answers "unknown server <server>", the error the catsize harness gave a tool of a server it doesn't run
  toolgraph  Codex connected only to serve.py on stores/large1k.rl (the catsize store) in front of the same 8 servers
             plus one stub entry per non-running server of the catalog, so serve.py's host servers are the catalog's
             servers, as the catsize toolgraph arm's; TOOLGRAPH_LEAN=on, TOOLGRAPH_MEMORY=off

Client settings as run 1 (eval/codex_agent.py): codex exec, gpt-5.6-sol at Codex's default effort, shell off, read-only
sandbox, MCP calls approved.

  .venv/bin/python eval/codex_agent506.py tools                 # tools each arm offers (tools/list), no key
  .venv/bin/python eval/codex_agent506.py [run3] dev SC ARM [full] [hint]  # one unscored run of a large_agent v1 task (not one of
                                                                 #   the 8) -> results/codex-agent506-dev.jsonl
  .venv/bin/python eval/codex_agent506.py run [reps]            # the scored runs -> results/codex-agent506-runs.jsonl
  .venv/bin/python eval/codex_agent506.py score [dev]           # keyless table from the committed rows
  .venv/bin/python eval/codex_agent506.py stub TOOLS.json [SERVER]   # the stub MCP server (stdio)
  .venv/bin/python eval/codex_agent506.py bridge URL USER:PASSWORD    # stdio -> streamable HTTP (Relate's MCP server)
  .venv/bin/python eval/codex_agent506.py run5 tools|dev SC ARM|run [reps]|score   # run 5: the 8 neo4j3 tasks (EXPS["run5"])
  .venv/bin/python eval/codex_agent506.py long probe SC...      # dev probe: long tasks, Codex direct -> results/codex-long-probe-runs.jsonl
"""
import json
import re
import shutil
import sys


def stub(path, server=None):
    """A stdio MCP server that lists the tools in path and answers every call with the catsize harness's error for a
    tool of a server the host doesn't run."""
    tools = json.load(open(path))
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        m, p = msg.get("method"), msg.get("params") or {}
        if m == "initialize":
            res = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "stub", "version": "0.1"}}
        elif m == "tools/list":
            res = {"tools": tools}
        elif m == "tools/call":
            name = str(p.get("name", ""))
            res = {"isError": True, "content": [{"type": "text", "text": f"unknown server {server or name.split('__', 1)[0]}"}]}
        elif m == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"unknown method {m}"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}), flush=True)


def bridge(url, auth):
    """A stdio MCP server that passes each message on to an MCP server over streamable HTTP (Relate's `serve --mcp`,
    Basic auth) and prints its reply: run 5 gives Relate's server to both arms this way, since serve.py runs stdio servers."""
    import base64
    import urllib.request
    head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
            "Authorization": "Basic " + base64.b64encode(auth.encode()).decode()}
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, line.encode(), head), timeout=300) as r:
                if r.headers.get("Mcp-Session-Id"):
                    head["Mcp-Session-Id"] = r.headers["Mcp-Session-Id"]
                body = r.read().decode()
                if "event-stream" in (r.headers.get("Content-Type") or ""):
                    body = "\n".join(x[5:].strip() for x in body.splitlines() if x.startswith("data:"))
        except Exception as e:  # noqa: BLE001
            if "id" in msg:
                print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": f"relate: {e}"}}), flush=True)
            continue
        if "id" in msg and body.strip():
            print(body.strip().splitlines()[-1], flush=True)


if __name__ == "__main__" and sys.argv[1:2] in (["stub"], ["bridge"]):  # before the heavy imports: they start fast
    (stub if sys.argv[1] == "stub" else bridge)(*sys.argv[2:4])
    sys.exit()

from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402

import codex_agent as ca  # noqa: E402
import domains_agent as da  # noqa: E402
import large_agent as la  # noqa: E402
import demo_agent as d  # noqa: E402
import neo4j_agent as na  # noqa: E402
import neo4j3_agent as n3  # noqa: E402
import neo4j4_agent as n4  # noqa: E402

ROOT, PY, ARMS = ca.ROOT, ca.PY, ca.ARMS
STORE = ROOT / "stores/large1k.rl"  # the catsize experiment's store
STUB = "x"  # one letter: mcp__x__<server>__<tool> stays within 64 characters for every tool of the catalog
OUT = ROOT / "results/codex-agent506-runs.jsonl"
DEV = ROOT / "results/codex-agent506-dev.jsonl"
LOGS = ROOT / "results/codex-agent506-logs"
# run 2: the catsize held-out tasks; run 3 (PREREG "Codex client A/B, 506 tools, run 3"): the 8 new-domains tasks of run 1
# on the same 506 tools, sandbox /tmp/tg-domains (fetch with --allow-private-ips, pages on 127.0.0.1:8787)
EXPS = {"run2": dict(box=da.CBOX, private=False, tasks=da.SCENARIOS_CAT, reset=la.reset, check=la.done_v3, out=OUT, dev=DEV, logs=LOGS),
        "run3": dict(box=da.DBOX, private=True, tasks=da.SCENARIOS_NEW, reset=da.reset_new, check=da.done_new,
                     out=ROOT / "results/codex-agent506-run3.jsonl", dev=ROOT / "results/codex-agent506-run3-dev.jsonl",
                     logs=ROOT / "results/codex-agent506-run3-logs")}
# run 4 (PREREG "Codex client A/B, 506 tools, run 4 (post hoc)"): run 2's and run 3's tasks, 1 rep, named stubs in all
EXPS["run4"] = dict(EXPS["run3"], out=ROOT / "results/codex-agent506-run4.jsonl", dev=ROOT / "results/codex-agent506-run4-dev.jsonl",
                    logs=ROOT / "results/codex-agent506-run4-logs", split=True)
# run 5 (PREREG "Codex client A/B, run 5 (confirmatory)"): the 8 neo4j3 tasks (sandbox /tmp/tg-neo4j3/run, Relate on
# Bolt 7700 / MCP 8076), the 8 servers plus Neo4j's 3 and Relate's own (12 running), the 47 stub servers of run 4; the
# store is large1k.rl with the 31 tools of those 4 servers added by `toolgraph.py reindex` (large1k-neo4j.rl)
EXPS["run5"] = dict(box=n3.BOX, private=False, tasks=n3.SCENARIOS, reset=n3.reset, check=na.done, split=True,
                    store=ROOT / "stores/large1k-neo4j.rl", out=ROOT / "results/codex-agent506-run5.jsonl",
                    dev=ROOT / "results/codex-agent506-run5-dev.jsonl", logs=ROOT / "results/codex-agent506-run5-logs")
# run 6: run 5's servers and stubs; the store gets neo4j3.rl's knowledge of the Neo4j tools (store6) and serve.py runs
# keyless (find_tools by full-text search and the graph, no model call: with a key each find_tools took ~25 s on Codex's
# long queries). Dev runs on run 5's tasks (seen); the scored tasks are set in PREREG first
EXPS["run6"] = dict(EXPS["run5"], box=n4.BOX, tasks=n4.SCENARIOS, reset=n4.reset, run6=True,
                    store=ROOT / "stores/large1k-neo4j2.rl", keyless=True, out=ROOT / "results/codex-agent506-run6.jsonl",
                    dev=ROOT / "results/codex-agent506-run6-dev.jsonl", logs=ROOT / "results/codex-agent506-run6-logs")
# long-task probe (dev, unscored, no PREREG): large_agent's long tasks across four servers (restock, acme; then the
# reorder variants), Codex direct only: the 8 servers of servers.large.json, no stubs, in /tmp/tg-codex-long
LONG = Path("/tmp/tg-codex-long")
EXPS["long"] = dict(box=LONG, private=False, reset=la.reset_long, check=la.done_long, direct=True,
                    tasks={k: v.replace(str(la.BOX), str(LONG)).replace(str(la.LBOX), str(LONG))
                           for k, v in {**la.SCENARIOS_LONG, **la.SCENARIOS_LONG_NEW}.items()},
                    out=ROOT / "results/codex-long-probe-runs.jsonl", dev=ROOT / "results/codex-long-probe-runs.jsonl",
                    logs=ROOT / "results/codex-long-probe-logs")


def store6(out=ROOT / "stores/large1k-neo4j2.rl"):
    """large1k-neo4j.rl (run 5's store) plus what neo4j3.rl knows about the 31 Neo4j and Relate tools: its DEPENDS_ON
    edges touching them that run 5's store lacks (the builder's, and fix v2's refine, names, alternatives and fix
    edges), then the measured facts (eval/neo4j3_agent.py facts). large1k.rl's (:Meta) settings are kept. In run 5's
    store neo4j-cypher's and Relate's tools had no edge at all."""
    import relate
    shutil.copy(ROOT / "stores/large1k-neo4j.rl", out)
    src = relate.connect(str(ROOT / "stores/neo4j3.rl"), read_only=True)
    db = relate.connect(str(out))
    new = [r["n"] for r in db.execute("MATCH (t:Tool) WHERE t.server IN $s RETURN t.name AS n ORDER BY n", {"s": list(na.NEO4J)})]
    have = {(r["a"], r["b"], r["k"]) for r in db.execute(
        "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n OR b.name IN $n RETURN a.name AS a, b.name AS b, d.kind AS k", {"n": new})}
    add = [{"a": r["a"], "b": r["b"], "p": {k: v for k, v in r["p"].items() if not k.startswith("instead_")}} for r in src.execute(
        "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n OR b.name IN $n RETURN a.name AS a, b.name AS b, properties(d) AS p "
        "ORDER BY a, b", {"n": new}) if (r["a"], r["b"], r["p"]["kind"]) not in have]
    src.close()
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[d:DEPENDS_ON]->(b) SET d = e.p", {"e": add})
    db.close()
    print(f"store6: {len(add)} edges from neo4j3.rl added to {out.name}")
    n3.facts(out)
    tmp = out.with_suffix(".tmp.rl")  # `relate clone` writes the store without its WAL: half the size
    tmp.unlink(missing_ok=True)
    subprocess.run(["relate", "clone", str(out), str(tmp)], check=True, capture_output=True)
    tmp.chmod(0o664)
    tmp.replace(out)


SETS = {"v3": "run2", "new": "run3"}  # run 4's task sets: run 2's held-out tasks, run 3's new-domains tasks
EXP = EXPS["run2"]


# a line for the client prompt, both arms (dev only so far): Codex describes no MCP tool up front (they are deferred, found
# through ALL_TOOLS in its code-mode exec), and with a read-only sandbox it gave up on writes without looking (run 2)
HINT = (" Your MCP tools (listed in ALL_TOOLS) reach files, git, databases, memory and the web, and Codex's sandbox does not"
        " apply to them.")


def dev_tasks():  # large_agent v1 tasks: in neither run's scored set
    return {k: v.replace("/tmp/tg-large", str(EXP["box"])) for k, v in la.SCENARIOS.items()}


def catalog():
    tools = da.catalogs()[506]
    return tools, [t for t in tools if t["server"] not in da.RUNNING]


def definition(t, name):
    return {"name": name, "description": t.get("description") or "", "inputSchema": t.get("input_schema") or {"type": "object", "properties": {}}}


def servers(arm, tmp, lean=True):
    """{name: codex mcp_servers entry} for the arm (d.SPECS: the 8 running servers on /tmp/tg-catsize, setup_cat)."""
    _, extra = catalog()
    me = str(Path(__file__).resolve())
    real = {n: {"command": str(PY), "args": [me, "bridge", s["url"], s["auth"]]} if "url" in s else s for n, s in d.SPECS.items()}
    stubs = {}  # one stub per non-running server, under its own name
    for s in sorted({t["server"] for t in extra}):
        f = Path(tmp) / f"stub-{s}.json"
        f.write_text(json.dumps([definition(t, t["name"]) for t in extra if t["server"] == s]))
        stubs[s] = {"command": str(PY), "args": [me, "stub", str(f), s]}
    if EXP.get("direct"):  # the long-task probe: the running servers only
        specs = real
    elif arm == "all" and EXP.get("split"):  # run 4: the all arm gets the same 47 named stub servers as serve.py
        specs = {**real, **stubs}
    elif arm == "all":  # runs 2-3: the 440 tools under one stub server, x
        f = Path(tmp) / "stub-all.json"
        f.write_text(json.dumps([definition(t, f"{t['server']}__{t['name']}") for t in extra]))
        specs = {**d.SPECS, STUB: {"command": str(PY), "args": [me, "stub", str(f)]}}
    else:
        cfg = Path(tmp) / "servers.catsize506.json"
        cfg.write_text(json.dumps({"mcpServers": {**real, **stubs}}, indent=1))
        specs = {"toolgraph": {"command": str(PY), "args": [str(ROOT / "serve.py"), str(cfg), str(EXP.get("store", STORE))],
                               "env": {"TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_LEAN": "on" if lean else "off",
                                       **({"OPENAI_API_KEY": ""} if EXP.get("keyless") else {})}}}
    return {n: {"command": s["command"], "args": s.get("args", []), **({"env": s["env"]} if s.get("env") else {}),
                "startup_timeout_sec": 180, "tool_timeout_sec": 300, "default_tools_approval_mode": "approve"}
            for n, s in specs.items()}


def command(arm, prompt, tmp, cwd, lean):
    cmd = ["codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
           "-m", ca.MODEL, "--sandbox", "read-only", "-C", str(cwd), "-c", 'web_search="disabled"']
    for f in ca.OFF:
        cmd += ["--disable", f]
    for n, s in servers(arm, tmp, lean).items():
        cmd += ["-c", f"mcp_servers.{n}={ca.toml(s)}"]
    return cmd + [prompt]


def calls(events):
    """run 1's call log; a stub call (server x, tool github__create_issue) is logged as the tool it names."""
    return [dict(c, tool=c["via"].split(".", 1)[1].replace("__", ".", 1)) if c["via"].startswith(f"{STUB}.") else c
            for c in ca.calls(events)]


def run_one(arm, sc, task, rep, tag, check, lean=True, reset=la.reset):
    """Fresh reset, one codex exec, the check on the real state; None if every try ended on an API error."""
    LOGS = EXP["logs"]
    LOGS.mkdir(parents=True, exist_ok=True)
    for attempt in range(ca.TRIES):
        reset(sc)
        log = LOGS / (f"{tag}-{sc}-{arm}{'' if lean or arm == 'all' else '-full'}-rep{rep}" + (f"-try{attempt}" if attempt else "")
                      + (f"-{time.strftime('%H%M%S')}" if tag == "dev" else ""))  # dev runs repeat: keep every log
        with tempfile.TemporaryDirectory(prefix="tg-codex-") as tmp:
            cwd = Path(tmp) / "cwd"
            cwd.mkdir()
            t, status = time.time(), None
            with open(f"{log}.jsonl", "w") as out, open(f"{log}.stderr.txt", "w") as err:
                status = ca.launch(command(arm, ca.PROMPT.format(task=task, box=EXP["box"]), tmp, cwd, lean), out, err)
            wall = time.time() - t
        events = [json.loads(x) for x in open(f"{log}.jsonl") if x.strip().startswith("{")]
        s = {**ca.summary(events), **ca.refused(Path(f"{log}.stderr.txt"))}
        answered = any(e.get("type") == "turn.completed" for e in events)
        if not answered and status != "timeout" and attempt < ca.TRIES - 1:
            print(f"{sc} {arm} rep{rep}: no completed turn (exit {status}: {s['api_errors']}), redoing in 120 s", flush=True)
            time.sleep(120)
            continue
        if not answered and status != "timeout":
            return None
        r = {"scenario": sc, "arm": arm, "lean": lean if arm == "toolgraph" else None, "rep": rep, "model": ca.MODEL, "prompt": ca.PROMPT,
             "done": bool(check(sc)), **s, "wall_s": round(wall, 1), "exit": status, "calls": calls(events),
             "log": str(Path(f"{log}.jsonl").relative_to(ROOT))}
        r["find_tools"] = sum(c["tool"] == "find_tools" for c in r["calls"])
        if tag.startswith("dev") and arm == "toolgraph" and lean:
            r["lean_version"] = 4 if "sandbox" in ca.serve.LEAN_INSTRUCTIONS else 3  # 4: the run-3 sandbox sentence
        r["traps"] = da.traps(r)
        return r


def line(r):
    return (f"{r['scenario']} {r['arm']}{' full' if r.get('lean') is False else ''} rep{r['rep']}: done {r['done']} mcp {r['mcp_calls']} "
            f"find_tools {r['find_tools']} resources {r['codex_resource_calls']} shell {len(r['shell'])} patch {r['patch_rejected']} "
            f"in {r['input_tokens']:,} (cached {r['cached_input_tokens']:,}) out {r['output_tokens']:,} "
            f"absent {r['traps']['absent_server']} exit {r['exit']} {r['wall_s']:.0f}s")


def dead(r):
    """calls to a tool of a server that doesn't run (a stub); Neo4j's and Relate's servers run in run 5"""
    return sum("." in c["tool"] and c["tool"].split(".", 1)[0] not in na.RUNNING for c in r["calls"])


def score(f, expected):
    rs = ca.rows(f)
    groups = [("all", lambda r: r["arm"] == "all"), ("toolgraph", lambda r: r["arm"] == "toolgraph" and r.get("lean") is not False),
              ("toolgraph full", lambda r: r["arm"] == "toolgraph" and r.get("lean") is False)]
    if f in (DEV, EXP["dev"]):  # the lean answer's dev iterations (PREREG): 1 whole_request=true, 2 without it, 3 with main
        groups[1:2] = [(f"toolgraph lean{v}", lambda r, v=v: r["arm"] == "toolgraph" and r.get("lean_version") == v  # kept,
                        and not r.get("prompt_variant")) for v in (1, 2, 3, 4)]  # 4 with run 3's sandbox sentence
        groups[0:1] = [("all", lambda r: r["arm"] == "all" and not r.get("prompt_variant"))]
        groups += [(f"{a} +hint", lambda r, a=a: r["arm"] == a and bool(r.get("prompt_variant"))) for a in ARMS]
    print(f"{'arm':15} {'done':>7}  {'in/run':>9} {'cached/run':>10} {'uncached/run':>12} {'out/run':>8} {'mcp/run':>7} "
          f"{'find/run':>8} {'res/run':>7} {'shell':>5} {'patch':>5} {'wall/run':>8}  absent-server runs  any trap  dead-server calls")
    res, tok, inc = {}, {}, {}
    for a, keep in groups:
        g = [r for r in rs if keep(r)]
        if not g:
            continue
        n = len(g)
        res[a], tok[a], inc[a] = sum(r["done"] for r in g), sum(r["input_tokens"] for r in g) / n, expected - n
        print(f"{a:15} {res[a]:3}/{n:<3} {tok[a]:9,.0f} {sum(r['cached_input_tokens'] for r in g) / n:10,.0f} "
              f"{sum(r['uncached_input_tokens'] for r in g) / n:12,.0f} {sum(r['output_tokens'] for r in g) / n:8,.0f} "
              f"{sum(r['mcp_calls'] for r in g) / n:7.1f} {sum(r['find_tools'] for r in g) / n:8.1f} {sum(r['codex_resource_calls'] for r in g) / n:7.1f} "
              f"{sum(len(r['shell']) for r in g):5} {sum(r['patch_rejected'] for r in g):5} {sum(r['wall_s'] for r in g) / n:7.0f}s  "
              f"{sum(r['traps']['absent_server'] for r in g):3}                 {sum(any(r['traps'].values()) for r in g):3}"
              f"        {sum(dead(r) for r in g):3} of {sum(len(r['calls']) for r in g)} ({sum(dead(r) > 0 for r in g)} runs)"
              + (f"  ({inc[a]} incomplete)" if expected and inc[a] > 0 else ""))
    if f in (DEV, EXP["dev"]):
        for r in rs:
            print("  " + line(r))
    elif rs:
        print("per task (all/toolgraph): " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in EXP["tasks"]))
        z = {a: sum(r["mcp_calls"] == 0 for r in rs if r["arm"] == a) for a in ARMS}
        print(f"runs with 0 MCP calls: all {z['all']}, toolgraph {z['toolgraph']}")
        print(f"claim rule (primary: toolgraph {res.get('toolgraph', 0)} >= all {res.get('all', 0)} - 2 of 16, at most 2 incomplete per arm "
              f"(all {inc.get('all', 16)}, toolgraph {inc.get('toolgraph', 16)})): "
              + ("not decided (incomplete)" if max(inc.get(a, 16) for a in ARMS) > 2 else "met" if res["toolgraph"] >= res["all"] - 2 else "not met")
              + f"; secondary (input tokens per run lower with toolgraph: {tok.get('toolgraph', 0):,.0f} vs {tok.get('all', 0):,.0f}): "
              + ("yes" if tok.get("toolgraph", 0) < tok.get("all", 0) else "no"))


def score6():
    """run 6 (PREREG "Codex client A/B, run 6", and its second rep): rep 0's table and rules, then rep 1's, then pooled."""
    rows = ca.rows(EXP["out"])
    for label, keep, n_exp, slack in (("rep 0", lambda r: r["rep"] == 0, 8, 1), ("rep 1", lambda r: r["rep"] == 1, 8, 1),
                                      ("pooled", lambda r: True, 16, 2)):
        rs = [r for r in rows if keep(r)]
        if label != "rep 0" and not any(r["rep"] == 1 for r in rows):
            break
        if label != "rep 0":
            print(f"== {label}")
        print(f"{'arm':10} {'done':>7} {'failed/run':>10} {'uncached/run':>12} {'in/run':>9} {'cached/run':>10} {'out/run':>8} "
              f"{'mcp/run':>7} {'find/run':>8} {'wall/run':>8}  dead-server calls")
        res, fail, unc, inc = {}, {}, {}, {}
        for a in ARMS:
            h = [r for r in rs if r["arm"] == a]
            n = len(h) or 1
            res[a], inc[a] = sum(r["done"] for r in h), n_exp - len(h)
            fail[a] = sum(sum(bool(c.get("error")) for c in r["calls"]) for r in h) / n
            unc[a] = sum(r["uncached_input_tokens"] for r in h) / n
            print(f"{a:10} {res[a]:3}/{len(h):<3} {fail[a]:10.2f} {unc[a]:12,.0f} {sum(r['input_tokens'] for r in h) / n:9,.0f} "
                  f"{sum(r['cached_input_tokens'] for r in h) / n:10,.0f} {sum(r['output_tokens'] for r in h) / n:8,.0f} "
                  f"{sum(r['mcp_calls'] for r in h) / n:7.1f} {sum(r['find_tools'] for r in h) / n:8.1f} {sum(r['wall_s'] for r in h) / n:7.0f}s  "
                  f"{sum(map(dead, h)):3}" + (f"  ({inc[a]} incomplete)" if inc[a] > 0 else ""))
        if not rs:
            return
        print("per task (all/toolgraph): " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in EXP["tasks"]))
        if max(inc.values()) > slack:
            print("claim rules: not decided (incomplete)")
            continue
        if label == "pooled":  # the tools measured failing on Relate (store facts APOC, DDL): get_neo4j_schema; CREATE ... INDEX/CONSTRAINT
            known = lambda c: c["tool"].endswith("get_neo4j_schema") or (c["tool"].endswith("write_neo4j_cypher") and bool(
                re.search(r"CREATE\s+(\w+\s+)?(INDEX|CONSTRAINT)", json.dumps(c.get("arguments") or {}), re.I)))
            k = {a: [sum(map(known, r["calls"])) for r in rs if r["arm"] == a] for a in ARMS}
            print("calls to tools measured failing on Relate: " + "; ".join(f"{a} {sum(v)} in {sum(x > 0 for x in v)} of {len(v)} runs" for a, v in k.items()))
        p, s1, s2 = res["toolgraph"] >= res["all"] - slack, fail["toolgraph"] < fail["all"], unc["toolgraph"] < unc["all"]
        print(f"primary (done {res['toolgraph']} >= {res['all']} - {slack}): {'met' if p else 'not met'}; "
              f"secondary 1 (failed calls/run {fail['toolgraph']:.2f} < {fail['all']:.2f}): {'met' if s1 else 'not met'}; "
              f"secondary 2 (uncached input/run {unc['toolgraph']:,.0f} < {unc['all']:,.0f}): {'met' if s2 else 'not met'}")


def score4():
    """run 4: the table per task set and pooled, each with the claim rule (primary on each set and pooled)."""
    rs = ca.rows(EXPS["run4"]["out"])
    for k, label, exp in (("v3", "run 2's held-out tasks (v3)", 8), ("new", "run 3's new-domains tasks", 8), (None, "pooled", 16)):
        g = [r for r in rs if k is None or r["set"] == k]
        print(f"== {label}")
        print(f"{'arm':10} {'done':>7}  {'in/run':>9} {'cached/run':>10} {'uncached/run':>12} {'mcp/run':>7} {'find/run':>8} "
              f"{'0-mcp':>5} {'wall/run':>8}  dead-server calls  runs with a dead call")
        res, tok, inc = {}, {}, {}
        for a in ARMS:
            h = [r for r in g if r["arm"] == a]
            n = len(h) or 1
            res[a], tok[a], inc[a] = sum(r["done"] for r in h), sum(r["input_tokens"] for r in h) / n, exp - len(h)
            print(f"{a:10} {res[a]:3}/{len(h):<3} {tok[a]:9,.0f} {sum(r['cached_input_tokens'] for r in h) / n:10,.0f} "
                  f"{sum(r['uncached_input_tokens'] for r in h) / n:12,.0f} {sum(r['mcp_calls'] for r in h) / n:7.1f} "
                  f"{sum(r['find_tools'] for r in h) / n:8.1f} {sum(r['mcp_calls'] == 0 for r in h):5} {sum(r['wall_s'] for r in h) / n:7.0f}s  "
                  f"{sum(map(dead, h)):3} of {sum(len(r['calls']) for r in h):<4}        {sum(dead(r) > 0 for r in h):3}"
                  + (f"  ({inc[a]} incomplete)" if inc[a] > 0 else ""))
        if g:
            tasks = list(dict.fromkeys(r["scenario"] for r in g))
            print("per task (all/toolgraph): " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in g if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in tasks))
        lim = 1 if k else 2  # incomplete runs allowed per arm: 1 per set, 2 pooled
        print(f"claim rule (primary: toolgraph {res['toolgraph']} >= all {res['all']} - 2 of {exp}): "
              + ("not decided (incomplete)" if max(inc.values()) > lim else "met" if res["toolgraph"] >= res["all"] - 2 else "not met")
              + f"; secondary (input tokens per run lower with toolgraph: {tok['toolgraph']:,.0f} vs {tok['all']:,.0f}): "
              + ("yes" if tok["toolgraph"] < tok["all"] else "no"))


if __name__ == "__main__":
    if sys.argv[1:2] in (["run3"], ["run4"], ["run5"], ["run6"], ["long"]):
        EXP = EXPS[sys.argv.pop(1)]
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if EXP.get("run6") and cmd == "dev":  # dev: run 5's tasks (seen) in run 5's world, with run 6's store and keyless serve.py
        EXP = dict(EXP, box=n3.BOX, tasks=n3.SCENARIOS, reset=n3.reset)
    da.sandbox(EXP["box"], fetch_private=EXP["private"])  # d.SPECS and la.BOX/REPO/DB (run 2: /tmp/tg-catsize, as setup_cat)
    srv = da.web() if EXP["private"] and cmd in ("dev", "run") else None  # run 3: the new-domains pages
    if EXP.get("run6"):  # the makerspace world (neo4j4_agent); dev: run 5's world and tasks
        n3.use_new() if cmd == "dev" else n4.use_new()
        na.setup()
        import atexit
        atexit.register(na.stop)
    if EXP is EXPS["run5"]:  # d.SPECS += Neo4j's 3 servers and Relate's (ports 7700/8076); dev: the neo4j2 tasks there
        n3.use_dev() if cmd == "dev" else n3.use_new()
        na.setup()
        import atexit
        atexit.register(na.stop)  # the `relate serve` the last reset started
    if cmd == "tools":
        if EXP in (EXPS["run5"], EXPS["run6"]):
            na.reset("deposit" if EXP.get("run6") else "reprice")  # a fresh sandbox and Relate on 7700/8076, for the bridge to reach
        with tempfile.TemporaryDirectory() as tmp:
            from mcp_tools import Session
            for arm in ARMS:
                names = []
                for n, s in servers(arm, tmp).items():
                    ses = Session(n, s)
                    names += [f"{n}.{t['name']}" for t in ses.tools()]
                    ses.close()  # its whole process group (uvx and its python)
                print(f"{arm}: {len(names)} MCP tools from {len({n.split('.')[0] for n in names})} servers")
    elif cmd == "store6":
        store6()
    elif cmd == "score" and EXP.get("run6") and sys.argv[2:3] != ["dev"]:
        score6()
    elif cmd == "score" and EXP is EXPS["run4"]:
        score4()
    elif cmd == "score":
        score(EXP["dev"] if sys.argv[2:3] == ["dev"] else EXP["out"], 0 if sys.argv[2:3] == ["dev"] else 16)
    elif cmd == "probe" and EXP is EXPS["long"]:  # long probe SC...: one direct run each, with the hint
        ca.PROMPT += HINT
        for sc in sys.argv[2:]:
            r = run_one("all", sc, EXP["tasks"][sc], 0, "probe", la.done_long, reset=la.reset_long)
            if r is None:
                print(f"{sc}: incomplete (API errors)", flush=True)
                continue
            branch = la.WANT[sc][0]
            r.update(arm="direct", parts=la.parts_long(sc), main_head=la.git("log", "-1", "--format=%h %s", "main").strip(),
                     branch_head=la.git("log", "-1", "--format=%h %s", branch).strip() if la.git("branch", "--list", branch).strip() else None,
                     current_branch=la.git("branch", "--show-current").strip(),
                     git_calls=[c["tool"] + " " + json.dumps(c["arguments"])[:160] for c in r["calls"] if c["tool"].startswith("git.")])
            with open(EXP["out"], "a") as f:
                f.write(json.dumps(r) + "\n")
            print(line(r), "| parts", r["parts"], "| main:", r["main_head"], "| branch:", r["branch_head"], flush=True)
            print("  reply:", r["reply"][:400].replace("\n", " "), flush=True)
    elif cmd == "dev" and EXP.get("run6"):  # dev: one of run 5's tasks (seen), with the hint
        sc, arm = sys.argv[2], sys.argv[3]
        ca.PROMPT += HINT
        try:
            r = run_one(arm, sc, EXP["tasks"][sc], -1, "dev", EXP["check"], reset=EXP["reset"])
        finally:
            na.stop()
        if r is None:
            sys.exit("dev: incomplete (API errors)")
        with open(EXP["dev"], "a") as f:
            f.write(json.dumps(r) + "\n")
        print(line(r))
        for c in r["calls"]:
            print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:160].replace("\n", " "))
        print("reply:", r["reply"][:300])
    elif cmd == "dev" and EXP is EXPS["run5"]:  # a neo4j2 task (fix v2's design set, not one of the 8), with the hint
        sc, arm = sys.argv[2], sys.argv[3]
        ca.PROMPT += HINT
        try:
            r = run_one(arm, sc, na.SCENARIOS[sc], -1, "dev", na.done, reset=na.reset)
        finally:
            na.stop()
        if r is None:
            sys.exit("dev: incomplete (API errors)")
        with open(EXP["dev"], "a") as f:
            f.write(json.dumps(r) + "\n")
        print(line(r))
        for c in r["calls"]:
            print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
        print("reply:", r["reply"][:300])
    elif cmd == "dev":
        sc, arm = sys.argv[2], sys.argv[3]
        if "hint" in sys.argv[4:]:
            ca.PROMPT += HINT
        r = run_one(arm, sc, dev_tasks()[sc], -1, "devhint" if "hint" in sys.argv[4:] else "dev", la.done, lean="full" not in sys.argv[4:])
        if "hint" in sys.argv[4:]:
            r["prompt_variant"] = "tools-hint: " + HINT.strip()
        if r is None:
            sys.exit("dev: incomplete (API errors)")
        with open(EXP["dev"], "a") as f:
            f.write(json.dumps(r) + "\n")
        print(line(r))
        for c in r["calls"]:
            print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
        print("reply:", r["reply"][:300])
    elif cmd == "run" and EXP is EXPS["run4"]:  # one rep; the arm order alternates task by task over the 16
        ca.PROMPT += HINT
        base, cells = EXP, [(k, sc) for k, e in SETS.items() for sc in EXPS[e]["tasks"]]
        srv = srv or da.web()
        for i, (k, sc) in enumerate(cells):
            sub = EXPS[SETS[k]]
            EXP = dict(sub, out=base["out"], logs=base["logs"], split=True)
            da.sandbox(sub["box"], fetch_private=sub["private"])
            for arm in (ARMS if i % 2 == 0 else ARMS[::-1]):
                if (k, sc, arm) in {(r["set"], r["scenario"], r["arm"]) for r in ca.rows(base["out"])}:
                    continue
                r = run_one(arm, sc, sub["tasks"][sc], 0, f"run-{k}", sub["check"], reset=sub["reset"])
                if r is None:
                    print(f"{k} {sc} {arm}: INCOMPLETE (API errors, {ca.TRIES} tries)", flush=True)
                    continue
                r["set"] = k
                with open(base["out"], "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(k, line(r), flush=True)
    elif cmd == "run":
        if EXP in (EXPS["run3"], EXPS["run5"], EXPS["run6"]):  # PREREG "Codex client A/B, 506 tools, run 3" (and run 5): the hint in both arms' prompt
            ca.PROMPT += HINT
        reps = (int(sys.argv[2]) if len(sys.argv) > 2 else 1) if EXP.get("run6") else int(sys.argv[2]) if len(sys.argv) > 2 else 2
        for rep in range(reps):  # rep 0: all then toolgraph per task; rep 1: toolgraph then all (as run 1)
            for i, sc in enumerate(EXP["tasks"]):  # run 6: the order alternates task by task, reversed in rep 1
                for arm in (ARMS if ((i + rep) if EXP.get("run6") else rep) % 2 == 0 else ARMS[::-1]):
                    if (rep, sc, arm) in {(r["rep"], r["scenario"], r["arm"]) for r in ca.rows(EXP["out"])}:
                        continue
                    r = run_one(arm, sc, EXP["tasks"][sc], rep, "run", EXP["check"], reset=EXP["reset"])
                    if r is None:
                        print(f"{sc} {arm} rep{rep}: INCOMPLETE (API errors, {ca.TRIES} tries)", flush=True)
                        continue
                    with open(EXP["out"], "a") as f:
                        f.write(json.dumps(r) + "\n")
                    print(line(r), flush=True)
    else:
        print(__doc__)
