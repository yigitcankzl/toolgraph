"""PREREG "The data graph", keyless: `toolgraph data add` on a CSV, then serve.py over stdio with the real sqlite MCP
server (uvx) and TOOLGRAPH_DATA=on: find_tools' answer carries the loaded CSV's fields; a rows result is profiled into
the store; an UPDATE whose WHERE matches nothing gets "matched 0 rows" with the values seen, one that matches gets
"changed N rows"; a misspelt column gets "did you mean"; grain.py's fan-out note comes on the same flag. Off (the default): results as before. Then, in process, a
PostgreSQL-like server ("No results" for writes, as postgres-mcp): a quoted column in the wrong case gets the real name.
.venv/bin/python tests/test_datagraph.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import datagraph  # noqa: E402
import grain  # noqa: E402
import relate  # noqa: E402


def session(d, on, store):
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_DATA": "on" if on else "off", "TOOLGRAPH_DATA_STORE": str(store),
           "TOOLGRAPH_ENV": "off", "TOOLGRAPH_GUARDS": "0", "TOOLGRAPH_CONTEXT_NOTE": "off"}  # ENV off: no session handoff line from the session before; context note off: not this feature's block; guards off: the blocks pinned are this feature's
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / "sqlite.json"), str(d / "large.rl")], cwd=ROOT, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    n = [0]

    def ask(method, params=None):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        while True:
            msg = json.loads(p.stdout.readline())
            if msg.get("id") == n[0]:
                return msg
    return p, ask


with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/large.rl", d / "large.rl")
    grain._demo_db(d / "shop.db")
    spec = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]["sqlite"]
    spec = {**spec, "args": [x if x != "/tmp/tg-large/shop.db" else str(d / "shop.db") for x in spec["args"]]}
    json.dump({"mcpServers": {"sqlite": spec}}, open(d / "sqlite.json", "w"))
    (d / "sales.csv").write_text("Region,Amount,Day\nnorth,1.5,2024-01-01\nsouth,2,2024-01-02\nnorth,,2024-01-03\n")
    store = d / "data.rl"
    out = subprocess.run([sys.executable, "-c", "import sys, init; sys.argv = ['toolgraph', *sys.argv[1:]]; init.cli()",
                          "data", "add", str(d / "sales.csv"), "--store", str(store)], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    line = f"- {d}/sales.csv (3 rows): Amount float (2 distinct, 1 empty: 1.5 (1), 2 (1)); Day date (3 distinct:"
    assert out.startswith(f"1 files loaded into {store}:") and line in out and "Region text (2 distinct: north (2), south (1))" in out, out

    def call(ask, tool, sql):
        got = ask("tools/call", {"name": "call_tool", "arguments": {"name": tool, "query": sql}})["result"]
        return [c["text"] for c in got["content"] if c.get("type") == "text"]
    for on in (True, False):
        p, ask = session(d, on, store)
        ask("initialize", {"protocolVersion": "2025-06-18"})
        got = ask("tools/call", {"name": "find_tools", "arguments": {"task": "Total sales per customer region"}})["result"]["content"]
        assert (len(got) == 2 and got[-1]["text"].startswith("Toolgraph data graph") and line in got[-1]["text"]) if on else len(got) == 1, got
        zero = call(ask, "sqlite.write_query", "UPDATE customers SET region = 'east' WHERE region = 'North'")
        if on:
            assert zero[-1] == ("Toolgraph data: UPDATE customers WHERE region = 'North' matched 0 rows, so it changed nothing; "
                                "region values seen: 'north' (5), 'south' (5)."), zero
            assert call(ask, "sqlite.write_query", "UPDATE customers SET region = 'east' WHERE id <= 2")[-1] == \
                "Toolgraph data: UPDATE customers WHERE id <= 2 changed 2 rows."
            assert len(call(ask, "sqlite.read_query", "SELECT region, COUNT(*) AS n FROM customers GROUP BY region")) == 1  # profiled
            assert call(ask, "sqlite.read_query", "SELECT regoin FROM customers")[-1] == \
                'Toolgraph data: regoin is not a column of customers as written; did you mean "region"?'
            fan = call(ask, "sqlite.read_query", "SELECT c.region, SUM(o.total) FROM customers c JOIN orders o ON o.customer_id = c.id "
                                                 "JOIN order_lines l ON l.order_id = o.id GROUP BY c.region")
            assert len(fan) == 2 and fan[1].startswith("Toolgraph grain check: SUM(o.total) reads orders rows"), fan  # grain.py, same flag
        else:
            assert len(zero) == 1, zero
        p.stdin.close(), p.wait(10)
    with relate.connect(str(store), read_only=True) as g:  # the judge's view: the CSV and the query result as data
        fields = {(r["o"], r["f"]): r for r in g.execute("MATCH (d:Dataset)-[:HAS_FIELD]->(f:Field) RETURN d.origin AS o, "
                                                          "f.exact_case AS f, f.type AS t, f.distinct AS n, f.top AS top")}
        assert fields[("file", "Region")]["top"] == ["north", "south"] and fields[("file", "Amount")]["t"] == "float", fields
        assert fields[("call", "region")]["top"][0] == "east" and fields[("call", "n")]["t"] == "int", fields
        assert {r["c"] for r in g.execute("MATCH (:Table {server: 'sqlite', short: 'customers'})-[:HAS_COLUMN]->(c:Column) RETURN c.name AS c")} == {"id", "region"}

ok = lambda s: {"content": [{"type": "text", "text": s}]}


def pg(tool, args):  # postgres-mcp's replies: rows as a Python repr, "No results" for a write
    sql = args["sql"]
    if "information_schema.columns" in sql:
        return ok(repr([{"table_schema": "public", "table_name": "Employee", "column_name": c, "data_type": "text"}
                        for c in ("EmployeeId", "Title", "salary")]))
    return ok("[{'n': 1}]" if "COUNT(*)" in sql else "No results")


dg = datagraph.DataGraph(pg, {"postgres-mcp.execute_sql": ("Execute any SQL query", {"properties": {"sql": {"type": "string"}}})})
sql = {"sql": 'UPDATE "Employee" SET "Salary" = 75000 WHERE "EmployeeId" = 8'}
got = dg.after("postgres-mcp.execute_sql", sql, pg("postgres-mcp.execute_sql", sql), dg.before("postgres-mcp.execute_sql", sql))
assert got["content"][-1]["text"] == ('Toolgraph data: UPDATE "Employee" WHERE "EmployeeId" = 8 changed 1 row.\n'
                                      'Toolgraph data: "Salary" is not a column of Employee as written; did you mean "salary"?'), got
assert dg.calls == 2 and dg.dialect == {"postgres-mcp": "postgres"}  # the catalog once, then one count
dg.close()
print("datagraph-mcp: ok")
