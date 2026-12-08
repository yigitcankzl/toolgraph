"""The data graph (TOOLGRAPH_DATA=on, off by default; PREREG "The data graph"): the data the tools touch, next to the
graph of what the tools need. It works in serve.py's call path (call_tool, or a tool called by its own name) and on
files with no MCP server (`toolgraph data add <file-or-dir>`).

  (:Dataset {source, origin, rows})-[:HAS_FIELD]->(:Field {name, exact_case, type, n, distinct, nulls, top, top_n})
  (:Table {server, name, short})-[:HAS_COLUMN]->(:Column {server, name, type})
  (:Dir)-[:CONTAINS]->(:File {path, lines})-[:HAS_LINE]->(:Line {n, text})   (fsindex.py's line index, in this store)

Profiled: a call result that reads as rows (JSON, the Python repr of a list of dicts as postgres-mcp and sqlite return
it, CSV / TSV / JSONL by file name) becomes a Dataset (source: tool and arguments); rows with table_name and column_name
(an information_schema listing) also become Tables and Columns; a file read through a file server becomes a File with
its lines. An SQL server's catalog is read once through its own SQL tool (facts.py's catalog queries), again after DDL.

Checked, on SQL a call sends through an SQL server (parsed with sqlglot), with no agent turn and no LLM call:
  - an UPDATE or DELETE with a WHERE: before it is forwarded, SELECT count(*) with the same FROM and WHERE through the
    server's SQL tool; after it, one line: "changed N rows", or "matched 0 rows" with the values the WHERE's column
    holds (postgres-mcp answers "No results" to every write). Skipped when an earlier statement of the same call
    writes a table this one reads, when the statement has UPDATE ... FROM / DELETE ... USING, or when the call failed.
  - names: a column or table the catalog does not have as written (PostgreSQL folds unquoted names to lower case and
    matches quoted names exactly) gets "did you mean" with the real name.
The write is never blocked, and a check that fails forwards the call as before. grain.py's fan-out note runs on the
same flag (serve.py). find_tools' answer gets the datasets and files `toolgraph data add` loaded (once per session,
at most 1,200 characters). No new agent-facing tool. The four flags this builds on (TOOLGRAPH_STATE, _LEDGER, _GRAIN,
_FSINDEX) work as before; their code is reused: facts.py's catalog queries and row parsing, ledger.py's effect rules
(which file a call read), fsindex.py's line index, grain.py's fan-out note.

  toolgraph data add <file-or-dir> ... [--store PATH]     (default ~/.toolgraph/data.rl; in a clone: .venv/bin/python datagraph.py add ...)
  .venv/bin/python datagraph.py check                      # keyless self-check on a temp sqlite database
"""
import argparse
import csv
import datetime
import difflib
import io
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

import facts
import fsindex
import ledger

try:
    import logging
    import sqlglot
    from sqlglot import exp
    logging.getLogger("sqlglot").setLevel(logging.ERROR)
except ImportError:  # without sqlglot only the profile is kept
    sqlglot = exp = None

MAX_ROWS, TOP, LOW_CARD, VALUE_CHARS = 100_000, 5, 12, 60  # rows profiled; top values kept; shown when distinct <= 12
DATA_BYTES = 50_000_000  # CSV / JSON files profiled up to 50 MB; lines indexed up to fsindex.MAX_BYTES (1 MB)
BUDGET, MAX_LINES, SEEN = 1200, 6, 6  # find_tools block; lines per call result; values shown for a 0-row WHERE
TIMEOUT_MS = 5000  # postgres: SET LOCAL statement_timeout for our own statements
PY_VALUE = re.compile(r"(?:Decimal|UUID)\('([^']*)'\)|datetime\.(date|datetime|time)\(([\d, ]*)\)")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _py_value(m):
    if m.group(1) is not None:
        return repr(m.group(1))
    n = [int(x) for x in m.group(3).split(",") if x.strip()]
    kind = {"date": datetime.date, "datetime": datetime.datetime, "time": datetime.time}[m.group(2)]
    try:
        return repr(kind(*n).isoformat(" " if kind is datetime.datetime else "T"))
    except (TypeError, ValueError):
        return repr(m.group(0))


def rows_of(text, path=""):
    """A tool result or a file's text as rows (a non-empty list of dicts), or None."""
    ext = path.rsplit(".", 1)[-1].lower() if "." in os.path.basename(path) else ""
    try:
        if ext in ("csv", "tsv"):
            rows = list(csv.DictReader(io.StringIO(text), delimiter="\t" if ext == "tsv" else ","))
            return rows if rows and len(rows[0]) > 1 else None
        if ext in ("jsonl", "ndjson"):
            rows = [json.loads(x) for x in text.splitlines() if x.strip()]
            return rows if rows and all(isinstance(r, dict) for r in rows) else None
    except (ValueError, csv.Error):
        return None
    got = facts.rows_of(text)
    if got is None and ("Decimal(" in text or "datetime." in text or "UUID(" in text):
        got = facts.rows_of(PY_VALUE.sub(_py_value, text))
    if got is None:
        try:
            got = json.loads(text)
        except ValueError:
            return None
        if isinstance(got, dict):
            got = next((v for v in got.values() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)), [got])
    return got if isinstance(got, list) and got and all(isinstance(r, dict) for r in got) else None


