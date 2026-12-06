"""A server that fails in a session is left out of find_tools for the rest of it, over real MCP stdio, keyless.

serve.py on stores/demo.rl with git played by a stand-in that answers every call "unknown server git" (the stub
convention), fetch by a command that doesn't exist (fails to start), and time by an echo server. After the failed calls
find_tools offers no git or fetch tool, says once which servers it left out, and the live server's tools still come.
.venv/bin/python tests/test_down.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUB = r'''
import json, sys
name = sys.argv[1]
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": name, "version": "0"}}
         if m["method"] == "initialize" else
         {"isError": True, "content": [{"type": "text", "text": f"unknown server {name}"}]} if name != "time" else
         {"content": [{"type": "text", "text": "12:00"}]})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''

with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/demo.rl", d / "demo.rl")  # serve.py appends its call log next to the store
    (d / "stub.py").write_text(STUB)
    json.dump({"mcpServers": {"git": {"command": sys.executable, "args": [str(d / "stub.py"), "git"]},
                              "time": {"command": sys.executable, "args": [str(d / "stub.py"), "time"]},
                              "fetch": {"command": str(d / "no-such-command")}}}, open(d / "servers.json", "w"))
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off"}
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / "servers.json"), str(d / "demo.rl")],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
    n = [0]

    def ask(method, params=None):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        while True:
            msg = json.loads(p.stdout.readline())
            if msg.get("id") == n[0]:
                return msg

    def find(task):
        return "\n".join(c["text"] for c in ask("tools/call", {"name": "find_tools", "arguments": {"task": task}})["result"]["content"])

    def call(name, **a):
        return ask("tools/call", {"name": "call_tool", "arguments": {"name": name, **a}})
    ask("initialize", {"protocolVersion": "2025-06-18"})
    GIT, WEB, TIME = "commit my changes to git", "fetch the web page https://example.com", "what time is it in Tokyo"
    assert '"git.' in find(GIT) and '"fetch.' in find(WEB), "both servers offered before any call"
    assert "unknown server git" in json.dumps(call("git.git_status", repo_path="/tmp"))
    got = find(GIT)
    assert '"git.' not in got and "Toolgraph: left out the tools of servers that failed in this session: git." in got, got
    assert "left out" not in find(GIT)  # said once
    call("fetch.fetch", url="https://example.com")  # the command doesn't exist: the server never starts
    got = find(WEB)
    assert '"fetch.' not in got and "servers that failed in this session: fetch." in got, got
    assert '"time.get_current_time"' in find(TIME)  # the live server's tools still come
    p.stdin.close()
    p.wait(10)
print("down: ok")
