"""Live state as graph data (TOOLGRAPH_STATE=on; PREREG "Using the found tools"): what the servers hold right now, read
through their own tools, kept in a small Relate graph per session, and shown where the agent writes against it.

  SQL servers  a tool that takes an SQL statement (an argument `sql` / `query` whose tool says SQL or SELECT): the
               database's tables and columns from the standard catalog (information_schema, else sqlite_master) ->
               (:Table)-[:HAS]->(:Column), foreign keys as (:Table)-[:REFERENCES {cols}]->(:Table); join paths are
               SHORTEST paths over REFERENCES.
  file servers a tool that lists the allowed roots and one that returns a directory tree -> (:Dir)-[:CONTAINS]->(:Dir|:File).

Read on first use (the first find_tools answer with a tool of that server) and again after a write through that server
(a non-SELECT statement; a file tool that is not a read/list/get/search). find_tools' answer gets the state of each of its
servers (tables and columns, join paths between the tables the request names; the directory tree); a call whose result
is an error, flagged or as plain text ("relation ... does not exist", ENOENT), gets "did you mean" with the nearest real
names. Nothing here knows a task: the same queries for every database, the same listing for every folder.
"""
import ast
import difflib
import json
import os
import re
import shutil
import tempfile

import relate

SQL_ARGS = ("sql", "query", "statement")
NOT_SQL = ("explain", "analyze", "index", "plan", "top_queries", "health")
WRITE_FS = ("read", "list", "get", "search", "directory_tree", "find")
COLUMNS = ("SELECT table_schema, table_name, column_name, data_type FROM information_schema.columns "
           "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY table_schema, table_name, ordinal_position")
FKEYS = ("SELECT tc.table_schema, tc.table_name, kcu.column_name, ccu.table_schema AS ref_schema, ccu.table_name AS ref_table, "
         "ccu.column_name AS ref_column FROM information_schema.table_constraints tc JOIN information_schema.key_column_usage kcu "
         "ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema JOIN "
         "information_schema.constraint_column_usage ccu ON ccu.constraint_name = tc.constraint_name AND "
         "ccu.table_schema = tc.table_schema WHERE tc.constraint_type = 'FOREIGN KEY'")
SQLITE_COLUMNS = ("SELECT 'main' AS table_schema, m.name AS table_name, p.name AS column_name, p.type AS data_type "
                  "FROM sqlite_master m JOIN pragma_table_info(m.name) p WHERE m.type = 'table' AND m.name NOT LIKE 'sqlite_%'")
SQLITE_FKEYS = ("SELECT 'main' AS table_schema, m.name AS table_name, f.\"from\" AS column_name, 'main' AS ref_schema, "
                "f.\"table\" AS ref_table, f.\"to\" AS ref_column FROM sqlite_master m JOIN pragma_foreign_key_list(m.name) f "
                "WHERE m.type = 'table'")
BUDGET = 7000  # characters of state per server in a find_tools answer
SQL_MISSING = [r'relation "([^"]+)" does not exist', r'column "?([\w.]+)"? (?:of relation "[^"]+" )?does not exist',
               r'table "?([\w.]+)"? does not exist', r"no such table: ([\w.]+)", r"no such column: ([\w.]+)",
               r'schema "([^"]+)" does not exist', r"has no column named (\w+)"]
FS_MISSING = [r"ENOENT: no such file or directory, \w+ '([^']+)'", r"Parent directory does not exist: (\S+)",
              r"ENOTDIR: not a directory, \w+ '([^']+)'", r"EISDIR: illegal operation on a directory, \w+ '?([^' ]*)",
              r"Access denied - path outside allowed directories: (\S+)"]


def text_of(out):
    return "\n".join(c.get("text", "") for c in (out or {}).get("content", []) if c.get("type") == "text")


def rows_of(text):
    """A query tool's reply as rows: JSON, or the Python repr of a list of dicts (postgres-mcp, sqlite)."""
    for parse in (json.loads, ast.literal_eval):
        try:
            got = parse(text.strip())
        except Exception:
            continue
        if isinstance(got, list) and all(isinstance(r, dict) for r in got):
            return got
    return None


def is_error(out, text):
    return bool((out or {}).get("isError")) or text.lstrip().startswith(("Error", "ERROR"))


def catalog(db):
    """{server.tool: (description, input schema)} of a store's tools."""
    return {r["n"]: (r["d"] or "", json.loads(r["s"] or "{}")) for r in db.execute(
        "MATCH (t:Tool) RETURN t.name AS n, t.description AS d, t.schema AS s")}


