"""Typed contracts, learned call order and graph checks for a Toolgraph store. Only enrich calls
the LLM (once; cached).

  contracts.py enrich <store.rl>                 # graph type + (:Type) nodes, (Tool)-[:CONSUMES|PRODUCES]->(Type)
  contracts.py mine <store.rl> <log.jsonl>...    # (later)-[:CALLED_AFTER {n, ok}]->(earlier) from call logs
  contracts.py check <store.rl>...               # CI gate: cycles without fix edges, edges without a reason
  contracts.py next <store.rl> <tool>            # which tools can consume what <tool> produces
  contracts.py why <store.rl> <tool> <prereq>    # the shortest chain of reasons from a tool to a prerequisite
  contracts.py learned <store.rl>                # call orders seen in use that the graph lacks, edges never used
  contracts.py hot <store.rl> [min]              # recurring chains from the call log (mine): candidates to fuse into one tool

Call logs: serve.py appends one line per call to <store>.calls.jsonl ({"run", "tool", "error"}); agent-test
records (results/agent-*.jsonl, a "trace" list per request) work too.
"""
import collections
import json
import re
import sys

import relate

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL}),
  (:Type => {name :: STRING NOT NULL, json :: STRING}),
  (:Type)-[:FITS =>]->(:Type),
  (:Tool)-[:DEPENDS_ON => {reason :: STRING}]->(:Tool),
  (:Tool)-[:CALLED_AFTER => {n :: INTEGER, ok :: INTEGER}]->(:Tool),
  (:Tool)-[:CONSUMES => {required :: BOOLEAN}]->(:Type),
  (:Tool)-[:PRODUCES => {via :: STRING}]->(:Type),
  (:Chain => {n :: INTEGER NOT NULL})
}"""

CYCLES = """MATCH p = (t:Tool)-[:DEPENDS_ON*1..6]->(t) WHERE none(r IN relationships(p) WHERE r.kind = 'fix')
RETURN [n IN nodes(p) | n.name] AS cycle LIMIT 20"""
NO_REASON = "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE coalesce(trim(d.reason), '') = '' RETURN a.name AS a, b.name AS b"
NEXT = """MATCH (:Tool {name: $n})-[:PRODUCES]->(:Type)-[:FITS*0..1]-(v:Type)<-[c:CONSUMES]-(t:Tool)
RETURN t.name AS tool, collect(DISTINCT v.name) AS takes, max(CASE WHEN c.required THEN 1 ELSE 0 END) = 1 AS required ORDER BY tool"""
WHY = """MATCH p = SHORTEST 1 (a:Tool {name: $a})-[:DEPENDS_ON]->+(b:Tool {name: $b})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.reason] AS reasons"""
UNSEEN = """MATCH (a:Tool)-[c:CALLED_AFTER]->(b:Tool) WHERE c.n >= $min AND NOT (a)-[:DEPENDS_ON*1..2]-(b)
  AND NOT EXISTS { MATCH (x:Tool)-[:DEPENDS_ON*1..2]->(a) WHERE (x)-[:DEPENDS_ON*1..2]->(b) }  // not siblings in one plan
RETURN a.name AS tool, b.name AS called_before, c.n AS times ORDER BY times DESC LIMIT 20"""
HOT = """MATCH (c:Chain) WHERE c.n >= $min
RETURN c.tools AS chain, c.n AS runs ORDER BY runs DESC, size(c.tools) DESC LIMIT 20"""
UNUSED = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE EXISTS { (a)-[:CALLED_AFTER]->() } AND NOT (a)-[:CALLED_AFTER]->(b)
RETURN a.name AS tool, b.name AS never_before_it, d.reason AS reason LIMIT 20"""


PRODUCES_PROMPT = """Tool A needs tool B to run first.
A: {a}
B: {b}
Why: {why}

Which of A's inputs does B's output supply a value for? Only inputs whose value B returns (a check or a
validation supplies nothing). Reply with JSON only: {{"inputs": ["name", ...]}} (empty list if none)."""


def words(name):
    """entityNames -> [entity, name]; repo_path -> [repo, path]; paths -> [path]."""
    parts = re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower())
    return [p[:-1] if p.endswith("s") and len(p) > 3 else p for p in parts]


def tokens(name):
    return frozenset(words(name))


