"""call_tool guards from the graph (serve.guarded_call, TOOLGRAPH_GUARDS), over stdio on a copy of large.rl's edges, keyless.

Fake stdio servers stand in for sqlite, git and filesystem (no real data is touched); each answers by tool name.
  1. Graph Mug shape: write_query with nothing run first -> list_tables (a state_read edge, read-only, no arguments)
     runs first and its result comes before the write's; a required prerequisite that changes state (git_commit needs
     git_add) is not run and the call is refused.
  2. Provenance: describe_table('productz') after list_tables -> a note that the value is not in list_tables' result,
     and the call still runs; an INSERT into a table the listing lacks is refused with the listing's names.
  3. Verify: write_file, then its VERIFIED_BY read (read_text_file, same path) runs once and its result is appended.
  On by default (TOOLGRAPH_GUARDS unset); TOOLGRAPH_GUARDS=0: write_query runs alone, as before.
.venv/bin/python tests/test_guards.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]
import json
import os
import shutil
import subprocess
import tempfile

FAKE = r'''
import json, sys
ANSWERS = {"list_tables": "[{'name': 'items'}, {'name': 'orders'}]", "write_query": "[{'affected_rows': 1}]",
           "describe_table": "[{'name': 'id', 'type': 'INTEGER'}]", "read_text_file": "hello from the file",
           "write_file": "Successfully wrote to /tmp/tg-guards/a.txt", "git_log": "commit 1a2b3c m"}
log = open(sys.argv[2], "a")
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    p = m.get("params") or {}
    if m["method"] == "tools/call":
        log.write(json.dumps([sys.argv[1], p["name"], p.get("arguments")]) + "\n")
        log.flush()
    r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": sys.argv[1], "version": "0"}}
         if m["method"] == "initialize" else {"content": [{"type": "text", "text": ANSWERS.get(p.get("name"), "ok")}]})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def session(d, calls, guards="1"):  # guards None: TOOLGRAPH_GUARDS unset (the default)
    """One serve.py session: call_tool for each (name, arguments) -> [(text of the reply, isError)]."""
    p = subprocess.Popen([sys.executable, str(_root / "serve.py"), str(d / "servers.json"), str(d / "g.rl")], text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={**{k: v for k, v in os.environ.items() if k != "TOOLGRAPH_GUARDS"}, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off",
                              **({"TOOLGRAPH_GUARDS": guards} if guards else {})})
    out = []
    for i, (name, args) in enumerate([("initialize", None)] + calls):
        msg = {"jsonrpc": "2.0", "id": i, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}} if name == "initialize" else \
            {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "call_tool", "arguments": {"name": name, "arguments": args}}}
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        while (r := json.loads(p.stdout.readline())).get("id") != i:
            pass
        if i:
            out.append(("\n".join(c["text"] for c in r["result"]["content"]), bool(r["result"].get("isError"))))
    p.stdin.close()
    p.wait()
    return out


def served(d):
    """The calls the fake servers got, then empties the log."""
    f = d / "calls.jsonl"
    got = [tuple(json.loads(x)[1:2]) + (json.loads(x)[2],) for x in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    return got


def main():
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        d = Path(d)
        shutil.copy(_root / "stores/large.rl", d / "g.rl")  # serve.py writes its call log next to the store
        (d / "fake.py").write_text(FAKE)
        json.dump({"mcpServers": {s: {"command": sys.executable, "args": [str(d / "fake.py"), s, str(d / "calls.jsonl")]}
                                  for s in ("sqlite", "git", "filesystem")}}, open(d / "servers.json", "w"))
        mug = "INSERT INTO items (name, price) VALUES ('Graph Mug', 12.5)"
        # 1. guard_before
        [(text, bad), (refused, rbad), (again, abad)] = session(d, [("sqlite.write_query", {"query": mug}),
                                                                     ("git.git_commit", {"repo_path": "/tmp/r", "message": "m"}),
                                                                     ("git.git_commit", {"repo_path": "/tmp/r", "message": "m"})])
        assert not bad and text.startswith("Toolgraph ran sqlite.list_tables first (Read the list of existing tables to confirm "
                                           "the table referenced in the query): [{'name': 'items'}, {'name': 'orders'}]"), text
        assert "[{'affected_rows': 1}]" in text and "ran sqlite.read_query" not in text, text  # read_query: a hedged state_read, not run
        assert rbad and refused == ("Toolgraph: not called: git.git_add must run first (Changes must be staged before a commit "
                                    "can succeed). If it already ran outside this session, call again with the same arguments."), refused
        # the same call again goes through (git add may have run in a shell), said so
        assert not abad and again.startswith("Toolgraph: called on the second try, though git.git_add did not run in this session."), again
        got = served(d)
        assert got == [("list_tables", {}), ("write_query", {"query": mug}),  # the first git_commit never reached the server
                       ("git_commit", {"repo_path": "/tmp/r", "message": "m"}), ("git_log", {"repo_path": "/tmp/r"})], got  # its verify-read
        # 2. provenance
        [_, (note, bad), (refused, rbad), (again, abad)] = session(d, [("sqlite.list_tables", {}), ("sqlite.describe_table", {"table_name": "productz"}),
                                                       ("sqlite.write_query", {"query": mug.replace("items", "products")}),
                                                       ("sqlite.write_query", {"query": mug.replace("items", "products")})])
        assert not bad and note.startswith("Toolgraph: 'productz' is not in sqlite.list_tables's result (items, orders).") and "INTEGER" in note, note
        assert rbad and refused.startswith("Toolgraph: not called: table 'products' is not in sqlite.list_tables's result (items, orders)."), refused
        assert refused.endswith("If it is there already, call again with the same arguments."), refused
        # once: the same write again goes through (the table may exist outside the listing), said so
        assert not abad and again.startswith("Toolgraph: called on the second try, though table 'products' is not in "
                                             "sqlite.list_tables's result (items, orders)."), again
        assert served(d) == [("list_tables", {}), ("describe_table", {"table_name": "productz"}),
                             ("write_query", {"query": mug.replace("items", "products")})]
        # the table check reads every listed table, not the 5 a note shows (a write into the 6th was refused)
        import serve
        seven = str([{"name": f"t{i}"} for i in range(7)])
        assert len(serve.seen_values(seven, "name")) == 5 and serve.seen_values(seven, "name", None)[-1] == "t6"
        # a path under an allowed root or a listed name is in the result (was a false "not in" note)
        assert serve.in_result("/tmp/c/reports/a.md", "Allowed directories: /tmp/c") and serve.in_result("/w/p/n.txt", "[FILE] n.txt")
        assert not serve.in_result("/etc/passwd", "Allowed directories: /tmp/c") and not serve.in_result("productz", "items, orders")
        # 3. verify_after
        [(text, bad)] = session(d, [("filesystem.write_file", {"path": "/tmp/tg-guards/a.txt", "content": "hello from the file"})])
        assert not bad and text.endswith("Toolgraph checked with filesystem.read_text_file (read-only, same server: its name holds "
                                         "write_file's object (file); it takes the same path): hello from the file"), text
        assert served(d) == [("write_file", {"path": "/tmp/tg-guards/a.txt", "content": "hello from the file"}),
                             ("read_text_file", {"path": "/tmp/tg-guards/a.txt"})]
        # a read-back that does not show what was written says so (the fake file still holds the old text)
        [(text, bad)] = session(d, [("filesystem.write_file", {"path": "/tmp/tg-guards/a.txt", "content": "new text"})])
        assert not bad and "it does not show what was written: hello from the file" in text, text
        served(d)
        # the guards' decisions are kept in the environment graph: what was refused and why, which write was read back
        import datagraph
        env = datagraph.Env(d / "g.rl.env.rl")
        refused = sorted((r["t"], r["w"][:30]) for r in env.db.execute("MATCH (:Session)-[r:REFUSED]->(t:Tool) RETURN t.name AS t, r.why AS w"))
        assert refused == [("git.git_commit", "git.git_add must run first (Ch"),
                           ("sqlite.write_query", "table 'products' is not in sql")], refused
        # the same INSERT again went through (once, by design): the trace says so on that REFUSED edge
        retried = {r["t"]: r["at"] for r in env.db.execute("MATCH (:Session)-[r:REFUSED]->(t:Tool) RETURN t.name AS t, r.retried_at AS at")}
        assert retried["sqlite.write_query"] is not None, retried
        checked = {(r["t"], r["by"], r["ok"]) for r in env.db.execute("MATCH (:Session)-[r:CHANGED]->() RETURN r.tool AS t, "
                                                                     "r.verified_by AS by, r.verified AS ok")}
        assert ("filesystem.write_file", "filesystem.read_text_file", True) in checked and \
               ("filesystem.write_file", "filesystem.read_text_file", False) in checked and \
               ("git.git_commit", "git.git_log", True) in checked, checked
        env.close()
        # on by default (unset), off with TOOLGRAPH_GUARDS=0
        [(text, bad)] = session(d, [("sqlite.write_query", {"query": mug})], guards=None)
        assert not bad and text.startswith(("Toolgraph ran", "Toolgraph, from the environment graph")), text
        # the graph names a read (write_query VERIFIED_BY read_query) that the INSERT's arguments do not fill: said, not silent
        assert text.rstrip().endswith("Toolgraph: not read back: sqlite.read_query needs arguments this call does not give; check the "
                             "write yourself if it matters."), text
        served(d)
        [(text, bad)] = session(d, [("sqlite.write_query", {"query": mug})], guards="0")
        assert not bad and not text.startswith("Toolgraph ran") and served(d) == [("write_query", {"query": mug})], text
    # an SQL write read back by a listing (create_table VERIFIED_BY list_tables) shows as its table's name, not its text
    assert serve.shows_write({"query": "CREATE TABLE IF NOT EXISTS products (id INTEGER)"}, {}, "[{'name': 'items'}, {'name': 'products'}]")
    assert not serve.shows_write({"query": "CREATE TABLE products (id INTEGER)"}, {}, "[{'name': 'items'}]")
    assert not serve.shows_write({"query": "CREATE TABLE item (id INTEGER)"}, {}, "[{'name': 'items'}]")  # a whole name
    assert serve.shows_write({"query": "CREATE TABLE Products (id INTEGER)"}, {}, "[{'name': 'products'}]")  # case aside
    print("guards: ok")


if __name__ == "__main__":
    main()
