"""Side by side on the real demo MCP servers: the same model, the same task, three ways to give it tools.

  flat     the 10 tools nearest to the task (vector search), as plain function tools
  all      all 43 tools of the 5 servers
  toolgraph  find_tools + call_tool (serve.py's tools): the agent asks for the tools of a task, then calls them

Each run starts fresh servers on a reset sandbox (/tmp/tg-sandbox) and is scored on the real state afterwards (the
memory graph, the git log, the file on disk). Needs a key (.env), npx and uvx, and network access for fetch.

  .venv/bin/python eval/demo_agent.py [repeats]        # -> results/demo-agent-<model>.jsonl
  .venv/bin/python eval/demo_agent.py score            # table, and site/scoreboard.json for the pages
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import subprocess
import sys
import time
from pathlib import Path

import relate

import hybrid
import serve
import toolgraph as tg
from mcp_tools import Session

ROOT = Path(__file__).resolve().parents[1]
BOX = Path("/tmp/tg-sandbox")
SPECS = json.load(open(ROOT / "catalogs/servers.demo.json"))["mcpServers"]
CATALOG = {f"{t['server']}.{t['name']}": t for t in json.load(open(ROOT / "catalogs/catalog.demo.json"))}
MODELS = ("gpt-oss-120b", "qwen3.6-35b-a3b")
ARMS = ("flat", "all", "toolgraph")
SYSTEM = "You are an agent that completes the user's request with tools. Do it, don't ask questions. {extra}"
TURNS = 15  # model turns a run may take (large_agent.py long: 30)
GUARDED = False  # True (PREREG "Guards and the environment graph on"): call_tool runs through serve.guarded_call, a fresh environment graph per run
KEEP_ENV = None  # a directory (PREREG "Refusals in real runs"): the run's environment graph is copied there before it is deleted
TOLERANT = False  # True: call_tool resolves names and argument types as serve.py does since the runtime fix (large_agent.py v2)
TG_NOTE = ("call find_tools(task) to get the tools for a task, in run order (step 1 first) with why each is needed, "
           "then run each one with call_tool(name, arguments). Call find_tools again for another part of the request.")


def sh(*cmd):
    subprocess.run(cmd, cwd=BOX, check=True, capture_output=True)


def reset(scenario):
    subprocess.run(["rm", "-rf", str(BOX)], check=True)
    BOX.mkdir()
    if scenario == "git":
        sh("git", "init", "-q")
        sh("git", "config", "user.name", "Demo")
        sh("git", "config", "user.email", "demo@example.com")
        (BOX / "README.md").write_text("# sandbox\n")
        sh("git", "add", "README.md")
        sh("git", "commit", "-qm", "init")
        (BOX / "notes.txt").write_text("graphs make tool chains explicit\n")


def done(scenario):
    if scenario == "memory":
        f = BOX / "memory.jsonl"
        rows = [json.loads(line) for line in open(f)] if f.exists() else []
        return any(r.get("type") == "entity" and r.get("name", "").lower() == "ada" and
                   any("graph" in o.lower() for o in r.get("observations", [])) for r in rows)
    if scenario == "git":
        out = subprocess.run(["git", "show", "--name-only", "--format=%s", "HEAD"], cwd=BOX, capture_output=True, text=True).stdout
        return out.startswith("Add notes") and "notes.txt" in out
    f = BOX / "example.md"
    return f.exists() and "Example Domain" in f.read_text()


SCENARIOS = {
    "memory": "Add the observation 'likes graphs' to Ada in the memory knowledge graph.",
    "git": "Commit my changes in /tmp/tg-sandbox with the message 'Add notes'.",
    "fetch": "Fetch https://example.com and save the page text to /tmp/tg-sandbox/example.md.",
}


def fn(name):  # function names can't hold dots
    t = CATALOG[name]
    return {"type": "function", "function": {"name": name.replace(".", "__"), "description": t["description"][:1000],
                                             "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}


META = [{"type": "function", "function": {"name": "find_tools", "description": serve.FIND["description"],
                                          "parameters": serve.FIND["inputSchema"]}},
        {"type": "function", "function": {"name": "call_tool", "description": serve.CALL["description"],
                                          "parameters": serve.CALL["inputSchema"]}}]


def run_one(model, arm, scenario, db):
    reset(scenario)
    sessions = {}

    def call(name, args):
        server, _, tool = name.partition(".")  # a bare tool name is an unknown server, not a crash
        if server not in SPECS:
            return {"isError": True, "content": [{"type": "text", "text": f"unknown server {server}"}]}
        if server not in sessions:
            sessions[server] = Session(server, SPECS[server])
        try:
            return sessions[server].request("tools/call", {"name": tool, "arguments": args or {}})
        except Exception as e:
            return {"isError": True, "content": [{"type": "text", "text": str(e)[:500]}]}

    task = SCENARIOS[scenario]
    known = serve.catalog(db) if TOLERANT else {}
    ran, envdir = set(), None  # GUARDED: the tools that ran without error, as serve.py's done
    if GUARDED:
        import shutil
        import tempfile
        import datagraph
        serve.GUARDS = True
        serve.session_results.clear(), serve.session_called.clear(), serve.last_arguments.clear(), serve.REFUSED.clear()
        envdir = tempfile.mkdtemp(prefix="tg-ab-env-")
        serve.env_graph = datagraph.Env(f"{envdir}/env.rl")
        raw = call

        def call(name, args):  # as serve.py's call: done, and listings into the environment graph
            out = raw(name, args)
            if not out.get("isError"):
                ran.add(name)
            if "content" in out:
                serve.env_graph.observe(name, args or {}, out)
            return out
    if arm == "toolgraph":
        tools, extra = META, "To find tools, " + TG_NOTE
    else:
        names = list(tg.search(db, task))[:10] if arm == "flat" else list(CATALOG)
        tools, extra = [fn(n) for n in names], f"The sandbox directory is {BOX}."
    if arm == "all+graph":  # hybrid.py (PREREG "Hybrid auto mode"): all's tools, each with its required prerequisites
        hint, hcat = hybrid.hints(db), {k: {"description": v.get("description") or "", "input_schema": v.get("input_schema") or {}}
                                         for k, v in CATALOG.items()}
        tools = [{**t, "function": {**t["function"], "description": t["function"]["description"] + f"\n{hint[n]}"}} if n in hint else t
                 for n, t in zip(names, tools)]
    if arm == "toolgraph":
        extra += f" The sandbox directory is {BOX}."
    msgs = [{"role": "system", "content": SYSTEM.format(extra=extra)}, {"role": "user", "content": task}]
    log, turns, prompt_tokens, kept_env = [], 0, 0, None
    try:
        for turns in range(1, TURNS + 1):
            r = tg.api("/chat/completions", {"model": model, "temperature": 0, "messages": msgs, "tools": tools})
            prompt_tokens += (r.get("usage") or {}).get("prompt_tokens", 0)
            m = r["choices"][0]["message"]
            msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
            if not m.get("tool_calls"):
                break
            for c in m["tool_calls"]:
                n = c["function"]["name"]
                try:
                    a = json.loads(c["function"].get("arguments") or "{}")
                except Exception:
                    a = {}
                # TOLERANT: a tool the model calls directly in the toolgraph arm (not offered there) runs like call_tool
                direct = TOLERANT and arm == "toolgraph" and n not in ("find_tools", "call_tool")
                args = a  # logged with the call (replayable: eval/replay_coldopen.py)
                mark = {"direct": True} if direct else {}
                if n == "find_tools":
                    plan = serve.find_tools(db, a.get("task", ""))
                    res = {"content": [{"type": "text", "text": json.dumps(plan)}]}
                    top = next((t["name"] for t in plan if t.get("role") == "main"), None)
                    if GUARDED and top and (note := serve.env_graph.context(top.split(".")[0])):  # as serve.py
                        res["content"].append({"type": "text", "text": note})
                elif n == "call_tool" or direct:
                    n, args = (n, a) if direct else (a.get("name", ""), serve.call_args(a))  # as serve.py unpacks call_tool (flat since ecbc3eb)
                    try:
                        n, args = serve.tolerant(known, n, args) if TOLERANT else (n, args)
                        res = serve.guarded_call(db, call, n, args, ran) if GUARDED else call(n, args)
                    except ValueError as e:  # as serve.py: a tool of a running server the store lacks is forwarded,
                        res = call(n, args) if "." in str(n) and str(n).split(".", 1)[0] in SPECS else {  # else not called
                            "isError": True, "content": [{"type": "text", "text": f"Toolgraph: not called. {e}"}]}
                elif arm == "all+graph":  # as serve.py runs a call in auto mode: tolerant names, else the nearest tool, said so
                    asked = n
                    try:
                        n, args, note = hybrid.route(hcat, asked, a)
                        res = hybrid.noted(call(n, args), note)
                    except ValueError as e:
                        n, note, res = asked.replace("__", ".", 1), None, {"isError": True, "content": [{"type": "text", "text": f"Toolgraph: not called. {e}"}]}
                    mark = {"asked": asked, "redirected": True} if note else {"asked": asked} if n != asked.replace("__", ".", 1) else {}
                else:
                    res = call(n.replace("__", ".", 1), a)
                    n = n.replace("__", ".", 1)
                text = "\n".join(x.get("text", "") for x in res.get("content", []) if x.get("type") == "text")
                log.append({"tool": n, "error": bool(res.get("isError")), "result": text[:200], "arguments": args,
                            **mark})
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text[:6000]})
    finally:
        if envdir:
            serve.env_graph.close()
            serve.env_graph = None
            if KEEP_ENV:
                KEEP_ENV.mkdir(parents=True, exist_ok=True)
                kept_env = KEEP_ENV / f"{model}-{arm}-{scenario}-{len(list(KEEP_ENV.glob(f'{model}-{arm}-{scenario}-*.rl')))}.rl"
                shutil.copyfile(f"{envdir}/env.rl", kept_env)
            shutil.rmtree(envdir, ignore_errors=True)
        for s in sessions.values():  # servers exit when stdin closes
            s.p.stdin.close()
            try:
                s.p.wait(10)
            except subprocess.TimeoutExpired:
                s.close()
    return {"model": model, "arm": arm, "scenario": scenario, "turns": turns, "errors": sum(x["error"] for x in log),
            "done": done(scenario), "prompt_tokens": prompt_tokens, "calls": log, "reply": (m.get("content") or "")[:300],
            **({"env": str(kept_env.relative_to(KEEP_ENV.parents[1]))} if kept_env else {})}


def score():
    rows = [json.loads(line) for f in sorted((ROOT / "results").glob("demo-agent-*.jsonl")) for line in open(f)]
    out = {}
    for r in rows:
        out.setdefault((r["model"], r["scenario"], r["arm"]), []).append(r)
    for (model, sc, arm), rs in sorted(out.items()):
        print(f"{model:16} {sc:7} {arm:9} done {sum(r['done'] for r in rs)}/{len(rs)}  turns {sum(r['turns'] for r in rs) / len(rs):.1f}  "
              f"errors {sum(r['errors'] for r in rs) / len(rs):.1f}  prompt tokens {sum(r['prompt_tokens'] for r in rs) / len(rs):.0f}")
    # the pages show the 126-tool run (large_agent.py score v2 writes site/scoreboard.json); scoring this one leaves it
    return out


def write_board(rows, title):  # site/scoreboard.json, read by both pages; large_agent.py score v2 writes it too
    board = {"title": title, "models": sorted({r["model"] for r in rows}), "tasks": SCENARIOS, "arms": {
        arm: {"done": sum(r["done"] for r in rs), "runs": len(rs), "turns": round(sum(r["turns"] for r in rs) / len(rs), 1),
              "errors": round(sum(r["errors"] for r in rs) / len(rs), 2), "prompt_tokens": round(sum(r["prompt_tokens"] for r in rs) / len(rs)),
              "by_task": {sc: f"{sum(r['done'] for r in rs if r['scenario'] == sc)}/{sum(r['scenario'] == sc for r in rs)}" for sc in SCENARIOS}}
        for arm in ARMS for rs in [[r for r in rows if r["arm"] == arm]] if rs}}
    json.dump(board, open(ROOT / "site/scoreboard.json", "w"), indent=1)


if __name__ == "__main__":
    if sys.argv[1:] == ["score"]:
        score()
        sys.exit()
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    tg.V = "v5"
    db = relate.connect(str(ROOT / "stores/demo.rl"), read_only=True)
    for model in MODELS:
        with open(ROOT / f"results/demo-agent-{model}.jsonl", "a") as f:
            for rep in range(reps):
                for sc in SCENARIOS:
                    for arm in ARMS:
                        t = time.time()
                        r = run_one(model, arm, sc, db)
                        f.write(json.dumps(r) + "\n")
                        f.flush()
                        print(f"{model} {sc} {arm} rep{rep}: done {r['done']} turns {r['turns']} errors {r['errors']} ({time.time() - t:.0f}s)", flush=True)