def kind_of(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return type(v).__name__
    if isinstance(v, (dict, list)):
        return "json"
    s = str(v).strip()
    for t, ok in (("int", r"[-+]?\d+"), ("float", r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?")):
        if re.fullmatch(ok, s):
            return t
    return "date" if DATE.match(s) else "text"


def profile(rows):
    """Per field: exact name, type, rows, distinct, empty, the top values (capped) and their counts."""
    rows = rows[:MAX_ROWS]
    out = []
    for k in dict.fromkeys(k for r in rows for k in r):
        vals = [r.get(k) for r in rows]
        full = [v for v in vals if v is not None and v != ""]
        kinds = {kind_of(v) for v in full}
        kinds = {"float"} if kinds == {"int", "float"} else kinds
        counts = Counter((json.dumps(v) if isinstance(v, (dict, list)) else str(v))[:VALUE_CHARS] for v in full)
        top = counts.most_common(TOP)
        out.append({"name": str(k).lower(), "exact_case": str(k), "type": kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "empty"),
                    "n": len(vals), "distinct": len(counts), "nulls": len(vals) - len(full),
                    "top": [v for v, _ in top], "top_n": [c for _, c in top]})
    return out


def q(name):
    return '"' + str(name).replace('"', '""') + '"'


def as_written(name, quoted, real, dialect):
    """The real names (of `real`) that `name` reaches: PostgreSQL matches a quoted name exactly and an unquoted one in
    lower case; SQLite in any case."""
    if dialect == "sqlite":
        return [r for r in real if r.lower() == name.lower()]
    return [r for r in real if r == (name if quoted else name.lower())]


class DataGraph:
    def __init__(self, call, tools_of, path=None, servers=None):
        """call(server.tool, args) -> MCP result (None: files only); tools_of: {server.tool: (description, schema)};
        path: the store (else a temp one); servers: the servers this host runs (None: any)."""
        self.call = call
        self.sql = {s: p[1:] for s, p in facts.providers(tools_of).items() if p[0] == "sql" and (servers is None or s in servers)}
        self.fx = fsindex.FsIndex(call, {}, path)  # its line index and _store, kept in this store
        self.db = self.fx.db
        self.dialect, self.fresh, self.shown = {}, set(), False
        self.calls, self.log, self.notes = 0, [], []  # our own statements (not agent calls); errors; the lines we added

    def close(self):
        self.fx.close()

    # ---------------------------------------------------------------- the graph
    def dataset(self, source, rows, origin):
        fields = profile(rows)
        self.db.execute("MATCH (d:Dataset {source: $s}) OPTIONAL MATCH (d)-[:HAS_FIELD]->(f:Field) DETACH DELETE f, d", {"s": source})
        self.db.execute("CREATE (d:Dataset {source: $s, origin: $o, rows: $n}) WITH d UNWIND $f AS f CREATE (d)-[:HAS_FIELD]->"
                        "(:Field {name: f.name, exact_case: f.exact_case, type: f.type, n: f.n, distinct: f.distinct, nulls: f.nulls, "
                        "top: f.top, top_n: f.top_n})", {"s": source, "o": origin, "n": len(rows), "f": fields})
        return fields

    def schema(self, server, rows, whole=False):
        """information_schema-like rows (table_name, column_name, ...) as Tables and Columns; whole: the server's catalog."""
        tables = {}
        for r in rows:
            r = {str(k).lower(): v for k, v in r.items()}
            if r.get("table_name") is None or r.get("column_name") is None:
                continue
            name = (f"{r['table_schema']}." if r.get("table_schema") else "") + str(r["table_name"])
            tables.setdefault(name, []).append({"name": str(r["column_name"]), "type": str(r.get("data_type") or "")})
        if whole:  # the catalog replaces what the server had; a listing that passes through only adds (it may be partial)
            self.db.execute("MATCH (t:Table {server: $s}) OPTIONAL MATCH (t)-[:HAS_COLUMN]->(c:Column) DETACH DELETE c, t", {"s": server})
        self.db.execute("UNWIND $t AS t MERGE (x:Table {server: $s, name: t.n}) SET x.short = t.short WITH x, t UNWIND t.c AS c "
                        "MERGE (x)-[:HAS_COLUMN]->(col:Column {server: $s, name: c.name}) SET col.type = c.type",
                        {"s": server, "t": [{"n": n, "short": n.rsplit(".", 1)[-1], "c": c} for n, c in tables.items()]})

    def file(self, server, path, text):
        rec = {"p": path, "d": os.path.dirname(path), "n": os.path.basename(path), "t": text if len(text) <= fsindex.MAX_BYTES else None}
        self.fx._store(server, [], [rec])

    # ---------------------------------------------------------------- reading through the server's SQL tool
    def _q(self, server, sql):
        tool, arg = self.sql[server]
        if self.dialect.get(server) == "postgres":
            sql = f"SET LOCAL statement_timeout = {TIMEOUT_MS}; {sql}"
        self.calls += 1
        try:
            out = self.call(tool, {arg: sql})
        except Exception as e:
            self.log.append({"sql": sql[:300], "why": str(e)[:200]})
            return None
        text = facts.text_of(out)
        return None if facts.is_error(out, text) else (rows_of(text) or ([] if text.strip() in ("[]", "No results") else None))

    def catalog(self, server):
        if server in self.fresh:
            return
        for dialect, cols in (("postgres", facts.COLUMNS), ("sqlite", facts.SQLITE_COLUMNS)):
            if self.dialect.get(server, dialect) != dialect:
                continue
            rows = self._q(server, cols)
            if rows is not None:
                self.dialect[server] = dialect
                self.schema(server, rows, whole=True)
                break
        self.fresh.add(server)  # read (or unreadable) until the next DDL through this server

    def tables(self, server):
        """{exact table name: (schema, [exact column names])} from the graph."""
        out = {}
        for r in self.db.execute("MATCH (t:Table {server: $s}) OPTIONAL MATCH (t)-[:HAS_COLUMN]->(c:Column) "
                                 "RETURN t.name AS t, t.short AS short, collect(c.name) AS cols", {"s": server}):
            schema = r["t"][:-len(r["short"]) - 1] if r["t"] != r["short"] else ""
            out.setdefault(r["short"], []).append((schema, [c for c in r["cols"] if c is not None]))
        return out

    # ---------------------------------------------------------------- the checks
    def before(self, name, args):
        """Before a call is forwarded: row counts for its UPDATE/DELETE statements and name hints, for after(); or None."""
        try:
            return self._before(name, args)
        except Exception as e:  # never breaks the call
            self.log.append({"sql": "", "why": f"before: {type(e).__name__}: {e}"[:200]})
            return None

    def _before(self, name, args):
        server, _, tool = name.partition(".")
        sql = next((args[a] for a in facts.SQL_ARGS if isinstance(args.get(a), str)), None) if isinstance(args, dict) else None
        if not sql or server not in self.sql or sqlglot is None or any(w in tool.lower() for w in ledger.READ_ONLY_TOOL):
            return None
        self.catalog(server)
        d = self.dialect.get(server, "postgres")
        trees = [t for t in sqlglot.parse(sql, read=d) if t is not None]
        tables = self.tables(server)
        pending = {"counts": [], "hints": self._hints(trees, tables, d)}
        written = set()
        for t in trees:
            if isinstance(t, exp.Command):  # a statement sqlglot can't read: nothing after it is counted
                break
            names = {x.name.lower() for x in t.find_all(exp.Table)}
            if isinstance(t, (exp.Update, exp.Delete)) and t.args.get("where") and not t.args.get("from_") \
                    and not t.args.get("using") and not names & written:
                pending["counts"].append(self._count(server, d, t))
            if isinstance(t, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Alter, exp.Drop)):
                x = t.this.this if isinstance(t.this, exp.Schema) else t.this
                written |= {x.name.lower()} if isinstance(x, exp.Table) else names
            elif not isinstance(t, (exp.Select, exp.Union, exp.Transaction, exp.Commit)):
                written |= names
        return pending

    def _count(self, server, d, t):
        target, where = t.this, t.args["where"].this
        sel = exp.select(exp.alias_(exp.Count(this=exp.Star()), "n")).from_(target.copy()).where(where.copy())
        if t.args.get("with_"):
            sel.set("with_", t.args["with_"].copy())
        rows = self._q(server, sel.sql(d))
        if not rows:
            return None
        bare = target.copy()
        bare.set("alias", None)
        item = {"verb": "UPDATE" if isinstance(t, exp.Update) else "DELETE FROM", "table": bare.sql(d), "where": where.sql(d),
                "n": int(next(iter(rows[0].values())) or 0)}
        if item["n"] == 0:  # the values the WHERE's columns hold, read before the write
            seen = []
            for c in dict.fromkeys(c.sql(d) for c in where.find_all(exp.Column)
                                   if isinstance(c.parent, (exp.EQ, exp.NEQ, exp.Like, exp.ILike, exp.In)) and c.parent.find(exp.Literal)):
                got = self._q(server, f"SELECT CAST({c} AS TEXT) AS v, COUNT(*) AS n FROM {target.sql(d)} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {SEEN}")
                if got is not None:
                    seen.append(f"{c} values seen: " + (", ".join(f"{r['v']!r} ({r['n']})" for r in got) if got else "none, the table has no rows"))
                if len(seen) == 2:
                    break
            item["seen"] = seen
        return item

    def _hints(self, trees, tables, d):
        """[(name as written, "a table" / "a column of T", (real names it may mean))] for names the catalog doesn't have
        as written and has a close name for. A statement whose columns may come from elsewhere (CTE, subquery in FROM,
        UNNEST, LATERAL, a table not in the catalog) gets no column check."""
        if not tables:
            return []
        target = lambda t: (t.this.this if isinstance(t.this, exp.Schema) else t.this) if isinstance(t, exp.Create) else None
        made = {x.name.lower() for t in trees if isinstance(x := target(t), exp.Table)}
        defined = {c.name for t in trees for c in t.find_all(exp.ColumnDef)}
        out = []
        for t in trees:
            if isinstance(t, exp.Command) or t.find(exp.CTE, exp.Unnest, exp.Lateral) or \
                    any(isinstance(s.parent, (exp.From, exp.Join)) for s in t.find_all(exp.Subquery)):
                continue
            src, whole = {}, True  # alias -> (real table name, its columns)
            for x in t.find_all(exp.Table):
                if x is target(t) or not x.name or not isinstance(x.this, exp.Identifier):
                    continue
                same = [r for r in tables if r.lower() == x.name.lower()]
                real = as_written(x.name, x.this.quoted, same, d)
                if real:
                    src[x.alias_or_name.lower()] = (real[0], [c for s, cols in tables[real[0]] if not x.db or s.lower() == x.db.lower() for c in cols])
                    continue
                whole = False
                hit = same or difflib.get_close_matches(x.name, list(tables), 1, 0.8)
                if hit and x.name.lower() not in made:
                    out.append((x.this.sql(d), "a table", tuple(hit)))
            if not whole or not src:
                continue
            known = list(dict.fromkeys(c for _, cols in src.values() for c in cols))
            aliases = {a.alias.lower() for a in t.find_all(exp.Alias)}
            refs = [(c.this, c.table.lower()) for c in t.find_all(exp.Column) if isinstance(c.this, exp.Identifier)]
            refs += [(i, s.this.alias_or_name.lower()) for s in t.find_all(exp.Schema) if isinstance(s.this, exp.Table)
                     and s.this is not target(t) for i in s.expressions if isinstance(i, exp.Identifier)]
            for ident, table in refs:
                if ident.name.lower() in aliases or ident.name in defined or table in ("excluded", "new", "old"):
                    continue
                owner, cols = src.get(table, (None, known))
                if as_written(ident.name, ident.quoted, cols, d):
                    continue
                hit = [c for c in cols if c.lower() == ident.name.lower()] or difflib.get_close_matches(ident.name, cols, 1, 0.75)
                if hit:
                    out.append((ident.sql(d), "a column of " + (owner or ", ".join(dict.fromkeys(r for r, _ in src.values()))), tuple(hit)))
        return list(dict.fromkeys(out))

    def after(self, name, args, out, pending=None):
        """A call's result, profiled into the graph, plus one text block with the write's row count and name hints."""
        try:
            lines = self._after(name, args if isinstance(args, dict) else {}, out, pending or {})
        except Exception as e:  # never breaks the call
            self.log.append({"sql": "", "why": f"after: {type(e).__name__}: {e}"[:200]})
            lines = []
        if not lines:
            return out
        if len(lines) > MAX_LINES:
            lines = lines[:MAX_LINES - 1] + [f"Toolgraph data: {len(lines) - MAX_LINES + 1} more lines not shown."]
        self.notes.append({"tool": name, "lines": lines})
        return {**out, "content": list(out.get("content") or []) + [{"type": "text", "text": "\n".join(lines)}]}

    def _after(self, name, args, out, pending):
        server = name.partition(".")[0]
        text = facts.text_of(out)
        failed = facts.is_error(out, text)
        sql = next((args[a] for a in facts.SQL_ARGS if isinstance(args.get(a), str)), "")
        if re.search(r"\b(create|alter|drop)\b", sql, re.I):  # the catalog is read again on the next SQL call
            self.fresh.discard(server)
        if not failed and text.strip():
            kind, eff = ledger.Ledger.effects(name, args)
            files = [p for rel, label, p, op in eff if rel == "READ" and label == "File"]
            path = files[0] if kind == "read" and len(files) == 1 and len(text) <= DATA_BYTES else ""
            if path:
                self.file(server, path, text)
            rows = rows_of(text, path) if len(text) <= DATA_BYTES else None
            if rows:
                self.dataset(f"file:{path}" if path else f"{name} {json.dumps(args, sort_keys=True, default=str)}"[:1000], rows, "call")
                if server in self.sql and not path:
                    self.schema(server, rows)
        lines = []
        for c in pending.get("counts") or []:
            if c is None or failed:
                continue
            what = f"{c['verb']} {c['table']} WHERE {c['where'] if len(c['where']) <= 80 else c['where'][:77] + '...'}"
            if c["n"]:
                lines.append(f"Toolgraph data: {what} changed {c['n']:,} row{'s' if c['n'] != 1 else ''}.")
            else:
                lines.append(f"Toolgraph data: {what} matched 0 rows, so it changed nothing" + ("; " + "; ".join(c["seen"]) if c.get("seen") else "") + ".")
        for written, where, hit in pending.get("hints") or []:
            lower = not written.startswith('"') and hit[0].lower() == written.lower()  # only PostgreSQL gets here with that
            lines.append(f"Toolgraph data: {written} is not {where} as written; did you mean {', '.join(q(h) for h in hit)}?"
                         + (" (unquoted names are read in lower case)" if lower else ""))
        return lines

    # ---------------------------------------------------------------- what find_tools shows; files with no server
    def for_answer(self, found=None, task=""):
        """Once per session: the datasets and text files `toolgraph data add` loaded, the request's words first; else None."""
        if self.shown:
            return None
        self.shown = True
        parts = self.render(task, BUDGET)
        return ("Toolgraph data graph (files loaded with toolgraph data add; exact field names):\n" + "\n".join(parts)) if parts else None

    def render(self, task="", budget=None):
        ds = list(self.db.execute("MATCH (d:Dataset {origin: 'file'})-[:HAS_FIELD]->(f:Field) WITH d, f ORDER BY f.name "
                                  "RETURN d.source AS s, d.rows AS n, collect(f {.*}) AS f"))
        have = {r["s"][5:] for r in ds}
        files = [r for r in self.db.execute("MATCH (f:File {server: 'local'}) WHERE f.text RETURN f.path AS p, f.lines AS n ORDER BY p")
                 if r["p"] not in have]
        words = {w for w in re.findall(r"[a-z0-9]+", task.lower()) if len(w) > 2}
        lines = []
        for r in ds:
            fields = []
            for f in r["f"]:
                s = f"{f['exact_case']} {f['type']} ({f['distinct']:,} distinct" + (f", {f['nulls']:,} empty" if f["nulls"] else "")
                if 0 < f["distinct"] <= LOW_CARD:
                    s += ": " + ", ".join(f"{v} ({c})" for v, c in zip(f["top"], f["top_n"])) + (", ..." if f["distinct"] > TOP else "")
                fields.append(s + ")")
            line = f"- {r['s'][5:]} ({r['n']:,} rows): " + "; ".join(fields)
            lines.append((-sum(w in line.lower() for w in words), line))
        lines += [(-sum(w in r["p"].lower() for w in words), f"- {r['p']} ({r['n']:,} lines of text)") for r in files]
        out, size = [], 0
        for _, line in sorted(lines, key=lambda x: x[0]):
            if budget and size + len(line) > budget:
                out.append(f"- ... {len(lines) - len(out)} more")
                break
            out.append(line)
            size += len(line)
        return out

    def add(self, path):
        """Load a file, or every file under a folder, into the graph; [paths loaded]."""
        path, dirs, paths, done = os.path.abspath(path), [], [], []
        if os.path.isfile(path):
            paths = [path]
        for d, subs, names in [] if paths else os.walk(path):
            subs[:] = sorted(s for s in subs if s not in fsindex.SKIP_DIRS)
            dirs += [{"d": d, "p": os.path.join(d, s)} for s in subs]
            paths += [os.path.join(d, n) for n in sorted(names)]
        self.fx._store("local", dirs, [])
        for p in paths:
            ext = p.rsplit(".", 1)[-1].lower() if "." in os.path.basename(p) else ""
            if ext in fsindex.BINARY or os.path.getsize(p) > DATA_BYTES:
                continue
            text = open(p, encoding="utf-8", errors="replace").read()
            if "\x00" in text:
                continue
            self.file("local", p, text)
            if ext in ("csv", "tsv", "json", "jsonl", "ndjson") and (rows := rows_of(text, p)):
                self.dataset(f"file:{p}", rows, "file")
            done.append(p)
        return done


# ---------------------------------------------------------------- the environment graph (serve.py, TOOLGRAPH_ENV)
ENV_BUDGET = 600  # characters of environment context in a find_tools answer
ENTRY = re.compile(r"^\s*\[(DIR|FILE)\]\s+(.+?)\s*$", re.M)  # the filesystem server's list_directory lines


def env_kind(name, args=None):
    """What a tool lists, by its name and arguments: 'tables' (a list verb, table in its noun, no table argument),
    'columns' (table in its noun and a table argument: describe_table), 'dir' (a list verb, a folder noun, a path
    argument), else None."""
    import contracts
    w, noun = contracts.words(name.split(".", 1)[-1]), contracts.noun(name)
    keys = [k.lower() for k in (args or {})]
    if "table" in noun and any("table" in k for k in keys):
        return "columns"
    if "table" in noun and "list" in w:
        return "tables"
    if "list" in w and noun & {"directory", "dir", "folder"} and any("path" in k for k in keys):
        return "dir"
    return None


class Env:
    """What the user's environment holds, as the listing tools returned it, kept across sessions next to the tool graph
    (<store>.env.rl; serve.py is its only writer):

      (:Tool {name, server, seen_at, stale})<-[:LISTED_BY]-(:Table {server, name, short, seen_at, described_at, stale})
      (:Table)-[:HAS_COLUMN]->(:Column {server, name, type}),  (:Table)-[:DESCRIBED_BY]->(:Tool)
      (:Dir {server, path, seen_at, stale})-[:CONTAINS]->(:Dir|:File {server, path}),  (:Dir)-[:LISTED_BY]->(:Tool)

    observe() after each call: a listing (env_kind) replaces what the graph had for it, with seen_at; a write marks what
    it touches stale (ledger.py's effect rules: a CREATE/ALTER/DROP the server's table listing and that table, a file
    write its folder). known() answers a listing call from the graph when it is there and not stale.

    The session handoff (record, handoff): each serve.py process that changed something or left a call failing is a
      (:Session {id, started_at, ended_at, task, handoff})-[:CHANGED {tool, at, kind, rows}]->(:Table|:File|:Dir|:Effect)
      (:Session)-[:LEFT_OPEN]->(:Failure {tool, error, at})   (deleted when the same tool succeeds later in the session)
      (:Session)-[:REFUSED {at, why, retried_at}]->(:Tool)   (a guard stopped the call; retried_at: the same call let through after), CHANGED {verified_by, verified} (the read-back)
    and the next session's first find_tools gets the most recent one's line (s.handoff, rendered from those edges)."""

    def __init__(self, path):
        import memory
        import relate
        self.db = memory.Owned(lambda: relate.connect(str(path)))
        self.sid, self.started, self.task = f"{os.getpid()}-{stamp()}", stamp(), None  # the session (record, handoff);
        # ended_at is its last recorded change or failure (serve.py closes this at exit, after the thread pools stop)
        self.opened, self.told, self.failing = False, False, set()

    def close(self):
        self.db.close()

    def observe(self, name, args, out):
        text = facts.text_of(out)
        if facts.is_error(out, text):
            return
        server, now, kind = name.split(".")[0], datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), env_kind(name, args)
        p = {"s": server, "t": name, "now": now}
        if kind == "tables":
            names = [str(r.get("name") or next(iter(r.values()), "")) for r in rows_of(text) or [] if isinstance(r, dict)]
            if not names:
                return
            self.db.execute("MERGE (t:Tool {name: $t}) SET t.server = $s, t.seen_at = $now, t.stale = false", p)
            self.db.execute("MATCH (x:Table {server: $s}) WHERE NOT x.name IN $n OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) "
                            "DETACH DELETE c, x", {**p, "n": names})
            self.db.execute("MATCH (t:Tool {name: $t}) UNWIND $n AS n MERGE (x:Table {server: $s, name: n}) "
                            "SET x.short = split(n, '.')[-1], x.seen_at = $now, x.stale = false MERGE (x)-[:LISTED_BY]->(t)", {**p, "n": names})
        elif kind == "columns":
            table = next(str(v) for k, v in args.items() if "table" in k.lower())
            cols = [{"name": str(r.get("name") or r.get("column_name")), "type": str(r.get("type") or r.get("data_type") or "")}
                    for r in rows_of(text) or [] if isinstance(r, dict) and (r.get("name") or r.get("column_name"))]
            if not cols:
                return
            self.db.execute("MERGE (t:Tool {name: $t}) SET t.server = $s MERGE (x:Table {server: $s, name: $x}) "
                            "SET x.short = split($x, '.')[-1], x.described_at = $now, x.stale = false MERGE (x)-[:DESCRIBED_BY]->(t) "
                            "WITH x OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) DETACH DELETE c", {**p, "x": table})
            self.db.execute("MATCH (x:Table {server: $s, name: $x}) UNWIND $c AS c CREATE (x)-[:HAS_COLUMN]->(:Column {server: $s, "
                            "name: c.name, type: c.type})", {**p, "x": table, "c": cols})
        elif kind == "dir":
            path = os.path.normpath(next(str(v) for k, v in args.items() if "path" in k.lower()))
            got = [{"k": "Dir" if k == "DIR" else "File", "p": os.path.join(path, n)} for k, n in ENTRY.findall(text)]
            if not got and text.strip():
                return
            self.db.execute("MERGE (t:Tool {name: $t}) SET t.server = $s MERGE (d:Dir {server: $s, path: $d}) "
                            "SET d.seen_at = $now, d.stale = false MERGE (d)-[:LISTED_BY]->(t) "
                            "WITH d OPTIONAL MATCH (d)-[c:CONTAINS]->() DELETE c", {**p, "d": path})
            for label in ("Dir", "File"):
                self.db.execute(f"MATCH (d:Dir {{server: $s, path: $d}}) UNWIND $x AS x MERGE (e:{label} {{server: $s, path: x}}) "
                                "MERGE (d)-[:CONTAINS]->(e)", {**p, "d": path, "x": [g["p"] for g in got if g["k"] == label]})
        for rel, label, key, op in ledger.Ledger.effects(name, args)[1]:  # what a write touched is no longer known
            if rel != "WROTE":
                continue
            if label == "Table" and op not in ("insert", "update", "delete"):
                self.db.execute("MATCH (t:Tool {server: $s}) SET t.stale = true", p)
                self.db.execute("MATCH (x:Table {server: $s}) WHERE x.name = $k OR x.short = $k SET x.stale = true", {**p, "k": key})
            elif label in ("File", "Dir"):
                self.db.execute("MATCH (d:Dir {server: $s}) WHERE d.path IN $d SET d.stale = true",
                                {**p, "d": [os.path.normpath(key), os.path.dirname(os.path.normpath(key))]})
        for table, cols, if_new in created_tables(next((v for k, v in args.items() if k in facts.SQL_ARGS and isinstance(v, str)), "")):
            # the CREATE TABLE's own columns: a later session gets them instead of guessing (chain run, RESULTS); an IF NOT
            # EXISTS on a table the graph already holds changed nothing, so its known columns stay (stale: listed again)
            if if_new and next(iter(self.db.execute("MATCH (x:Table {server: $s}) WHERE x.name = $x OR x.short = $x RETURN 1 AS y",
                                                    {**p, "x": table})), None):
                continue
            self.db.execute("MERGE (x:Table {server: $s, name: $x}) SET x.short = split($x, '.')[-1], x.described_at = $now, "
                            "x.stale = false WITH x OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) DETACH DELETE c", {**p, "x": table})
            self.db.execute("MATCH (x:Table {server: $s, name: $x}) UNWIND $c AS c CREATE (x)-[:HAS_COLUMN]->(:Column {server: $s, "
                            "name: c.name, type: c.type})", {**p, "x": table, "c": cols})

    def known(self, name, args):
        """(the listing as the tool returns it, seen_at) when the graph holds a fresh answer for this call, else None."""
        kind, server = env_kind(name, args), name.split(".")[0]
        if kind == "tables":
            r = next(iter(self.db.execute("MATCH (t:Tool {name: $t}) WHERE NOT t.stale OPTIONAL MATCH (x:Table)-[:LISTED_BY]->(t) "
                                          "RETURN t.seen_at AS at, collect(x.name) AS n", {"t": name})), None)
            return (json.dumps([{"name": n} for n in sorted(r["n"])]), r["at"]) if r and r["n"] else None
        if kind == "columns":
            table = next(str(v) for k, v in args.items() if "table" in k.lower())
            r = next(iter(self.db.execute("MATCH (x:Table {server: $s, name: $x}) WHERE NOT x.stale AND x.described_at IS NOT NULL "
                                          "OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) RETURN x.described_at AS at, "
                                          "collect({name: c.name, type: c.type}) AS c", {"s": server, "x": table})), None)
            return (json.dumps(r["c"]), r["at"]) if r and r["c"] and r["c"][0]["name"] else None
        if kind == "dir":
            path = os.path.normpath(next(str(v) for k, v in args.items() if "path" in k.lower()))
            r = next(iter(self.db.execute("MATCH (d:Dir {server: $s, path: $d}) WHERE NOT d.stale AND d.seen_at IS NOT NULL "
                                          "OPTIONAL MATCH (d)-[:CONTAINS]->(e) RETURN d.seen_at AS at, "
                                          "collect([labels(e)[0], e.path]) AS e", {"s": server, "d": path})), None)
            if not r:
                return None
            return "\n".join(f"[{'DIR' if k == 'Dir' else 'FILE'}] {os.path.basename(p)}" for k, p in sorted(r["e"]) if p), r["at"]
        return None

    def listers(self, server):
        """{lister tool: (listing text, seen_at)} of this server's fresh table listings."""
        return {r["t"]: self.known(r["t"], {}) for r in self.db.execute("MATCH (t:Tool {server: $s}) WHERE t.seen_at IS NOT NULL "
                                                                         "AND NOT t.stale RETURN t.name AS t", {"s": server})
                if self.known(r["t"], {})}

    def context(self, server):
        """A few lines for find_tools: the server's fresh tables (with columns when described) and folders, capped."""
        lines = []
        tabs = list(self.db.execute("MATCH (x:Table {server: $s}) WHERE NOT x.stale OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) "
                                    "WITH x, c ORDER BY c.name RETURN x.name AS n, x.seen_at AS at, x.described_at AS d, "
                                    "collect(c.name) AS c ORDER BY n", {"s": server}))
        if tabs:
            at = max(t["d"] or t["at"] or "" for t in tabs)
            lines.append(f"{server} tables (environment graph, seen {at}): " + ", ".join(
                t["n"] + (f"({', '.join(t['c'])})" if t["c"] else "") for t in tabs))
        for r in self.db.execute("MATCH (d:Dir {server: $s}) WHERE NOT d.stale AND d.seen_at IS NOT NULL OPTIONAL MATCH (d)-[:CONTAINS]->(e) "
                                 "WITH d, e ORDER BY e.path RETURN d.path AS p, d.seen_at AS at, collect([labels(e)[0], e.path]) AS e "
                                 "ORDER BY p", {"s": server}):
            lines.append(f"{r['p']} (environment graph, seen {r['at']}): " + (", ".join(
                os.path.basename(p) + ("/" if k == "Dir" else "") for k, p in r["e"] if p) or "empty"))
        text = "\n".join(lines)
        return text if len(text) <= ENV_BUDGET else text[:ENV_BUDGET - 3] + "..."

    # the session handoff: each serve.py process is one (:Session); its calls, not a summary, say what it left behind
    def record(self, name, args, out, writes, auto=False):
        """After each call. A failure is LEFT_OPEN until the same tool succeeds later in this session; a successful
        state-changing call (writes: serve.changes_state) is CHANGED {tool, at, kind, rows} to the table, file or folder
        it touched (ledger.py's effect rules), else to an (:Effect {tool, summary}). The Session node is made at the
        first of these, so a session that only read leaves nothing; its handoff line is rendered again from the edges.
        auto: a read a guard ran itself (a listing before a write, a read-back); its failure is what the guard checks
        for, not something the session left open."""
        text, now = facts.text_of(out), stamp()
        p, bad = {"id": self.sid, "t": name, "at": now}, facts.is_error(out, text)
        if bad and auto:
            return
        if bad:
            self._open()
            self.failing.add(name)
            self.db.execute("MATCH (s:Session {id: $id}) CREATE (s)-[:LEFT_OPEN]->(:Failure {tool: $t, error: $e, at: $at})",
                            {**p, "e": " ".join((text or "no reply from the server").split())[:120]})
        elif name in self.failing:  # resolved: the same tool succeeded after it failed
            self.failing.discard(name)
            self.db.execute("MATCH (:Session {id: $id})-[:LEFT_OPEN]->(f:Failure {tool: $t}) DETACH DELETE f", p)
            self._render(now)
        if writes and not bad:
            hits = [(label, key, op) for rel, label, key, op in ledger.Ledger.effects(name, args)[1]
                    if rel == "WROTE" and (label == "Table" or label in ("File", "Dir") and op in FILE_OPS)]
            m = ROWS.search(text) if sum(h[0] == "Table" for h in hits) == 1 else None
            self._open()
            for label, key, op in hits:
                q = {**p, "s": name.split(".")[0], "op": op, "r": int(next(g for g in m.groups() if g)) if m and label == "Table" else None}
                if label == "Table":  # the table the listing knows by this name (or its short name), else a new node
                    known = next(iter(self.db.execute("MATCH (x:Table {server: $s}) WHERE x.name = $k OR x.short = $k RETURN x.name AS n",
                                                      {**q, "k": key})), {})
                    self.db.execute("MATCH (s:Session {id: $id}) MERGE (x:Table {server: $s, name: $k}) ON CREATE SET x.short = split($k, '.')[-1] "
                                    "CREATE (s)-[:CHANGED {tool: $t, at: $at, kind: $op, rows: $r}]->(x)", {**q, "k": known.get("n", key)})
                else:
                    self.db.execute(f"MATCH (s:Session {{id: $id}}) MERGE (x:{label} {{server: $s, path: $k}}) "
                                    "CREATE (s)-[:CHANGED {tool: $t, at: $at, kind: $op}]->(x)", {**q, "k": os.path.normpath(key)})
            if not hits:
                summary = ", ".join(f"{k}={v}" for k, v in args.items() if isinstance(v, (str, int, float, bool)))
                self.db.execute("MATCH (s:Session {id: $id}) CREATE (s)-[:CHANGED {tool: $t, at: $at}]->(:Effect {tool: $t, summary: $x})",
                                {**p, "x": " ".join(summary.split())[:80]})
        if bad or writes:
            self._render(now)

    def refused(self, name, why):
        """A guard refused this call: (:Session)-[:REFUSED {at, why}]->(:Tool), so a later query sees what was stopped and why."""
        self._open()
        self.db.execute("MATCH (s:Session {id: $id}) MERGE (t:Tool {name: $t}) SET t.server = $s "
                        "CREATE (s)-[:REFUSED {at: $at, why: $w}]->(t)",
                        {"id": self.sid, "t": name, "s": name.split(".")[0], "at": stamp(), "w": " ".join(why.split())[:300]})

    def retried(self, name, why):
        """The same call again after a refusal goes through (once, by design: the table may exist outside the listing):
        the REFUSED edge with that tool and reason (the reason names the arguments) gets retried_at."""
        self.db.execute("MATCH (:Session {id: $id})-[r:REFUSED]->(:Tool {name: $t}) WHERE r.why = $w AND r.retried_at IS NULL "
                        "SET r.retried_at = $at", {"id": self.sid, "t": name, "w": " ".join(why.split())[:300], "at": stamp()})

    def checked(self, name, by, ok):
        """verify_after read the write back with `by`: this session's CHANGED edges of that tool not checked yet get
        verified_by and verified (false: the read-back failed), so the agent's word is not the only record."""
        self.db.execute("MATCH (:Session {id: $id})-[r:CHANGED]->() WHERE r.tool = $t AND r.verified_by IS NULL "
                        "SET r.verified_by = $by, r.verified = $ok", {"id": self.sid, "t": name, "by": by, "ok": ok})

    def _open(self):
        if not self.opened:
            self.db.execute("CREATE (s:Session {id: $id, started_at: $st, ended_at: $st}) SET s.task = $task",
                            {"id": self.sid, "st": self.started, "task": self.task})
            self.opened = True

    def _render(self, now):
        changes = self.db.execute("MATCH (:Session {id: $id})-[r:CHANGED]->(x) OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) "
                                  "WITH x, r, c ORDER BY c.name WITH x, r, collect(c.name) AS cols RETURN labels(x)[0] AS l, coalesce(x.name, x.path) AS k, "
                                  "x.summary AS sum, r.tool AS t, r.kind AS kind, r.rows AS rows, r.at AS at, cols ORDER BY at", {"id": self.sid})
        fails = self.db.execute("MATCH (:Session {id: $id})-[:LEFT_OPEN]->(f:Failure) RETURN f.tool AS t, f.error AS e, f.at AS at "
                                "ORDER BY at", {"id": self.sid})
        self.db.execute("MATCH (s:Session {id: $id}) SET s.ended_at = $now, s.task = $task, s.handoff = $h",
                        {"id": self.sid, "now": now, "task": self.task, "h": handoff_line(now, self.task, changes, fails)})

    def last(self):
        """The handoff line of the most recent earlier session that changed something or left a call failing, or None."""
        r = next(iter(self.db.execute(HANDOFF, {"id": self.sid})), None)
        return r["h"] if r else None

    def handoff(self, task):
        """The first find_tools of a session: its task is kept, and last() is returned once."""
        if self.task is None and task:
            self.task = task
            if self.opened:
                self._render(stamp())
        if self.told:
            return None
        self.told = True
        return self.last()


