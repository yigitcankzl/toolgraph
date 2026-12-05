"""Edges the per-tool builder leaves out because they sit between servers, or in what an argument has to name
(PREREG "Neo4j's MCP servers on Relate, fix v2"). Three LLM passes over a built store, each idempotent and cached
under cache/, each edge labelled with its pass as `source`:

  .venv/bin/python gaps.py servers <store.rl> <catalog.json> [servers.json ...]  # per server: package, launch spec, one
                                                               #   sentence on what it works on -> (:Server)
  .venv/bin/python gaps.py names <store.rl>                    # a query-language argument -> the tool of the same server
                                                               #   that lists the names it must use (source 'names')
  .venv/bin/python gaps.py alternatives <store.rl>             # the same operation on another server that works on the
                                                               #   same system -> fix edge (source 'alternatives')
  .venv/bin/python gaps.py feeds <store.rl> <catalog.json>     # data flow: which tool's result field each argument
                                                               #   takes -> (:Tool)-[:FEEDS {from_field, to_param}]->(:Tool)
  .venv/bin/python gaps.py show <store.rl>                     # the (:Server) sentences and the edges of both passes

The first builder asks about one tool and its likely prerequisites; it never sees that a write tool's query has to
use labels and properties a schema tool lists (neo4j.rl: read_neo4j_cypher, relate.read_cypher and relate.write_cypher
had no schema step), nor that another server runs the same operation on the same database (write_neo4j_cypher refuses
CREATE CONSTRAINT, relate.write_cypher runs it). `servers` gives the main-tool pick and find_tools what each server
works on ((:Meta).pick = 'servers', (:Meta).alternatives = 'per-server'; unset on every other store).
"""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import relate

import toolgraph as tg


def ask(prompt, key):
    """One cached model call (temperature 0) -> the reply's JSON object, {} if unparseable (not cached then)."""
    f = tg.CACHE / "gaps" / f"{key}-{hashlib.sha1(prompt.encode()).hexdigest()[:16]}.json"
    if f.exists():
        return json.load(open(f))
    text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": prompt}]}
                  )["choices"][0]["message"]["content"] or ""
    try:
        got = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except Exception:
        print(f"gaps: unparseable reply ({key})", file=sys.stderr)
        return {}
    f.parent.mkdir(parents=True, exist_ok=True)
    json.dump(got, open(f, "w"))
    return got


def tools(db):
    return {r["n"]: r for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.server AS s, t.description AS d, "
                                          "coalesce(t.schema, t.parameters) AS p ORDER BY n")}


SERVER = """An AI agent's host runs this MCP server.
Server: {name}
Package: {source}
How the host starts it: {conn}
Its tools (name: description):
{tools}

In one sentence (at most 35 words): first what kind of server it is, in a few words taken from its package name and
tools, then which system it reads and writes (name the database, service,
files or account; the package line says what it connects to) and what kind of data an agent keeps or finds there
through it. Plain facts from the tools and the package only.

Reply with JSON only: {{"about": "one sentence"}}"""


SECRET = ("PASSWORD", "TOKEN", "KEY", "SECRET")


def connection(spec):
    """A server's launch spec from the host's servers.json (command, args, env, url), secrets masked: where it connects."""
    out = {k: spec[k] for k in ("command", "args", "url") if k in spec}
    out.update({"env": {k: "***" if any(x in k.upper() for x in SECRET) else v for k, v in spec["env"].items()}} if spec.get("env") else {})
    out.update({k: v for k, v in spec.items() if k.startswith("_")})  # the host's own notes (how it started the server)
    return json.dumps(out)


def servers(store, catalog_path, *servers_paths):
    """(:Server {name, source, connection, about}) for every server of the store: the catalog's package line, the host's
    launch spec (servers.json, secrets masked) and one LLM sentence from those and the server's tools."""
    source, conn = {}, {}
    for t in json.load(open(catalog_path)):
        source.setdefault(t["server"], t.get("source") or "")
    for path in servers_paths:
        conn.update({k: connection(v) for k, v in json.load(open(path))["mcpServers"].items()})
    db = relate.connect(str(store))
    ts = tools(db)
    by = {}
    for n, r in ts.items():
        by.setdefault(r["s"], []).append(r)
    about = {s: ask(SERVER.format(name=s, source=source.get(s, ""), conn=conn.get(s, "not given"), tools="\n".join(
        f"- {r['n']}: {' '.join((r['d'] or '').split())[:140]}" for r in rs)), f"server-{s}").get("about") or "" for s, rs in by.items()}
    db.execute("UNWIND $s AS s MERGE (x:Server {name: s.n}) SET x.source = s.src, x.connection = s.c, x.about = s.a",
               {"s": [{"n": s, "src": source.get(s, ""), "c": conn.get(s), "a": a} for s, a in about.items()]})
    db.close()
    for s, a in sorted(about.items()):
        print(f"{s}: {a}")


