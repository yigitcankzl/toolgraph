"""PREREG "Using the found tools", end to end over stdio with serve.py as the server, keyless.
TOOLGRAPH_EXPOSE=on (the host's one server never starts): find_tools' answer becomes tools in tools/list (each with its
own input schema, server__tool), the server sends tools/list_changed, and a call by that name takes the call_tool path.
TOOLGRAPH_STATE=on (the real sqlite MCP server, uvx, on a temp database): find_tools' answer carries the tables and
columns as read just now, a misspelt table gets "did you mean", and a write makes the next answer read them again.
Off (the default): tools/list, answers and calls as before.
.venv/bin/python tests/test_expose.py"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def session(d, expose, state=False, servers="none.json", store="demo.rl"):
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_GUARDS": "0", "TOOLGRAPH_EXPOSE": "on" if expose else "off",  # GUARDS=0: the call path as PREREG "Using the found tools" measured it
           "TOOLGRAPH_STATE": "on" if state else "off", "TOOLGRAPH_ENV": "off", "TOOLGRAPH_CONTEXT_NOTE": "off"}  # ENV off: no session handoff line from the session before; context note off: the block count is this feature's
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / servers), str(d / store)], cwd=ROOT, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    n = [0]

    def ask(method, params=None):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        seen = []
        while True:
            msg = json.loads(p.stdout.readline())
            if msg.get("id") == n[0]:
                return msg, seen
            seen.append(msg)  # notifications before the reply

    def notes():  # a notification is written right after its reply: ping and collect what came before the pong
        return [m.get("method") for m in ask("ping")[1]]
    return p, ask, notes


with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/demo.rl", d / "demo.rl")  # serve.py appends its call log next to the store
    json.dump({"mcpServers": {"git": {"command": "/bin/false"}}}, open(d / "none.json", "w"))  # never starts: the call fails there
    task = {"name": "find_tools", "arguments": {"task": "commit my changes to git"}}

    p, ask, notes = session(d, True)
    caps = ask("initialize", {"protocolVersion": "2025-06-18"})[0]["result"]["capabilities"]
    assert caps["tools"] == {"listChanged": True}, caps
    assert [t["name"] for t in ask("tools/list")[0]["result"]["tools"]] == ["find_tools"]  # no call_tool listed (plan_code, run_code: TOOLGRAPH_CODE=on)
    answer = ask("tools/call", task)[0]["result"]["content"][0]["text"]  # serve.brief: one line per tool, in run order
    found = [{"name": x[2:].split(" (")[0].replace("__", ".", 1)} for x in answer.splitlines() if x.startswith("- ")]
    assert notes() == ["notifications/tools/list_changed"]
    listed = {t["name"]: t for t in ask("tools/list")[0]["result"]["tools"]}
    names = [t["name"].replace(".", "__") for t in found]
    assert [n for n in listed if "__" in n] == names and "git__git_commit" in listed, list(listed)
    commit = listed["git__git_commit"]
    assert commit["inputSchema"]["properties"].keys() >= {"repo_path", "message"} and "Toolgraph: run git.git_add first" in commit["description"], commit
    ask("tools/call", task)
    assert notes() == []  # the same answer again: nothing new, no notification
    out = ask("tools/call", {"name": "git__git_commit", "arguments": {"repo_path": "/tmp/x", "message": "m"}})[0]
    assert out["result"]["isError"] and "Toolgraph: git.git_commit failed. It needs first: git.git_add" in json.dumps(out), out  # the call_tool path (checked_call)
    out = ask("tools/call", {"name": "call_tool", "arguments": {}})[0]  # what a host sends when the model's JSON did not parse
    assert "not valid JSON" in out["result"]["content"][0]["text"] and "call git__git_status" in out["result"]["content"][0]["text"], out
    out = ask("tools/call", {"name": "git__not_found", "arguments": {}})[0]
    assert out["result"]["isError"] and "not called" in out["result"]["content"][0]["text"], out  # any name takes the call_tool path; no such tool: not called
    p.stdin.close(), p.wait(10)

    p, ask, notes = session(d, False)
    caps = ask("initialize", {"protocolVersion": "2025-06-18"})[0]["result"]["capabilities"]
    assert caps["tools"] == {}, caps
    ask("tools/call", task)
    assert notes() == [] and [t["name"] for t in ask("tools/list")[0]["result"]["tools"]] == ["find_tools", "call_tool"]
    out = ask("tools/call", {"name": "git__git_commit", "arguments": {}})[0]  # by its own name with nothing listed: the call_tool path too
    assert out["result"]["isError"] and "Toolgraph: git.git_commit failed." in json.dumps(out), out
    p.stdin.close(), p.wait(10)

    shutil.copy(ROOT / "stores/large.rl", d / "large.rl")
    con = sqlite3.connect(d / "shop.db")
    con.executescript("CREATE TABLE products (sku TEXT PRIMARY KEY, label TEXT, price REAL); CREATE TABLE orders "
                      "(id INTEGER PRIMARY KEY, sku TEXT REFERENCES products(sku), qty INTEGER);")
    con.close()
    spec = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]["sqlite"]
    spec = {**spec, "args": [x if x != "/tmp/tg-large/shop.db" else str(d / "shop.db") for x in spec["args"]]}
    json.dump({"mcpServers": {"sqlite": spec}}, open(d / "sqlite.json", "w"))
    shop = {"name": "find_tools", "arguments": {"task": "Add a stock column to the products in the shop database"}}
    for on in (True, False):
        p, ask, notes = session(d, False, on, "sqlite.json", "large.rl")
        ask("initialize", {"protocolVersion": "2025-06-18"})
        got = ask("tools/call", shop)[0]["result"]["content"]
        assert json.loads(got[0]["text"]) and len(got) == (2 if on else 1), got
        bad = ask("tools/call", {"name": "call_tool", "arguments": {"name": "sqlite.read_query", "arguments": {"query": "SELECT * FROM prodcts"}}})[0]
        if not on:
            assert "did you mean" not in json.dumps(bad), bad
            p.stdin.close(), p.wait(10)
            continue
        assert "main.products(sku TEXT, label TEXT, price REAL)" in got[1]["text"] and "orders.sku = products.sku" in got[1]["text"], got[1]
        assert "prodcts: did you mean products" in bad["result"]["content"][-1]["text"], bad
        ask("tools/call", {"name": "call_tool", "arguments": {"name": "sqlite.write_query", "arguments": {
            "query": "INSERT INTO products VALUES ('A-1', 'Pen', 2.5)"}}})  # a write: not a schema change, but read again
        ask("tools/call", {"name": "call_tool", "arguments": {"name": "sqlite.create_table", "arguments": {
            "query": "CREATE TABLE stock_moves (id INTEGER PRIMARY KEY, sku TEXT)"}}})
        assert "main.stock_moves(id INTEGER, sku TEXT)" in ask("tools/call", shop)[0]["result"]["content"][1]["text"]
        p.stdin.close(), p.wait(10)
print("expose: ok")