HANDOFF = ("MATCH (s:Session) WHERE s.id <> $id AND s.handoff IS NOT NULL AND s.handoff <> '' "  # plugin/hooks/guard.py: the same
           "RETURN s.handoff AS h ORDER BY s.started_at DESC LIMIT 1")
FILE_OPS = {"write", "create", "edit", "move", "rename", "copy", "append", "mkdir", "make", "save", "delete", "remove", "overwrite",
            "patch", "upload", "moved_away"}  # file and folder writes; a push or a commit on a repo path is an (:Effect)
ROWS = re.compile(r"affected_rows\W{0,4}(\d+)|\b(\d+)\s+rows?\s+(?:affected|inserted|updated|deleted|changed)\b|"
                  r"^\s*(?:INSERT\s+\d+|UPDATE|DELETE)\s+(\d+)\s*$", re.I | re.M)
PAST = {"insert": "inserted", "update": "updated", "delete": "deleted", "create": "created", "drop": "dropped", "alter": "altered",
        "truncate": "truncated", "write": "wrote", "edit": "edited", "append": "appended to", "move": "moved", "rename": "renamed",
        "copy": "copied", "remove": "removed", "mkdir": "created", "make": "created", "save": "saved", "overwrite": "overwrote",
        "patch": "patched", "upload": "uploaded"}


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")


