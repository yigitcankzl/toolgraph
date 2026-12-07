"""Typed contracts, learned call order and graph checks for a Toolgraph store. Only enrich calls
the LLM (once; cached).

  contracts.py enrich <store.rl>                 # graph type + (:Type) nodes, (Tool)-[:CONSUMES|PRODUCES]->(Type)
  contracts.py mine <store.rl> <log.jsonl>...    # (later)-[:CALLED_AFTER {n, ok}]->(earlier) from call logs
  contracts.py check <store.rl>... [--fail-stale]  # CI gate: cycles without fix edges, edges without a reason, unknown kinds, duplicate edges;
                                                 # stale edges (toolgraph.py drift) warn, or fail with --fail-stale
  contracts.py check --invariants <store.rl>...  # graph invariants, one Cypher query each, printed with their violating rows
                                                 # (required cycles, cross-server edges without data flow, reasons, sources,
                                                 # kinds, reasons that read backwards); exits 1 on any violation
  contracts.py check --feeds <store.rl>...       # the same for FEEDS edges (gaps.py feeds): the argument and the field
                                                 # exist, a reason, one edge each, never against a required DEPENDS_ON path
  contracts.py next <store.rl> <tool>            # which tools can consume what <tool> produces
  contracts.py why <store.rl> <tool> <prereq>    # the shortest chain of reasons from a tool to a prerequisite
  contracts.py learned <store.rl>                # call orders seen in use that the graph lacks, edges never used
  contracts.py risk <store.rl> [servers.json]     # t.mutates / t.destructive: MCP annotations, else a name rule
  contracts.py blast <store.rl> <tool>           # what depends on a tool (what breaks if it fails or is removed)
  contracts.py provenance <store.rl>             # DEPENDS_ON edges by source (llm:<model>, opus, refine, fix, label, ...)
  contracts.py author <store.rl> [log.jsonl]...  # hubs, tools nothing needs / nothing called, optional-only, cross-server
  contracts.py audit <store.rl>                  # redundant edges, shared prerequisites, same-state tools in one step
  contracts.py hot <store.rl> [min]              # recurring chains from the call log (mine): candidates to fuse into one tool
  contracts.py edges <store.rl>                  # every DEPENDS_ON edge as one sorted line: the store's reviewable diff
                                                 # (stores/demo.edges.txt, stores/large.edges.txt; check.sh checks they match)

Call logs: serve.py appends one line per call to <store>.calls.jsonl ({"run", "tool", "error"}); agent-test
records (results/agent-*.jsonl, a "trace" list per request) work too.
"""
import collections
import json
import re
import sys

import relate

