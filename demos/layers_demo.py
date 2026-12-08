"""The explorer's three layers from one real session set: tools (large.rl), environment (<store>.env.rl) and memory
(<store>.memory.rl), filled by serve.py on the real sqlite and filesystem MCP servers, keyless, about half a minute.

A copy of large.rl, a shop.db that already has items and orders, and a small project folder. Five serve.py sessions
(memory and the environment graph on, scripted calls, no LLM; the servers, their errors, the guards and the stores are
real):
  1, 2. "Add the Graph Mug to the shop database", "Add an order of 2 Graph Mugs": list_tables, then the INSERT; done
     when the row is in shop.db. Run 1 first scripts the Graph Mug runs' mistake, an INSERT into products, which the
     shop does not have: the guard refuses it ((:Session)-[:REFUSED]->(:Tool) in the environment graph), then the
     INSERT into items. list_tables puts items and orders in the environment graph (a Table LISTED_BY it).
  3, 4. "Save the orders to exports/orders.csv", "Back up notes.txt to backup/": run 3's write_file fails (the folder
     is not there), create_directory, write_file again; run 4 creates the folder first. Done when the file exists.
  5. A look around: list_tables, describe_table on both tables (their columns), list_directory on the folder.
Then memory.distil: each chain done in two runs becomes a Skill that USES its tools in order, DISTILLED_FROM the two
runs; the failed write_file becomes an AntiPattern GROUNDED_IN run 3. Nothing is written to large.rl.

  .venv/bin/python demos/layers_demo.py [dir]     # the stores stay in dir (else a new /tmp/tg-layers-*, removed after)
  .venv/bin/python demos/layers_demo.py --record  # and copy them to results/layers/large.{env,memory}.rl (app.py /api/layers)

Needs uvx (sqlite server) and npx (filesystem server); the first run fetches them.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "demos")]
import memory  # noqa: E402
from skill_loop_demo import Server, text  # noqa: E402  one serve.py session over MCP stdio

RECORDED = ROOT / "results/layers"  # app.py LAYERS: <id>.env.rl, <id>.memory.rl


def setup(box):
    graph = box / "graph.rl"
    shutil.copy(ROOT / "stores/large.rl", graph)
    (box / "project/data").mkdir(parents=True)
    (box / "project/README.md").write_text("# shop\n")
    (box / "project/notes.txt").write_text("prices in EUR\n")
    (box / "project/data/orders.csv").write_text("product,qty\n")
    with sqlite3.connect(box / "shop.db") as db:  # the shop's own tables, there before any session
        db.executescript("CREATE TABLE items (id INTEGER PRIMARY KEY, sku TEXT, name TEXT, price REAL);"
                         "CREATE TABLE orders (id INTEGER PRIMARY KEY, item_id INTEGER, qty INTEGER);"
                         "INSERT INTO items (sku, name, price) VALUES ('MUG-001', 'Mug', 9.5), ('CAP-001', 'Cap', 14.0);")
    spec = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]
    sqlite, fs = spec["sqlite"], spec["filesystem"]
    sqlite["args"] = sqlite["args"][:sqlite["args"].index("--db-path") + 1] + [str(box / "shop.db")]
    fs["args"] = fs["args"][:-1] + [str(box / "project")]
    json.dump({"mcpServers": {"sqlite": sqlite, "filesystem": fs}}, open(box / "servers.json", "w"))
    return graph


def rows(box, q):
    try:
        with sqlite3.connect(box / "shop.db") as db:
            return db.execute(q).fetchall()
    except sqlite3.Error:
        return []


def session(box, graph, title, task, calls, done=None):
    """One scripted agent session: find_tools for the task, then the calls, then the host's outcome (done(box))."""
    s = Server(box, graph)
    s.rpc("tools/call", {"name": "find_tools", "arguments": {"task": task}})
    print(f"{title}: {task}")
    for tool, args in calls:
        r = s.call(tool, args)
        print(f"  {tool:28} {'FAILED' if r.get('isError') else 'ok    '} {text(r).splitlines()[0][:90] if text(r) else ''!r}")
    if done:
        ok = done(box)
        s.rpc("toolgraph/outcome", {"done": ok})
        print(f"  outcome reported: done {str(ok).lower()}")
    s.close()