def jtype(spec):
    t = spec.get("type") if isinstance(spec, dict) else None
    return f"array:{(spec.get('items') or {}).get('type')}" if t == "array" else str(t)


def fits(a, b):
    """a, b: (input name, JSON type). A value of one can fill the other: one name's words contain the other's
    (path / repo_path, paths / path) and the JSON types agree (same, or an array of the other)."""
    (na, ja), (nb, jb) = sorted([a, b], key=lambda x: len(tokens(x[0])))
    ta, tb = tokens(na), tokens(nb)  # a: the shorter name; it must hold b's head word (path / repo_path, not source / source_branch)
    return (na.lower() != nb.lower() and ta <= tb and words(nb)[-1] in ta and "None" not in (ja, jb)
            and (ja == jb or ja == f"array:{jb}" or jb == f"array:{ja}"))


def inputs(text):
    """({input: JSON schema}, required names) from an MCP JSON Schema or a ToolLinkOS parameter list."""
    s = json.loads(text or "{}")
    if isinstance(s, list):  # ToolLinkOS: [{"name", "type", "description"}], no required flag
        return {p["name"]: p for p in s}, {p["name"] for p in s}
    return s.get("properties", {}), set(s.get("required", []))


def supplies(a, b, why):
    """Which inputs of a the output of b supplies (configured LLM, cached)."""
    import toolgraph as tg
    f = tg.CACHE / "produces" / f"{a['name']}--{b['name']}.json"
    if f.exists():
        return json.load(open(f))
    f.parent.mkdir(exist_ok=True)
    text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": PRODUCES_PROMPT.format(
        a=json.dumps(a), b=json.dumps(b), why=why)}]})["choices"][0]["message"]["content"] or ""
    got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("inputs", [])
    json.dump(got, open(f, "w"))
    return got


def enrich(store):
    """CONSUMES: each tool's inputs, from its JSON Schema. PRODUCES: for each parameter edge A -> B, the LLM names the
    inputs of A whose value B returns. Needs a key the first time (cached in cache/produces/)."""
    # ponytail: a type is an input name; FITS links names whose words nest and whose JSON types agree (no full subtyping)
    db = relate.connect(str(store))
    db.execute(GRAPH_TYPE)
    db.execute("MATCH (:Tool)-[r:CONSUMES|PRODUCES]->(:Type) DELETE r")
    db.execute("MATCH (:Type)-[r:FITS]->(:Type) DELETE r")
    db.execute("MATCH (v:Type) DELETE v")
    tools, consumes, types = {}, [], {}
    for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d, coalesce(t.schema, t.parameters) AS s"):
        props, req = inputs(r["s"])
        tools[r["n"]] = {"name": r["n"], "description": r["d"], "inputs": sorted(props)}
        consumes += [{"t": r["n"], "v": p.lower(), "req": p in req} for p in props]
        for p in props:
            types.setdefault(p.lower(), (p, jtype(props[p])))
    db.execute("UNWIND $v AS v CREATE (:Type {name: v.name, json: v.json})", {"v": [{"name": k, "json": j} for k, (_, j) in types.items()]})
    db.execute("UNWIND $c AS c MATCH (v:Type {name: c.v}), (t:Tool {name: c.t}) "
               "CREATE (t)-[:CONSUMES {required: c.req}]->(v)", {"c": consumes})
    fit = [(a, b) for a in types for b in types if a < b and fits(types[a], types[b])]
    db.execute("UNWIND $f AS f MATCH (a:Type {name: f[0]}), (b:Type {name: f[1]}) CREATE (a)-[:FITS]->(b)", {"f": [list(x) for x in fit]})
    edges = list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.kind = 'parameter' RETURN a.name AS a, b.name AS b, d.reason AS why"))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        got = pool.map(lambda e: supplies(tools[e["a"]], tools[e["b"]], e["why"]), edges)
    produces = {}
    for e, ins in zip(edges, got):
        for v in ins:
            if v in tools[e["a"]]["inputs"]:
                produces.setdefault((e["b"], v.lower()), e["a"])
    db.execute("UNWIND $p AS p MATCH (b:Tool {name: p.b}), (v:Type {name: p.v}) CREATE (b)-[:PRODUCES {via: p.a}]->(v)",
               {"p": [{"b": b, "v": v, "a": a} for (b, v), a in produces.items()]})
    print(f"{store}: {len(types)} types ({len(fit)} FITS pairs), {len(consumes)} CONSUMES, "
          f"{len(produces)} PRODUCES from {len(edges)} parameter edges")
    db.close()