import memory  # atomic: multi-statement writes as one Relate transaction

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL, server :: STRING NOT NULL, description :: STRING NOT NULL, schema :: STRING,
             parameters :: STRING, words :: STRING, asks :: STRING, emb :: LIST<FLOAT NOT NULL>, labelled :: BOOLEAN,
             mutates :: BOOLEAN, destructive :: BOOLEAN, def_hash :: STRING, output :: STRING}),
  (:Type => {name :: STRING NOT NULL, json :: STRING}),
  (:Type)-[:FITS =>]->(:Type),
  (:Tool)-[:DEPENDS_ON => {kind :: STRING NOT NULL, required :: BOOLEAN NOT NULL, reason :: STRING NOT NULL, source :: STRING,
                            votes :: INTEGER, stale :: BOOLEAN, stale_since :: STRING}]->(:Tool),
  (:Tool)-[:CALLED_AFTER => {n :: INTEGER, ok :: INTEGER}]->(:Tool),
  (:Tool)-[:FEEDS => {from_field :: STRING NOT NULL, to_param :: STRING NOT NULL, why :: STRING NOT NULL, rank :: INTEGER,
                      source :: STRING}]->(:Tool),  // gaps.py feeds: an argument's value comes from a field of a result
  (:Tool)-[:VERIFIED_BY => {reason :: STRING NOT NULL, source :: STRING NOT NULL}]->(:Tool),  // verify.py: confirms a state change
  (:Tool)-[:CONSUMES => {required :: BOOLEAN}]->(:Type),
  (:Tool)-[:PRODUCES => {via :: STRING}]->(:Type),
  (:Chain => {n :: INTEGER NOT NULL, tools :: LIST<STRING NOT NULL>}),
  (:Meta => {closure :: STRING, hops :: INTEGER, fill :: BOOLEAN, mode :: STRING}),
  (:Skill => {name :: STRING NOT NULL, path :: STRING, description :: STRING, status :: STRING, steps :: LIST<STRING NOT NULL>}),
  (:Skill)-[:REQUIRES => {reason :: STRING, required :: BOOLEAN}]->(:Skill),
  (:Skill)-[:USES => {reason :: STRING, required :: BOOLEAN, i :: INTEGER}]->(:Tool),
  (:Tool)-[:GUIDED_BY => {reason :: STRING, required :: BOOLEAN}]->(:Skill),
  CONSTRAINT FOR (t:Tool) REQUIRE t.name IS KEY,
  CONSTRAINT FOR (t:Type) REQUIRE t.name IS KEY,
  CONSTRAINT FOR (s:Skill) REQUIRE s.name IS KEY
}"""

CYCLES = """MATCH p = (t:Tool) (()-[r:DEPENDS_ON WHERE coalesce(r.kind, '') <> 'fix']->()){1,6} (t)
RETURN [n IN nodes(p) | n.name] AS cycle LIMIT 20"""
NO_REASON = "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE coalesce(trim(d.reason), '') = '' RETURN a.name AS a, b.name AS b"
KINDS = ["parameter", "precondition", "state_read", "fix", "label", "learned"]  # builder kinds, hand labels, memory.py accept
# what the graph type can't say: a kind outside the list, two DEPENDS_ON edges between the same pair of tools
ODD = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WITH a, b, collect(d.kind) AS kinds
WHERE size(kinds) > 1 OR NOT kinds[0] IN $kinds RETURN a.name AS a, b.name AS b, kinds ORDER BY a, b"""
STALE = "MATCH (a)-[d:DEPENDS_ON|USES|REQUIRES|GUIDED_BY]->(b) WHERE d.stale RETURN a.name AS a, b.name AS b, d.stale_since AS since ORDER BY a, b"
NEXT = """MATCH (:Tool {name: $n})-[:PRODUCES]->(:Type)-[:FITS]-{0,1}(v:Type)<-[c:CONSUMES]-(t:Tool)
RETURN t.name AS tool, collect(DISTINCT v.name) AS takes, max(CASE WHEN c.required THEN 1 ELSE 0 END) = 1 AS required ORDER BY tool"""
EDGES = """MATCH (a:Tool)-[r:DEPENDS_ON]->(b:Tool)
RETURN a.name AS a, b.name AS b, r.kind AS kind, r.required AS req, r.source AS source, r.votes AS votes,
       r.stale AS stale, r.reason AS reason ORDER BY a, b, kind"""

WHY = """MATCH p = SHORTEST 1 (a:Tool {name: $a})-[:DEPENDS_ON]->+(b:Tool {name: $b})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.reason] AS reasons, [r IN relationships(p) | r.source] AS sources"""
PROVENANCE = """MATCH (:Tool)-[d:DEPENDS_ON]->(:Tool)
RETURN coalesce(d.source, '(not recorded)') AS source, count(*) AS edges ORDER BY edges DESC, source"""
UNSEEN = """MATCH (a:Tool)-[c:CALLED_AFTER]->(b:Tool) WHERE c.n >= $min AND NOT EXISTS { (a)-[:DEPENDS_ON]-{1,2}(b) }
  AND NOT EXISTS { MATCH (x:Tool)-[:DEPENDS_ON]->{1,2}(a) WHERE EXISTS { (x)-[:DEPENDS_ON]->{1,2}(b) } }  // not siblings in one plan
RETURN a.name AS tool, b.name AS called_before, c.n AS times ORDER BY times DESC LIMIT 20"""
HOT = """MATCH (c:Chain) WHERE c.n >= $min
RETURN c.tools AS chain, c.n AS runs ORDER BY runs DESC, size(c.tools) DESC LIMIT 20"""
REDUNDANT = """MATCH (a:Tool)-[r:DEPENDS_ON]->(d:Tool), (a)-[r1:DEPENDS_ON]->(b:Tool)-[r2:DEPENDS_ON]->(d)
WHERE b <> d AND a <> b AND none(x IN [r, r1, r2] WHERE x.kind = 'fix')
RETURN a.name AS tool, d.name AS also_through, collect(b.name)[0] AS via"""
SAME_STATE = """MATCH (x:Tool)-[:DEPENDS_ON {kind: 'state_read'}]->(g:Tool)<-[:DEPENDS_ON {kind: 'state_read'}]-(y:Tool)
WHERE x.name < y.name RETURN x.name AS a, y.name AS b, collect(g.name) AS state"""
PLAN_NEEDS = """MATCH (t:Tool) WHERE t.name IN $n OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(p:Tool) WHERE p.name IN $n
RETURN t.name AS name, collect(CASE WHEN p IS NULL THEN NULL ELSE [p.name, d.kind] END) AS needs"""
DEMO_TASKS = ["commit my changes to git", "write a file", "rename notes.txt to old-notes.txt", "remember that Ada likes graphs",
              "add an observation about Alice to the knowledge graph", "merge a branch", "what time is it in Tokyo",
              "fetch a web page and save it to a file", "show the diff of my staged changes", "delete a relation in memory",
              "copy a file", "create a new branch"]