def about(db):
    try:
        return {r["n"]: r["a"] for r in db.execute("MATCH (s:Server) RETURN s.name AS n, s.about AS a")}
    except Exception:
        return {}


NAMES = """A tool of an AI agent's MCP server:
{tool}

Does one of its arguments hold a statement in a query language (SQL, Cypher, GraphQL, SPARQL and the like: not a
name, an id, a path or search words) that has to use the names of the database's structure (tables, columns, node
labels, property keys, relationship types)? If it does, which ONE tool of the same server lists those structure names
(the schema), so the agent reads them before writing the statement instead of guessing? Only a tool from this list:
{cands}

Reply with JSON only: {{"argument": "argument name or null", "tool": "tool name or null", "reason": "short reason"}}"""


def names(store):
    """Tool -> the tool of its own server that lists the names its query argument must use: a required state_read
    edge (source 'names'), unless an edge between the two already exists."""
    db = relate.connect(str(store))
    ts = tools(db)
    by = {}
    for n, r in ts.items():
        by.setdefault(r["s"], []).append(n)
    todo = [n for n in ts if len(by[ts[n]["s"]]) > 1 and ts[n]["p"] not in (None, "", "[]", "{}")]

    def one(n):
        cands = [c for c in by[ts[n]["s"]] if c != n]
        got = ask(NAMES.format(tool=json.dumps({"name": n, "description": ts[n]["d"], "arguments": json.loads(ts[n]["p"] or "{}")})[:3000],
                               cands="\n".join(f"- {c}: {' '.join((ts[c]['d'] or '').split())[:140]}" for c in cands)), f"names-{n}")
        return (n, got) if got.get("argument") and got.get("tool") in cands else None

    with ThreadPoolExecutor(8) as pool:
        found = [x for x in pool.map(one, todo) if x]
    edges = [{"a": a, "b": g["tool"], "r": f"{g['tool']} lists the names `{g['argument']}` has to use: {g.get('reason') or ''}".strip()}
             for a, g in found]
    # an optional edge the builder already has between the two becomes required (raised_by keeps where that came from)
    raised = [r["a"] for r in db.execute(
        "UNWIND $e AS e MATCH (a:Tool {name: e.a})-[d:DEPENDS_ON]->(b:Tool {name: e.b}) WHERE NOT d.required "
        "SET d.required = true, d.raised_by = 'names' RETURN a.name AS a", {"e": edges})]
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) WHERE NOT (a)-[:DEPENDS_ON]-(b) "
               "CREATE (a)-[:DEPENDS_ON {kind: 'state_read', required: true, reason: e.r, source: 'names'}]->(b)", {"e": edges})
    db.close()
    print(f"names: {len(todo)} tools asked, {len(edges)} found" + "".join(
        f"\n    {e['a']} -> {e['b']}" + (" (the builder's optional edge, now required)" if e["a"] in raised else "") for e in edges))


ALT = """Two tools of two MCP servers that an AI agent's host runs.

Tool A: {a}
Its server, {sa}: {about_a}
Package: {src_a}
How the host starts it: {conn_a}

Tool B: {b}
Its server, {sb}: {about_b}
Package: {src_b}
How the host starts it: {conn_b}

1. same_store: do the two servers read and write the very same store (the same database instance, the same files, the
   same account), so a change made through one is seen through the other? Two separate stores of the same kind (two
   different databases, a file-backed store and a database) are not the same store.
2. same_operation: does A do the same operation as B (the same kind of statement or change, not a narrower or wider
   one), so an agent could call one instead of the other when it fails or refuses its input?

Reply with JSON only: {{"same_store": true|false, "same_operation": true|false, "reason": "short reason"}}"""

NEAR = """MATCH (t:Tool {name: $n}) MATCH (s:Tool) SEARCH s IN (VECTOR INDEX tool_emb FOR t.emb LIMIT 40) SCORE AS sim
WITH t, s, sim WHERE s.server <> t.server RETURN s.name AS n ORDER BY sim DESC LIMIT 5"""


