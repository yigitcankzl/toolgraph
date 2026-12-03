"""Typed contracts, learned call order and graph checks for a Toolgraph store. Only enrich calls
the LLM (once; cached).

  contracts.py enrich <store.rl>                 # graph type + (:Type) nodes, (Tool)-[:CONSUMES|PRODUCES]->(Type)
  contracts.py mine <store.rl> <log.jsonl>...    # (later)-[:CALLED_AFTER {n, ok}]->(earlier) from call logs
  contracts.py check <store.rl>...               # CI gate: cycles without fix edges, edges without a reason
  contracts.py next <store.rl> <tool>            # which tools can consume what <tool> produces
  contracts.py why <store.rl> <tool> <prereq>    # the shortest chain of reasons from a tool to a prerequisite
  contracts.py learned <store.rl>                # call orders seen in use that the graph lacks, edges never used

Call logs: serve.py appends one line per call to <store>.calls.jsonl ({"run", "tool", "error"}); agent-test
records (results/agent-*.jsonl, a "trace" list per request) work too.
"""
import collections
import json
import sys

import relate

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL}),
  (:Type => {name :: STRING NOT NULL}),
  (:Tool)-[:DEPENDS_ON => {reason :: STRING}]->(:Tool),
  (:Tool)-[:CALLED_AFTER => {n :: INTEGER, ok :: INTEGER}]->(:Tool),
  (:Tool)-[:CONSUMES => {required :: BOOLEAN}]->(:Type),
  (:Tool)-[:PRODUCES => {via :: STRING}]->(:Type)
}"""

CYCLES = """MATCH p = (t:Tool)-[:DEPENDS_ON*1..6]->(t) WHERE none(r IN relationships(p) WHERE r.kind = 'fix')
RETURN [n IN nodes(p) | n.name] AS cycle LIMIT 20"""
NO_REASON = "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE coalesce(trim(d.reason), '') = '' RETURN a.name AS a, b.name AS b"
NEXT = """MATCH (:Tool {name: $n})-[:PRODUCES]->(v:Type)<-[c:CONSUMES]-(t:Tool)
RETURN t.name AS tool, collect(v.name) AS takes, max(CASE WHEN c.required THEN 1 ELSE 0 END) = 1 AS required ORDER BY tool"""
WHY = """MATCH p = SHORTEST 1 (a:Tool {name: $a})-[:DEPENDS_ON]->+(b:Tool {name: $b})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.reason] AS reasons"""
UNSEEN = """MATCH (a:Tool)-[c:CALLED_AFTER]->(b:Tool) WHERE c.n >= $min AND NOT (a)-[:DEPENDS_ON*1..2]-(b)
  AND NOT EXISTS { MATCH (x:Tool)-[:DEPENDS_ON*1..2]->(a) WHERE (x)-[:DEPENDS_ON*1..2]->(b) }  // not siblings in one plan
RETURN a.name AS tool, b.name AS called_before, c.n AS times ORDER BY times DESC LIMIT 20"""
UNUSED = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE EXISTS { (a)-[:CALLED_AFTER]->() } AND NOT (a)-[:CALLED_AFTER]->(b)
RETURN a.name AS tool, b.name AS never_before_it, d.reason AS reason LIMIT 20"""


PRODUCES_PROMPT = """Tool A needs tool B to run first.
A: {a}
B: {b}
Why: {why}

Which of A's inputs does B's output supply a value for? Only inputs whose value B returns (a check or a
validation supplies nothing). Reply with JSON only: {{"inputs": ["name", ...]}} (empty list if none)."""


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
    # ponytail: a type is an input name (the idea's "pragmatic v1": named-type matching); no structural subtyping
    db = relate.connect(str(store))
    db.execute(GRAPH_TYPE)
    db.execute("MATCH (:Tool)-[r:CONSUMES|PRODUCES]->(:Type) DELETE r")
    db.execute("MATCH (v:Type) DELETE v")
    tools, consumes = {}, []
    for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d, coalesce(t.schema, t.parameters) AS s"):
        s = json.loads(r["s"] or "{}")
        props, req = s.get("properties", {}), set(s.get("required", []))
        tools[r["n"]] = {"name": r["n"], "description": r["d"], "inputs": sorted(props)}
        consumes += [{"t": r["n"], "v": p.lower(), "req": p in req} for p in props]
    db.execute("UNWIND $c AS c MERGE (v:Type {name: c.v}) WITH c, v MATCH (t:Tool {name: c.t}) "
               "CREATE (t)-[:CONSUMES {required: c.req}]->(v)", {"c": consumes})
    edges = list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.kind = 'parameter' RETURN a.name AS a, b.name AS b, d.reason AS why"))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        got = pool.map(lambda e: supplies(tools[e["a"]], tools[e["b"]], e["why"]), edges)
    produces = {}
    for e, inputs in zip(edges, got):
        for v in inputs:
            if v in tools[e["a"]]["inputs"]:
                produces.setdefault((e["b"], v.lower()), e["a"])
    db.execute("UNWIND $p AS p MATCH (b:Tool {name: p.b}), (v:Type {name: p.v}) CREATE (b)-[:PRODUCES {via: p.a}]->(v)",
               {"p": [{"b": b, "v": v, "a": a} for (b, v), a in produces.items()]})
    print(f"{store}: {len({c['v'] for c in consumes})} types, {len(consumes)} CONSUMES, "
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
    n, ok = collections.Counter(), collections.Counter()
    for path in logs:
        for seq in runs(path):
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
    db.close()
    print(f"{store}: {len(n)} CALLED_AFTER edges from {sum(len(r) for p in logs for r in runs(p))} calls")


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
    elif cmd == "learned":
        print("called before a tool in use, not linked in the graph:", json.dumps(query(store, UNSEEN, min=2), indent=1))
        print("prerequisites never called before their tool:", json.dumps(query(store, UNUSED), indent=1))
