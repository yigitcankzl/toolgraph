"""The schema graph knows the grain (TOOLGRAPH_GRAIN=on; PREREG "Grain guard"): how many rows each key has, which
tables keep history, what values the columns hold, read through the SQL server's own tool, kept as graph data, and a
check on every SQL result that aggregates at the wrong grain.

  profile  per SQL server, on first use: tables, columns, primary keys and foreign keys from the standard catalog
           (information_schema, else sqlite_master); per column its distinct count, null share, the top values of a
           low-cardinality column, the maximum of a date column and a far-future maximum as a sentinel; per foreign key
           its fan-out (rows per referenced value, average and maximum); a history table is one with a repeated key
           to another table and a "current" marker (a date column whose maximum is a far-future sentinel). Shown once
           per session in find_tools' answer (at most 1,200 characters per server).
           Graph (Neo4j Labs Neocarta's vocabulary): (:Database)-[:HAS_SCHEMA]->(:Schema)-[:HAS_TABLE]->(:Table)
           -[:HAS_COLUMN]->(:Column)-[:HAS_VALUE {share}]->(:Value), (:Column)-[:REFERENCES {fanout_avg, fanout_max}]->(:Column).
  guard    each SQL statement the agent runs is parsed (sqlglot); per SELECT (also inside INSERT ... SELECT and
           CREATE ... AS): an aggregate SUM/AVG/COUNT(col) over columns of a table whose rows a join repeats (the other
           side's join column is not unique), a COUNT/SUM/AVG or a copy (INSERT/CREATE) over a history table with no
           condition on its current marker, or a "not current" condition read as ended keys, gets one short note with
           the multiplier measured on that query (one COUNT(*) vs COUNT(DISTINCT row) statement over the same FROM and
           WHERE). Silent when the measured rows don't repeat. Stored as (:Query)-[:FANS_OUT]->(:Table) and
           (:Query)-[:READS_HISTORY]->(:Table).

No agent turn and no LLM call: the stats and the measuring statements go through the server's SQL tool and are counted
apart from the agent's calls (Grain.calls, Grain.log). Nothing here knows a task, a database or a table: the same
queries for every database, the same rules for every statement.
"""
import os
import re
import shutil
import tempfile
import time

import relate

import facts

try:
    import logging
    import sqlglot
    from sqlglot import exp
    logging.getLogger("sqlglot").setLevel(logging.ERROR)  # "unsupported syntax, parsing as a Command": not checked, said in Grain.log
except ImportError:  # the guard needs sqlglot (requirements.txt); without it only the profile is shown
    sqlglot = exp = None

PG_COLUMNS = ("SELECT c.table_schema, c.table_name, c.column_name, c.data_type FROM information_schema.columns c "
              "JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
              "WHERE t.table_type = 'BASE TABLE' AND c.table_schema NOT IN ('pg_catalog', 'information_schema') "
              "ORDER BY c.table_schema, c.table_name, c.ordinal_position")
PG_KEYS = ("SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, kcu.column_name "
           "FROM information_schema.table_constraints tc JOIN information_schema.key_column_usage kcu "
           "ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema AND tc.table_name = kcu.table_name "
           "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE')")
SQLITE_KEYS = ("SELECT 'main' AS table_schema, m.name AS table_name, 'pk' AS constraint_name, 'PRIMARY KEY' AS constraint_type, "
               "p.name AS column_name FROM sqlite_master m JOIN pragma_table_info(m.name) p WHERE m.type = 'table' AND p.pk > 0")
COUNTABLE = ("int", "numeric", "decimal", "real", "double", "float", "char", "text", "date", "time", "bool", "uuid", "")
DATE_TYPES = ("date", "time")
LOW_CARD, TOP, MAX_TOP_QUERIES = 12, 5, 40  # a column with at most 12 distinct values gets its top 5 values
FAR_FUTURE = 2200  # a date column whose maximum is after this year: an open-ended marker ("valid until further notice")
BUDGET = 1200  # characters of profile per server in a find_tools answer
STATS_SECONDS = 60  # profile time per server; tables after that get row counts only
REPEAT = 1.05  # a join that repeats rows less than this (measured) is not reported
TIMEOUT_MS = {"stats": 15000, "measure": 5000}  # postgres: SET LOCAL statement_timeout for our own statements


def q_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def q_lit(value):
    return "'" + str(value).replace("'", "''") + "'"


def num(n):
    return f"{n:,}" if isinstance(n, int) else f"{n:.1f}"