def says_sql(description, schema, arg):
    words = f"{description} {((schema.get('properties') or {}).get(arg) or {}).get('description') or ''}".lower()
    return bool(re.search(r"\bsql\b|\bselect\b", words))


def providers(tools_of):
    """{server: ("sql", tool, argument) | ("fs", roots tool, tree tool)} from the tools' names, descriptions and input
    schemas (tools_of: catalog(db))."""
    by = {}
    for name, (desc, schema) in tools_of.items():
        by.setdefault(name.split(".", 1)[0], []).append((name, schema or {}, desc))
    out = {}
    for server, tools in by.items():
        sql = [(n, a) for n, s, d in tools for a in SQL_ARGS if a in (s.get("properties") or {}) and says_sql(d, s, a)
               and not any(w in n.split(".", 1)[1] for w in NOT_SQL)]
        if sql:  # the statement tool that reads: "any SQL" or SELECT first, then the rest
            sql.sort(key=lambda x: (not any(w in x[0].lower() for w in ("execute", "read", "query")), "write" in x[0].lower()))
            out[server] = ("sql",) + sql[0]
            continue
        roots = [n for n, s, d in tools if "allowed" in n and "director" in n]
        tree = [n for n, s, d in tools if "tree" in n and "path" in (s.get("properties") or {})]
        if roots and tree:
            out[server] = ("fs", roots[0], tree[0])
    return out


def is_write_sql(statement):
    s = re.sub(r"^(\s|--[^\n]*\n|/\*.*?\*/)+", "", str(statement or ""), flags=re.S).lower()
    return not s.startswith(("select", "with", "explain", "show", "pragma", "describe", "values", "table "))


