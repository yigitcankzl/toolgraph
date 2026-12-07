"""A tool called by its own name over real MCP stdio (PREREG "MCPMark's own harness, after the fix"), keyless.

serve.py on stores/mcpmark.rl with one server, postgres-mcp, played by a stand-in stdio server that echoes the tool and
arguments it gets: a tools/call named "execute_sql" (no prefix) reaches postgres-mcp.execute_sql, as call_tool would;
call_tool takes the tool's arguments next to name (flat), nested or as JSON text, and find_tools shows the flat call; a
name that is no tool gets "not called" with close matches; plan_code and run_code are not listed and refuse unless
TOOLGRAPH_CODE=on, which lists them again.
.venv/bin/python tests/test_direct.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ECHO = r'''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "echo", "version": "0"}}
         if m["method"] == "initialize" else
         {"content": [{"type": "text", "text": json.dumps({"tool": m["params"]["name"], "arguments": m["params"]["arguments"]})}]})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def session(d, code):
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_CODE": "on" if code else "off"}
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / "servers.json"), str(d / "mcpmark.rl")],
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
    ask("initialize", {"protocolVersion": "2025-06-18"})
    return p, ask


with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/mcpmark.rl", d / "mcpmark.rl")  # serve.py appends its call log next to the store
    (d / "echo.py").write_text(ECHO)
    json.dump({"mcpServers": {"postgres-mcp": {"command": sys.executable, "args": [str(d / "echo.py")]}}}, open(d / "servers.json", "w"))

    p, ask = session(d, False)
    assert [t["name"] for t in ask("tools/list")["result"]["tools"]] == ["find_tools", "call_tool"]
    got = ask("tools/call", {"name": "execute_sql", "arguments": {"sql": "SELECT 1"}})["result"]
    assert not got.get("isError") and json.loads(got["content"][-1]["text"]) == {"tool": "execute_sql", "arguments": {"sql": "SELECT 1"}}, got
    got = ask("tools/call", {"name": "call_tool", "arguments": {"name": "postgres-mcp.execute_sql", "arguments": {"sql": "SELECT 2"}}})["result"]
    assert json.loads(got["content"][-1]["text"]) == {"tool": "execute_sql", "arguments": {"sql": "SELECT 2"}}, got
    got = ask("tools/call", {"name": "call_tool", "arguments": {"name": "postgres-mcp.execute_sql", "sql": "SELECT 4"}})["result"]  # flat form
    assert json.loads(got["content"][-1]["text"]) == {"tool": "execute_sql", "arguments": {"sql": "SELECT 4"}}, got
    got = ask("tools/call", {"name": "call_tool", "arguments": {"name": "postgres-mcp.execute_sql", "arguments": '{"sql": "SELECT 5"}'}})["result"]
    assert json.loads(got["content"][-1]["text"]) == {"tool": "execute_sql", "arguments": {"sql": "SELECT 5"}}, got  # nested JSON text
    call = next(t for t in ask("tools/list")["result"]["tools"] if t["name"] == "call_tool")
    assert call["inputSchema"]["additionalProperties"] is True and "next to it" in call["description"], call
    found = json.loads(next(c["text"] for c in ask("tools/call", {"name": "find_tools", "arguments": {"task": "run an SQL query on the database"}})["result"]["content"] if c["text"].lstrip().startswith("[")))
    assert {"name": "postgres-mcp.execute_sql", "sql": "<sql>"} in [t.get("call") for t in found], found  # each entry shows its flat call
    got = ask("tools/call", {"name": "execute_sqll", "arguments": {}})["result"]
    assert got["isError"] and "not called" in got["content"][0]["text"] and "postgres-mcp.execute_sql" in got["content"][0]["text"], got
    got = ask("tools/call", {"name": "run_code", "arguments": {"code": "print(1)"}})["result"]
    assert got["isError"] and "TOOLGRAPH_CODE=on" in got["content"][0]["text"], got
    p.stdin.close()
    p.wait(timeout=30)

    p, ask = session(d, True)
    assert [t["name"] for t in ask("tools/list")["result"]["tools"]] == ["find_tools", "plan_code", "run_code", "call_tool"]
    got = ask("tools/call", {"name": "run_code", "arguments": {"code": 'print(call("postgres-mcp.execute_sql", {"sql": "SELECT 3"}))'}})["result"]
    assert '\\"sql\\": \\"SELECT 3\\"' in got["content"][0]["text"], got
    p.stdin.close()
    p.wait(timeout=30)
print("direct: ok")
