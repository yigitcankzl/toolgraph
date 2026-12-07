"""PREREG "Grain guard", end to end over stdio with serve.py as the server and the real sqlite MCP server (uvx), keyless.
TOOLGRAPH_GRAIN=on: find_tools' answer carries the data profile read just now (rows per key, history tables, common
values); a SUM over the one side of a 1:N join and a COUNT over a history table with no condition on its current
marker get one grain note with the multiplier measured on that query; an aggregate at the right grain gets none; with
TOOLGRAPH_GRAIN_STORE the flagged query is graph data a judge can query: (:Query)-[:FANS_OUT]->(:Table).
Off (the default): answers and results as before.
.venv/bin/python tests/test_grain.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import grain  # noqa: E402
import relate  # noqa: E402


def session(d, on, store=None):
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_GRAIN": "on" if on else "off",
           "TOOLGRAPH_CONTEXT_NOTE": "off"}  # the blocks pinned are this feature's
    env.update({"TOOLGRAPH_GRAIN_STORE": str(store)} if store else {})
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


def query(ask, sql):
    out = ask("tools/call", {"name": "call_tool", "arguments": {"name": "sqlite.read_query", "arguments": {"query": sql}}})["result"]
    return [c["text"] for c in out["content"] if c.get("type") == "text"]


with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/large.rl", d / "large.rl")  # serve.py appends its call log next to the store
    grain._demo_db(d / "shop.db")
    spec = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]["sqlite"]
    spec = {**spec, "args": [x if x != "/tmp/tg-large/shop.db" else str(d / "shop.db") for x in spec["args"]]}
    json.dump({"mcpServers": {"sqlite": spec}}, open(d / "sqlite.json", "w"))
    task = {"name": "find_tools", "arguments": {"task": "Total order sales per customer region in the shop database"}}
    fan = ("SELECT c.region, SUM(o.total) AS sales FROM customers c JOIN orders o ON o.customer_id = c.id "
           "JOIN order_lines l ON l.order_id = o.id GROUP BY c.region")
    right = "SELECT c.region, SUM(o.total) AS sales FROM customers c JOIN orders o ON o.customer_id = c.id GROUP BY c.region"
    hist = "SELECT team, COUNT(*) AS n FROM assignments GROUP BY team"
    for on in (True, False):
        p, ask = session(d, on, d / "grain.rl" if on else None)
        ask("initialize", {"protocolVersion": "2025-06-18"})
        got = ask("tools/call", task)["result"]["content"]
        assert json.loads(got[0]["text"]) and len(got) == (2 if on else 1), got
        if on:
            assert "order_lines.order_id -> orders: 4.0 rows per orders (max 4)" in got[1]["text"], got[1]
            assert "history: assignments has 2.0 rows per person_id over time; current rows: to_date = '9999-12-31'" in got[1]["text"], got[1]
        out = query(ask, fan)
        assert "'region': 'north'" in out[0], out  # the server's own result comes first, untouched
        if on:
            assert len(out) == 2 and "SUM(o.total) reads orders rows, and the join to order_lines repeats them" in out[1], out
            assert "160 joined rows for 40 orders rows (4.0x)" in out[1], out
            assert len(query(ask, right)) == 1  # N:1 only: no note
            h = query(ask, hist)
            assert len(h) == 2 and "assignments keeps history" in h[1] and "COUNT(*) has no condition on to_date" in h[1], h
            assert len(query(ask, hist.replace("GROUP BY", "WHERE to_date = '9999-12-31' GROUP BY"))) == 1  # current rows only
        else:
            assert len(out) == 1 and len(query(ask, hist)) == 1, out
        p.stdin.close(), p.wait(10)
    with relate.connect(str(d / "grain.rl"), read_only=True) as g:  # the judge's view: which queries fanned out, and why
        rows = list(g.execute("MATCH (q:Query)-[f:FANS_OUT]->(t:Table)-[:HAS_COLUMN]->(:Column)<-[r:REFERENCES]-(c:Column) "
                              "RETURN DISTINCT t.name AS t, f.aggregate AS agg, f.factor_measured AS x, c.name AS via, r.fanout_avg AS avg"))
        assert rows == [{"t": "orders", "agg": "SUM(o.total)", "x": 4.0, "via": "order_id", "avg": 4.0}], rows
        assert [r["t"] for r in g.execute("MATCH (:Query)-[:READS_HISTORY]->(t:Table {history: true}) RETURN t.name AS t")] == ["assignments"]
print("grain-mcp: ok")
