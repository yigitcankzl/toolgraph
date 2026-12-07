"""The environment graph (datagraph.Env, <store>.env.rl, TOOLGRAPH_ENV: on unless off) over stdio, keyless.

A fake stdio sqlite server keeps its tables in a JSON file (CREATE TABLE adds one); serve.py runs on a copy of large.rl
with TOOLGRAPH_GUARDS=1.
  1. Session 1 lists the tables: the environment graph keeps them (Table nodes LISTED_BY the tool, seen_at).
  2. Session 2 (a new process): find_tools for a write shows the tables; write_query gets list_tables' answer from the
     environment graph and the server sees no list_tables call. A CREATE TABLE marks the listing stale: the next
     write runs list_tables again, and the new table is there.
  3. Session 3: describe_table('productz') is answered and checked from the graph (not in the listing: a note) and an
     INSERT into a table the graph does not hold is refused, with no list_tables call in the session.
  TOOLGRAPH_ENV=off: session 2's write runs list_tables itself.
.venv/bin/python tests/test_env.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]
import json
import os
import re
import shutil
import subprocess
import tempfile

FAKE = r'''
import json, re, sys
state, log = sys.argv[1], open(sys.argv[2], "a")
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    p, tables = m.get("params") or {}, json.load(open(state))
    if m["method"] == "tools/call":
        log.write(json.dumps([p["name"], p.get("arguments")]) + "\n")
        log.flush()
    name, a = p.get("name"), p.get("arguments") or {}
    if name == "list_tables":
        text = repr([{"name": t} for t in tables])
    elif name == "describe_table":
        text = repr([{"name": c, "type": "TEXT"} for c in tables.get(a.get("table_name"), [])])
    elif name == "write_query" and (c := re.match(r"\s*create table (\w+)\s*\(([^)]*)\)", a.get("query", ""), re.I)):
        tables[c.group(1)] = [x.split()[0] for x in c.group(2).split(",")]
        json.dump(tables, open(state, "w"))
        text = "[{'affected_rows': 0}]"
    else:
        text = "[{'affected_rows': 1}]"
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "sqlite", "version": "0"}}
         if m["method"] == "initialize" else {"content": [{"type": "text", "text": text}]})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def session(d, steps, env="on"):
    """One serve.py session: ("find", task) or (tool, arguments) steps -> [reply text]."""
    p = subprocess.Popen([sys.executable, str(_root / "serve.py"), str(d / "servers.json"), str(d / "g.rl")], text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_GUARDS": "1", "TOOLGRAPH_ENV": env})
    out = []
    for i, (name, args) in enumerate([("initialize", None)] + steps):
        params = {"protocolVersion": "2025-06-18"} if name == "initialize" else \
            {"name": "find_tools", "arguments": {"task": args}} if name == "find" else {"name": "call_tool", "arguments": {"name": name, "arguments": args}}
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": "initialize" if name == "initialize" else "tools/call", "params": params}) + "\n")
        p.stdin.flush()
        while (r := json.loads(p.stdout.readline())).get("id") != i:
            pass
        if i:
            out.append("\n".join(c["text"] for c in r["result"]["content"]))
    p.stdin.close()
    p.wait()
    return out


def served(d):
    f = d / "calls.jsonl"
    got = [json.loads(x)[0] for x in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    return got


def main():
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        d = Path(d)
        shutil.copy(_root / "stores/large.rl", d / "g.rl")
        (d / "fake.py").write_text(FAKE)
        json.dump({"items": ["sku", "label", "cost"], "orders": ["id", "sku"]}, open(d / "tables.json", "w"))
        json.dump({"mcpServers": {"sqlite": {"command": sys.executable, "args": [str(d / "fake.py"), str(d / "tables.json"), str(d / "calls.jsonl")]}}},
                  open(d / "servers.json", "w"))
        mug = "INSERT INTO items (sku, label, cost) VALUES ('GM-1', 'Graph Mug', 12.5)"
        # 1. a listing and a description go into the environment graph
        session(d, [("sqlite.list_tables", {}), ("sqlite.describe_table", {"table_name": "items"})])
        assert served(d) == ["list_tables", "describe_table"] and (d / "g.rl.env.rl").exists()
        # 2. a new session starts knowing them; DDL makes the listing stale
        found, write, ddl, write2 = session(d, [("find", "Add the Graph Mug to the items table in the shop database"),
                                                 ("sqlite.write_query", {"query": mug}),
                                                 ("sqlite.write_query", {"query": "CREATE TABLE products (sku TEXT, name TEXT)"}),
                                                 ("sqlite.write_query", {"query": mug.replace("items", "products")})])
        assert re.search(r"\nsqlite tables \(environment graph, seen [\d-]+ [\d:]+\): items\(cost, label, sku\), orders$", found), found[-300:]
        assert write.startswith("Toolgraph, from the environment graph (seen ") and "in place of running sqlite.list_tables (Read the list " \
            "of existing tables to confirm the table referenced in the query): [{\"name\": \"items\"}, {\"name\": \"orders\"}]" in write, write
        assert write2.startswith("Toolgraph ran sqlite.list_tables first") and "'products'" in write2 and "not called" not in write2, write2
        assert served(d) == ["write_query", "write_query", "list_tables", "write_query"]  # list_tables once, after the DDL
        # 3. a fresh session checks names against the graph
        note, refused = session(d, [("sqlite.describe_table", {"table_name": "productz"}),
                                    ("sqlite.write_query", {"query": mug.replace("items", "prodcts")})])
        assert "Toolgraph: 'productz' is not in sqlite.list_tables's result (items, orders, products)." in note, note
        assert refused.startswith("Toolgraph: not called: table 'prodcts' is not in sqlite.list_tables's result (items, orders, products)."), refused
        assert served(d) == ["describe_table"]
        # off: nothing is read from the graph
        [write] = session(d, [("sqlite.write_query", {"query": mug})], env="off")
        assert write.startswith("Toolgraph ran sqlite.list_tables first") and served(d) == ["list_tables", "write_query"], write
    print("env: ok")


if __name__ == "__main__":
    main()