BLAST = """MATCH p = (u:Tool) (()-[r:DEPENDS_ON WHERE coalesce(r.kind, '') <> 'fix']->()){1,6} (:Tool {name: $n})
RETURN u.name AS tool, min(length(p)) AS hops, max(CASE WHEN all(r IN relationships(p) WHERE coalesce(r.required, true))
  THEN 1 ELSE 0 END) = 1 AS required, u.mutates AS mutates ORDER BY required DESC, hops, tool"""
READ_VERBS = {"get", "list", "read", "search", "find", "show", "check", "validate", "is", "fetch", "query", "view", "open",
              "lookup", "calculate", "compute", "convert", "count", "verify", "describe", "diff", "status", "log"}
WRITE_VERBS = {"write", "edit", "delete", "remove", "create", "move", "rename", "commit", "set", "add", "push", "merge", "fork",
               "reset", "update", "checkout", "install", "uninstall", "book", "cancel", "send", "post", "pay", "upload",
               "append", "insert", "drop", "clear", "enable", "disable", "login", "logout", "order", "schedule", "submit",
               "transfer", "save", "store", "launch", "copy", "play", "start", "stop", "turn", "change", "make", "reserve", "buy"}
HUBS = """MATCH (t:Tool)<-[:DEPENDS_ON]-{1,3}(u:Tool) RETURN t.name AS tool, count(DISTINCT u) AS needed_by
ORDER BY needed_by DESC, tool LIMIT 5"""
LEAVES = "MATCH (t:Tool) WHERE NOT ()-[:DEPENDS_ON]->(t) RETURN t.name AS tool ORDER BY tool"
ALL_OPTIONAL = """MATCH (t:Tool)-[d:DEPENDS_ON]->() WITH t, collect(coalesce(d.required, true)) AS req
WHERE none(x IN req WHERE x) RETURN t.name AS tool, size(req) AS edges ORDER BY tool"""
CROSS = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.server <> b.server  // benchmark stores have no server: none
RETURN a.name AS tool, b.name AS needs, d.reason AS reason ORDER BY tool"""
UNUSED = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE EXISTS { (a)-[:CALLED_AFTER]->() } AND NOT (a)-[:CALLED_AFTER]->(b)
RETURN a.name AS tool, b.name AS never_before_it, d.reason AS reason LIMIT 20"""


# each required input of a chain tool, and the chain tools whose output supplies it (PRODUCES, or a FITS neighbour)
FEEDS = """MATCH (a:Tool)-[c:CONSUMES]->(v:Type) WHERE a.name IN $c AND c.required
MATCH (b:Tool)-[:PRODUCES]->(:Type)-[:FITS]-{0,1}(v) WHERE b.name IN $c AND b <> a
RETURN a.name AS a, v.name AS arg, collect(DISTINCT b.name) AS src"""


def noun(tool):
    """The words of a tool's name that name its objects: slack.slack_list_channels -> {channel}."""
    server, _, name = tool.rpartition(".")
    return set(words(name)) - READ_VERBS - WRITE_VERBS - set(words(server)) - GENERIC