class Grain:
    def __init__(self, call, tools_of, path=None):
        self.call = call
        self.providers = {s: p for s, p in facts.providers(tools_of).items() if p[0] == "sql"}
        self.calls, self.log, self.notes = 0, [], []  # our statements (not agent calls); the notes we added
        self.keep = path is not None
        self.dir = None if self.keep else tempfile.mkdtemp(prefix="tg-grain-")
        self.db = relate.connect(path or os.path.join(self.dir, "grain.rl"))
        self.prof, self.stale, self.broken, self.queries = {}, set(), set(), 0
        self.shown = set()  # servers whose profile a find_tools answer already carried (once per session)

    def close(self):
        self.db.close()
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    # ---------------------------------------------------------------- reading through the server's SQL tool
    def _q(self, server, sql, kind="stats"):
        _, tool, arg = self.providers[server]
        p = self.prof.get(server)
        if p and p["dialect"] == "postgres":  # our statements never wait long; SET LOCAL ends with postgres-mcp's transaction
            sql = f"SET LOCAL statement_timeout = {TIMEOUT_MS[kind]}; {sql}"
        self.calls += 1
        t = time.time()
        try:
            out = self.call(tool, {arg: sql})
        except Exception as e:
            out = {"isError": True, "content": [{"type": "text", "text": str(e)}]}
        text = facts.text_of(out)
        rows = None if facts.is_error(out, text) else facts.rows_of(text)
        self.log.append({"kind": kind, "sql": sql[:300], "ok": rows is not None, "s": round(time.time() - t, 2)})
        return rows

    def profile(self, server):
        """The server's profile (read on first use, again for new tables after a write), or None."""
        if server not in self.providers or server in self.broken:
            return None
        if server in self.prof and server not in self.stale:
            return self.prof[server]
        old = self.prof.get(server)
        cols = None
        for dialect, cq, kq, fq in (("postgres", PG_COLUMNS, PG_KEYS, facts.FKEYS), ("sqlite", facts.SQLITE_COLUMNS, SQLITE_KEYS, facts.SQLITE_FKEYS)):
            if old and old["dialect"] != dialect:
                continue
            cols = self._q(server, cq)
            if cols is not None:
                break
        if cols is None:
            self.broken.add(server)
            return None
        p = {"dialect": dialect, "tables": {}, "fks": [], "started": time.time()}
        self.prof[server] = p
        self.stale.discard(server)
        for r in cols:
            key = f"{r['table_schema']}.{r['table_name']}".lower()
            t = p["tables"].setdefault(key, {"schema": r["table_schema"], "name": r["table_name"], "cols": {}, "keys": {}, "rows": None})
            t["cols"][str(r["column_name"]).lower()] = {"name": r["column_name"], "type": str(r.get("data_type") or "").lower()}
        for r in self._q(server, kq) or []:
            t = p["tables"].get(f"{r['table_schema']}.{r['table_name']}".lower())
            if t:
                t["keys"].setdefault(f"{r['constraint_type']}:{r['constraint_name']}", []).append(str(r["column_name"]).lower())
        for r in self._q(server, fq) or []:
            c, pt = f"{r['table_schema']}.{r['table_name']}".lower(), f"{r['ref_schema']}.{r['ref_table']}".lower()
            if c in p["tables"] and pt in p["tables"]:
                p["fks"].append({"t": c, "c": str(r["column_name"]).lower(), "pt": pt, "pc": str(r["ref_column"]).lower()})
        p["top_queries"] = old["top_queries"] if old else 0
        for key, t in p["tables"].items():  # after a write: tables read before keep their stats, new tables get read
            o = old and old["tables"].get(key)
            if o and o.get("rows") is not None:
                t.update(rows=o["rows"], history=o.get("history"), known=True)
                for ck, c in t["cols"].items():
                    c.update({x: v for x, v in (o["cols"].get(ck) or {}).items() if x not in ("name", "type")})
            else:
                self._stats(server, p, t)
        oldf = {(f["t"], f["c"], f["pt"], f["pc"]): f for f in old["fks"]} if old else {}
        for f in p["fks"]:
            k = (f["t"], f["c"], f["pt"], f["pc"])
            f.update(oldf[k]) if k in oldf else self._fanout(server, p, f)
        for t in p["tables"].values():
            if not t.get("known"):
                self._history(server, p, t)
        self._store(server, p)
        return p

    def _ref(self, p, t):
        return (q_ident(t["schema"]) + "." if p["dialect"] == "postgres" else "") + q_ident(t["name"])

    def _stats(self, server, p, t):
        late = time.time() - p["started"] > STATS_SECONDS
        cols = [(k, c) for k, c in t["cols"].items() if any(w in c["type"] for w in COUNTABLE)] if not late else []
        parts = ["COUNT(*) AS n"]
        for i, (k, c) in enumerate(cols):
            parts += [f"COUNT(DISTINCT {q_ident(c['name'])}) AS d{i}", f"COUNT({q_ident(c['name'])}) AS v{i}"]
            if any(w in c["type"] for w in DATE_TYPES) or p["dialect"] == "sqlite":
                parts.append(f"CAST(MAX({q_ident(c['name'])}) AS TEXT) AS m{i}")
        got = self._q(server, f"SELECT {', '.join(parts)} FROM {self._ref(p, t)}")
        if not got:
            return
        r = got[0]
        t["rows"] = int(r["n"])
        for i, (k, c) in enumerate(cols):
            c.update(distinct=int(r[f"d{i}"]), nonnull=int(r[f"v{i}"]))
            c["null_share"] = round(1 - c["nonnull"] / t["rows"], 3) if t["rows"] else 0.0
            m = r.get(f"m{i}")
            if m and re.match(r"^\d{4}-\d{2}-\d{2}", str(m)):
                c["max"], c["date"] = str(m), True
        single = [ks[0] for name, ks in t["keys"].items() if len(ks) == 1]
        for k, c in t["cols"].items():
            c["unique"] = k in single or ("distinct" in c and c["distinct"] == c["nonnull"] and c["nonnull"] > 0)
        for k, c in cols:
            if c.get("date") and int(str(c["max"])[:4]) >= FAR_FUTURE:
                got = self._q(server, f"SELECT COUNT(*) AS n FROM {self._ref(p, t)} WHERE {q_ident(c['name'])} = "
                                      f"(SELECT MAX({q_ident(c['name'])}) FROM {self._ref(p, t)})")
                if got:
                    c["sentinel"], c["sentinel_rows"] = c["max"], int(got[0]["n"])
            elif not c["unique"] and 0 < c.get("distinct", 99) <= LOW_CARD and t["rows"] >= 10 and p["top_queries"] < MAX_TOP_QUERIES:
                got = self._q(server, f"SELECT CAST({q_ident(c['name'])} AS TEXT) AS v, COUNT(*) AS n FROM {self._ref(p, t)} "
                                      f"GROUP BY {q_ident(c['name'])} ORDER BY n DESC, v LIMIT {TOP}")
                p["top_queries"] += 1
                if got:
                    c["top"] = [(r["v"], round(int(r["n"]) / t["rows"], 3)) for r in got]

    def _fanout(self, server, p, f):
        t, c = p["tables"][f["t"]], p["tables"][f["t"]]["cols"].get(f["c"], {})
        if not c.get("distinct"):
            return
        f["avg"] = round(c["nonnull"] / c["distinct"], 2)
        f["max"] = 1
        if f["avg"] > 1:
            got = self._q(server, f"SELECT MAX(c) AS m FROM (SELECT {q_ident(c['name'])}, COUNT(*) AS c FROM {self._ref(p, t)} "
                                  f"WHERE {q_ident(c['name'])} IS NOT NULL GROUP BY {q_ident(c['name'])}) g")
            f["max"] = int(got[0]["m"]) if got and got[0]["m"] is not None else None

    def _history(self, server, p, t):
        """A repeated key to another table plus a current marker: a date column whose maximum is a far-future sentinel."""
        keys = [f for f in p["fks"] if f["t"] == f"{t['schema']}.{t['name']}".lower() and f.get("avg", 1) > 1]
        if not keys or not t.get("rows"):
            return
        key = max(keys, key=lambda f: t["cols"][f["c"]].get("distinct", 0))
        marker = next((c for c in t["cols"].values() if c.get("sentinel")), None)
        if not marker:  # a nullable end date alone is too weak a sign (an open rental, an unanswered ticket): not history
            return
        cond = f"{q_ident(marker['name'])} = {q_lit(marker['sentinel'])}"
        k, ref = q_ident(t["cols"][key["c"]]["name"]), self._ref(p, t)
        got = self._q(server, f"SELECT COUNT(*) AS cur, COUNT(DISTINCT {k}) AS kc FROM {ref} WHERE {cond}")
        ended = self._q(server, f"SELECT COUNT(DISTINCT h.{k}) AS ended, COUNT(DISTINCT CASE WHEN h.{k} IN (SELECT {k} FROM {ref} "
                                f"WHERE {cond}) THEN h.{k} END) AS still FROM {ref} h WHERE NOT ({cond.replace(q_ident(marker['name']), 'h.' + q_ident(marker['name']))})")
        if not got:
            return
        t["history"] = {"key": t["cols"][key["c"]]["name"], "parent": key["pt"], "marker": marker["name"],
                        "current": cond, "value": marker.get("sentinel"), "current_rows": int(got[0]["cur"]),
                        "current_keys": int(got[0]["kc"]), "per_key": key["avg"],
                        "ended_keys": int(ended[0]["ended"]) if ended else None, "ended_still": int(ended[0]["still"]) if ended else None}

    def _store(self, server, p):
        self.db.execute("MATCH (n {server: $s}) WHERE NOT n:Query DETACH DELETE n", {"s": server})
        self.db.execute("CREATE (:Database {server: $s, dialect: $d})", {"s": server, "d": p["dialect"]})
        for schema in sorted({t["schema"] for t in p["tables"].values()}):
            self.db.execute("MATCH (d:Database {server: $s}) CREATE (d)-[:HAS_SCHEMA]->(:Schema {server: $s, name: $n})", {"s": server, "n": schema})
        rows = []
        for key, t in p["tables"].items():
            h = t.get("history") or {}
            rows.append({"key": key, "schema": t["schema"], "name": t["name"], "rows": t.get("rows"), "history": bool(h),
                         "current": h.get("current"), "hkey": h.get("key"),
                         "cols": [{"k": f"{key}.{ck}", "name": c["name"], "type": c["type"], "distinct": c.get("distinct"),
                                   "null_share": c.get("null_share"), "unique": c.get("unique", False), "max": c.get("max"),
                                   "sentinel": c.get("sentinel"), "top": [{"v": str(v), "share": s} for v, s in c.get("top", [])]}
                                  for ck, c in t["cols"].items()]})
        self.db.execute("UNWIND $t AS t MATCH (s:Schema {server: $s, name: t.schema}) "
                        "CREATE (s)-[:HAS_TABLE]->(x:Table {server: $s, key: t.key, name: t.name, rows: t.rows, history: t.history, "
                        "current_filter: t.current, history_key: t.hkey}) WITH x, t UNWIND t.cols AS c "
                        "CREATE (x)-[:HAS_COLUMN]->(col:Column {server: $s, key: c.k, name: c.name, type: c.type, distinct: c.distinct, "
                        "null_share: c.null_share, unique: c.unique, max: c.max, sentinel: c.sentinel}) WITH col, c UNWIND c.top AS v "
                        "CREATE (col)-[:HAS_VALUE {share: v.share}]->(:Value {server: $s, v: v.v})", {"s": server, "t": rows})
        self.db.execute("UNWIND $f AS f MATCH (a:Column {server: $s, key: f.a}), (b:Column {server: $s, key: f.b}) "
                        "CREATE (a)-[:REFERENCES {fanout_avg: f.avg, fanout_max: f.max}]->(b)",
                        {"s": server, "f": [{"a": f"{f['t']}.{f['c']}", "b": f"{f['pt']}.{f['pc']}", "avg": f.get("avg"), "max": f.get("max")}
                                            for f in p["fks"]]})

    # ---------------------------------------------------------------- what the agent sees: the profile in find_tools
    def for_answer(self, found, task=""):
        servers = [s for s in dict.fromkeys(t["name"].split(".", 1)[0] for t in found if "." in t.get("name", "")) if s not in self.shown]
        try:
            parts = [r for s in servers if s in self.providers and self.profile(s) and (r := self.render(s, task))]
        except Exception as e:  # never breaks find_tools: no profile this time (logged)
            self.log.append({"kind": "profile-error", "sql": "", "why": f"{type(e).__name__}: {e}"[:200], "ok": False})
            return None
        self.shown.update(s for s in servers if s in self.prof)
        return ("Toolgraph, data profile read just now (rows per key, history tables, common values):\n" + "\n".join(parts)) if parts else None

    def render(self, server, task):
        p = self.prof[server]
        words = {w for w in re.findall(r"[a-z0-9]+", task.lower()) if len(w) > 2}
        hit = lambda key: -sum(w in key for w in words)
        tname = lambda key: (p["tables"][key]["schema"] + "." if p["tables"][key]["schema"] not in ("public", "main") else "") + p["tables"][key]["name"]
        cname = lambda key, col: p["tables"][key]["cols"][col]["name"]
        lines = []
        for k in sorted((k for k, t in p["tables"].items() if t.get("history")), key=hit):
            h, t = p["tables"][k]["history"], p["tables"][k]
            cur = f"{h['marker']} = {q_lit(h['value'])}"
            lines.append(f"- history: {tname(k)} has {h['per_key']:.1f} rows per {h['key']} over time; current rows: {cur} "
                         f"({num(h['current_rows'])} of {num(t['rows'])})")
        fan = sorted((f for f in p["fks"] if f.get("avg", 1) >= REPEAT and not p["tables"][f["t"]].get("history")),
                     key=lambda f: (hit(f["t"]) + hit(f["pt"]), -f["avg"]))
        for f in fan[:8]:
            lines.append(f"- {tname(f['t'])}.{cname(f['t'], f['c'])} -> {tname(f['pt'])}: {f['avg']:.1f} rows per {p['tables'][f['pt']]['name']}"
                         + (f" (max {f['max']})" if f.get("max") else ""))
        markers = {(k, t["history"]["marker"].lower()) for k, t in p["tables"].items() if t.get("history")}
        fkcols = {(f["t"], f["c"]) for f in p["fks"]}
        vals = sorted(((k, ck, c) for k, t in p["tables"].items() for ck, c in t["cols"].items()
                       if (c.get("top") and (k, ck) not in fkcols) or (c.get("sentinel") and (k, ck) not in markers)), key=lambda x: hit(x[0]))
        for k, ck, c in vals[:8]:
            if c.get("sentinel"):
                lines.append(f"- {tname(k)}.{c['name']}: max {c['sentinel']} (far-future marker, {num(c['sentinel_rows'])} rows)")
            else:
                lines.append(f"- {tname(k)}.{c['name']} values: " + ", ".join(f"{v} {s:.0%}" if s >= 0.01 else f"{v} <1%" for v, s in c["top"]))
        head = f"{server} ({len(p['tables'])} tables; 'N rows per X': a join to that table repeats each X row N times on average):"
        out, size = [head], 0
        for line in lines:
            if size + len(line) > BUDGET:
                out.append(f"- ... {len(lines) - len(out) + 1} more")
                break
            out.append(line)
            size += len(line)
        return "\n".join(out) if len(out) > 1 else None

    # ---------------------------------------------------------------- the guard on each SQL result
    def after(self, name, args, out):
        """A call's result, plus one grain note when an SQL statement aggregated at the wrong grain (flagged results and
        errors pass through untouched). Marks the profile stale after a write, for tables it creates."""
        server = name.partition(".")[0]
        args = args if isinstance(args, dict) else {}
        sql = next((args[a] for a in facts.SQL_ARGS if isinstance(args.get(a), str)), None)
        if server not in self.providers or not sql:
            return out
        text = facts.text_of(out)
        if facts.is_write_sql(sql):
            self.stale.add(server)
        if facts.is_error(out, text) or sqlglot is None:
            return out
        try:
            note = self.check(server, sql)
        except Exception as e:  # the guard never breaks a call: an SQL shape it can't follow is logged, not checked
            self.log.append({"kind": "guard-error", "sql": sql[:300], "why": f"{type(e).__name__}: {e}"[:200], "ok": False})
            note = None
        return {**out, "content": list(out.get("content") or []) + [{"type": "text", "text": note}]} if note else out

    def check(self, server, sql):
        try:
            trees = [t for t in sqlglot.parse(sql, read=self.prof.get(server, {}).get("dialect", "postgres")) if t is not None]
        except Exception as e:  # SQL sqlglot can't read is not checked (logged), never guessed
            self.log.append({"kind": "unparsed", "sql": sql[:300], "why": str(e)[:200]})
            return None
        if not any(t.find(exp.Select) for t in trees):
            return None
        p = self.profile(server)  # after a write: the catalog again, stats for the tables it created
        if not p:
            return None
        findings = []
        for tree in trees:
            write = isinstance(tree, (exp.Insert, exp.Create))
            for sel in tree.find_all(exp.Select):
                findings += self._scope(server, p, tree, sel, write)
        seen, kept = set(), []
        for f in findings:  # one finding per rule and table
            if (f["kind"], f["table"]) not in seen:
                seen.add((f["kind"], f["table"]))
                kept.append(f)
        findings = kept[:2]
        if not findings:
            return None
        self.queries += 1
        qid = f"{server}#{self.queries}"
        self.db.execute("CREATE (:Query {server: $s, id: $id, sql: $sql})", {"s": server, "id": qid, "sql": sql[:2000]})
        for f in findings:
            rel = "FANS_OUT" if f["kind"] == "fanout" else "READS_HISTORY"
            self.db.execute(f"MATCH (q:Query {{id: $id}}), (t:Table {{server: $s, key: $t}}) CREATE (q)-[:{rel} {{rule: $k, "
                            "aggregate: $a, factor_measured: $x, rows: $n, via: $v}]->(t)",
                            {"id": qid, "s": server, "t": f["table"], "k": f["kind"], "a": f.get("agg"), "x": f.get("factor"),
                             "n": f.get("rows"), "v": f.get("via")})
        note = "Toolgraph grain check: " + " ".join(f["text"] for f in findings)
        self.notes.append({"server": server, "kinds": [f["kind"] for f in findings], "note": note})
        return note

    def _table(self, p, t):
        """A sqlglot Table node -> the profile's table key (schema-qualified or the one table of that name; public first)."""
        name, db = t.name.lower(), (t.db or "").lower()
        if db:
            return f"{db}.{name}" if f"{db}.{name}" in p["tables"] else None
        hits = [k for k in p["tables"] if k.split(".", 1)[1] == name]
        if len(hits) > 1:
            hits = [k for k in hits if k.startswith(("public.", "main."))] or hits
        return hits[0] if len(hits) == 1 else None

    def _scope(self, server, p, tree, sel, write):
        """Findings for one SELECT: its own FROM/JOINs, aggregates and conditions (nested SELECTs are their own scope)."""
        own = lambda node: node.find_ancestor(exp.Select) is sel
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        alias = {}  # alias -> table key (None: a derived table or CTE)
        sources = [sel.args.get("from_").this] if sel.args.get("from_") else []
        sources += [j.this for j in sel.args.get("joins") or []]
        idents = {}
        for s in sources:
            a = s.alias_or_name.lower()
            alias[a] = self._table(p, s) if isinstance(s, exp.Table) and s.name.lower() not in ctes else None
            idents[a] = s.args["alias"].this if s.args.get("alias") else s.this
        real = {a: k for a, k in alias.items() if k}
        if not real:
            return []

        def owner(col):
            if col.table:
                return col.table.lower() if col.table.lower() in alias else None
            hits = [a for a, k in real.items() if col.name.lower() in p["tables"][k]["cols"]]
            return hits[0] if len(hits) == 1 else None

        edges = []
        conds = [j.args.get("on") for j in sel.args.get("joins") or [] if j.args.get("on")]
        conds += [sel.args["where"].this] if sel.args.get("where") else []
        for c in conds:
            for eq in c.find_all(exp.EQ):
                l, r = eq.left, eq.right
                if isinstance(l, exp.Column) and isinstance(r, exp.Column) and own(eq):
                    a, b = owner(l), owner(r)
                    if a and b and a != b and a in real and b in real:
                        edges.append((a, l.name.lower(), b, r.name.lower()))
        for j in sel.args.get("joins") or []:
            for u in j.args.get("using") or []:
                b = j.this.alias_or_name.lower()
                others = [a for a in real if a != b and u.name.lower() in p["tables"][real[a]]["cols"]]
                if b in real and others:
                    edges.append((others[0], u.name.lower(), b, u.name.lower()))

        def fan(a, cols):  # rows of `a` per value of its join columns (1 if they hold a key)
            t = p["tables"][real[a]]
            if any(set(ks) <= cols for ks in t["keys"].values()) or any(t["cols"].get(c, {}).get("unique") for c in cols):
                return 1.0
            fs = [t["cols"][c]["nonnull"] / t["cols"][c]["distinct"] for c in cols if t["cols"].get(c, {}).get("distinct")]
            return min(fs) if fs else 1.0

        pairs = {}  # {(a, b): (columns of a, columns of b)}: a composite join is one edge
        for a, ca, b, cb in edges:
            (a, ca, b, cb) = (a, ca, b, cb) if a < b else (b, cb, a, ca)
            got = pairs.setdefault((a, b), (set(), set()))
            got[0].add(ca), got[1].add(cb)
        repeated = {}  # alias -> (via alias, static factor): its rows are repeated by a join
        for (a, b), (ca, cb) in pairs.items():
            side, grow = {a}, True  # a's side of the join tree without this edge
            while grow:
                grow = False
                for x, y in pairs:
                    if (x, y) != (a, b) and (x in side) != (y in side):
                        side |= {x, y}
                        grow = True
            if b in side:  # a cycle: rows can't be attributed to one edge, the measured check would still see them
                continue
            other = {x for e in pairs for x in e} - side
            for group, by, f in ((side, b, fan(b, cb)), (other, a, fan(a, ca))):
                if f >= REPEAT:
                    for x in group:
                        if x not in repeated or repeated[x][1] < f:
                            repeated[x] = (by, f)

        aggs = [g for g in sel.find_all(exp.Sum, exp.Avg, exp.Count) if own(g) and not isinstance(g.parent, exp.Window)]
        counting = [g for g in aggs if not isinstance(g.this, exp.Distinct)]
        out, fan_hits = [], {}
        for g in counting:
            if isinstance(g.this, exp.Star):  # COUNT(*) counts the joined rows: often meant (lines per order); history rule only
                continue
            for col in g.find_all(exp.Column):
                a = owner(col)
                if a in repeated and a not in fan_hits:
                    fan_hits[a] = g.sql(p["dialect"])
        cols_here = [c for c in sel.find_all(exp.Column) if own(c)]
        filters = [c for x in conds for c in x.find_all(exp.Column) if own(c)]
        hist_hits, ended = [], []
        for a, k in real.items():
            h = p["tables"][k].get("history")
            if not h:
                continue
            is_marker = lambda c: c.name.lower() == h["marker"].lower() and owner(c) == a
            on_marker = [c for c in cols_here if is_marker(c)]
            blind = [g for g in counting if not any(is_marker(c) for c in g.find_all(exp.Column))]  # counts that ignore the marker
            if not any(is_marker(c) for c in filters) and (blind or (write and not aggs and not on_marker and not sel.args.get("distinct"))):
                group = sel.args.get("group")
                if not (group and any(isinstance(x, exp.Column) and x.name.lower() == h["key"].lower() and owner(x) == a for x in group.expressions)):
                    hist_hits.append(a)
            neg = [c for c in on_marker if isinstance(c.parent, exp.NEQ) or (isinstance(c.parent, (exp.EQ, exp.Is)) and isinstance(c.parent.parent, exp.Not))
                   or (isinstance(c.parent, exp.LT) and str(c.parent.expression.this) == str(h["value"]))]
            if neg and h.get("ended_keys") and h["ended_still"] / h["ended_keys"] >= 0.2:
                ended.append(a)
        if not fan_hits and not hist_hits and not ended:
            return []
        measured = self._measure(server, p, tree, sel, idents, real, list(fan_hits), hist_hits)
        for a, agg in fan_hits.items():
            m = measured and measured.get(a)
            if not m or m[0] < REPEAT * m[1] or not m[1]:
                continue  # silent: not measured, or the rows don't repeat on this query
            by, f = repeated[a]
            t, v = p["tables"][real[a]], p["tables"][real[by]]
            out.append({"kind": "fanout", "table": real[a], "via": real[by], "agg": agg, "factor": round(m[0] / m[1], 2), "rows": m[0],
                        "text": f"{agg} reads {t['name']} rows, and the join to {v['name']} repeats them ({v['name']} has {f:.1f} rows per "
                                f"joined value). Measured on this query: {num(m[0])} joined rows for {num(m[1])} {t['name']} rows "
                                f"({m[0] / m[1]:.1f}x), so each {t['name']} row is counted {m[0] / m[1]:.1f} times on average."})
        for a in hist_hits:
            m = measured and measured.get(("h", a))
            if not m or not m[0] or m[1] >= m[0] or m[3] < REPEAT * m[2]:
                continue  # silent: every row read is current, or one period per key is read (picked on purpose)
            h, t = p["tables"][real[a]]["history"], p["tables"][real[a]]
            cur = f"{h['marker']} = {q_lit(h['value'])}"
            agg = next((g.sql(p["dialect"]) for g in counting if not any(c.name.lower() == h["marker"].lower() for c in g.find_all(exp.Column))), None)
            out.append({"kind": "history", "table": real[a], "rows": m[0], "factor": round(m[0] / max(m[2], 1), 2), "agg": agg or "copy",
                        "text": f"{t['name']} keeps history ({h['per_key']:.1f} rows per {h['key']} over time; current rows have {cur}), and "
                                f"{agg or 'this statement'} has no condition on {h['marker']}. Measured: {num(m[3])} "
                                f"{t['name']} rows read for {num(m[2])} {h['key']} values, {num(m[1])} of {num(m[0])} joined rows current."})
        for a in ended:
            h, t = p["tables"][real[a]]["history"], p["tables"][real[a]]
            cur = f"{h['marker']} = {q_lit(h['value'])}"
            out.append({"kind": "ended", "table": real[a], "rows": h["ended_keys"],
                        "text": f"{t['name']} rows without {cur} are ended periods, not ended {h['key']} values: "
                                f"{num(h['ended_still'])} of the {num(h['ended_keys'])} {h['key']} values with an ended row "
                                f"({h['ended_still'] / h['ended_keys']:.0%}) also have a current row."})
        return out

    def _measure(self, server, p, tree, sel, idents, real, fanned, hist):
        """One statement over the scope's FROM, JOINs and WHERE: COUNT(*), and per fanned table COUNT(DISTINCT its row id),
        per history table its current rows. {alias: (rows, distinct rows), ("h", alias): (rows, current rows)}, or None."""
        rowid = "ctid" if p["dialect"] == "postgres" else "rowid"
        cols = [exp.alias_(exp.Count(this=exp.Star()), "n")]
        for i, a in enumerate(fanned):
            col = exp.Column(this=exp.to_identifier(rowid), table=idents[a].copy())
            cols.append(exp.alias_(exp.Count(this=exp.Distinct(expressions=[col])), f"d{i}"))
        for i, a in enumerate(hist):
            h = p["tables"][real[a]]["history"]
            mcol = exp.Column(this=exp.to_identifier(h["marker"], quoted=True), table=idents[a].copy())
            cond = exp.EQ(this=mcol, expression=exp.Literal.string(h["value"]))
            cols.append(exp.alias_(exp.Sum(this=exp.Case(ifs=[exp.If(this=cond, true=exp.Literal.number(1))], default=exp.Literal.number(0))), f"h{i}"))
            kcol = exp.Column(this=exp.to_identifier(h["key"], quoted=True), table=idents[a].copy())
            cols.append(exp.alias_(exp.Count(this=exp.Distinct(expressions=[kcol])), f"k{i}"))
            rcol = exp.Column(this=exp.to_identifier(rowid), table=idents[a].copy())
            cols.append(exp.alias_(exp.Count(this=exp.Distinct(expressions=[rcol])), f"r{i}"))
        m = sel.copy()
        for k in ("group", "having", "order", "limit", "offset", "distinct", "qualify", "windows", "into", "locks"):
            m.set(k, None)
        m.set("expressions", cols)
        x = sel.parent
        while x is not None and not m.args.get("with_"):  # the CTEs the scope may read (an enclosing WITH)
            if x.args.get("with_"):
                m.set("with_", x.args["with_"].copy())
            x = x.parent
        try:
            sql = m.sql(p["dialect"])
        except Exception:
            return None
        got = self._q(server, sql, "measure")
        if not got:
            return None
        r = got[0]
        out = {a: (int(r["n"]), int(r[f"d{i}"] or 0)) for i, a in enumerate(fanned)}
        out.update({("h", a): (int(r["n"]), int(r[f"h{i}"] or 0), int(r[f"k{i}"] or 0), int(r[f"r{i}"] or 0)) for i, a in enumerate(hist)})
        return out