def alternatives(store):
    """Two tools of two servers that do the same operation on the same store: a fix edge each way (find_tools shows it
    as "only if <tool> reports a problem"), source 'alternatives'. Pairs: each tool and its 5 nearest tools of other
    servers (vector index); one question per pair, both conditions must hold."""
    db = relate.connect(str(store))
    ts = tools(db)
    srv = {r["n"]: r for r in db.execute("MATCH (s:Server) RETURN s.name AS n, s.about AS a, s.source AS src, s.connection AS c")}
    pairs = sorted({tuple(sorted((n, r["n"]))) for n in ts for r in db.execute(NEAR, {"n": n})})
    info = lambda n: (json.dumps({"name": n, "description": " ".join((ts[n]["d"] or "").split())[:600]}), ts[n]["s"],
                      *[(srv.get(ts[n]["s"]) or {}).get(k) or "not given" for k in ("a", "src", "c")])

    def one(p):
        (a, sa, aa, pa, ca), (b, sb, ab, pb, cb) = info(p[0]), info(p[1])
        return p, ask(ALT.format(a=a, sa=sa, about_a=aa, src_a=pa, conn_a=ca, b=b, sb=sb, about_b=ab, src_b=pb, conn_b=cb), f"alt-{p[0]}-{p[1]}")

    with ThreadPoolExecutor(8) as pool:
        got = [(p, g) for p, g in pool.map(one, pairs) if g.get("same_store") is True and g.get("same_operation") is True]
    edges = [{"a": a, "b": b, "r": f"{b} does the same on another server ({g.get('reason') or ''}); use it if {a} fails or refuses the input"}
             for (x, y), g in got for a, b in ((x, y), (y, x))]
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) WHERE NOT (a)-[:DEPENDS_ON]->(b) "
               "CREATE (a)-[:DEPENDS_ON {kind: 'fix', required: false, reason: e.r, source: 'alternatives'}]->(b)", {"e": edges})
    db.close()
    print(f"alternatives: {len(pairs)} pairs asked, {len(got)} the same operation on the same store" + "".join(
        f"\n    {x} <-> {y}: {g.get('reason')}" for (x, y), g in got))


FEEDS = """A tool of an AI agent's catalog:
{tool}

Tools whose results may hold values for its arguments (name: description | fields of its result):
{cands}

For each argument whose value the agent has to take from another tool's result (an id, a token, a password, an
account email or name it must not guess), list up to 3 tools from the list whose result holds it, best first, each
with the field of that result as a path (`access_token`, `[].song_id`, `songs[].id`). Leave out arguments the user
gives or the agent chooses (search words, text to write, amounts, page numbers, flags) and arguments no listed tool
returns.

Reply with JSON only: {{"feeds": [{{"argument": "name", "from": [{{"tool": "name from the list", "field": "path",
"why": "short reason"}}]}}]}}"""


def fields(s, at=""):
    """The leaf paths of a JSON Schema: {"type": "array", "items": {"properties": {"id": ...}}} -> ["[].id"]."""
    if not isinstance(s, dict):
        return []
    if s.get("type") == "array":
        return fields(s.get("items"), at + "[]") or [at + "[]"]
    return [x for k, v in (s.get("properties") or {}).items() for x in fields(v, f"{at}.{k}" if at else k)] or ([at] if at else [])


def leaf(path):
    return path.replace("[]", "").rsplit(".", 1)[-1]