def feeds(db, tools, step, needs):
    """Per chain tool, which earlier chain tool's output supplies each required argument: [{arg, from_tool, from_field,
    how}]. how "type": a PRODUCES edge (contracts.py enrich) for the argument or a FITS neighbour; "name": no such edge,
    but the argument's words hold the earlier tool's noun (channel_id <- list_channels). from_field: the argument's words
    left after the noun (id), else the argument (tools declare no output schema: a guess that serve.field resolves)."""
    try:
        typed = {(r["a"], r["arg"]): r["src"] for r in db.execute(FEEDS, {"c": sorted(step)})}
    except Exception:  # a store without (:Type) nodes: names only
        typed = {}
    out = {}
    for a, schema in tools.items():
        for arg in schema.get("required", []):
            earlier = sorted((b for b in step if step[b] < step[a]), key=lambda b: (b not in needs.get(a, ()), -step[b], b))
            src = [b for b in earlier if b in typed.get((a, arg.lower()), ())]
            how = "type" if src else "name"
            src = src or [b for b in earlier if set(words(arg)) & noun(b)]
            if src:
                rest = [w for w in words(arg) if w not in noun(src[0])]
                field = "_".join(rest) if rest and len(rest) < len(words(arg)) else arg
                out.setdefault(a, []).append({"arg": arg, "from_tool": src[0], "from_field": field, "how": how})
    return out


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


GENERIC = {"name", "id", "value", "type", "key", "text", "data", "query", "target"}  # too vague to fit a specific input


