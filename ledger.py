"""The session's effect ledger (TOOLGRAPH_LEDGER=on; PREREG "The session's effect ledger"): every call through Toolgraph
records what it read and what it changed, as graph data in a small Relate store per session, and the running tally is
shown where the agent can compare it with the request, with no extra turn.

  (:Call {i, tool, ok, kind})-[:READ]->(:File|:Dir|:Table)
  (:Call)-[:WROTE {op}]->(:File|:Dir|:Table|:Object)

The effect comes from the call itself, never from a task: a statement argument (`sql` / `query` / `statement`) is read
as SQL (SELECT / WITH / EXPLAIN / SHOW read, anything else writes; the tables it names after INSERT INTO, UPDATE,
DELETE FROM, CREATE / ALTER / DROP / TRUNCATE TABLE, CREATE INDEX ... ON, GRANT ... ON are written, the ones after FROM /
JOIN are read); any other tool by the first word of its name (read / list / get / search ... vs write / create / edit /
move / delete ...), with its path arguments as the files or folders. A failed call has no effect.

Shown: a successful write's result gets one line with the tally ("this session so far: read 5 files in X (...); wrote 4
files in X/uppercase (...)"), and so does a later find_tools answer. Optional (the host asks for it, once): when the agent
replies with no write in the whole session after a request whose words ask to create / write / save / update / insert,
one line saying so (end_note).
"""
import os
import re
import shutil
import tempfile
import threading

import relate

import facts
import memory

SQL_ARGS = facts.SQL_ARGS
SQL_START = ("select", "with", "insert", "update", "delete", "create", "alter", "drop", "truncate", "grant", "revoke",
             "explain", "show", "set", "begin", "commit", "copy", "comment", "values", "merge", "do", "call", "vacuum",
             "analyze", "reindex", "refresh", "pragma", "describe", "replace", "upsert", "table")
READ_ONLY_TOOL = ("explain", "analyze", "analyse", "plan", "describe", "validate", "lint", "format")  # takes SQL, runs none of it
READ_WORDS = {"read", "list", "get", "search", "find", "show", "describe", "tree", "info", "stat", "view", "fetch", "explain",
              "analyze", "count", "exists", "head", "tail", "cat", "query", "inspect", "browse", "lookup", "directory"}
WRITE_WORDS = {"write", "create", "edit", "move", "rename", "insert", "update", "delete", "remove", "drop", "copy", "append",
               "put", "set", "add", "make", "mkdir", "save", "upload", "replace", "patch", "alter", "truncate", "grant",
               "commit", "push", "upsert", "store", "modify", "overwrite"}
DEST_KEYS = ("destination", "dest", "target", "new_path", "to", "newpath", "dst")
SQL_WRITE = [  # (op, pattern): the name after the keywords is written
    ("insert", r"\binsert\s+into\s+({n})"),
    ("update", r"(?<!do )\bupdate\s+(?:only\s+)?({n})"),
    ("delete", r"\bdelete\s+from\s+(?:only\s+)?({n})"),
    ("create", r"\bcreate\s+(?:or\s+replace\s+)?(?:(?:global|local)\s+)?(?:temp(?:orary)?\s+|unlogged\s+)?(?:materialized\s+)?"
               r"(?:table|view)\s+(?:if\s+not\s+exists\s+)?({n})"),
    ("index", r"\bcreate\s+(?:unique\s+)?index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?(?:{n}\s+)?on\s+(?:only\s+)?({n})"),
    ("alter", r"\balter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?({n})"),
    ("drop", r"\bdrop\s+(?:materialized\s+)?(?:table|view)\s+(?:if\s+exists\s+)?({n})"),
    ("truncate", r"\btruncate\s+(?:table\s+)?(?:only\s+)?({n})"),
    ("grant", r"\bgrant\s+[\w\s,()]+?\s+on\s+(?:table\s+)?({n})\s+to\b"),
]
SQL_OBJECT = r"\b(create|alter|drop)\s+(?:or\s+replace\s+)?(role|user|function|procedure|trigger|schema|sequence|type|policy|extension)\s+(?:if\s+(?:not\s+)?exists\s+)?({n})"
NAME = r'(?:"[^"]+"(?:\."[^"]+"|\.\w+)?|\w+(?:\.(?:"[^"]+"|\w+))?)(?![\w".])'  # whole names only (no backtracking into one)
NOT_TABLES = {"select", "lateral", "only", "set", "where", "values", "unnest", "jsonb_array_elements", "json_array_elements"}
ASKS_WRITE = re.compile(r"\b(?:creat(?:e[sd]?|ing)|writ(?:e[s]?|ing|ten)|sav(?:e[sd]?|ing)|updat(?:e[sd]?|ing)|insert(?:s|ed|ing)?|"
                        r"renam(?:e[sd]?|ing)|mov(?:e[sd]?|ing)|delet(?:e[sd]?|ing)|modif(?:y|ies|ied|ying))\b", re.I)