def feeds(store, catalog_path):
    """(:Tool A)-[:FEEDS {from_field, to_param, why, rank, source: 'feeds'}]->(:Tool B): B's argument to_param takes
    the value at from_field of A's result (rank 0: the best of up to 3 sources). One question per tool with arguments;
    the candidates are its DEPENDS_ON targets (2 hops) and tools whose declared result (MCP outputSchema, catalog
    `output_schema`; stored as t.output) has a field named like an argument (named), except tools that require it
    first. Replaces earlier FEEDS edges."""
    import contracts
    out = {f"{t['server']}.{t['name']}": t["output_schema"] for t in json.load(open(catalog_path)) if t.get("output_schema")}
    db = relate.connect(str(store))
    db.execute(contracts.GRAPH_TYPE)
    db.execute("UNWIND $o AS o MATCH (t:Tool {name: o.n}) SET t.output = o.s", {"o": [{"n": n, "s": json.dumps(s)} for n, s in out.items()]})
    ts = tools(db)
    paths = {n: fields(s) for n, s in out.items() if n in ts}
    by_leaf = {}
    for n, ps in paths.items():
        for p in ps:
            by_leaf.setdefault(leaf(p), []).append(n)
    args = {n: json.loads(r["p"] or "{}").get("properties", {}) for n, r in ts.items()}
    deps = {}
    for r in db.execute("MATCH (b:Tool)-[:DEPENDS_ON]->{1,2}(a:Tool) RETURN b.name AS b, collect(DISTINCT a.name) AS a"):
        deps[r["b"]] = r["a"]
    after = {}  # tools that require this one first can't supply its arguments
    for r in db.execute("MATCH (b:Tool)-[d:DEPENDS_ON WHERE d.required AND d.kind <> 'fix']->(a:Tool) RETURN a.name AS a, collect(b.name) AS b"):
        after[r["a"]] = set(r["b"])
    req = {n: set(json.loads(r["p"] or "{}").get("required", [])) for n, r in ts.items()}
    todo = [n for n in ts if args[n]]

    def named(a, spec):
        """Tools whose result has a field named like the argument (song_id; <noun>_id <- a <noun> tool's id), else one
        named by a word of its description ("Your account email." <- email)."""
        got = by_leaf.get(a, []) + [m for m in by_leaf.get("id", []) if a.endswith("_id")
                                    and set(contracts.words(a[:-3])) <= set(contracts.words(m.split(".", 1)[1]))]
        desc = spec.get("description", "") if isinstance(spec, dict) else ""
        return got or [m for w in contracts.words(desc) if len(w) > 3 and w not in contracts.GENERIC for m in by_leaf.get(w, [])]

    def one(n):
        mine = {leaf(p) for p in paths.get(n, [])}  # a tool that takes what this one returns (a token) runs after it
        ok = lambda m: m != n and m not in after.get(n, ()) and not req[m] & mine
        cands = deps.get(n, [])[:10]
        for a, spec in args[n].items():  # per argument its 8 likeliest: tools needing fewer inputs, the own server first
            cands += sorted(filter(ok, named(a, spec)), key=lambda m: (len(req[m]), len(args[m]), ts[m]["s"] != ts[n]["s"]))[:8]
        cands = [c for c in dict.fromkeys(cands) if c != n][:30]
        if not cands:
            return []
        got = ask(FEEDS.format(tool=json.dumps({"name": n, "description": ts[n]["d"], "arguments": args[n]})[:3000], cands="\n".join(
            f"- {c}: {' '.join((ts[c]['d'] or '').split())[:120]}" + (f" | {', '.join(paths[c])[:300]}" if c in paths else "")
            for c in cands)), f"feeds-{n}")
        keep = []
        for g in got.get("feeds") or []:
            if not isinstance(g, dict) or g.get("argument") not in args[n]:
                continue
            for s in [s for s in g.get("from") or [] if isinstance(s, dict) and s.get("tool") in cands][:3]:
                field = str(s.get("field") or g["argument"])
                if s["tool"] in paths and leaf(field) not in {leaf(p) for p in paths[s["tool"]]} or \
                        any(e["a"] == s["tool"] and e["p"] == g["argument"] for e in keep):
                    continue  # a field the source's declared result does not have; a source named twice
                keep.append({"a": s["tool"], "b": n, "f": field, "p": g["argument"], "w": s.get("why") or "",
                             "i": sum(e["p"] == g["argument"] for e in keep)})
        return keep

    with ThreadPoolExecutor(8) as pool:
        edges = [e for es in pool.map(one, todo) for e in es]
    db.execute("MATCH (:Tool)-[f:FEEDS]->(:Tool) DELETE f")
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[:FEEDS {from_field: e.f, "
               "to_param: e.p, why: e.w, rank: e.i, source: 'feeds'}]->(b)", {"e": edges})
    db.close()
    print(f"feeds: {len(todo)} tools asked, {len(edges)} FEEDS edges ({sum(e['i'] == 0 for e in edges)} best sources), "
          f"{len(paths)} tools with a declared result")


def show(store):
    db = relate.connect(str(store), read_only=True)
    for s, a in sorted(about(db).items()):
        print(f"server {s}: {a}")
    for r in db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.source IN ['names', 'alternatives', 'hand'] "
                        "RETURN d.source AS s, a.name AS a, b.name AS b, d.required AS q, d.reason AS r ORDER BY s, a, b"):
        print(f"{r['s']:12} {r['a']} -> {r['b']}{' (required)' if r['q'] else ''}: {r['r']}")


if __name__ == "__main__":
    cmd, args = sys.argv[1] if len(sys.argv) > 1 else "", [tg.locate(a) for a in sys.argv[2:]]
    if cmd == "servers":
        servers(*args)
    elif cmd == "feeds":
        feeds(*args[:2])
    elif cmd in ("names", "alternatives", "show"):
        {"names": names, "alternatives": alternatives, "show": show}[cmd](args[0])
    else:
        sys.exit(__doc__)