def created_tables(sql):
    """[(table, [{name, type}], IF NOT EXISTS)] for each CREATE TABLE with a column list in sql; [] without sqlglot or on a
    parse error."""
    try:
        trees = sqlglot.parse(sql, read="sqlite") if sql and "create" in sql.lower() else []
    except Exception:
        return []
    return [(t.this.this.name, [{"name": c.name, "type": c.args["kind"].sql("sqlite") if c.args.get("kind") else ""}
                                for c in t.this.expressions if isinstance(c, exp.ColumnDef)], bool(t.args.get("exists")))
            for t in trees if isinstance(t, exp.Create) and t.kind == "TABLE" and isinstance(t.this, exp.Schema)]


def handoff_line(at, task, changes, fails):
    """'Last session (<at>, task "..."): inserted 3 rows into items; created reports/sales/; git.git_push failed: ... (not
    resolved).' from a session's CHANGED and LEFT_OPEN rows, capped at ENV_BUDGET; '' when it has neither."""
    groups = {}
    for c in changes:
        if c["kind"] == "moved_away":  # the move's destination says it
            continue
        g = groups.setdefault((c["l"], c["t"] if c["l"] == "Effect" else c["k"], c["kind"]), {"rows": 0, "n": 0, "sum": c["sum"]})
        g["cols"] = c.get("cols") or []
        g["n"] += 1
        g["rows"] = None if g["rows"] is None or c["rows"] is None else g["rows"] + c["rows"]
    parts, told = [], set()
    for (label, key, kind), g in groups.items():
        cols = f" ({', '.join(g['cols'])})" if label == "Table" and g["cols"] and key not in told else ""  # once per table
        told.add(key) if cols else None
        if label == "Effect":
            parts.append(f"ran {key}" + (f" {g['n']} times" if g["n"] > 1 else f" ({g['sum']})" if g["sum"] else ""))
        elif label == "Table" and kind in ("insert", "update", "delete"):
            n = g["rows"]
            parts.append(f"{PAST[kind]} " + (f"{n} row{'s' * (n != 1)} " if n is not None else "") +
                         {"insert": "into", "update": "in", "delete": "from"}[kind] + f" {key}{cols}")
        else:
            parts.append(f"{PAST.get(kind, kind)} " + ("to " if kind in ("move", "rename", "copy") else "table " if label == "Table" else "")
                         + key + ("/" if label == "Dir" else "") + cols)
    last = {}
    for f in fails:  # the last error of each tool still failing
        last.pop(f["t"], None)
        last[f["t"]] = f["e"]
    parts += [f"{t} failed: {e} (not resolved)" for t, e in last.items()]
    if not parts:
        return ""
    line = f"Last session ({at[:16]}" + (f', task "{" ".join(task.split())[:120]}"' if task else "") + "): " + "; ".join(parts) + "."
    return line if len(line) <= ENV_BUDGET else line[:ENV_BUDGET - 3] + "..."