def _demo_db(path):
    """A small shop: orders with lines (1:N), customers, and a team-assignment history with a far-future 'current' date."""
    import sqlite3
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE customers (id INTEGER PRIMARY KEY, region TEXT);"
        "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), total REAL);"
        "CREATE TABLE order_lines (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id), qty INTEGER, price REAL);"
        "CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT);"
        "CREATE TABLE assignments (person_id INTEGER REFERENCES people(id), team TEXT, from_date DATE, to_date DATE,"
        " PRIMARY KEY (person_id, from_date));")
    con.executemany("INSERT INTO customers VALUES (?, ?)", [(i, ("north", "south")[i % 2]) for i in range(1, 11)])
    con.executemany("INSERT INTO orders VALUES (?, ?, ?)", [(i, i % 10 + 1, 10.0 * i) for i in range(1, 41)])
    con.executemany("INSERT INTO order_lines VALUES (?, ?, ?, ?)", [(i, i % 40 + 1, 1, 2.5) for i in range(1, 161)])
    con.executemany("INSERT INTO people VALUES (?, ?)", [(i, f"p{i}") for i in range(1, 21)])
    rows = []
    for i in range(1, 21):
        rows += [(i, "red", "2020-01-01", "2022-01-01"), (i, ("red", "blue")[i % 2], "2022-01-01", "9999-12-31")]
    con.executemany("INSERT INTO assignments VALUES (?, ?, ?, ?)", rows)
    con.commit()
    con.close()