def runs(path):
    """Tool-call sequences from a serve.py call log or from agent-test records: [[(tool, failed)]]."""
    out = collections.defaultdict(list)
    for i, line in enumerate(open(path)):
        r = json.loads(line)
        if "trace" in r:
            out[i] = [(c["tool"], '"error"' in str(c.get("result", ""))[:200]) for c in r["trace"]]  # ponytail: SIM results flag errors as JSON
        else:
            out[r["run"]].append((r["tool"], bool(r.get("error"))))
    return list(out.values())


def mine(store, logs):
    """(b)-[:CALLED_AFTER {n, ok}]->(a): in n runs b was called after a, and in ok of them a call of b after a succeeded."""
    n, ok, chains = collections.Counter(), collections.Counter(), collections.Counter()
    for path in logs:
        for seq in runs(path):
            chains[tuple(dict.fromkeys(t for t, _ in seq))] += 1  # distinct tools in first-call order
            pairs = {}
            for j, (b, failed) in enumerate(seq):
                for a in {x for x, _ in seq[:j]} - {b}:
                    pairs[(b, a)] = pairs.get((b, a), False) or not failed
            n.update(pairs.keys())
            ok.update(k for k, v in pairs.items() if v)
    db = relate.connect(str(store))
    db.execute("MATCH (:Tool)-[c:CALLED_AFTER]->(:Tool) DELETE c")
    db.execute("UNWIND $p AS p MATCH (a:Tool {name: p.a}), (b:Tool {name: p.b}) CREATE (a)-[:CALLED_AFTER {n: p.n, ok: p.ok}]->(b)",
               {"p": [{"a": a, "b": b, "n": c, "ok": ok[(a, b)]} for (a, b), c in n.items()]})
    db.execute("MATCH (c:Chain) DETACH DELETE c")
    db.execute("UNWIND $c AS c CREATE (:Chain {tools: c.t, n: c.n})", {"c": [{"t": list(t), "n": k} for t, k in chains.items() if len(t) > 1]})
    db.close()
    print(f"{store}: {len(n)} CALLED_AFTER edges, {sum(len(t) > 1 for t in chains)} chains "
          f"from {sum(len(r) for p in logs for r in runs(p))} calls")


def check(stores):
    bad = 0
    for store in stores:
        db = relate.connect(str(store), read_only=True)
        cyc, nor = list(db.execute(CYCLES)), list(db.execute(NO_REASON))
        db.close()
        print(f"{store}: {len(cyc)}{'+' if len(cyc) == 20 else ''} cycles, {len(nor)} edges without a reason")
        for r in cyc[:3]:
            print("  cycle:", " -> ".join(r["cycle"]))
        bad += bool(cyc or nor)
    sys.exit(bad and 1)


def query(store, q, **p):
    db = relate.connect(str(store), read_only=True)
    rows = list(db.execute(q, p))
    db.close()
    return rows


if __name__ == "__main__":
    assert tokens("entityNames") == {"entity", "name"} and tokens("paths") == {"path"}
    assert fits(("paths", "array:string"), ("path", "string")) and fits(("path", "string"), ("repo_path", "string"))
    assert not fits(("branch_name", "string"), ("entityName", "string")) and not fits(("path", "string"), ("paths", "array:integer"))
    assert not fits(("source", "string"), ("source_branch", "string")) and fits(("timezone", "string"), ("target_timezone", "string"))
    cmd, store, *rest = sys.argv[1:]
    if cmd == "enrich":
        enrich(store)
    elif cmd == "mine":
        mine(store, rest)
    elif cmd == "check":
        check([store] + rest)
    elif cmd == "next":
        print(json.dumps(query(store, NEXT, n=rest[0]), indent=1))
    elif cmd == "why":
        print(json.dumps(query(store, WHY, a=rest[0], b=rest[1]), indent=1))
    elif cmd == "hot":
        print(json.dumps(query(store, HOT, min=int(rest[0]) if rest else 2), indent=1))
    elif cmd == "learned":
        print("called before a tool in use, not linked in the graph:", json.dumps(query(store, UNSEEN, min=2), indent=1))
        print("prerequisites never called before their tool:", json.dumps(query(store, UNUSED), indent=1))