def cli(argv=None):
    """`toolgraph data add <file-or-dir> ... [--store PATH]`."""
    ap = argparse.ArgumentParser(prog="toolgraph data", description="Load CSV, TSV, JSON, JSONL and text files into a data graph.")
    ap.add_argument("cmd", choices=["add"])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--store", default=str(Path.home() / ".toolgraph" / "data.rl"))
    a = ap.parse_args(argv)
    os.makedirs(os.path.dirname(os.path.abspath(a.store)), exist_ok=True)
    dg = DataGraph(None, {}, a.store)
    try:
        n = sum(len(dg.add(p)) for p in a.paths)
        print(f"{n} files loaded into {a.store}:\n" + "\n".join(dg.render()))
    finally:
        dg.close()
    print(f"Serve it: TOOLGRAPH_DATA=on TOOLGRAPH_DATA_STORE={a.store} toolgraph serve <servers.json> <store.rl>")


def check():
    """Keyless, on a temp sqlite database (grain.py's shop) with a stand-in SQL server, and a temp CSV."""
    import grain
    import shutil
    import sqlite3
    d = tempfile.mkdtemp(prefix="tg-data-check-")
    try:
        grain._demo_db(f"{d}/shop.db")
        read = grain._sqlite_call(f"{d}/shop.db")

        def call(tool, args):  # read_query reads; write_query runs the statements and says "No results", as postgres-mcp does
            if not tool.endswith("write_query"):
                return read(tool, args)
            con = sqlite3.connect(f"{d}/shop.db")
            try:
                con.executescript(args["query"])
                return {"content": [{"type": "text", "text": "No results"}]}
            except sqlite3.Error as e:
                return {"isError": True, "content": [{"type": "text", "text": f"Error: {e}"}]}
            finally:
                con.close()
        tools = {"db.read_query": ("Execute a SELECT query on the SQLite database", {"properties": {"query": {"type": "string"}}}),
                 "db.write_query": ("Execute an INSERT, UPDATE, or DELETE query", {"properties": {"query": {"type": "string"}}})}
        dg = DataGraph(call, tools, f"{d}/data.rl")

        def note(tool, sql):  # the line(s) the agent sees after the server's own result, or ""
            pre = dg.before(tool, {"query": sql})
            out = dg.after(tool, {"query": sql}, call(tool, {"query": sql}), pre)
            return out["content"][-1]["text"] if len(out["content"]) > 1 else ""
        got = note("db.write_query", "UPDATE customers SET region = 'east' WHERE region = 'North'")
        assert got == ("Toolgraph data: UPDATE customers WHERE region = 'North' matched 0 rows, so it changed nothing; "
                       "region values seen: 'north' (5), 'south' (5)."), got
        got = note("db.write_query", "UPDATE customers SET region = 'east' WHERE id <= 2")
        assert got == "Toolgraph data: UPDATE customers WHERE id <= 2 changed 2 rows.", got
        got = note("db.write_query", "INSERT INTO customers VALUES (11, 'west'); DELETE FROM customers WHERE id = 11; DELETE FROM orders WHERE id > 39")
        assert got == "Toolgraph data: DELETE FROM orders WHERE id > 39 changed 1 row.", got  # customers was written first: not counted
        got = note("db.write_query", "INSERT INTO orders SELECT 41, id, 1 FROM customers WHERE id = 3; UPDATE customers SET region = 'x' WHERE id = 3")
        assert got == "Toolgraph data: UPDATE customers WHERE id = 3 changed 1 row.", got  # customers was only read before
        got = note("db.write_query", "UPDATE customers SET regoin = 'x' WHERE id = 1")
        assert got == 'Toolgraph data: regoin is not a column of customers as written; did you mean "region"?', got
        assert note("db.read_query", "SELECT region, COUNT(*) AS n FROM customers GROUP BY region") == ""  # a read: profiled, no line
        f = {r["n"]: r for r in dg.db.execute("MATCH (:Dataset {origin: 'call'})-[:HAS_FIELD]->(f:Field) RETURN f.exact_case AS n, "
                                               "f.type AS t, f.distinct AS d, f.top AS top")}
        assert f["region"]["d"] == 4 and f["n"]["t"] == "int" and "east" in f["region"]["top"], f
        pg = DataGraph(call, {})  # PostgreSQL's rules for names, on catalog rows like MCPMark's chinook
        pg.schema("pg", [{"table_schema": "public", "table_name": "Employee", "column_name": c} for c in ("EmployeeId", "Title", "salary")], whole=True)
        hints = lambda sql: pg._hints(sqlglot.parse(sql, read="postgres"), pg.tables("pg"), "postgres")
        assert hints('UPDATE "Employee" SET "Salary" = 75000 WHERE "EmployeeId" = 8') == [('"Salary"', "a column of Employee", ("salary",))]
        assert hints('SELECT employeeid FROM "Employee"') == [("employeeid", "a column of Employee", ("EmployeeId",))]
        assert hints("SELECT * FROM employee") == [("employee", "a table", ("Employee",))]
        assert pg._after("x.y", {}, {"content": []}, {"hints": hints("SELECT * FROM Employee")}) == \
            ['Toolgraph data: Employee is not a table as written; did you mean "Employee"? (unquoted names are read in lower case)']
        assert hints('UPDATE "Employee" SET salary = 1 WHERE "Title" = \'x\'') == []
        assert hints('ALTER TABLE "Employee" ADD COLUMN "Bonus" INT; SELECT e."Title" AS t, "Bonus" FROM "Employee" e ORDER BY t') == []
        pg.close()
        open(f"{d}/sales.csv", "w").write("Region,Amount,Day\nnorth,1.5,2024-01-01\nsouth,2,2024-01-02\nnorth,,2024-01-03\n")
        open(f"{d}/notes.txt", "w").write("first line\nsecond line\n")
        assert sorted(os.path.basename(p) for p in dg.add(d) if p.endswith((".csv", ".txt"))) == ["notes.txt", "sales.csv"]
        shown = dg.for_answer([], "sales by region")
        assert f"- {d}/sales.csv (3 rows): Amount float (2 distinct, 1 empty: 1.5 (1), 2 (1)); Day date (3 distinct: " in shown, shown
        assert "Region text (2 distinct: north (2), south (1))" in shown and f"- {d}/notes.txt (2 lines of text)" in shown, shown
        assert dg.for_answer([], "again") is None  # once per session
        dg.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("datagraph: ok")


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else cli(sys.argv[1:])