MAX_NAMES, MAX_GROUPS, MAX_LINE = 6, 4, 700


def strip_sql(s):
    s = re.sub(r"--[^\n]*|/\*.*?\*/", " ", str(s or ""), flags=re.S)
    s = re.sub(r"'(?:[^']|'')*'", "''", s)  # string literals hold no names
    return re.sub(r"\b(?:extract|substring|trim|overlay|position)\s*\([^()]*\)", "f()", s, flags=re.I)  # EXTRACT(x FROM y)


def clean(name):
    """Quotes off; PostgreSQL's default schema off, so public.t and t are one table."""
    name = name.replace('"', "")
    return name[7:] if name.lower().startswith("public.") else name


def sql_effects(statement):
    """(reads, writes): table names a statement reads, and (op, name, label) it writes."""
    s = strip_sql(statement)
    low = s.lower()
    if not low.strip():
        return [], []
    ctes = {m.lower() for m in re.findall(r"(?:\bwith\s+(?:recursive\s+)?|,\s*)(\w+)\s*(?:\([^()]*\)\s*)?as\s*(?:not\s+)?(?:materialized\s+)?\(", s, re.I)}
    writes, wrote = [], set()
    for op, pat in SQL_WRITE:
        for m in re.finditer(pat.format(n=NAME), s, re.I):
            n = clean(m.group(m.lastindex))
            if n.lower() not in NOT_TABLES and n.lower() not in ctes:
                writes.append((op, n, "Table"))
                wrote.add(n.lower())
    for m in re.finditer(SQL_OBJECT.format(n=NAME), s, re.I):
        writes.append((m.group(1).lower(), f"{m.group(2).lower()} {clean(m.group(3))}", "Object"))
    if re.match(r"\s*grant\b", low) and not writes:  # GRANT role TO user
        writes.append(("grant", " ".join(s.split()[:6]), "Object"))
    reads = []
    for m in re.finditer(r"(?<!distinct )\b(?:from|join)\s+(?:only\s+)?(" + NAME + r")(?!\s*\()", s, re.I):
        n = clean(m.group(1))
        if n.lower() not in NOT_TABLES and n.lower() not in ctes and n.lower() not in wrote and n not in reads:
            reads.append(n)
    return reads, writes


def is_sql(value):
    s = strip_sql(value).strip().lower()
    return bool(s) and s.split(None, 1)[0].strip("(;") in SQL_START


def words(tool):
    return [w for w in re.split(r"[_\-\s.]+|(?<=[a-z])(?=[A-Z])", tool) if w]


def tool_kind(tool):
    """'read', 'write' or None from the tool's name: its first word, else any word."""
    ws = [w.lower() for w in words(tool)]
    for group in (ws[:1], ws):
        if any(w in WRITE_WORDS for w in group):
            return "write"
        if any(w in READ_WORDS for w in group):
            return "read"
    return None