class Facts:
    def __init__(self, call, tools_of):
        self.call, self.providers, self.calls = call, providers(tools_of), 0
        self.dir = tempfile.mkdtemp(prefix="tg-state-")
        self.db = relate.connect(os.path.join(self.dir, "state.rl"))
        self.fresh, self.broken = set(), set()  # servers read since their last write; servers whose state can't be read

    def close(self):
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _ask(self, tool, args):
        self.calls += 1
        try:
            out = self.call(tool, args)
        except Exception as e:  # the host can't reach the server: no state for it
            return None, str(e)
        text = text_of(out)
        return (None if is_error(out, text) else text), text

    def refresh(self, server):
        """Read the server's state into the graph (replacing what it had for that server)."""
        if server in self.fresh or server in self.broken or server not in self.providers:
            return server in self.fresh
        kind, *p = self.providers[server]
        self.db.execute("MATCH (n {server: $s}) DETACH DELETE n", {"s": server})
        ok = self._read_sql(server, *p) if kind == "sql" else self._read_fs(server, *p)
        (self.fresh if ok else self.broken).add(server)
        return ok

    def _read_sql(self, server, tool, arg):
        for cols_q, fk_q in ((COLUMNS, FKEYS), (SQLITE_COLUMNS, SQLITE_FKEYS)):
            text, _ = self._ask(tool, {arg: cols_q})
            cols = rows_of(text) if text is not None else None
            if cols is not None:
                break
        else:
            return False
        fk = rows_of(self._ask(tool, {arg: fk_q})[0] or "") or []
        tables = {}
        for r in cols:
            t = f"{r['table_schema']}.{r['table_name']}"
            tables.setdefault(t, []).append({"name": r["column_name"], "type": str(r.get("data_type") or "")})
        self.db.execute("UNWIND $t AS t CREATE (x:Table {server: $s, name: t.n, short: t.short}) WITH x, t UNWIND t.c AS c "
                        "CREATE (x)-[:HAS]->(:Column {server: $s, name: c.name, type: c.type, i: c.i})",
                        {"s": server, "t": [{"n": n, "short": n.split(".", 1)[1], "c": [{**x, "i": i} for i, x in enumerate(c)]}
                                            for n, c in tables.items()]})
        self.db.execute("UNWIND $f AS f MATCH (a:Table {server: $s, name: f.a}), (b:Table {server: $s, name: f.b}) "
                        "CREATE (a)-[:REFERENCES {server: $s, cols: f.c}]->(b)",
                        {"s": server, "f": [{"a": f"{r['table_schema']}.{r['table_name']}", "b": f"{r['ref_schema']}.{r['ref_table']}",
                                             "c": f"{r['table_name']}.{r['column_name']} = {r['ref_table']}.{r['ref_column']}"} for r in fk]})
        return True

    def _read_fs(self, server, roots_tool, tree_tool):
        text, _ = self._ask(roots_tool, {})
        roots = [x.strip() for x in (text or "").splitlines() if x.strip().startswith("/")]
        if not roots:
            return False
        dirs, files = [], []
        for root in roots:
            got, _ = self._ask(tree_tool, {"path": root})
            try:
                tree = json.loads(got or "")
            except ValueError:
                continue
            dirs.append({"p": root, "parent": None})
            todo = [(root, tree)]
            while todo:
                base, kids = todo.pop()
                for k in kids if isinstance(kids, list) else []:
                    path = f"{base.rstrip('/')}/{k.get('name')}"
                    if k.get("type") == "directory":
                        dirs.append({"p": path, "parent": base})
                        todo.append((path, k.get("children") or []))
                    else:
                        files.append({"p": path, "parent": base})
        if not dirs:
            return False
        self.db.execute("UNWIND $d AS d CREATE (:Dir {server: $s, path: d.p, parent: d.parent})", {"s": server, "d": dirs})
        self.db.execute("UNWIND $f AS f CREATE (:File {server: $s, path: f.p, parent: f.parent})", {"s": server, "f": files})
        self.db.execute("MATCH (c {server: $s}) WHERE c.parent IS NOT NULL MATCH (d:Dir {server: $s, path: c.parent}) "
                        "CREATE (d)-[:CONTAINS]->(c)", {"s": server})
        return True

    # ---------------------------------------------------------------- what the agent sees
    def for_answer(self, found, task=""):
        """The live state of each server with a tool in find_tools' answer (one text block), or None."""
        servers = list(dict.fromkeys(t["name"].split(".", 1)[0] for t in found if "." in t.get("name", "")))
        parts = [p for s in servers if s in self.providers and self.refresh(s) and (p := self.render(s, task))]
        return ("Toolgraph, live state read just now (use these exact names and paths):\n" + "\n\n".join(parts)) if parts else None

    def render(self, server, task):
        return self._render_sql(server, task) if self.providers[server][0] == "sql" else self._render_fs(server)

    def _render_sql(self, server, task):
        tables = [{**r, "cols": [c["c"] for c in sorted(r["cols"], key=lambda c: c["i"])]} for r in self.db.execute(
            "MATCH (t:Table {server: $s}) OPTIONAL MATCH (t)-[:HAS]->(c:Column) "
            "RETURN t.name AS t, collect({c: c.name + ' ' + c.type, i: c.i}) AS cols ORDER BY t", {"s": server})]
        if not tables:
            return None
        words = {w for w in re.findall(r"[a-z0-9]+", task.lower()) if len(w) > 2}
        score = lambda r: -sum(w in r["t"].lower() or any(w in c.lower() for c in r["cols"]) for w in words)
        ranked = sorted(tables, key=score)
        lines, size, short = [], 0, []
        for r in ranked:
            line = f"{r['t']}({', '.join(r['cols'])})"
            if size + len(line) > BUDGET:
                short.append(r["t"])
                continue
            lines.append(line)
            size += len(line)
        fks = [f"{r['c']}" for r in self.db.execute("MATCH (:Table {server: $s})-[f:REFERENCES]->(:Table) RETURN f.cols AS c ORDER BY c", {"s": server})]
        named = [r["t"] for r in ranked[:4] if score(r) < 0]
        joins = []
        for i, a in enumerate(named):
            for b in named[i + 1:]:
                p = next(iter(self.db.execute(
                    "MATCH p = ANY SHORTEST (a:Table {server: $s, name: $a})-[:REFERENCES]-{1,6}(b:Table {server: $s, name: $b}) "
                    "RETURN [r IN relationships(p) | r.cols] AS j", {"s": server, "a": a, "b": b})), None)
                if p and len(p["j"]) > 1:
                    joins.append(f"{a} to {b}: " + " AND ".join(p["j"]))
        mixed = any(c.split(" ", 1)[0] != c.split(" ", 1)[0].lower() for r in tables for c in r["cols"])
        out = (f"{server}: {len(tables)} tables (schema.table(column type, ...))" +
               (" -- mixed-case names must be double-quoted in SQL" if mixed else "") + "\n" + "\n".join(lines))
        out += f"\n(names only, over budget: {', '.join(short)})" if short else ""
        out += ("\nforeign keys: " + "; ".join(fks[:60])) if fks else ""
        out += ("\njoin paths (shortest over foreign keys): " + "; ".join(joins)) if joins else ""
        return out

    def _render_fs(self, server):
        rows = list(self.db.execute("MATCH (n {server: $s}) WHERE n:Dir OR n:File RETURN n.path AS p, n:Dir AS d, n.parent AS parent", {"s": server}))
        kids = {}
        for r in rows:
            kids.setdefault(r["parent"], []).append(r)
        lines = []

        def walk(path, depth):
            items = sorted(kids.get(path, []), key=lambda r: (not r["d"], r["p"]))
            for i, r in enumerate(items):
                if len(lines) > 220 or i >= 25:
                    lines.append("  " * depth + f"... {len(items) - i} more")
                    return
                lines.append("  " * depth + r["p"].rsplit("/", 1)[1] + ("/" if r["d"] else ""))
                if r["d"]:
                    walk(r["p"], depth + 1)
        for root in sorted(r["p"] for r in rows if r["parent"] is None):
            lines.append(root + "/  (allowed directory; use absolute paths under it)")
            walk(root, 1)
        files = sum(not r["d"] for r in rows)
        return f"{server}: {files} files, {len(rows) - files} folders\n" + "\n".join(lines)

    def after(self, name, args, out):
        """A call's result, plus "did you mean" if it failed on a name or path the state doesn't have; marks the server's
        state stale after a write through it."""
        server, _, tool = name.partition(".")
        if server not in self.providers:
            return out
        kind, *p = self.providers[server]
        text = text_of(out)
        args = args if isinstance(args, dict) else {}
        if kind == "sql" and any(a in args for a in SQL_ARGS) and any(is_write_sql(args.get(a)) for a in SQL_ARGS if a in args):
            self.fresh.discard(server)
        if kind == "fs" and not tool.startswith(WRITE_FS):
            self.fresh.discard(server)
        note = self.did_you_mean(server, kind, text)  # flagged or not: postgres-mcp and sqlite return SQL errors as plain text
        return {**out, "content": list(out.get("content") or []) + [{"type": "text", "text": note}]} if note else out

    def did_you_mean(self, server, kind, text):
        pats = SQL_MISSING if kind == "sql" else FS_MISSING
        missing = [m for pat in pats for m in re.findall(pat, text)]
        if not missing or not self.refresh(server):
            return None
        if kind == "sql":
            names = [r["n"] for r in self.db.execute("MATCH (t:Table {server: $s}) RETURN t.name AS n UNION "
                                                     "MATCH (t:Table {server: $s}) RETURN t.short AS n UNION "
                                                     "MATCH (:Table {server: $s})-[:HAS]->(c:Column) RETURN c.name AS n", {"s": server})]
            tables = {r["c"]: r["t"] for r in self.db.execute("MATCH (t:Table {server: $s})-[:HAS]->(c:Column) RETURN c.name AS c, t.name AS t", {"s": server})}
        else:
            names = [r["n"] for r in self.db.execute("MATCH (n {server: $s}) WHERE n:Dir OR n:File RETURN n.path AS n", {"s": server})]
            roots = [r["n"] for r in self.db.execute("MATCH (d:Dir {server: $s}) WHERE d.parent IS NULL RETURN d.path AS n", {"s": server})]
        out = []
        for m in dict.fromkeys(missing):
            key = m.rsplit(".", 1)[-1].lower() if kind == "sql" else m
            if kind == "sql":
                hits = difflib.get_close_matches(key, {n.lower(): n for n in names}, 3, 0.5)
                hits = [next(n for n in names if n.lower() == h) for h in hits]
                hits = [f"{h} (column of {tables[h]})" if h in tables else h for h in hits]
            else:
                base = m.rstrip("/").rsplit("/", 1)[-1]
                hits = [n for n in names if n.rsplit("/", 1)[-1] == base][:3] or difflib.get_close_matches(m, names, 3, 0.6)
                if not hits and roots and not any(m.startswith(r) for r in roots):
                    hits = [f"a path under {', '.join(roots)} (the allowed directories)"]
            out.append(f"{m}: " + (f"did you mean {', '.join(hits)}?" if hits else "no close name in the live state"))
        return "Toolgraph, from the live state read just now: " + "; ".join(out)