def _sqlite_call(path):
    import sqlite3

    def call(tool, args):
        con = sqlite3.connect(path)
        con.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in con.execute(args["query"]).fetchall()]
            return {"content": [{"type": "text", "text": repr(rows)}]}
        except sqlite3.Error as e:
            return {"isError": True, "content": [{"type": "text", "text": f"Error: {e}"}]}
        finally:
            con.close()
    return call


if __name__ == "__main__":  # keyless self-check on a temp sqlite database (no MCP server): .venv/bin/python grain.py
    import json
    import sys
    d = tempfile.mkdtemp(prefix="tg-grain-check-")
    try:
        _demo_db(f"{d}/shop.db")
        tools = {"db.read_query": ("Execute a SELECT query on the SQLite database", {"properties": {"query": {"type": "string"}}})}
        g = Grain(_sqlite_call(f"{d}/shop.db"), tools, f"{d}/grain.rl")
        shown = g.for_answer([{"name": "db.read_query"}], "total sales per region")
        assert "order_lines.order_id -> orders: 4.0 rows per orders (max 4)" in shown, shown
        assert "history: assignments has 2.0 rows per person_id over time; current rows: to_date = '9999-12-31' (20 of 40)" in shown, shown
        assert "customers.region values: north 50%, south 50%" in shown, shown
        assert g.for_answer([{"name": "db.read_query"}], "total sales per region") is None  # once per session
        ok = lambda: {"content": [{"type": "text", "text": "[]"}]}
        fan = "SELECT c.region, SUM(o.total) AS sales FROM customers c JOIN orders o ON o.customer_id = c.id JOIN order_lines l ON l.order_id = o.id GROUP BY c.region"
        note = facts.text_of(g.after("db.read_query", {"query": fan}, ok()))
        assert "SUM(o.total) reads orders rows, and the join to order_lines repeats them" in note and "160 joined rows for 40 orders rows (4.0x)" in note, note
        for quiet in ("SELECT c.region, SUM(o.total) FROM customers c JOIN orders o ON o.customer_id = c.id GROUP BY c.region",  # N:1 only
                      "SELECT o.id, SUM(l.qty * l.price) FROM orders o JOIN order_lines l ON l.order_id = o.id GROUP BY o.id",  # child side
                      "SELECT COUNT(DISTINCT o.id) FROM orders o JOIN order_lines l ON l.order_id = o.id",  # distinct
                      "SELECT SUM(o.total) FROM orders o JOIN order_lines l ON l.order_id = o.id WHERE l.id = 1",  # filtered to one line
                      "SELECT team, COUNT(*) FROM assignments WHERE to_date = '9999-12-31' GROUP BY team",  # current rows only
                      "SELECT COUNT(DISTINCT person_id) FROM assignments"):  # distinct keys
            assert facts.text_of(g.after("db.read_query", {"query": quiet}, ok())) == "[]", quiet
        hist = facts.text_of(g.after("db.read_query", {"query": "SELECT team, COUNT(*) FROM assignments GROUP BY team"}, ok()))
        assert "assignments keeps history (2.0 rows per person_id over time; current rows have to_date = '9999-12-31'), and COUNT(*) has no condition on to_date" in hist, hist
        assert "40 assignments rows read for 20 person_id values, 20 of 40 joined rows current" in hist, hist
        ended = facts.text_of(g.after("db.read_query", {"query": "SELECT COUNT(DISTINCT person_id) FROM assignments WHERE to_date <> '9999-12-31'"}, ok()))
        assert "ended periods, not ended person_id values: 20 of the 20 person_id values with an ended row (100%) also have a current row" in ended, ended
        err = {"isError": True, "content": [{"type": "text", "text": "Error: no such table"}]}
        assert g.after("db.read_query", {"query": fan}, err) is err  # errors pass through untouched
        rows = list(g.db.execute("MATCH (q:Query)-[f:FANS_OUT]->(t:Table) MATCH (t)-[:HAS_COLUMN]->(c:Column)<-[r:REFERENCES]-(:Column) "
                                 "RETURN DISTINCT t.name AS t, f.factor_measured AS x, r.fanout_avg AS avg"))
        assert rows and rows[0]["t"] == "orders" and rows[0]["x"] == 4.0 and rows[0]["avg"] == 4.0, rows
        assert [r["t"] for r in g.db.execute("MATCH (:Query)-[:READS_HISTORY {rule: 'history'}]->(t:Table) RETURN t.name AS t")] == ["assignments"]
        assert [r["v"] for r in g.db.execute("MATCH (:Table {name: 'customers'})-[:HAS_COLUMN]->(:Column {name: 'region'})-[:HAS_VALUE]->(v:Value) "
                                             "RETURN v.v AS v ORDER BY v")] == ["north", "south"]
        if "-v" in sys.argv:
            print(shown, note, hist, ended, json.dumps(rows), sep="\n\n")
        g.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("grain: ok")