def path_args(args):
    """[(key, path)] of the arguments that name files or folders."""
    out = []
    for k, v in (args or {}).items():
        lk = k.lower()
        if not (any(w in lk for w in ("path", "file", "dir", "folder")) or lk in ("source", "src") + DEST_KEYS):
            continue
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, str) and x.strip() and "\n" not in x and len(x) < 1000:
                out.append((lk, os.path.normpath(x.strip())))
    return out


class Ledger:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="tg-ledger-")
        self.db = memory.Owned(lambda: relate.connect(os.path.join(self.dir, "ledger.rl")))  # serve.py records from run_code's threads too
        self.i, self.ended, self.lock = 0, False, threading.Lock()

    def close(self):
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---------------------------------------------------------------- recording
    @staticmethod
    def effects(name, args):
        """(kind, [(rel, label, key, op)]) of one call, from its name and arguments only."""
        tool = name.partition(".")[2] or name
        args = args if isinstance(args, dict) else {}
        stmts = [args[a] for a in SQL_ARGS if isinstance(args.get(a), str) and is_sql(args[a])]
        if stmts:
            readonly = any(w in tool.lower() for w in READ_ONLY_TOOL)
            out, kind = [], "read"
            for st in stmts:
                reads, writes = sql_effects(st)
                out += [("READ", "Table", n, "select") for n in reads]
                if writes and not readonly and facts.is_write_sql(st):
                    kind = "write"
                    out += [("WROTE", label, n, op) for op, n, label in writes]
                elif not readonly and facts.is_write_sql(st):
                    kind = "write"
                    out.append(("WROTE", "Object", " ".join(strip_sql(st).split()[:3])[:60], "other"))
                else:
                    out += [("READ", "Table", n, "select") for op, n, label in writes if label == "Table"]
            return kind, out
        kind = tool_kind(tool)
        paths = path_args(args)
        listing = kind == "read" and any(w.lower() in ("list", "search", "find", "tree") for w in words(tool))  # its path is a folder
        folder = listing or any(w in tool.lower() for w in ("director", "folder", "mkdir", "tree"))
        label = lambda k: "Dir" if folder or "dir" in k or "folder" in k else "File"
        if kind == "read":
            return kind, [("READ", label(k), p, "read") for k, p in paths]
        if kind == "write":
            ws = [w.lower() for w in words(tool)]
            op = next((w for w in ws if w in WRITE_WORDS), "write")
            dest = [(k, p) for k, p in paths if k in DEST_KEYS]
            if dest and op in ("move", "rename", "copy"):
                src = [(k, p) for k, p in paths if k not in DEST_KEYS]
                return kind, [("WROTE", label(k), p, op) for k, p in dest] + \
                    ([("WROTE", label(k), p, "moved_away") for k, p in src] if op != "copy" else [("READ", label(k), p, "read") for k, p in src])
            return kind, [("WROTE", label(k), p, op) for k, p in paths]
        return None, []

    def record(self, name, args, out):
        """Record one call and its effect (none if it failed); returns its kind ('read', 'write' or None)."""
        with self.lock:
            return self._record(name, args, out)

    def _record(self, name, args, out):
        self.i += 1
        text = facts.text_of(out)
        ok = not facts.is_error(out, text)
        kind, eff = self.effects(name, args)
        self.db.execute("CREATE (:Call {i: $i, tool: $t, ok: $ok, kind: $k})", {"i": self.i, "t": name, "ok": ok, "k": kind or "other"})
        if not ok:
            return None
        for rel, label, key, op in eff:
            extra = "f.dir = $d, f.name = $b" if label in ("File", "Dir") else "f.name = $b"
            prop = "path" if label in ("File", "Dir") else "key"
            self.db.execute(f"MATCH (c:Call {{i: $i}}) MERGE (f:{label} {{{prop}: $p}}) ON CREATE SET {extra} "
                            f"CREATE (c)-[:{rel} {{op: $o}}]->(f)",
                            {"i": self.i, "p": key, "d": os.path.dirname(key) or ".", "b": os.path.basename(key) or key, "o": op})
        return kind

    def after(self, name, args, out):
        """A call's result, recorded; a successful write's result gets the tally line."""
        kind = self.record(name, args, out)
        line = self.tally() if kind == "write" else None
        return {**out, "content": list(out.get("content") or []) + [{"type": "text", "text": line}]} if line else out

    # ---------------------------------------------------------------- what the agent sees
    def writes(self):
        return next(iter(self.db.execute("MATCH (:Call)-[w:WROTE]->() RETURN count(w) AS n")))["n"]

    def tally(self):
        """One line: what this session read and changed so far, grouped by folder / table, or None if nothing yet."""
        def files(rel, cond=""):  # [(path, folder)] in first-touched order
            return [(r["p"], r["d"]) for r in self.db.execute(
                f"MATCH (c:Call)-[e:{rel}]->(f:File) {cond} RETURN f.path AS p, f.dir AS d, min(c.i) AS i ORDER BY i")]

        def group(paths, verb):
            """Files by folder; with more than MAX_GROUPS folders, by the folder above them until they fit."""
            key = {p: d for p, d in paths}
            while len(set(key.values())) > MAX_GROUPS and any(os.path.dirname(k) != k for k in key.values()):
                key = {p: os.path.dirname(k) or k for p, k in key.items()}
            parts = []
            for g in dict.fromkeys(key[p] for p, _ in paths):
                mine = [p for p, _ in paths if key[p] == g]
                ns = [os.path.relpath(p, g) for p in mine]
                dirs = len({d for p, d in paths if key[p] == g})
                shown = ", ".join(ns[:MAX_NAMES]) + (f", +{len(ns) - MAX_NAMES} more" if len(ns) > MAX_NAMES else "")
                where = f"in {g}" if dirs == 1 and all("/" not in n for n in ns) else f"in {dirs} folders under {g}"
                parts.append(f"{verb} {len(ns)} file{'s' if len(ns) != 1 else ''} {where} ({shown})")
            return parts
        parts = group(files("READ"), "read") + group(files("WROTE", "WHERE e.op <> 'moved_away'"), "wrote")
        moved = files("WROTE", "WHERE e.op = 'moved_away'")
        parts += [f"moved {sum(d == g for _, d in moved)} out of {g}" for g in dict.fromkeys(d for _, d in moved)][:MAX_GROUPS]
        made = [r["p"] for r in self.db.execute("MATCH (c:Call)-[e:WROTE]->(d:Dir) WHERE e.op <> 'moved_away' RETURN DISTINCT d.path AS p, min(c.i) AS i ORDER BY i")]
        parts += [f"created folder{'s' if len(made) > 1 else ''} {', '.join(made[:MAX_NAMES])}"] if made else []
        read_t = [r["n"] for r in self.db.execute("MATCH (c:Call)-[:READ]->(t:Table) RETURN t.key AS n, min(c.i) AS i ORDER BY i")]
        wrote_t = list(self.db.execute("MATCH (c:Call)-[e:WROTE]->(t) WHERE t:Table OR t:Object WITH t.key AS n, c.i AS i, e.op AS op "
                                       "ORDER BY i RETURN n, collect(op) AS ops, min(i) AS first ORDER BY first"))
        if read_t:
            parts.append(f"read table{'s' if len(read_t) > 1 else ''} " + ", ".join(read_t[:MAX_NAMES])
                         + (f", +{len(read_t) - MAX_NAMES} more" if len(read_t) > MAX_NAMES else ""))
        if wrote_t:
            ops = lambda xs: ", ".join(dict.fromkeys(xs)) + (f" x{len(xs)}" if len(xs) > 1 and len(set(xs)) == 1 else "")
            parts.append("changed " + "; ".join(f"{r['n']} ({ops(r['ops'])})" for r in wrote_t[:MAX_NAMES * 2])
                         + (f"; +{len(wrote_t) - 2 * MAX_NAMES} more" if len(wrote_t) > 2 * MAX_NAMES else ""))
        if not parts:
            return None
        line = "Toolgraph ledger, this session so far: " + "; ".join(parts) + "."
        return line if len(line) <= MAX_LINE else line[:MAX_LINE - 4] + " ..."

    def end_note(self, task):
        """Once, when the agent ends with no write in the session and the request's words ask for one: one line, else None."""
        asks = list(dict.fromkeys(m.group(0).lower() for m in ASKS_WRITE.finditer(task or "")))
        if self.ended or self.writes() or not asks:
            return None
        self.ended = True
        reads = self.tally()
        return ("Toolgraph ledger: this session changed nothing yet (no successful write, create, insert or update call)"
                + (f"; {reads[len('Toolgraph ledger, this session so far: '):].rstrip('.')}" if reads else "")
                + f". The request says: {', '.join(asks[:4])}. Text in a reply changes nothing: if that change is still to make, "
                  "make it with the tools now; otherwise reply again.")