def fits(a, b):
    """a, b: (input name, JSON type). A value of one can fill the other: one name's words contain the other's
    (path / repo_path, paths / path) and the JSON types agree (same, or an array of the other)."""
    (na, ja), (nb, jb) = sorted([a, b], key=lambda x: len(tokens(x[0])))
    ta, tb = tokens(na), tokens(nb)  # a: the shorter name; it must hold b's head word (path / repo_path, not source / source_branch)
    return (na.lower() != nb.lower() and ta <= tb and words(nb)[-1] in ta and "None" not in (ja, jb)
            and not (ta <= GENERIC and len(tb) > len(ta))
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
    tools, consumes, types = {}, [], {}
    for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d, coalesce(t.schema, t.parameters) AS s"):
        props, req = inputs(r["s"])
        tools[r["n"]] = {"name": r["n"], "description": r["d"], "inputs": sorted(props)}
        consumes += [{"t": r["n"], "v": p.lower(), "req": p in req} for p in props]
        for p in props:
            types.setdefault(p.lower(), (p, jtype(props[p])))
    fit = [(a, b) for a in types for b in types if a < b and fits(types[a], types[b])]
    edges = list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.kind = 'parameter' RETURN a.name AS a, b.name AS b, d.reason AS why"))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        got = pool.map(lambda e: supplies(tools[e["a"]], tools[e["b"]], e["why"]), edges)
    produces = {}
    for e, ins in zip(edges, got):
        for v in ins:
            if v in tools[e["a"]]["inputs"]:
                produces.setdefault((e["b"], v.lower()), e["a"])

    def write(db):  # the model calls are done: old types out, new ones in, as one transaction
        db.execute("MATCH (:Tool)-[r:CONSUMES|PRODUCES]->(:Type) DELETE r")
        db.execute("MATCH (:Type)-[r:FITS]->(:Type) DELETE r")
        db.execute("MATCH (v:Type) DELETE v")
        db.execute("UNWIND $v AS v CREATE (:Type {name: v.name, json: v.json})", {"v": [{"name": k, "json": j} for k, (_, j) in types.items()]})
        db.execute("UNWIND $c AS c MATCH (v:Type {name: c.v}), (t:Tool {name: c.t}) "
                   "CREATE (t)-[:CONSUMES {required: c.req}]->(v)", {"c": consumes})
        db.execute("UNWIND $f AS f MATCH (a:Type {name: f[0]}), (b:Type {name: f[1]}) CREATE (a)-[:FITS]->(b)", {"f": [list(x) for x in fit]})
        db.execute("UNWIND $p AS p MATCH (b:Tool {name: p.b}), (v:Type {name: p.v}) CREATE (b)-[:PRODUCES {via: p.a}]->(v)",
                   {"p": [{"b": b, "v": v, "a": a} for (b, v), a in produces.items()]})
    memory.atomic(db, write)
    print(f"{store}: {len(types)} types ({len(fit)} FITS pairs), {len(consumes)} CONSUMES, "
          f"{len(produces)} PRODUCES from {len(edges)} parameter edges")
    db.close()


def runs(path):
    """Tool-call sequences from a serve.py call log, agent-test records or agent runs: [[(tool, failed)]]."""
    out = collections.defaultdict(list)
    for i, line in enumerate(open(path)):
        r = json.loads(line)
        if "calls" in r:  # agent runs on the real servers (demo_agent.py, large_agent.py, memory_eval*.py)
            out[i] = [(c["tool"], bool(c.get("error"))) for c in r["calls"] if c["tool"] not in ("find_tools", "plan_code", "run_code")]
        elif "trace" in r:
            out[i] = [(c["tool"], '"error"' in str(c.get("result", ""))[:200]) for c in r["trace"]]  # ponytail: SIM results flag errors as JSON
        elif "run" in r:
            out[r["run"]].append((r["tool"], bool(r.get("error"))))  # other lines (an eval's summary) have no calls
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
    def write(db):  # one transaction: the old mined edges and chains are replaced together
        db.execute("MATCH (:Tool)-[c:CALLED_AFTER]->(:Tool) DELETE c")
        made = list(db.execute("UNWIND $p AS p MATCH (a:Tool {name: p.a}), (b:Tool {name: p.b}) "
                               "CREATE (a)-[:CALLED_AFTER {n: p.n, ok: p.ok}]->(b) RETURN count(*) AS k",  # pairs of tools in this store
                               {"p": [{"a": a, "b": b, "n": c, "ok": ok[(a, b)]} for (a, b), c in n.items()]}))[0]["k"]
        db.execute("MATCH (c:Chain) DETACH DELETE c")
        db.execute("UNWIND $c AS c CREATE (:Chain {tools: c.t, n: c.n})", {"c": [{"t": list(t), "n": k} for t, k in chains.items() if len(t) > 1]})
        return made
    db = relate.connect(str(store))
    made = memory.atomic(db, write)
    db.close()
    print(f"{store}: {made} CALLED_AFTER edges ({len(n) - made} pairs name tools not in the store), {sum(len(t) > 1 for t in chains)} chains "
          f"from {sum(len(r) for p in logs for r in runs(p))} calls")


def check(stores, fail_stale=False):
    bad = 0
    for store in stores:
        db = relate.connect(str(store), read_only=True)
        cyc, nor, stale = list(db.execute(CYCLES)), list(db.execute(NO_REASON)), list(db.execute(STALE))
        odd = list(db.execute(ODD, {"kinds": KINDS}))
        db.close()
        print(f"{store}: {len(cyc)}{'+' if len(cyc) == 20 else ''} cycles, {len(nor)} edges without a reason, "
              f"{len(stale)} stale edges (a tool or skill changed since index)")
        for r in cyc[:3]:
            print("  cycle:", " -> ".join(r["cycle"]))
        for r in odd[:5]:
            print(f"  {r['a']} -> {r['b']}: {'duplicate edges' if len(r['kinds']) > 1 else 'unknown kind'} {r['kinds']}")
        for r in stale[:5]:
            print(f"  {'stale' if fail_stale else 'warning, stale'}: {r['a']} -> {r['b']} (since {r['since']})")
        bad += bool(cyc or nor or odd or (fail_stale and stale))
    sys.exit(bad and 1)


# Graph invariants (check --invariants): one Cypher query each, whose rows are the violations.
SOURCES = ["opus", "refine", "refine-checks", "fix", "label", "learned"]  # and llm:<model>
INVARIANTS = [
    ("required-acyclic", "a required prerequisite never depends back on its tool through required edges (any length, fix edges aside)",
     """MATCH (a:Tool)-[r:DEPENDS_ON WHERE r.required AND r.kind <> 'fix']->(b:Tool)
WHERE EXISTS { (b) (()-[q:DEPENDS_ON WHERE q.required AND q.kind <> 'fix']->())+ (a) }
RETURN a.name AS tool, b.name AS needs, r.kind AS kind, r.reason AS reason ORDER BY tool, needs"""),
    ("cross-server-dataflow", "an edge to another server's tool is a parameter edge, and that tool PRODUCES a type this one CONSUMES (or a FITS neighbour)",
     """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.server <> b.server
  AND (d.kind <> 'parameter' OR NOT EXISTS { (b)-[:PRODUCES]->(:Type)-[:FITS]-{0,1}(:Type)<-[:CONSUMES]-(a) })
RETURN a.name AS tool, b.name AS needs, d.kind AS kind, d.reason AS reason ORDER BY tool, needs"""),
    ("reason-and-source", "every edge has a non-empty reason and a source: opus, refine, refine-checks, fix, label, learned or llm:<model>",
     """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE coalesce(trim(d.reason), '') = '' OR NOT (coalesce(d.source, '') IN $sources OR coalesce(d.source, '') =~ 'llm:.+')
RETURN a.name AS tool, b.name AS needs, d.reason AS reason, d.source AS source ORDER BY tool, needs"""),
    ("one-known-kind", "one edge per pair of tools, never from a tool to itself, of a known kind (KINDS)",
     """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WITH a, b, collect(d.kind) AS kinds
WHERE a = b OR size(kinds) > 1 OR NOT kinds[0] IN $kinds RETURN a.name AS tool, b.name AS needs, kinds ORDER BY tool, needs"""),
    ("reason-direction", "a reason never says the prerequisite runs after its own tool ('after <tool>')",
     """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE toLower(d.reason) CONTAINS 'after ' + toLower(substring(a.name, size(a.server) + 1))
RETURN a.name AS tool, b.name AS needs, d.reason AS reason ORDER BY tool, needs"""),
    ("server-prefix", "every tool's server is the prefix of its name (what cross-server-dataflow compares)",
     "MATCH (t:Tool) WHERE NOT t.name STARTS WITH t.server + '.' RETURN t.name AS tool, t.server AS server ORDER BY tool"),
]


# A reason that says the prerequisite runs after its tool created something ("Reads the newly created PR's details ...
# after creation", "Can be used after creation to read the updated list"): the reason-direction rule in other words. Not
# one of INVARIANTS (check.sh pins their counts per store, eval/ecosystem.py leaves them out of its measured numbers);
# serve.FLAGGED leaves these edges out of find_tools' steps too.
READS_AFTER = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE toLower(d.reason) CONTAINS 'after creat'
RETURN a.name AS tool, b.name AS needs, d.reason AS reason ORDER BY tool, needs"""


# FEEDS edges (gaps.py feeds; check --feeds): kept apart so the DEPENDS_ON counts check.sh pins don't move
FEEDS_INVARIANTS = [
    ("feeds-param", "the argument a FEEDS edge fills is an input of the tool it feeds",
     """MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WHERE NOT coalesce(b.schema, b.parameters, '') CONTAINS '"' + f.to_param + '"'
RETURN a.name AS tool, b.name AS feeds, f.to_param AS param ORDER BY tool, feeds"""),
    ("feeds-field", "the field is in the source's declared result, when it declares one (t.output)",
     """MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WITH a, b, f, last(split(replace(f.from_field, '[]', ''), '.')) AS leaf
WHERE a.output IS NOT NULL AND leaf <> '' AND NOT a.output CONTAINS '"' + leaf + '"'
RETURN a.name AS tool, b.name AS feeds, f.from_field AS field ORDER BY tool, feeds"""),
    ("feeds-why", "every FEEDS edge has a reason and a source",
     """MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WHERE coalesce(trim(f.why), '') = '' OR f.source IS NULL
RETURN a.name AS tool, b.name AS feeds, f.to_param AS param ORDER BY tool, feeds"""),
    ("feeds-once", "never from a tool to itself; one edge per source, tool and argument",
     """MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WITH a, b, f.to_param AS param, count(f) AS n WHERE a = b OR n > 1
RETURN a.name AS tool, b.name AS feeds, param ORDER BY tool, feeds"""),
    ("feeds-direction", "a tool never feeds a tool it needs first (a required DEPENDS_ON path, fix edges aside)",
     """MATCH (a:Tool)-[f:FEEDS]->(b:Tool)
WHERE EXISTS { (a) (()-[r:DEPENDS_ON WHERE r.required AND r.kind <> 'fix']->())+ (b) }
RETURN a.name AS tool, b.name AS feeds, f.to_param AS param ORDER BY tool, feeds"""),
]


def invariants(store, rules=INVARIANTS):
    """{invariant: violating rows} for one store."""
    db = relate.connect(str(store), read_only=True)
    out = {name: list(db.execute(q, {"kinds": KINDS, "sources": SOURCES})) for name, _, q in rules}
    db.close()
    return out


def check_invariants(stores, show=10, rules=INVARIANTS):
    bad = 0
    for store in stores:
        got = invariants(store, rules)
        print(f"{store}: invariants " + ", ".join(f"{n} {len(r)}" for n, r in got.items()))
        for name, rule, q in rules:
            print(f"  [{name}] {rule}: {len(got[name])} violations\n    " + q.replace("\n", "\n    "))
            for r in got[name][:show]:
                print("    !", " | ".join(str(v) for v in r.values()))
            if len(got[name]) > show:
                print(f"    ! ... {len(got[name]) - show} more")
        bad += any(got.values())
    return bad and 1


def audit(store, plans):
    """(1) edges a -> d that a -> b -> d already implies; (2) diamonds: calls a plan saves because branches share
    prerequisites; (3) tools that change the same state (state_read edges to one tool) put in the same parallel step.
    plans: lists of tool names, main first (find_tools order)."""
    import serve
    red, same = query(store, REDUNDANT), query(store, SAME_STATE)
    print(f"{store}: {len(red)} redundant edges (implied by a two-hop path), {len(same)} tool pairs changing the same state")
    for r in red[:3]:
        print(f"  {r['tool']} -> {r['also_through']} is implied by {r['tool']} -> {r['via']} -> {r['also_through']}")
    pair = {frozenset((r["a"], r["b"])): r["state"] for r in same}
    db = relate.connect(str(store), read_only=True)
    naive = saved = 0
    clash = []
    for names in plans:
        needs = {r["name"]: [tuple(x) for x in r["needs"] if x] for r in db.execute(PLAN_NEEDS, {"n": names})}
        needs = {n: needs[n] for n in names if n in needs}
        if not needs:
            continue
        def tree(n, seen=()):  # calls if every branch ran its own prerequisites
            return 1 + sum(tree(p, seen + (n,)) for p, k in needs.get(n, []) if k != "fix" and p not in seen)
        t = tree(names[0])
        reach = {names[0]} | {p for n in needs for p, k in needs[n] if k != "fix"}
        naive, saved = naive + t, saved + t - len(reach & set(needs))
        step, fixes = serve.steps(names[0], needs)  # fix-only tools run one by one after their check: never in parallel
        clash += [(a, b, pair[frozenset((a, b))]) for a in needs for b in needs if a < b and frozenset((a, b)) in pair
                  and step.get(a) == step.get(b) and a not in fixes and b not in fixes]
    db.close()
    print(f"  {len(plans)} plans: {naive} calls if each branch ran its own prerequisites, {saved} saved by shared ones "
          f"(diamonds); {len(clash)} same-step pairs that change the same state")
    for c in clash[:5]:
        print("  same step:", c)
    return clash


def plans_for(store, tasks):
    import serve
    db = relate.connect(str(store), read_only=True)
    out = [[t["name"] for t in sorted(serve.find_tools(db, task), key=lambda t: t["role"] != "main")] for task in tasks]
    db.close()
    return out


def mutates_by_name(name):
    """LLM-free fallback: a tool changes something unless its name starts with a read verb and holds no write verb."""
    w = words(name.split(".")[-1])
    return bool(w) and w[0] not in READ_VERBS and bool(set(w) & WRITE_VERBS)


def risk(store, servers=None):
    """t.mutates / t.destructive: MCP annotations (readOnlyHint, destructiveHint) from the live servers when a
    servers file is given, else the name rule."""
    import mcp_tools
    ann = {}
    for s, spec in (json.load(open(servers))["mcpServers"].items() if servers else []):
        try:
            se = mcp_tools.Session(s, spec)
            ann.update({f"{s}.{t['name']}": t["annotations"] for t in se.tools() if t.get("annotations")})
            se.close()
        except Exception as e:
            print(f"  {s}: no annotations ({str(e)[:80]}); name rule")
    db = relate.connect(str(store))
    db.execute(GRAPH_TYPE)
    names = [r["n"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n")]
    rows = [{"n": n, "m": not ann[n].get("readOnlyHint", False), "d": bool(ann[n].get("destructiveHint"))} if n in ann
            else {"n": n, "m": mutates_by_name(n), "d": None} for n in names]  # no annotation: keep a destructive mark already set
    db.execute("UNWIND $r AS r MATCH (t:Tool {name: r.n}) SET t.mutates = r.m, t.destructive = coalesce(r.d, t.destructive, false)", {"r": rows})
    db.close()
    agree = [r["m"] == mutates_by_name(r["n"]) for r in rows if r["n"] in ann]
    print(f"{store}: {sum(r['m'] for r in rows)} of {len(rows)} tools change state ({len(ann)} from annotations, "
          f"name rule agrees on {sum(agree)} of {len(agree)}), {next(iter(relate.connect(str(store), read_only=True).execute("MATCH (t:Tool) WHERE t.destructive RETURN count(t) AS c")))['c']} destructive")


def author(store, logs=()):
    """For a tool author: which tools are hubs, which nothing needs (and, with a call log, nothing called), which have
    only optional prerequisites, and which edges cross servers."""
    called = {t for p in logs for seq in runs(p) for t, _ in seq}
    leaves = [r["tool"] for r in query(store, LEAVES)]
    report = {"hubs (tools needed by the most others, up to 3 hops)": query(store, HUBS),
              "only optional prerequisites": [r["tool"] for r in query(store, ALL_OPTIONAL)],
              "cross-server edges": query(store, CROSS)}
    if logs:
        report["never called"] = sorted({r["n"] for r in query(store, "MATCH (t:Tool) RETURN t.name AS n")} - called)
        report["never called and nothing needs them"] = [t for t in leaves if t not in called]
    else:
        report["nothing needs them (entry points, or dead tools)"] = leaves
    print(json.dumps(report, indent=1))
    return report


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
    assert not fits(("names", "array:string"), ("branch_name", "string"))
    assert mutates_by_name("git.git_commit") and mutates_by_name("lufthansa_book_flight") and not mutates_by_name("get_user_settings")
    assert not mutates_by_name("filesystem.read_text_file") and not mutates_by_name("get_reset_time")
    assert noun("slack.slack_list_channels") == {"channel"} and noun("git.git_status") == {"statu"}
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    import toolgraph as tg
    sys.argv[2:] = map(tg.locate, sys.argv[2:])  # bare store and catalog names: stores/, catalogs/
    cmd, store, *rest = sys.argv[1:]
    if cmd == "enrich":
        enrich(store)
    elif cmd == "mine":
        mine(store, rest)
    elif cmd == "check":
        args = [store] + rest
        if "--invariants" in args:
            sys.exit(check_invariants([s for s in args if s != "--invariants"]))
        if "--feeds" in args:
            sys.exit(check_invariants([s for s in args if s != "--feeds"], rules=FEEDS_INVARIANTS))
        check([s for s in args if s != "--fail-stale"], "--fail-stale" in args)
    elif cmd == "next":
        print(json.dumps(query(store, NEXT, n=rest[0]), indent=1))
    elif cmd == "why":
        rows = query(store, WHY, a=rest[0], b=rest[1])
        known = {r["n"] for r in query(store, "MATCH (t:Tool) WHERE t.name IN $n RETURN t.name AS n", n=rest[:2])}
        missing = [n for n in rest[:2] if n not in known]
        print(json.dumps(rows, indent=1) if rows or not missing else f"not a tool in {store}: {', '.join(missing)}")
    elif cmd == "risk":
        risk(store, rest[0] if rest else None)
    elif cmd == "blast":
        print(json.dumps(query(store, BLAST, n=rest[0]), indent=1))
    elif cmd == "author":
        author(store, rest)
    elif cmd == "provenance":
        print(json.dumps(query(store, PROVENANCE), indent=1))
    elif cmd == "audit":
        audit(store, plans_for(store, DEMO_TASKS))
    elif cmd == "edges":  # the .rl file is binary: this text is what a reviewer reads in a pull request
        for r in query(store, EDGES):
            tags = [r["kind"]] + ["required"] * bool(r["req"]) + [r["source"] or "no source"] + \
                   [f"votes {r['votes']}"] * (r["votes"] is not None) + ["STALE"] * bool(r["stale"])
            print(f"{r['a']} -> {r['b']}  [{', '.join(tags)}]  {r['reason']}")
    elif cmd == "hot":
        print(json.dumps(query(store, HOT, min=int(rest[0]) if rest else 2), indent=1))
    elif cmd == "learned":
        print("called before a tool in use, not linked in the graph:", json.dumps(query(store, UNSEEN, min=2), indent=1))
        print("prerequisites never called before their tool:", json.dumps(query(store, UNUSED), indent=1))
