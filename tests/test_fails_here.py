"""What fails on your setup, learned from call_tool and reviewed, end to end over stdio, keyless.

A fake stdio MCP server "pkg": pip_install always errors (pip is not installed here), uv_install and run_script work;
the store says run_script needs pip_install. Two serve.py sessions (two runs in the experience memory) call pip_install
(it fails with the same error), then uv_install and run_script. The memory then holds a proposed "fails here" fact
(memory.py review), and the graph is unchanged: find_tools still numbers pip_install as step 1. After
`memory.py accept-fact` a new session's find_tools marks pip_install not a step ("failed here 2 times ...") with
uv_install in its place, and a failed pip_install call names uv_install.
.venv/bin/python tests/test_fails_here.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]
import json
import os
import subprocess
import tempfile

import relate

import contracts
import serve
import toolgraph as tg

FAKE = r'''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    name = (m.get("params") or {}).get("name")
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "pkg", "version": "0"}}
         if m["method"] == "initialize" else
         {"isError": True, "content": [{"type": "text", "text": "pip: command not found: /usr/bin/pip (exit 127)"}]} if name == "pip_install" else
         {"content": [{"type": "text", "text": "ok"}]})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''
TOOLS = [("pkg.pip_install", "Install a Python package with pip"), ("pkg.uv_install", "Install a Python package with uv"),
         ("pkg.run_script", "Run a Python script; its packages must be installed first")]
TASK = "Run my Python script"


def session(d, *calls):
    """One serve.py session: find_tools(TASK), then call_tool for each name. -> (the answer's entries, the call results)."""
    p = subprocess.Popen([sys.executable, str(_root / "serve.py"), str(d / "servers.json"), str(d / "g.rl")], text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "on", "TOOLGRAPH_REPLAY_SERVERS": ""})
    n = [0]

    def ask(method, params):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n")
        p.stdin.flush()
        while (msg := json.loads(p.stdout.readline())).get("id") != n[0]:
            pass
        return msg["result"]
    ask("initialize", {"protocolVersion": "2025-06-18"})
    found = json.loads(next(c["text"] for c in ask("tools/call", {"name": "find_tools", "arguments": {"task": TASK}})["content"] if c["text"].lstrip().startswith("[")))
    out = [ask("tools/call", {"name": "call_tool", "arguments": {"name": c, "arguments": {"package": "requests"}}}) for c in calls]
    p.stdin.close()
    p.wait()
    return {t["name"]: t for t in found}, out


def main():
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        d = Path(d)
        (d / "fake.py").write_text(FAKE)
        json.dump({"mcpServers": {"pkg": {"command": sys.executable, "args": [str(d / "fake.py")]}}}, open(d / "servers.json", "w"))
        g = relate.connect(str(d / "g.rl"))
        g.execute(contracts.GRAPH_TYPE)
        g.execute("UNWIND $t AS t CREATE (:Tool {name: t[0], server: 'pkg', description: t[1], schema: '{}'})", {"t": TOOLS})
        g.execute("MATCH (a:Tool {name: 'pkg.run_script'}), (b:Tool {name: 'pkg.pip_install'}) CREATE (a)-[:DEPENDS_ON "
                  "{kind: 'precondition', required: true, reason: 'its packages must be installed', source: 'test'}]->(b)")
        g.execute(tg.WORDS)
        g.execute(tg.TEXT_INDEX)
        g.close()
        for _ in range(2):  # two runs: pip_install fails the same way, uv_install then does the job
            found, out = session(d, "pkg.pip_install", "pkg.uv_install", "pkg.run_script")
            assert found["pkg.pip_install"]["step"] == 1 and found["pkg.run_script"]["step"] == 2, found
            assert [bool(o.get("isError")) for o in out] == [True, False, False], out
        rev = subprocess.run([sys.executable, str(_root / "memory.py"), "review", str(d / "g.rl")], capture_output=True, text=True, check=True)
        [f] = json.loads(rev.stdout[rev.stdout.index("{"):])["fails here"]
        assert {k: f[k] for k in ("tool", "count", "instead", "status")} == {
            "tool": "pkg.pip_install", "count": 2, "instead": "pkg.uv_install", "status": "proposed"}, f
        assert f["error"] == "pip: command not found: /usr/bin/pip (exit 127)", f
        found, _ = session(d)  # proposed only: the graph is unchanged
        assert found["pkg.pip_install"]["step"] == 1 and "only_if_needed" not in found["pkg.pip_install"], found
        acc = subprocess.run([sys.executable, str(_root / "memory.py"), "accept-fact", str(d / "g.rl"), "pkg.pip_install"],
                             capture_output=True, text=True, check=True)
        assert "pkg.pip_install -> pkg.uv_install: fails here (failed here 2 times in 2 runs (" in acc.stdout, acc.stdout
        found, out = session(d, "pkg.pip_install")
        pip, uv, run = found["pkg.pip_install"], found["pkg.uv_install"], found["pkg.run_script"]
        assert pip["step"] is None and pip["how"] == serve.FAILS_HERE, pip
        assert pip["only_if_needed"] == ["instead pkg.uv_install: " + f"failed here 2 times in 2 runs ({f['since']}"
                                         + ("" if f["since"] == f["last"] else f" to {f['last']}") + "): " + f["error"]], pip
        assert uv["step"] == 1 and run["step"] == 2 and [x["tool"] for x in run["needs"]] == ["pkg.uv_install"], (uv, run)
        assert "Call pkg.uv_install instead." in json.dumps(out[0]), out  # a failed call names the tool to use
    print("fails-here: ok")


if __name__ == "__main__":
    main()