if __name__ == "__main__":
    lg = Ledger()
    for p in "abcde":
        lg.after("filesystem.read_text_file", {"path": f"/r/{p}.txt"}, {"content": [{"type": "text", "text": "x"}]})
    assert lg.end_note("Convert each file to uppercase and save it in uppercase/") .startswith("Toolgraph ledger: this session changed nothing")
    other = Ledger()
    assert lg.end_note("again") is None and other.end_note("list the movies and the creatures") is None
    other.close()
    for p in "abcd":
        out = lg.after("filesystem.write_file", {"path": f"/r/uppercase/{p}.txt", "content": "X"}, {"content": [{"type": "text", "text": "ok"}]})
    lg.after("filesystem.write_file", {"path": "/r/uppercase/e.txt"}, {"isError": True, "content": [{"type": "text", "text": "EACCES"}]})
    line = out["content"][-1]["text"]
    assert "read 5 files in /r (a.txt, b.txt, c.txt, d.txt, e.txt)" in line and "wrote 4 files in /r/uppercase (a.txt, b.txt, c.txt, d.txt)" in line, line
    r, w = sql_effects("-- x\nWITH t AS (SELECT * FROM a.emp e JOIN a.dept d ON true) INSERT INTO a.stats (x) SELECT EXTRACT(YEAR FROM hire) FROM t")
    assert r == ["a.emp", "a.dept"] and w == [("insert", "a.stats", "Table")], (r, w)
    assert sql_effects("INSERT INTO inventory SELECT f.id FROM film f CROSS JOIN generate_series(1, 3) JOIN s.fn(2) x ON true")[0] == ["film"]
    assert Ledger.effects("fs.search_files", {"path": "/r", "pattern": "*.txt"}) == ("read", [("READ", "Dir", "/r", "read")])
    assert sql_effects('CREATE INDEX IF NOT EXISTS i ON "Track" (x); UPDATE b SET y = 1')[1] == [("update", "b", "Table"), ("index", "Track", "Table")]
    many = Ledger()
    for k in range(30):
        many.record("fs.read_text_file", {"path": f"/db/s{k:02}/info.txt"}, {"content": [{"type": "text", "text": "x"}]})
    many.record("fs.write_file", {"path": "/db/out.txt"}, {"content": [{"type": "text", "text": "ok"}]})
    assert many.tally() == ("Toolgraph ledger, this session so far: read 30 files in 30 folders under /db (s00/info.txt, s01/info.txt, "
                            "s02/info.txt, s03/info.txt, s04/info.txt, s05/info.txt, +24 more); wrote 1 file in /db (out.txt)."), many.tally()
    many.close()
    lg.after("pg.execute_sql", {"sql": "CREATE TABLE s.t (a int)"}, {"content": [{"type": "text", "text": "No results"}]})
    lg.after("pg.explain_query", {"sql": "INSERT INTO s.t SELECT 1"}, {"content": [{"type": "text", "text": "plan"}]})
    assert "changed s.t (create)" in lg.tally() and "insert" not in lg.tally(), lg.tally()
    lg.close()
    print("ledger: ok")