def main(box=None, record=False):
    for cmd in ("uvx", "npx"):
        if not shutil.which(cmd):
            raise RuntimeError(f"{cmd} not found")
    os.environ["OPENAI_API_KEY"] = ""
    keep = box is not None
    box = Path(box) if box else Path(tempfile.mkdtemp(prefix="tg-layers-"))
    try:
        graph = setup(box)
        mug = "INSERT INTO items (sku, name, price) VALUES ('GRAPH-MUG-001', 'Graph Mug', 12.5)"
        # run 1 scripts the Graph Mug runs' mistake, a write into a table the shop doesn't have: the guard refuses it
        # (a REFUSED edge in the environment graph), then the write into items
        session(box, graph, "run 1", "Add a product called 'Graph Mug' that costs 12.5 to the shop database.", [
            ("sqlite.list_tables", {}),
            ("sqlite.write_query", {"query": mug.replace("items (sku, name, price)", "products (name, price)").replace("'GRAPH-MUG-001', ", "")}),
            ("sqlite.write_query", {"query": mug})],
            lambda b: rows(b, "SELECT sku FROM items WHERE name = 'Graph Mug'") == [("GRAPH-MUG-001",)])
        session(box, graph, "run 2", "Add an order of 2 Graph Mugs to the shop database.", [
            ("sqlite.list_tables", {}),
            ("sqlite.write_query", {"query": "INSERT INTO orders (item_id, qty) VALUES (3, 2)"})],
            lambda b: rows(b, "SELECT item_id, qty FROM orders") == [(3, 2)])
        csv = {"path": str(box / "project/exports/orders.csv"), "content": "product,qty\nGraph Mug,2\n"}
        session(box, graph, "run 3", "Save the orders to exports/orders.csv in my project folder.", [
            ("filesystem.write_file", csv),
            ("filesystem.create_directory", {"path": str(box / "project/exports")}),
            ("filesystem.write_file", csv)],
            lambda b: (b / "project/exports/orders.csv").exists())
        session(box, graph, "run 4", "Back up notes.txt to backup/notes.txt in my project folder.", [
            ("filesystem.create_directory", {"path": str(box / "project/backup")}),
            ("filesystem.write_file", {"path": str(box / "project/backup/notes.txt"), "content": "prices in EUR\n"})],
            lambda b: (b / "project/backup/notes.txt").exists())
        session(box, graph, "run 5", "What is in my shop database and my project folder?", [
            ("sqlite.list_tables", {}),
            ("sqlite.describe_table", {"table_name": "items"}),
            ("sqlite.describe_table", {"table_name": "orders"}),
            ("filesystem.list_directory", {"path": str(box / "project")})])

        mem = memory.open_store(graph)
        g = relate.connect(str(graph), read_only=True)
        names = memory.distil(mem, g)
        g.close()
        for k in memory.skills_of(mem):
            print(f"memory.distil: Skill {k['name']} USES {' -> '.join(k['steps'])}, DISTILLED_FROM runs {', '.join(k['runs'])}, "
                  f"{k['anti_patterns']} anti-pattern(s)")
        mem.close()
        env = relate.connect(f"{graph}.env.rl", read_only=True)
        for r in env.execute("MATCH (x:Table)-[:LISTED_BY]->(t:Tool) OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) "
                             "RETURN x.name AS x, t.name AS t, x.stale AS stale, collect(c.name) AS cols ORDER BY x", {}):
            print(f"environment: Table {r['x']}({', '.join(r['cols'])}) LISTED_BY {r['t']}{' (stale)' if r['stale'] else ''}")
        for r in env.execute("MATCH (d:Dir)-[:CONTAINS]->(e) RETURN d.path AS d, count(e) AS n", {}):
            print(f"environment: Dir {r['d']} CONTAINS {r['n']} entries")
        env.close()
        assert len(names) == 2, f"two skills expected (runs 1-2, 3-4), got {names}"
        if record:
            RECORDED.mkdir(exist_ok=True)
            for layer in ("env", "memory"):
                shutil.copy(f"{graph}.{layer}.rl", RECORDED / f"large.{layer}.rl")
            print(f"recorded: {RECORDED.relative_to(ROOT)}/large.env.rl, large.memory.rl")
    finally:
        if not keep:
            shutil.rmtree(box, ignore_errors=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--record"]
    try:
        main(args[0] if args else None, "--record" in sys.argv)
    except Exception as e:
        sys.exit(f"Live run failed: {str(e) or type(e).__name__}. Needs uvx and npx (and, the first time, network).")
