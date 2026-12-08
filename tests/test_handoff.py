"""The session handoff (datagraph.Env.record / handoff, <store>.env.rl, TOOLGRAPH_ENV: on unless off) over stdio, keyless.

One fake stdio server stands in for sqlite, filesystem and git (it answers by tool name); serve.py runs on a copy of
large.rl, one process per session.
  1. Session 1 (task given to find_tools) inserts 3 rows, creates a folder and its git_push fails: the environment graph
     holds (:Session)-[:CHANGED]->(:Table|:Dir) and -[:LEFT_OPEN]->(:Failure).
  2. Session 2's first find_tools answer ends with one line saying so; its second answer doesn't; the resource says it.
  3. Session 3's git_push fails, then succeeds: the failure is resolved, not listed in session 4's line.
  4. Sessions 4 and 5 only read: no line of their own, and session 3's line is still the one shown.
  TOOLGRAPH_ENV=off: no line, no resource.
.venv/bin/python tests/test_handoff.py"""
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
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    p = m.get("params") or {}
    name, a, bad = p.get("name"), p.get("arguments") or {}, False
    if name == "write_query":
        text = "[{'affected_rows': 3}]"
    elif name == "create_directory":
        text = f"Successfully created directory {a.get('path')}"
    elif name == "git_push":
        bad = "nope" in str(a.get("remote", ""))
        text = "Error: remote rejected the push (non-fast-forward)" if bad else "pushed main"
    elif name == "list_tables":
        text = repr([{"name": "items"}])
    else:
        text = "[{'n': 3}]"
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
         if m["method"] == "initialize" else {"content": [{"type": "text", "text": text}], **({"isError": True} if bad else {})})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def session(d, steps, env="on"):
    """One serve.py session: ("find", task), ("resource", uri or None for the list) or (tool, arguments) -> [reply text]."""
    p = subprocess.Popen([sys.executable, str(_root / "serve.py"), str(d / "servers.json"), str(d / "g.rl")], text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_ENV": env})
    out = []
    for i, (name, args) in enumerate([("initialize", None)] + steps):
        method, params = ("initialize", {"protocolVersion": "2025-06-18"}) if name == "initialize" else \
            ("resources/read", {"uri": args}) if name == "resource" and args else ("resources/list", {}) if name == "resource" else \
            ("tools/call", {"name": "find_tools", "arguments": {"task": args}}) if name == "find" else \
            ("tools/call", {"name": "call_tool", "arguments": {"name": name, "arguments": args}})
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
        p.stdin.flush()
        while (r := json.loads(p.stdout.readline())).get("id") != i:
            pass
        if i:
            res = r["result"]
            out.append("\n".join(c["text"] for c in res["content"]) if "content" in res else
                       res["contents"][0]["text"] if "contents" in res else json.dumps(res))
    p.stdin.close()
    p.wait()
    return out


def last_line(text):  # the handoff note: the answer's first block since notes go before it
    return text.splitlines()[0]


def main():
    import relate
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        d = Path(d)
        shutil.copy(_root / "stores/large.rl", d / "g.rl")
        (d / "fake.py").write_text(FAKE)
        json.dump({"mcpServers": {s: {"command": sys.executable, "args": [str(d / "fake.py")]} for s in ("sqlite", "filesystem", "git")}},
                  open(d / "servers.json", "w"))
        task = "Add three items to the shop database, make a sales report folder, then push"
        # 1. inserts, a folder, a failed push
        session(d, [("find", task), ("sqlite.write_query", {"query": "INSERT INTO items (sku) VALUES ('a'), ('b'), ('c')"}),
                    ("filesystem.create_directory", {"path": "reports/sales"}),
                    ("git.git_push", {"repo_path": "/w/shop", "remote": "nope"})])
        env = relate.connect(str(d / "g.rl.env.rl"), read_only=True)
        got = sorted((r["l"], r["k"], r["kind"], r["rows"]) for r in env.execute(
            "MATCH (s:Session)-[r:CHANGED]->(x) RETURN labels(x)[0] AS l, coalesce(x.name, x.path) AS k, r.kind AS kind, r.rows AS rows"))
        assert got == [("Dir", "reports/sales", "create", None), ("Table", "items", "insert", 3)], got
        got = [(r["t"], r["task"]) for r in env.execute("MATCH (s:Session)-[:LEFT_OPEN]->(f:Failure) RETURN f.tool AS t, s.task AS task")]
        assert got == [("git.git_push", task)], got
        env.close()
        # 2. the next session's first find_tools answer, once; the resource
        first, second, listed, read = session(d, [("find", "What is left to do for the sales report?"), ("find", "push the repo"),
                                                 ("resource", None), ("resource", "toolgraph://session/last")])
        line = last_line(first)
        assert re.fullmatch(r'Last session \(\d{4}-\d\d-\d\d \d\d:\d\d, task "Add three items to the shop database, make a sales report '
                            r'folder, then push"\): inserted 3 rows into items; created reports/sales/; git.git_push failed: Error: remote '
                            r'rejected the push \(non-fast-forward\) \(not resolved\)\.', line), line
        assert "Last session" not in second and read == line and "toolgraph://session/last" in listed, (second, read, listed)
        print(f"  {line}")
        # 3. a failure resolved within its session is not listed
        session(d, [("git.git_push", {"repo_path": "/w/shop", "remote": "nope"}), ("git.git_push", {"repo_path": "/w/shop", "remote": "origin"})])
        # 4. a read-only session: no line of its own, the last one still shown (twice: it hides nothing)
        found, _ = session(d, [("find", "how many items are there"), ("sqlite.read_query", {"query": "SELECT COUNT(*) AS n FROM items"})])
        line = last_line(found)
        assert re.fullmatch(r"Last session \(\d{4}-\d\d-\d\d \d\d:\d\d\): ran git.git_push \(repo_path=/w/shop, remote=origin\)\.", line), line
        [again] = session(d, [("find", "list the tables")])
        assert last_line(again) == line, again
        print(f"  {line}")
        env = relate.connect(str(d / "g.rl.env.rl"), read_only=True)
        n = next(iter(env.execute("MATCH (s:Session) OPTIONAL MATCH (s)-[:LEFT_OPEN]->(f) RETURN count(DISTINCT s) AS s, count(f) AS f")))
        assert (n["s"], n["f"]) == (2, 1), n  # sessions 1 and 3; session 1's push is the only open failure
        env.close()
        # off: no line, no resource
        found, listed = session(d, [("find", "push the repo"), ("resource", None)], env="off")
        assert "Last session" not in found and "toolgraph://session/last" not in listed, (found[-300:], listed)
        # a table a session created: the next session gets its columns from the CREATE TABLE (it guessed them before)
        import datagraph
        e = datagraph.Env(d / "made.rl")
        ok = lambda t: {"content": [{"type": "text", "text": t}]}
        for name, sql, out in [("sqlite.create_table", "CREATE TABLE readings (sensor TEXT, taken_on TEXT, celsius REAL)", "Table created"),
                               ("sqlite.write_query", "INSERT INTO readings VALUES ('a', 'b', 1)", "[{'affected_rows': 1}]")]:
            e.observe(name, {"query": sql}, ok(out))
            e.record(name, {"query": sql}, ok(out), True)
        h = next(iter(e.db.execute("MATCH (s:Session) RETURN s.handoff AS h")))["h"]
        assert h.endswith("created table readings (celsius, sensor, taken_on); inserted 1 row into readings."), h
        assert e.context("sqlite").endswith("readings(celsius, sensor, taken_on)"), e.context("sqlite")
        # CREATE TABLE IF NOT EXISTS on a table the graph holds changes nothing there: its known columns stay
        e.observe("sqlite.write_query", {"query": "CREATE TABLE IF NOT EXISTS readings (id INTEGER, name TEXT)"}, ok("ok"))
        cols = sorted(r["c"] for r in e.db.execute("MATCH (:Table {name: 'readings'})-[:HAS_COLUMN]->(c:Column) RETURN c.name AS c"))
        assert cols == ["celsius", "sensor", "taken_on"], cols
        # a read a guard ran itself and expected to fail (list_directory before create_directory) is not left open
        bad = {"content": [{"type": "text", "text": "ENOENT: no such file or directory"}], "isError": True}
        e.record("filesystem.list_directory", {"path": "/w/new"}, bad, False, auto=True)
        assert not list(e.db.execute("MATCH (:Session)-[:LEFT_OPEN]->(f:Failure {tool: 'filesystem.list_directory'}) RETURN f")), "guard read left open"
        e.close()
    print("handoff: ok")


if __name__ == "__main__":
    main()
