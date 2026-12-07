"""Tool graph: an LLM reads plain tool definitions and writes their dependencies into Relate; retrieval follows them.

  .venv/bin/python toolgraph.py build      # LLM builds the dependency graph -> stores/toollinkos.rl (no dataset labels)
  .venv/bin/python toolgraph.py eval       # embedding top-10 vs auto graph vs gold graph on all queries
  .venv/bin/python toolgraph.py index <catalog.json> <store.rl> [labels.json]   # any MCP catalog -> store
  .venv/bin/python toolgraph.py drift <catalog.json|servers.json> <store.rl> [--dry-run]  # mark edges of changed tools stale
                                                        # (servers.json: also of skills served over MCP, SEP-2640)
  .venv/bin/python toolgraph.py reindex <catalog.json|servers.json> <store.rl>   # rebuild changed and new tools
  .venv/bin/python toolgraph.py refine-checks <store.rl> [--dry-run]   # after index / reindex: required check and sign-in
                                                        # steps that feed the tool nothing become optional (PREREG)
  .venv/bin/python toolgraph.py refine-checks --selftest  # the rule on a tiny store
  .venv/bin/python toolgraph.py impact <store.rl> <old tools.json> <new tools.json>  # a server author's change: stale and
                                                        # broken edges, lost data flow, dependents, chains; exit 1 if one breaks
  .venv/bin/python toolgraph.py plan "<task>" [store.rl] [--mcpfs[=/tmp/mcp]] [--main=server.tool]   # the chain in run
                                                        # order as shell commands (mcp_tools.py call, or mcpfs paths)
"""
import hashlib
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent
for line in open(ROOT / ".env") if (ROOT / ".env").exists() else []:  # KEY=value lines, real env wins
    if "=" in line and not line.lstrip().startswith("#"):
        os.environ.setdefault(*[x.strip() for x in line.split("=", 1)])
LLM = os.environ.get("LLM_MODEL", "gpt-oss-120b")
EMBEDDER = os.environ.get("EMBED_MODEL", "qwen3-embedding-8b")
CACHE = ROOT / "cache"
STORE = ROOT / "stores/toollinkos.rl"
K = 10
V = os.environ.get("BUILDER", "v1")  # v1: first builder (pre-registered run); v2: dev-split improvement
STORE = ROOT / ("stores/toollinkos.rl" if V == "v1" else f"stores/toollinkos-{V}.rl")
PREFIX = "dep" if V == "v1" else f"dep{V}"
REQUIRED_ONLY = os.environ.get("REQUIRED_ONLY") == "1"
HOPS = 2


def locate(name):
    """A store or catalog by its bare name (demo.rl, servers.demo.json) or its old path at the repo root: the path as given
    when it exists, else the file in stores/ or catalogs/ (where they live since 2026-12-05). Anything else comes back
    unchanged. The CLIs pass their arguments through it, so `app.py demo.rl`, `serve.py servers.demo.json demo.rl` and
    MCP configs written before the move keep working."""
    p = Path(name)
    if p.exists() or (p.parent != Path(".") and p.parent.resolve() != ROOT):
        return name
    for q in (ROOT / "stores" / p.name, ROOT / "catalogs" / p.name):
        if q.exists():
            return str(q.relative_to(Path.cwd()) if q.is_relative_to(Path.cwd()) else q)
    return name


API_REFUSED = None
TRIES, TIMEOUT = 5, 180  # builds and evals wait out a slow endpoint; serve.py and app.py answer live requests: 2, 30
LIVE, API_DOWN_UNTIL = False, 0.0  # live (serve.py, app.py): an unreachable endpoint is skipped for 60 s, not retried per request
SEARCH_NOTE = None  # why the last search() used the full-text index although a key is set (None: vector search or no key)
PICK_NOTE = None  # why the last find() took the top search hit as the main tool although a key is set (None: the LLM picked)
FEEDS = os.environ.get("TOOLGRAPH_FEEDS", "off") == "on"  # off until measured: chains add each required argument's best FEEDS source (gaps.py feeds)
HOST_SERVERS = None  # the servers this host runs (serve.py sets it from servers.json): search and the walk offer only their tools; None: all


def api(path, body):
    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("OPENAI_API_BASE"):
        sys.exit(f"this step calls the model API ({path}) and has no saved result to use: set OPENAI_API_BASE and "
                 "OPENAI_API_KEY in .env (see .env.example). The keyless steps are in the README Quickstart.")
    global API_REFUSED, API_DOWN_UNTIL
    import time
    if API_REFUSED:  # the endpoint refused this key or model earlier in this process: don't wait on it again
        raise RuntimeError(API_REFUSED)
    if time.time() < API_DOWN_UNTIL:
        raise RuntimeError(f"{path}: endpoint unreachable less than 60 s ago")
    req = urllib.request.Request(os.environ["OPENAI_API_BASE"].rstrip("/") + path, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": "application/json"})
    for attempt in range(TRIES):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code != 429:  # wrong key, unknown model...: retrying won't help
                API_REFUSED = f"{path}: HTTP {e.code} {e.reason}"
                raise
            if attempt == TRIES - 1:
                raise
        except Exception:
            if attempt == TRIES - 1:
                if LIVE:
                    API_DOWN_UNTIL = time.time() + 60
                raise
        time.sleep(5 * (attempt + 1))


def tools():
    """Plain definitions only: the dataset's depends_on labels and core/regular flag are dropped here."""
    raw = json.load(open(ROOT / "data/tl_core_tools.json")) + json.load(open(ROOT / "data/tl_regular_tools.json"))
    return [{"name": t["name"], "description": t["description"],
             "parameters": [{k: p.get(k) for k in ("name", "type", "description")} for p in t.get("parameters", [])]}
            for t in raw]


def gold_edges():
    raw = json.load(open(ROOT / "data/tl_core_tools.json")) + json.load(open(ROOT / "data/tl_regular_tools.json"))
    return {(t["name"], d["name"]) for t in raw for d in t.get("depends_on", [])}


def rankings():
    """Every ToolLinkOS query's tools by embedding similarity (qwen3-embedding-8b), shipped in data/ so the
    retrieval numbers reproduce without an API key."""
    f = ROOT / "data/rankings.json"
    if not f.exists():
        import numpy as np
        te = np.array(embed(None, "tools")); te /= np.linalg.norm(te, axis=1, keepdims=True)
        qe = np.array(embed(None, "queries")); qe /= np.linalg.norm(qe, axis=1, keepdims=True)
        json.dump(np.argsort(-(qe @ te.T), axis=1).tolist(), open(f, "w"))
    names = [t["name"] for t in tools()]
    qs = json.load(open(ROOT / "data/tl_instances.json"))
    return {q["user_query"]: [names[i] for i in row] for q, row in zip(qs, json.load(open(f)))}


def embed(texts, name):
    f = CACHE / f"emb-{name}.json"
    if f.exists():
        return json.load(open(f))
    out = []
    for i in range(0, len(texts), 64):
        out += [d["embedding"] for d in api("/embeddings", {"model": EMBEDDER, "input": texts[i:i + 64]})["data"]]
    CACHE.mkdir(exist_ok=True)
    json.dump(out, open(f, "w"))
    return out


BUILD = """You are wiring a tool catalog for an AI agent. Which other tools must (or may) run BEFORE this tool, either
to produce one of its parameter values or to satisfy a precondition (permission, connectivity, a lookup, a
validation, the current date/location...)?

Tool:
{tool}

Catalog (name: description):
{catalog}

Reply with JSON only: {{"depends_on": ["tool names from the catalog"]}}. Empty list if none."""


BUILD_V2 = """You are wiring a tool catalog for an AI agent. List every tool from the catalog that must (or may) run
BEFORE this tool. Check each of these, one by one:
1. Parameters: for each parameter, which tool produces or validates that value (an id, a code, a lookup, a
   validated email/phone, the current date/time/location...)?
2. Environment: does this tool need something about the device or session to be in the right state first (network
   connectivity, location services, being logged in, an app installed, a permission, storage, a mode turned on or
   off)? Include the tools that check and that change that state.
3. State changes: if this tool changes some state, include the tool that reads the current value of that state.

Tool:
{tool}

Catalog (name: description):
{catalog}

Reply with JSON only: {{"depends_on": ["tool names from the catalog"]}}. Empty list if none."""


BUILD_V3 = """You are wiring a tool catalog for an AI agent. List the tools from the catalog that must run BEFORE this
tool. Check, one by one:
1. parameter: which tool produces or validates a value one of its parameters needs (an id, a code, a path, a
   validated email, the current date/time/location...)?
2. precondition: does the device or session have to be in some state first (network, location services, logged in,
   app installed, permission, a mode on/off)? Include the tool that checks it and the tool that changes it.
3. state_read: if this tool changes some state, the tool that reads the current value of that state.
Mark required=true only if the tool usually cannot work without it; otherwise false. Do not list tools that merely
could be used afterwards or that do the opposite thing.

Tool:
{tool}

Catalog (name: description):
{catalog}

Reply with JSON only:
{{"depends_on": [{{"tool": "name from the catalog", "kind": "parameter|precondition|state_read", "required": true,
                  "reason": "short reason"}}]}}"""


REFINE = """You are checking the dependency list of one tool in a catalog for an AI agent. Tools similar to it need
the candidate tools below to run first. Which candidates must ALSO run before this tool (to produce or validate a
parameter value, to check a precondition such as connectivity or a setting, or to read state it changes)? Only
pick candidates that apply to this tool itself.

Tool:
{tool}

Already listed as prerequisites: {have}

Candidates (name: description, how many similar tools need it):
{cands}

Reply with JSON only:
{{"depends_on": [{{"tool": "candidate name", "kind": "parameter|precondition|state_read", "required": true,
                  "reason": "short reason"}}]}}"""

NEIGHBORS = """MATCH (t:Tool {name: $n}) MATCH (s:Tool) SEARCH s IN (VECTOR INDEX tool_emb FOR t.emb LIMIT 11) SCORE AS sim
WITH t, s WHERE s <> t MATCH (s)-[:DEPENDS_ON]->(p:Tool) WHERE p <> t AND NOT (t)-[:DEPENDS_ON]->(p)
RETURN p.name AS p, p.description AS d, count(s) AS votes ORDER BY votes DESC, p LIMIT 8"""


FIX = """Before running other tools, an AI agent runs this tool to check or read something:
{tool}

If the result is not what the next tool needs (a setting off, a service unavailable, something missing), which
catalog tools change it so the agent can continue? Only the one or two tools that directly change what this tool reports.

Catalog (name: description):
{catalog}

Reply with JSON only: {{"fix": [{{"tool": "name from the catalog", "reason": "short reason"}}]}}. Empty list if none."""


def fixes(ts, edges, prefix):
    """Check -> fix edges: for each tool that other tools wait on (3+ incoming edges), which tool fixes a bad result."""
    names = {t["name"] for t in ts}
    incoming = {}
    for a, b in edges:
        incoming[b] = incoming.get(b, 0) + 1
    checks = [t for t in ts if incoming.get(t["name"], 0) >= 3 and not t["parameters"]]  # state reads: no inputs
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)

    def ask(t):
        f = CACHE / f"{prefix}-{t['name']}.json"
        if f.exists():
            return json.load(open(f))
        text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [
            {"role": "user", "content": FIX.format(tool=json.dumps(t), catalog=catalog)}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("fix", [])
        except Exception:  # unparseable reply: log it and don't cache it, so a rerun asks again
            print(f"{prefix}: unparseable reply for {t['name']}", file=sys.stderr)
            return []
        got = [{"tool": d["tool"], "kind": "fix", "required": False, "reason": d.get("reason") or ""}
               for d in got if isinstance(d, dict) and d.get("tool") in names and d["tool"] != t["name"]]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(8) as pool:
        added = {(t["name"], d["tool"]): {**d, "source": "fix"} for t, ds in zip(checks, pool.map(ask, checks)) for d in ds}
    print(f"{len(checks)} checks, {len(added)} fix edges")
    return {**added, **edges}


HUB = """In an AI agent's tool catalog, this tool runs before other tools:
{hub}

Which of the tools below must run it first, because it produces or validates a value one of their parameters needs,
or checks a condition they need (connectivity, a setting, a login, an app installed...)? Include tools that usually
need it, not ones that merely could use it.

Tools (name(parameters): description):
{chunk}

Reply with JSON only: {{"tools": [{{"tool": "name", "reason": "short reason"}}]}}. Empty list if none."""


def hub_pass(ts, edges, prefix, chunk=96):
    """Column-wise pass: for each tool that 3+ tools depend on, ask which catalog tools need it, a chunk at a time.
    Returns candidates {tool: {hub: ...}} for edges not in the graph yet."""
    names = {t["name"] for t in ts}
    incoming = {}
    for a, b in edges:
        incoming[b] = incoming.get(b, 0) + 1
    hubs = [t for t in ts if incoming.get(t["name"], 0) >= 3]
    line = lambda t: f"- {t['name']}({', '.join(p['name'] for p in t['parameters'])}): {t['description'][:110]}"
    jobs = [(h, i) for h in hubs for i in range(0, len(ts), chunk)]

    def ask(job):
        h, i = job
        f = CACHE / f"{prefix}-{h['name']}-{i}.json"
        if f.exists():
            return json.load(open(f))
        part = [t for t in ts[i:i + chunk] if t["name"] != h["name"]]
        text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content": HUB.format(
            hub=json.dumps(h), chunk="\n".join(map(line, part)))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tools", [])
        except Exception:  # unparseable reply: log it and don't cache it, so a rerun asks again
            print(f"{prefix}: unparseable reply for {h['name']}", file=sys.stderr)
            return []
        got = [{"tool": d["tool"], "reason": d.get("reason") or ""} for d in got
               if isinstance(d, dict) and d.get("tool") in names and d["tool"] != h["name"]]
        json.dump(got, open(f, "w"))
        return got

    by = {t["name"]: t for t in ts}
    cand_of = {}
    with ThreadPoolExecutor(8) as pool:
        for (h, _), ds in zip(jobs, pool.map(ask, jobs)):
            for d in ds:
                if (d["tool"], h["name"]) not in edges:
                    cand_of.setdefault(d["tool"], {})[h["name"]] = {"d": by[h["name"]]["description"], "votes": d["reason"]}
    print(f"{len(hubs)} hubs, {sum(map(len, cand_of.values()))} new candidate edges")
    return cand_of


def add_vectors(store, ts, embs):
    db = relate.connect(str(store))
    rows = [{"name": t["name"], "emb": e} for t, e in zip(ts, embs)]
    for i in range(0, len(rows), 1000):  # Relate caps one commit's WAL record at 256 MB (4096-dim vectors)
        db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.name}) SET x.emb = t.emb", {"t": rows[i:i + 1000]})
    db.execute("CREATE VECTOR INDEX tool_emb IF NOT EXISTS FOR (t:Tool) ON t.emb OPTIONS {indexConfig: "
               f"{{`vector.dimensions`: {len(embs[0])}, `vector.similarity_function`: 'cosine'}}}}", {})
    db.close()


SERVERS = """Tool names start with their MCP server ("server.tool"). Servers are separate programs that do not check
each other's state, so a tool from ANOTHER server is a prerequisite only if it produces a value this tool takes as
input. Never list another server's tool to validate, check or confirm something.
"""
BUILD_MCP = BUILD_V3.replace("Mark required=true", SERVERS + "Mark required=true")
REFINE_MCP = REFINE.replace("pick candidates that apply to this tool itself.", "pick candidates that apply to this tool itself.\n" + SERVERS)


PRODUCES = """Tool A:
{a}

Tool B:
{b}

Does tool B return a value that tool A takes as one of its input parameters (not a check, validation or
confirmation)? Reply with JSON only: {{"produces": true}} or {{"produces": false}}."""


def cross_server_check(ts, edges, prefix):
    """MCP servers are separate programs: keep an edge to another server's tool only if that tool produces an input."""
    by = {t["name"]: t for t in ts}
    cross = [e for e in edges if e[0].split(".")[0] != e[1].split(".")[0]]

    def ask(e):
        f = CACHE / f"{prefix}-{e[0]}--{e[1]}.json"
        if f.exists():
            return json.load(open(f))
        text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content": PRODUCES.format(
            a=json.dumps(by[e[0]]), b=json.dumps(by[e[1]]))}]})["choices"][0]["message"]["content"] or ""
        ok = '"produces": true' in text.replace("\n", " ").replace('"produces":true', '"produces": true')
        json.dump(ok, open(f, "w"))
        return ok

    with ThreadPoolExecutor(8) as pool:
        drop = {e for e, ok in zip(cross, pool.map(ask, cross)) if not ok}
    print(f"{len(cross)} cross-server edges, {len(drop)} dropped")
    return {e: m for e, m in edges.items() if e not in drop}


VERIFY = """You are checking the dependency list of one tool in a catalog for an AI agent. A review of the catalog
suggested that the candidate tools below may have to run before this tool. Which candidates must really run first
(to produce or validate a parameter value, to check a precondition such as connectivity or a setting, or to read
state it changes)? Drop candidates this tool can usually do without.

Tool:
{tool}

Already listed as prerequisites: {have}

Candidates (name: description, why it was suggested):
{cands}

Reply with JSON only:
{{"depends_on": [{{"tool": "candidate name", "kind": "parameter|precondition|state_read", "required": true,
                  "reason": "short reason"}}]}}"""


def refine(ts, edges, store, prefix, prompt=REFINE, cand_of=None):
    """Second pass: candidate prerequisites (default: what similar tools depend on, from Relate's vector index and
    graph) are shown to the LLM, which keeps what applies."""
    if cand_of is None:
        db = relate.connect(str(store), read_only=True)  # connections are thread-affine: query here, LLM in threads
        cand_of = {t["name"]: {r["p"]: r for r in db.execute(NEIGHBORS, {"n": t["name"]}) if r["votes"] >= 2} for t in ts}
        db.close()
    have = {}
    for a, b in edges:
        have.setdefault(a, []).append(b)

    def more(t):
        f = CACHE / f"{prefix}-{t['name']}.json"
        if f.exists():
            return json.load(open(f))
        cands = cand_of.get(t["name"], {})
        got = []
        if cands:
            text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content": prompt.format(
                tool=json.dumps(t), have=", ".join(have.get(t["name"], [])) or "none",
                cands="\n".join(f"- {n}: {r['d'][:110]} ({r['votes']})" for n, r in cands.items()))}]})["choices"][0]["message"]["content"] or ""
            try:
                got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("depends_on", [])
            except Exception:  # unparseable reply: log it and don't cache it, so a rerun asks again
                print(f"{prefix}: unparseable reply for {t['name']}", file=sys.stderr)
                return []
            got = [{"tool": d["tool"], "kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or ""}
                   for d in got if isinstance(d, dict) and d.get("tool") in cands]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(16) as pool:
        added = {(t["name"], d["tool"]): {**d, "source": "refine"} for t, ds in zip(ts, pool.map(more, ts)) for d in ds}
    return {**edges, **added}


def qbc_pick(n=20):
    """Query by committee: the n dev main tools (outside the first 20 labelled ones) whose prerequisite lists differ
    most between the two builder models' graphs (f5: gpt-oss, f5q: qwen)."""
    import split
    out = {}
    for part in ("f5", "f5q"):
        db = relate.connect(str(ROOT / f"stores/toollinkos-{part}.rl"), read_only=True)
        for r in db.execute("MATCH (a:Tool)-[:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b", {}):
            out.setdefault(r["a"], [set(), set()])[part == "f5q"].add(r["b"])
        db.close()
    raw = {t["name"] for t in json.load(open(ROOT / "data/tl_regular_tools.json"))}
    pool = sorted(({q["main_golden_function_name"] for q in split.split()[0]} & raw) - set(examples(20, 3)[0]))
    return sorted(pool, key=lambda n: (-len(out.get(n, [set(), set()])[0] ^ out.get(n, [set(), set()])[1]), n))[:n]


def examples(n=20, seed=3, spread=False, picked=None):
    """Hand-labelled examples for the builder: n regular tools that are main tools on the DEV split only, with their
    dataset labels (the labels of every other tool stay hidden). picked: use these tools instead."""
    import random
    import split
    raw = {t["name"]: t for t in json.load(open(ROOT / "data/tl_regular_tools.json"))}
    dev_mains = sorted({q["main_golden_function_name"] for q in split.split()[0]} & set(raw))
    if picked:
        pass
    elif spread:  # one tool per k-means cluster of the tool embeddings, so every kind of tool has an example
        import numpy as np
        names = [t["name"] for t in tools()]
        e = np.array(embed(None, "tools"))[[names.index(m) for m in dev_mains]]
        e /= np.linalg.norm(e, axis=1, keepdims=True)
        c = e[random.Random(seed).sample(range(len(e)), n)]
        for _ in range(25):
            lab = np.argmax(e @ c.T, axis=1)
            c = np.array([e[lab == k].mean(0) if (lab == k).any() else c[k] for k in range(n)])
            c /= np.linalg.norm(c, axis=1, keepdims=True)
        picked = sorted({dev_mains[int(np.argmax(e @ c[k]))] for k in range(n)})
    else:
        picked = random.Random(seed).sample(dev_mains, n)
    kind = lambda d: "parameter" if d["dependence_type"].startswith("PARAMETER") else "precondition"
    lines = {n: f"- {n}: " + (", ".join(f"{d['name']} ({kind(d)}, {'required' if 'INDIRECTLY' not in d['dependence_type'] else 'optional'})"
                                        for d in raw[n].get("depends_on", [])) or "none") for n in picked}
    return picked, "\n".join(lines.values()), lines


def nearest_examples(ts, lines, k=10):
    """For each tool, the k most similar labelled tools, found with Relate's vector index."""
    store = CACHE / "tools-vec.rl"
    load(ts, {}, store)
    add_vectors(store, ts, embed(None, "tools"))
    db = relate.connect(str(store))
    db.execute("UNWIND $n AS n MATCH (t:Tool {name: n}) SET t.labelled = true", {"n": list(lines)})
    near = {t["name"]: [r["n"] for r in db.execute(
        "MATCH (t:Tool {name: $n}) MATCH (node:Tool) SEARCH node IN (VECTOR INDEX tool_emb FOR t.emb LIMIT 80) SCORE AS sim "
        "WITH t, node, sim WHERE node.labelled AND node <> t RETURN node.name AS n ORDER BY sim DESC LIMIT $k", {"n": t["name"], "k": k})] for t in ts}
    db.close()
    return lambda t: "\n".join(lines[n] for n in near[t["name"]])


BUILD_FEW = BUILD_V3.replace("Tool:\n{tool}", """Hand-checked examples from this catalog (tool: what must run before it). Follow the same conventions:
{examples}

Tool:
{tool}""")


RULES = """Below are hand-checked dependency lists for some tools of an AI agent's tool catalog (tool: what must run
before it). Write the general conventions they follow, as short rules another person could apply to the OTHER
tools of the catalog, e.g. "Tools that X need Y first". Cover every kind of prerequisite the examples show
(connectivity, device state, apps, logins, ids/codes, dates, units, profile data...). Only rules the examples support.

Catalog (name: description), for context:
{catalog}

Examples:
{examples}

Reply with the rules as a plain numbered list."""


PRODUCER = """You are checking the dependency list of one tool in a catalog for an AI agent, parameter by parameter.
Hand-checked examples from this catalog (tool: what must run before it). Follow the same conventions:
{shots}

Tool:
{{tool}}

Already listed as prerequisites: {{have}}

Candidates (name: description, the parameter it may supply):
{{cands}}

For each parameter of the tool: which candidate produces, looks up or validates its value, or gives the context the
value depends on (e.g. today's date for a relative date, the current location for "nearby")? Only candidates that
apply to this tool itself.

Reply with JSON only:
{{{{"depends_on": [{{{{"tool": "candidate name", "kind": "parameter", "required": true, "reason": "short reason"}}}}]}}}}"""


def producer_candidates(ts, edges, k=3):
    """For each parameter, the k tools whose embedding is closest to the parameter's name + description."""
    import numpy as np
    names = [t["name"] for t in ts]
    te = np.array(embed(None, "tools")); te /= np.linalg.norm(te, axis=1, keepdims=True)
    params = [(t["name"], p["name"]) for t in ts for p in t["parameters"]]
    pe = np.array(embed([f"{p['name']}: {p.get('description') or ''}" for t in ts for p in t["parameters"]], "params"))
    pe /= np.linalg.norm(pe, axis=1, keepdims=True)
    desc = {t["name"]: t["description"] for t in ts}
    cand = {}
    for (tool, param), row in zip(params, pe @ te.T):
        for i in np.argsort(-row)[:k + 1]:
            n = names[i]
            if n != tool and (tool, n) not in edges:
                cand.setdefault(tool, {}).setdefault(n, {"d": desc[n], "votes": param})
    return cand


def conventions(ts, shots, prefix):
    """One LLM call: the rules behind the labelled examples (cached)."""
    f = CACHE / f"{prefix}-rules.txt"
    if not f.exists():
        catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
        f.write_text(api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content":
                     RULES.format(catalog=catalog, examples=shots)}]})["choices"][0]["message"]["content"] or "")
    return f.read_text()


def infer_edges(ts, prompt, prefix, shots=None, only=None):
    """Ask the LLM, tool by tool, which catalog tools must run first. Cached per tool. shots(tool) fills {examples}.
    only: ask for these tools (names) only; the catalog shown is still all of ts."""
    names = {t["name"] for t in ts}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
    CACHE.mkdir(exist_ok=True)

    def deps(t):
        f = CACHE / f"{prefix}-{t['name']}.json"
        if f.exists():
            return json.load(open(f))
        text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [
            {"role": "user", "content": prompt.format(tool=json.dumps(t), catalog=catalog, examples=shots(t) if shots else "")}]}
        )["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("depends_on", [])
        except Exception:  # unparseable reply: log it and don't cache it, so a rerun asks again
            print(f"{prefix}: unparseable reply for {t['name']}", file=sys.stderr)
            return []
        got = [d if isinstance(d, dict) else {"tool": d} for d in got]
        got = [{"tool": d["tool"], "kind": d.get("kind"), "required": d.get("required") is not False,
                "reason": d.get("reason") or ""} for d in got if d.get("tool") in names and d.get("tool") != t["name"]]
        json.dump(got, open(f, "w"))
        return got

    todo = [t for t in ts if only is None or t["name"] in only]
    with ThreadPoolExecutor(16) as pool:
        return {(t["name"], d["tool"] if isinstance(d, dict) else d): {**(d if isinstance(d, dict) else {}), "source": f"llm:{LLM}"}
                for t, ds in zip(todo, pool.map(deps, todo)) for d in ds}


LABELSETS = {"f5q": lambda: examples(20, 3), "f5g": lambda: examples(20, 3), "f5d": lambda: examples(20, 3),
             "f5b": lambda: examples(20, 4), "f5s5": lambda: examples(20, 5), "f5s6": lambda: examples(20, 6),
             "f5n10": lambda: examples(10, 3), "f5qbc": lambda: examples(20, picked=qbc_pick())}


def build():
    global LLM  # some builders set their own model
    ts = tools()
    if V == "f6":  # 50 labelled tools; each tool sees its 10 most similar ones (Relate vector index); refine; fix
        edges = infer_edges(ts, BUILD_FEW, "depf6", nearest_examples(ts, examples(50)[2]))
        load(ts, edges, STORE)
        add_vectors(STORE, ts, embed(None, "tools"))
        edges = fixes(ts, refine(ts, edges, STORE, "depf6r"), "fixv5b")
    elif V in ("f8", "f8q"):  # f5 recipe + rules the LLM wrote from the same 20 labelled tools
        LLM = {"f8q": "qwen3.6-35b-a3b"}.get(V, LLM)
        shots = examples(20, seed=3)[1]
        rules = conventions(ts, shots, "rulesf8")  # rules written once by the default builder, shared by f8 and f8q
        block = (shots + "\n\nConventions these examples follow:\n" + rules).replace("{", "{{").replace("}", "}}")
        edges = infer_edges(ts, BUILD_FEW.replace("{examples}", block), f"dep{V}")
        load(ts, edges, STORE)
        add_vectors(STORE, ts, embed(None, "tools"))
        edges = fixes(ts, refine(ts, edges, STORE, f"dep{V}r"), "fixv5b")
    elif V in ("p9", "p9q"):  # f5e + a parameter-by-parameter producer pass (same 20 labels)
        LLM = {"p9q": "qwen3.6-35b-a3b"}.get(V, LLM)
        edges = {}
        for part in ["f5", "f5q"]:
            db = relate.connect(str(ROOT / f"stores/toollinkos-{part}.rl"), read_only=True)
            for r in db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, "
                                "d.required AS required, d.reason AS reason", {}):
                edges.setdefault((r["a"], r["b"]), {k: r[k] for k in ("kind", "required", "reason")})
            db.close()
        shots = examples(20, seed=3)[1].replace("{", "{{{{").replace("}", "}}}}")
        edges = refine(ts, edges, None, f"prod{V}", PRODUCER.format(shots=shots), cand_of=producer_candidates(ts, edges))
    elif V in ("f5e", "f5e40"):  # ensemble: the union of graphs built from the same labels by different builder models
        edges = {}
        for part in ["f5", "f5q"] + (["f5b"] if V == "f5e40" else []):
            db = relate.connect(str(ROOT / f"stores/toollinkos-{part}.rl"), read_only=True)
            for r in db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, "
                                "d.required AS required, d.reason AS reason", {}):
                edges.setdefault((r["a"], r["b"]), {k: r[k] for k in ("kind", "required", "reason")})
            db.close()
    elif V in ("f5q", "f5g", "f5d", "f5b", "f5n10", "f5s5", "f5s6", "f5qbc"):  # f5 recipe; same 20 labels with another
        # builder model, or other labels: f5b/f5s5/f5s6 20 random (seed 4/5/6), f5n10 10 random, f5qbc 20 by committee
        LLM = {"f5q": "qwen3.6-35b-a3b", "f5g": "gemma-4-26b", "f5d": "qwen3.8-27b"}.get(V, LLM)
        shots = LABELSETS[V]()[1].replace("{", "{{").replace("}", "}}")
        edges = infer_edges(ts, BUILD_FEW.replace("{examples}", shots), f"dep{V}")
        load(ts, edges, STORE)
        add_vectors(STORE, ts, embed(None, "tools"))
        edges = fixes(ts, refine(ts, edges, STORE, f"dep{V}r"), "fixv5b")
    elif V in ("f7r", "f7s"):  # 40 labelled tools, all shown (random / one per cluster), then refine and check -> fix
        shots = examples(40, spread=V == "f7s")[1].replace("{", "{{").replace("}", "}}")
        edges = infer_edges(ts, BUILD_FEW.replace("{examples}", shots), f"dep{V}")
        load(ts, edges, STORE)
        add_vectors(STORE, ts, embed(None, "tools"))
        edges = fixes(ts, refine(ts, edges, STORE, f"dep{V}r"), "fixv5b")
    elif V.startswith("f"):  # v3 prompt + 20 hand-labelled examples (f3), then check -> fix (f5x), then refine (f5)
        edges = infer_edges(ts, BUILD_FEW.replace("{examples}", examples()[1].replace("{", "{{").replace("}", "}}")), "depf3")
        if V == "f5":
            load(ts, edges, STORE)
            add_vectors(STORE, ts, embed([f"{t['name']}: {t['description']}" for t in ts], "tools"))
            edges = refine(ts, edges, STORE, "depf4")
        if V in ("f5", "f5x"):
            edges = fixes(ts, edges, "fixv5b")
    else:
        edges = infer_edges(ts, {"v1": BUILD, "v2": BUILD_V2}.get(V, BUILD_V3), PREFIX if V in ("v1", "v2", "v3") else "depv3")
    if V in ("v4", "v5"):  # v3 edges, then one refine pass over the graph
        load(ts, edges, STORE)
        add_vectors(STORE, ts, embed([f"{t['name']}: {t['description']}" for t in ts], "tools"))
        edges = refine(ts, edges, STORE, "depv4")
    if V in ("v5", "v6"):  # then check -> fix edges
        edges = fixes(ts, edges, "fixv5b")
    if V == "v6":  # then the column-wise hub pass proposes, the row-wise LLM check keeps
        edges = refine(ts, edges, None, "verv6", VERIFY, cand_of=hub_pass(ts, edges, "hubv6"))
    load(ts, edges, STORE)
    g = gold_edges()
    e = set(edges)
    print(f"auto edges {len(e)}, gold edges {len(g)}, overlap {len(e & g)} "
          f"(precision {len(e & g) / max(1, len(e)):.2f}, recall {len(e & g) / len(g):.2f})")


def load(ts, edges, store):
    if store.exists():
        import shutil; shutil.rmtree(store) if store.is_dir() else store.unlink()
    db = relate.connect(str(store))
    db.execute("UNWIND $t AS t CREATE (:Tool {name: t.name, description: t.description, parameters: t.p})",
               {"t": [{"name": t["name"], "description": t["description"], "p": json.dumps(t["parameters"])} for t in ts]})
    write_edges(db, edges)
    db.close()


def write_edges(db, edges):
    meta = edges if isinstance(edges, dict) else {}
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) "
               "CREATE (a)-[:DEPENDS_ON {kind: e.kind, required: e.required, reason: e.reason, source: e.source}]->(b)",
               {"e": [{"a": a, "b": b, "kind": meta.get((a, b), {}).get("kind"), "source": meta.get((a, b), {}).get("source"),
                       "required": meta.get((a, b), {}).get("required", True),
                       "reason": meta.get((a, b), {}).get("reason", "")} for a, b in edges]})


def closure(db, name):
    """Prerequisites in breadth-first order (nearest first), as the eval scripts run them. The MCP server uses prereqs()
    with the store's own (:Meta) settings instead."""
    if V == "v1":  # the pre-registered first run, kept as it was
        rows = db.execute("MATCH p = (t:Tool {name: $n})(()-[:DEPENDS_ON]->()){1,4}(d:Tool) "
                          "RETURN d.name AS d, min(length(p)) AS hops ORDER BY hops, d", {"n": name})
    elif REQUIRED_ONLY:
        rows = db.execute("MATCH p = (t:Tool {name: $n})(()-[r:DEPENDS_ON WHERE r.required]->()){1,2}(d:Tool) "
                          "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths "
                          "ORDER BY hops, paths DESC, d", {"n": name})
    else:  # chosen on the dev split: two hops, prerequisites reached by more paths first
        hops = 4 if V.startswith("f") else HOPS  # few-shot graphs are precise enough to follow 4 hops (dev)
        rows = db.execute(f"MATCH p = (t:Tool {{name: $n}})(()-[:DEPENDS_ON]->()){{1,{hops}}}(d:Tool) WHERE d <> t "
                          "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths "
                          "ORDER BY hops, paths DESC, d", {"n": name})
    return [r["d"] for r in rows]


def closure_many(db, names):
    """closure() for several tools in one statement: {tool: its prerequisites} (decompose.find reads its candidates'
    chains at once). The v1 and REQUIRED_ONLY settings, kept as they ran, read them one tool at a time."""
    if V == "v1" or REQUIRED_ONLY:
        return {n: closure(db, n) for n in names}
    hops = 4 if V.startswith("f") else HOPS
    return {r["n"]: r["pre"] for r in db.execute(
        f"UNWIND $ns AS n MATCH (t:Tool {{name: n}}) CALL (t) {{ OPTIONAL MATCH p = (t)(()-[:DEPENDS_ON]->()){{1,{hops}}}(d:Tool) "
        "WHERE d <> t WITH d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d.name "
        "RETURN collect(d.name) AS pre } RETURN t.name AS n, pre", {"ns": list(dict.fromkeys(names))})}


def graph_rank(db, ranking, seeds_first=0):
    """Each hit followed by its prerequisites. seeds_first > 0 puts the top hits themselves first (dev change)."""
    out = list(ranking[:seeds_first])
    for hit in ranking:
        for name in [hit] + closure(db, hit):
            if name not in out:
                out.append(name)
            if len(out) == K:
                return out
    return out


def evaluate():
    ts = tools()
    qs = json.load(open(ROOT / "data/tl_instances.json"))
    te = embed([f"{t['name']}: {t['description']}" for t in ts], "tools")
    qe = embed([q["user_query"] for q in qs], "queries")
    import numpy as np
    te = np.array(te); te /= np.linalg.norm(te, axis=1, keepdims=True)
    qe = np.array(qe); qe /= np.linalg.norm(qe, axis=1, keepdims=True)
    order = np.argsort(-(qe @ te.T), axis=1)
    gold_store = ROOT / "cache" / "gold.rl"
    load(ts, gold_edges(), gold_store)
    dbs = {"auto": relate.connect(str(STORE), read_only=True), "gold": relate.connect(str(gold_store), read_only=True)}
    score = {a: [0, 0.0] for a in ("embedding", "auto", "gold")}
    for q, row in zip(qs, order):
        ranking = [ts[i]["name"] for i in row]
        got = {"embedding": ranking[:K], "auto": graph_rank(dbs["auto"], ranking), "gold": graph_rank(dbs["gold"], ranking)}
        want = set(q["golden_function_names"])
        for a, lst in got.items():
            hit = len(want & set(lst))
            score[a][0] += hit == len(want)
            score[a][1] += hit / len(want)
    for a, (c, r) in score.items():
        print(f"{a:9} complete@{K} {c / len(qs):.3f}   recall@{K} {r / len(qs):.3f}")


def read_labels(path, names):
    """Hand labels: {"server.tool": ["server.prereq", {"tool": "server.prereq", "reason": "why"}, ...], ...}."""
    labels = {}
    for tool, deps in json.load(open(path)).items():
        assert tool in names, f"labels: unknown tool {tool}"
        labels[tool] = [d if isinstance(d, dict) else {"tool": d} for d in deps]
        for d in labels[tool]:
            assert d["tool"] in names, f"labels: unknown tool {d['tool']}"
    return labels


def apply_labels(edges, labels):
    """A labelled tool's prerequisites are exactly its labels."""
    kept = {e: m for e, m in edges.items() if e[0] not in labels}
    return {**kept, **{(t, d["tool"]): {"kind": "label", "required": True, "reason": d.get("reason") or "hand-labelled", "source": "label"}
                       for t, ds in labels.items() for d in ds}}


def index(catalog_path, store_path, labels_path=None):
    """Any MCP catalog (from mcp_tools.py) -> Relate store: tools, dependencies (final builder), vector + full-text index.
    With labels, the builder follows the hand-labelled tools as examples and keeps their labels as they are."""
    ts = catalog(catalog_path)
    store = Path(store_path)
    labels = read_labels(labels_path, {t["name"] for t in ts}) if labels_path else {}
    embs = embed([f"{t['name']}: {t['description']}" for t in ts], f"idx-{store.stem}")
    if labels:
        import hashlib
        tag = hashlib.sha1(json.dumps(labels, sort_keys=True).encode()).hexdigest()[:8]
        shots = "\n".join(f"- {t}: " + (", ".join(d["tool"] for d in ds) or "none") for t, ds in labels.items())
        prompt = BUILD_MCP.replace("Tool:\n{tool}", "Hand-checked examples from this catalog (tool: what must run before it). "
                                   "Follow the same conventions:\n" + shots.replace("{", "{{").replace("}", "}}") + "\n\nTool:\n{tool}")
        edges = apply_labels(infer_edges(ts, prompt, f"idxl3-{tag}-{store.stem}"), labels)
    else:
        tag, edges = "", infer_edges(ts, BUILD_MCP, f"idxm3-{store.stem}")
    load(ts, edges, store)
    add_vectors(store, ts, embs)
    p = f"idxl{tag}-" if labels else "idxm"
    edges = fixes(ts, refine(ts, edges, store, f"{p}4-{store.stem}", REFINE_MCP), f"{p}5-{store.stem}")
    edges = apply_labels(cross_server_check(ts, edges, f"idxmx-{store.stem}"), labels)
    load(ts, edges, store)
    add_vectors(store, ts, embs)
    db = relate.connect(str(store))
    db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.name}) SET x.server = t.server, x.schema = t.schema, x.def_hash = t.h",
               {"t": [{"name": t["name"], "server": t["server"], "schema": json.dumps(t.get("input_schema") or {}), "h": def_hash(t)}
                      for t in ts]})
    db.execute("UNWIND $n AS n MATCH (x:Tool {name: n}) SET x.labelled = true", {"n": list(labels)})
    db.execute(WORDS, {})
    db.close()
    add_asks(store)  # doc2query requests and the full-text index over them (keyless search)
    print(f"{len(ts)} tools, {len(edges)} dependencies ({len(labels)} tools hand-labelled) -> {store}")


def catalog(path):
    """A catalog.json (mcp_tools.py output), or a servers.json whose servers are asked for their tools now; names
    become server.tool."""
    raw = json.load(open(path))
    if isinstance(raw, dict):
        import mcp_tools
        raw = []
        for name, spec in json.load(open(path))["mcpServers"].items():
            s = mcp_tools.Session(name, spec)
            raw += [mcp_tools.catalog_entry(name, t) for t in s.tools()]
            s.close()
    return [{**t, "name": f"{t['server']}.{t['name']}"} for t in raw]


def def_hash(t):
    """Fingerprint of a tool definition as indexed: name, description, input schema (drift compares it)."""
    import hashlib
    return hashlib.sha256(json.dumps([t["name"], t["description"], t.get("input_schema") or {}], sort_keys=True).encode()).hexdigest()[:16]


TOUCHING = "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE (a.name IN $n OR b.name IN $n) AND d.stale IS NULL "


# each tool of the catalog against the hash stored at index time, and the indexed tools the catalog no longer has
DRIFT = """UNWIND $now AS d OPTIONAL MATCH (t:Tool {name: d.n})
RETURN d.n AS n, CASE WHEN t IS NULL THEN 'new' WHEN t.def_hash IS NULL THEN 'no_hash' WHEN t.def_hash <> d.h THEN 'changed' END AS state
UNION ALL
MATCH (t:Tool) WHERE NOT t.name IN [d IN $now | d.n] RETURN t.name AS n, 'removed' AS state"""


def drift(catalog_path, store_path, dry_run=False):
    """Compares the tool definitions in a catalog (or live servers) with the hashes stored at index time. The
    DEPENDS_ON edges from and to a changed or removed tool get stale = true, stale_since = today; new tools are listed
    (they need reindex). dry_run: report only."""
    import datetime
    now = {t["name"]: def_hash(t) for t in catalog(catalog_path)}
    db = relate.connect(str(store_path), read_only=dry_run)
    out = {k: [] for k in ("changed", "removed", "new", "no_hash")}
    for r in db.execute(DRIFT, {"now": [{"n": n, "h": h} for n, h in now.items()]}):  # the comparison is one query
        if r["state"]:
            out[r["state"]].append(r["n"])
    out = {k: sorted(v) for k, v in out.items()}
    had = next(iter(db.execute("MATCH (t:Tool) RETURN count(t) AS c", {})))["c"]
    names, since = out["changed"] + out["removed"], datetime.date.today().isoformat()
    out["stale"] = [(r["a"], r["b"]) for r in db.execute(TOUCHING + "RETURN a.name AS a, b.name AS b ORDER BY a, b", {"n": names})]
    if not dry_run:
        db.execute(TOUCHING + "SET d.stale = true, d.stale_since = $s", {"n": names, "s": since})
    db.close()
    print(f"{store_path} vs {catalog_path}: {had} tools indexed, {len(now)} now")
    for k, label in [("changed", "changed since index"), ("removed", "removed"), ("new", "new, not indexed (run reindex)"),
                     ("no_hash", "indexed without a definition hash, not compared")]:
        print(f"  {label}: {', '.join(out[k]) or '-'}")
    print(f"  {'would mark' if dry_run else 'marked'} {len(out['stale'])} edges stale" + ("" if dry_run else f" (since {since})")
          + "".join(f"\n    {a} -> {b}" for a, b in out["stale"]))
    if isinstance(json.load(open(catalog_path)), dict):  # live servers: the skills they serve over MCP too
        out["skills"] = skill_drift(catalog_path, store_path, dry_run)
    return out


SKILL_TOUCHING = "MATCH (s:Skill)-[d:USES|REQUIRES|GUIDED_BY]-() WHERE s.name IN $n AND d.stale IS NULL "


def skill_drift(servers_path, store_path, dry_run=False):
    """Skills imported over MCP (skills.py mcp-import) against what their servers serve now (SEP-2640): a skill whose
    files' digests changed, or that skills/get no longer finds, gets its USES / REQUIRES / GUIDED_BY edges marked
    stale, as drift does for tools; skills listed but not imported are new (run mcp-import again)."""
    import datetime
    import mcp_tools
    db = relate.connect(str(store_path), read_only=dry_run)
    had = list(db.execute("MATCH (s:Skill) WHERE s.server IS NOT NULL RETURN s.name AS n, s.server AS server, s.path AS uri, "
                          "s.resources AS res ORDER BY n", {}))
    out = {"changed": [], "removed": [], "new": []}
    for server, spec in json.load(open(servers_path))["mcpServers"].items():
        try:
            s = mcp_tools.Session(server, spec, skills=True)
        except Exception as e:
            print(f"{server}: failed ({e}); its skills not compared", file=sys.stderr)
            continue
        listed = {e["uri"]: e for e in s.skills()}
        for r in (r for r in had if r["server"] == server):
            try:  # a listing may be partial: skills/get answers for every skill the server serves
                entry = listed.get(r["uri"]) or s.request("skills/get", {"uri": r["uri"]})["skill"]
            except RuntimeError:
                out["removed"].append(r["n"])
                continue
            if json.dumps(entry["resources"], sort_keys=True) != r["res"]:
                out["changed"].append(r["n"])
        out["new"] += [f"{server} {u}" for u in listed if u not in {r["uri"] for r in had if r["server"] == server}]
        s.close()
    names, since = out["changed"] + out["removed"], datetime.date.today().isoformat()
    out["stale"] = [(r["a"], r["b"]) for r in db.execute(SKILL_TOUCHING + "RETURN DISTINCT startNode(d).name AS a, endNode(d).name AS b "
                                                         "ORDER BY a, b", {"n": names})]
    if not dry_run:
        db.execute(SKILL_TOUCHING + "SET d.stale = true, d.stale_since = $s", {"n": names, "s": since})
    db.close()
    print(f"{store_path} vs {servers_path}: {len(had)} skills imported over MCP")
    for k, label in [("changed", "changed since import"), ("removed", "no longer served"), ("new", "new, not imported (run mcp-import)")]:
        print(f"  {label}: {', '.join(out[k]) or '-'}")
    print(f"  {'would mark' if dry_run else 'marked'} {len(out['stale'])} skill edges stale" + "".join(f"\n    {a} -> {b}" for a, b in out["stale"]))
    return out


LOST_FLOW = """UNWIND $v AS v MATCH (x:Tool)-[p:PRODUCES]->(:Type {name: v[1]}) WHERE p.via = v[0]
RETURN x.name AS from_tool, v[0] AS tool, v[1] AS arg ORDER BY tool, arg, from_tool"""
CHAINS = "MATCH (c:Chain) WHERE any(t IN c.tools WHERE t IN $n) RETURN c.tools AS tools, c.n AS runs ORDER BY runs DESC, tools LIMIT 10"


def impact(store_path, old_path, new_path):
    """For a server author's CI: the tools of old_path vs new_path (catalog files, or servers.json), and what that does
    to the graph: the edges that turn stale, the required ones that break (into a removed tool, or one with a removed or
    renamed argument or a new required argument), the data flow (PRODUCES) into a lost argument, what depends on each changed
    tool (contracts.py blast) and the recorded agent chains through them. Read-only."""
    import contracts
    old, new = ({t["name"]: t for t in catalog(p)} for p in (old_path, new_path))
    out = {"changed": {}, "added": sorted(set(new) - set(old))}
    for n, t in old.items():
        if n not in new:
            out["changed"][n] = ["tool removed"]
            continue
        (po, ro), (pn, rn) = (contracts.inputs(json.dumps(x.get("input_schema") or {})) for x in (t, new[n]))
        added, c = [a for a in pn if a not in po], []
        for a in (a for a in po if a not in pn):  # a gone argument and a new one of the same JSON type: a rename
            b = next((b for b in added if contracts.jtype(pn[b]) == contracts.jtype(po[a])), None)
            c.append(f"argument '{a}' renamed to '{b}'" if b else f"argument '{a}' removed")
            added = [x for x in added if x != b]
        c += [f"argument '{a}' added" + (" (required)" if a in rn else "") for a in added]
        c += [f"argument '{a}' now required" for a in pn if a in po and a in rn and a not in ro]
        c += ["description changed"] * (t["description"] != new[n]["description"])
        if c:
            out["changed"][n] = c
    breaking = [n for n, c in out["changed"].items() if any(x != "description changed" and not x.endswith("added") for x in c)]
    lost = [[n, x.split("'")[1].lower()] for n, c in out["changed"].items() for x in c if x.startswith("argument") and ("renamed" in x or x.endswith("removed"))]
    db = relate.connect(str(store_path), read_only=True)
    rows = db.execute(TOUCHING + "RETURN a.name AS a, b.name AS b, d.kind AS kind, d.required AS required, d.reason AS reason "
                      "ORDER BY a, b", {"n": list(out["changed"])})
    out["stale"] = [dict(r, broken=r["required"] is not False and r["b"] in breaking) for r in rows]  # a required tool broke its interface
    out["lost_flow"] = list(db.execute(LOST_FLOW, {"v": lost})) + [  # PRODUCES via a removed tool: what fed it
        r for r in db.execute("MATCH (x:Tool)-[p:PRODUCES]->(v:Type) WHERE p.via IN $n RETURN x.name AS from_tool, p.via AS tool, "
                              "v.name AS arg ORDER BY tool, arg", {"n": [n for n, c in out["changed"].items() if c == ["tool removed"]]})]
    out["dependents"] = {n: list(db.execute(contracts.BLAST, {"n": n})) for n in out["changed"]}
    out["chains"] = list(db.execute(CHAINS, {"n": list(out["changed"])}))
    db.close()
    broken = [e for e in out["stale"] if e["broken"]]
    out["exit"] = int(bool(broken))  # the CLI's exit code: 1 when a required edge breaks
    print(f"{store_path}: {old_path} ({len(old)} tools) -> {new_path} ({len(new)} tools)")
    print("changed:" + "".join(f"\n  {n}: {'; '.join(c)}" for n, c in out["changed"].items()) + (" none" if not out["changed"] else "")
          + (f"\nnew, not indexed: {', '.join(out['added'])}" if out["added"] else ""))
    print(f"edges that turn stale: {len(out['stale'])}, required and broken: {len(broken)}" + "".join(
        f"\n  {'BROKEN' if e['broken'] else 'stale '} {e['a']} -> {e['b']} [{e['kind']}{', required' if e['required'] else ''}]: "
        f"{' '.join(str(e['reason']).split())[:120]}" for e in out["stale"]))
    print("data flow lost:" + ("".join(f"\n  {r['from_tool']} output -> {r['tool']} '{r['arg']}'" for r in out["lost_flow"]) or " none"))
    print("what depends on them (contracts.py blast):" + "".join(
        f"\n  {n}: " + (", ".join(f"{r['tool']} ({r['hops']} hop{'s' * (r['hops'] > 1)}{', required' if r['required'] else ''})" for r in rs) or "nothing")
        for n, rs in out["dependents"].items()))
    print("recorded agent chains through them:" + ("".join(f"\n  {r['runs']} runs: {' -> '.join(r['tools'])}" for r in out["chains"]) or " none"))
    print(f"impact: {len(broken)} required edge(s) break" if broken else "impact: no required edge breaks")
    return out


def plan(task, store="stores/demo.rl", mcpfs=None, main=None):
    """find_tools for a shell agent: the chain in run order as commands, each after the reasons it runs there.
    Default: mcp_tools.py call on the store's servers.<name>.json; mcpfs: the tool's executable in an mcpfs mount
    (<mount>/<server>/tools/<tool> --arg value), skills read from <mount>/<server>/skills/. main: as in find_tools."""
    import shlex
    import serve
    db = relate.connect(str(store), read_only=True)
    found = serve.find_tools(db, task, main)
    out = [f"# Toolgraph plan for: {' '.join(task.split())}  ({store}; run the steps in order, replace each <...>)"]
    tools = [t for t in found if t.get("kind") != "skill" and t["step"] is not None]
    weak = next((t for t in found if t.get("role") == "main" and t.get("weak_match")), None)  # no steps: unconfirmed
    if not tools and not weak:
        out.append(f"# {serve.no_match(db, task)}")
    db.close()
    if not tools and not weak:
        return "\n".join(out)
    servers = Path(store).with_name(f"servers.{Path(store).stem}.json")  # next to the store, or catalogs/ for the repo's
    servers = servers if servers.exists() else Path(locate(servers.name))
    for k in (t for t in found if t.get("kind") == "skill"):
        uri = k["path"].split("://", 1)[-1]
        out.append(f"# skill {k['name']}: read it first. " + (f"cat {mcpfs}/{k['server']}/skills/{uri}" if mcpfs and k.get("server")
                                                                else f"(server {k['server']}) {k['path']}" if k.get("server") else f"cat {k['path']}"))
    main = weak or next(t for t in tools if t["role"] == "main")
    for key in ("weak_match", "confirm", "pick"):
        if main.get(key):
            out.append(f"# {main['name']}: {main[key]}")
    if main.get("other_matches"):
        out.append(f"# not the right main tool? other matches: {', '.join(main['other_matches'])} (plan again with --main=<one>)")
    if main.get("by_server"):
        out.append("# best matches by server: " + "; ".join(f"{s}: {', '.join(ns)}" for s, ns in main["by_server"].items()))
    if main.get("weak_match"):  # as on the page: nothing to run until someone says which tool, if any
        return "\n".join(out + ["# No plan: ask the user which tool does this, if any, then plan again with --main=<tool>."])

    def command(t):
        server, name = t["name"].split(".", 1)
        props = t["input_schema"].get("properties", {})
        need = {a: f"<{a}>" if props.get(a, {}).get("type", "string") == "string" else f"<{a}: JSON {props[a]['type']}>"
                for a in t["input_schema"].get("required", [])}
        if mcpfs:
            return " ".join([shlex.quote(f"{mcpfs}/{server}/tools/{name}")] + [f"--{a} {shlex.quote(v)}" for a, v in need.items()])
        return f".venv/bin/python mcp_tools.py call {shlex.quote(str(servers))} {t['name']} {shlex.quote(json.dumps(need))}"

    for s in sorted({t["step"] for t in tools}):
        group = [t for t in tools if t["step"] == s]
        out += ["", f"# step {s}" + (" (main tool)" if main in group else "") + (": these don't depend on each other" if len(group) > 1 else "")]
        for t in group:
            out += [f"# {t['name']} needs {x['tool']} first ({x['kind']}{', stale' if x.get('stale') else ''}): {' '.join(str(x['reason']).split())}"
                    for x in t["needs"] if x["tool"] in {u["name"] for u in tools} and x["kind"] != "fix"]
            out.append(f"# only if {' or '.join(c.split()[0] for c in t['only_if'])} reports a problem: {command(t)}" if t.get("only_if") else command(t))
    held = [t for t in found if t.get("only_if_needed")]  # optional state changes: not a step
    out += [""] * bool(held) + [f"# only if needed (it changes state): {'; '.join(t['only_if_needed'])}: {command(t)}" for t in held]
    return "\n".join(out)


def reindex(catalog_path, store_path):
    """After drift: rebuilds the tools whose definition changed and adds new ones (node properties, vector, then their
    own prerequisites: first pass, refine, cross-server check, asked again under a cache key holding the new
    definitions), replacing their outgoing edges, so those lose the stale flag. Removed tools are deleted with their
    edges. Edges into a changed tool from unchanged tools stay stale: those tools were not asked again."""
    import hashlib
    ts, store = catalog(catalog_path), Path(store_path)
    db = relate.connect(str(store))
    had = {r["n"]: r["h"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.def_hash AS h", {})}
    todo = [t for t in ts if t["name"] not in had or (had[t["name"]] and had[t["name"]] != def_hash(t))]
    gone = sorted(set(had) - {t["name"] for t in ts})
    names = {t["name"] for t in todo}
    if todo:  # the model calls first, so the writes below are one transaction with nothing slow inside
        tag = hashlib.sha1(" ".join(sorted(def_hash(t) for t in todo)).encode()).hexdigest()[:8]
        embs = embed([f"{t['name']}: {t['description']}" for t in todo], f"idx-{store.stem}-{tag}")
        their_asks = [" ; ".join(asks(t["name"], t["description"])) for t in todo]  # the changed tools' doc2query requests
        edges = infer_edges(ts, BUILD_MCP, f"idxr3-{tag}-{store.stem}", only=names)

    def replace_edges(edges):
        db.execute("MATCH (t:Tool)-[d:DEPENDS_ON]->() WHERE t.name IN $n DELETE d", {"n": list(names)})
        write_edges(db, edges)

    db.autocommit = False  # a failure halfway leaves the store as it was (Relate transaction)
    try:
        db.execute("UNWIND $n AS n MATCH (t:Tool {name: n}) DETACH DELETE t", {"n": gone})
        if todo:
            db.execute("UNWIND $t AS t MERGE (x:Tool {name: t.name}) SET x.description = t.d, x.parameters = t.p, x.server = t.server, "
                       "x.schema = t.schema, x.def_hash = t.h, x.emb = t.emb, x.asks = t.a",
                       {"t": [{"name": t["name"], "d": t["description"], "p": json.dumps(t["parameters"]), "server": t["server"],
                               "schema": json.dumps(t.get("input_schema") or {}), "h": def_hash(t), "emb": e, "a": a}
                              for t, e, a in zip(todo, embs, their_asks)]})
            db.execute(WORDS, {})
            replace_edges(edges)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.autocommit = True
    if todo:
        db.close()  # refine reads the store through its own connection
        edges = cross_server_check(ts, refine(todo, edges, store, f"idxr4-{tag}-{store.stem}", REFINE_MCP), f"idxrx-{tag}-{store.stem}")
        db = relate.connect(str(store))
        db.autocommit = False
        replace_edges(edges)  # the refined edges replace the first pass's in one transaction
        db.commit()
        db.autocommit = True
    left = list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.stale RETURN a.name AS a, b.name AS b ORDER BY a, b", {}))
    db.close()
    print(f"{store}: rebuilt {', '.join(sorted(names)) or 'no tools'}" + (f", {len(edges)} edges" if todo else "")
          + f"; deleted {', '.join(gone) or 'no tools'}; {len(left)} edges still stale"
          + "".join(f"\n    {r['a']} -> {r['b']}" for r in left))


# refine-checks (PREREG "Check steps marked required"): the builder marks "check first" steps as required; a hand
# check of large1k.rl found most of them not needed (the call itself reports a stopped service or a missing login).
# Keyless and deterministic: a required precondition / state_read edge whose prerequisite feeds the tool nothing
# (no PRODUCES -> CONSUMES type) and is a check or sign-in tool by its name's words becomes optional. Never deleted;
# parameter, fix, label and learned edges are never touched.
CHECK_WORDS = {"health", "status", "ping", "check", "connection", "whoami", "self", "info", "user", "exists",  # checks
               "auth", "login", "connect"}  # sign-in
CHECK_EDGES = """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE d.required AND d.kind IN ['precondition', 'state_read']
  AND NOT EXISTS { (b)-[:PRODUCES]->(:Type)-[:FITS]-{0,1}(:Type)<-[:CONSUMES]-(a) }
RETURN a.name AS tool, b.name AS needs, d.kind AS kind, d.source AS source, b.server AS server ORDER BY tool, needs"""


def name_words(name, server=None):
    """A tool's name without its server prefix, as lower-case words: 'API-get-self' -> {api, get, self}."""
    short = name[len(server) + 1:] if server and name.startswith(server + ".") else name.split(".", 1)[-1]
    return set(re.split(r"[^a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", short).lower())) - {""}


def check_edges(db):
    """The edges refine-checks demotes: [{tool, needs, kind, source, server}]."""
    return [r for r in db.execute(CHECK_EDGES, {}) if name_words(r["needs"], r["server"]) & CHECK_WORDS]


def refine_checks(store, dry_run=False):
    """Demote the check edges of a store (required -> false, source -> refine-checks) in one transaction."""
    db = relate.connect(str(store), read_only=dry_run)
    rows = check_edges(db)
    if rows and not dry_run:
        db.execute("UNWIND $e AS e MATCH (:Tool {name: e[0]})-[d:DEPENDS_ON]->(:Tool {name: e[1]}) "
                   "SET d.required = false, d.source = 'refine-checks'", {"e": [[r["tool"], r["needs"]] for r in rows]})
    db.close()
    by = {}
    for r in rows:
        by[r["needs"]] = by.get(r["needs"], 0) + 1
    print(f"{store}: {'would demote' if dry_run else 'demoted'} {len(rows)} required check edges to optional"
          + "".join(f"\n    {n} {b}" for b, n in sorted(by.items(), key=lambda x: (-x[1], x[0]))))
    return rows


def refine_checks_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        store = Path(d) / "t.rl"
        load([{"name": f"s.{n}", "description": n, "parameters": []} for n in
              ("run", "health-check", "getStatus", "login", "list_items", "get_info", "whoami", "checkout")], {
            ("s.run", "s.health-check"): {"kind": "precondition", "reason": "up", "source": "llm:m"},       # demoted
            ("s.run", "s.getStatus"): {"kind": "state_read", "reason": "state", "source": "refine"},        # demoted
            ("s.run", "s.login"): {"kind": "precondition", "reason": "signed in", "source": "llm:m"},     # demoted
            ("s.run", "s.list_items"): {"kind": "precondition", "reason": "exists", "source": "llm:m"},   # not a check name
            ("s.run", "s.get_info"): {"kind": "parameter", "reason": "an id", "source": "llm:m"},          # parameter
            ("s.run", "s.whoami"): {"kind": "precondition", "reason": "user id", "source": "llm:m"},      # feeds a type
            ("s.run", "s.checkout"): {"kind": "precondition", "reason": "branch", "source": "llm:m"},     # 'checkout'
            ("s.getStatus", "s.login"): {"kind": "precondition", "reason": "x", "required": False, "source": "llm:m"},
            ("s.whoami", "s.login"): {"kind": "fix", "reason": "log in again", "source": "fix"}}, store)
        db = relate.connect(str(store))
        db.execute("MATCH (w:Tool {name: 's.whoami'}), (r:Tool {name: 's.run'}) CREATE (w)-[:PRODUCES]->(:Type {name: 'user_id'})"
                   "<-[:CONSUMES]-(r)", {})
        db.execute("MATCH (t:Tool) SET t.server = 's'", {})
        db.close()
        got = refine_checks(store, dry_run=True)
        assert [r["needs"] for r in got] == ["s.getStatus", "s.health-check", "s.login"], got
        rows = lambda: {(r["a"], r["b"]): (r["req"], r["src"]) for r in relate.connect(str(store), read_only=True).execute(
            "MATCH (a)-[d:DEPENDS_ON]->(b) RETURN a.name AS a, b.name AS b, d.required AS req, d.source AS src", {})}
        before = rows()
        assert before[("s.run", "s.login")] == (True, "llm:m")  # the dry run wrote nothing
        refine_checks(store)
        after = rows()
        changed = {e for e in before if before[e] != after[e]}
        assert changed == {("s.run", "s.getStatus"), ("s.run", "s.health-check"), ("s.run", "s.login")}, changed
        assert all(after[e] == (False, "refine-checks") for e in changed) and len(after) == len(before) == 9
        assert refine_checks(store) == []  # a second run finds nothing
        assert name_words("x.API-get-self", "x") == {"api", "get", "self"} and name_words("x.getSimulatorStatus") == {"get", "simulator", "status"}
    print("refine-checks: ok")


TEXT_INDEX = "CREATE FULLTEXT INDEX tool_text IF NOT EXISTS FOR (t:Tool) ON EACH [t.words, t.description, t.asks]"
ASKS = """A user talks to an AI agent that has this tool. Write 8 short requests (2-10 words) the user might type when
they want what this tool does. Vary the wording: everyday words, terse commands, synonyms of the tool's own words; no
tool names, no arguments in quotes.

Tool: {name}
Description: {description}

Reply with JSON only: {{"requests": ["...", ...]}}"""


def asks(name, description):
    """Requests a user might type for this tool, written once at index time (doc2query): the full-text index then
    matches everyday wording without a key at query time. Cached in cache/asks/."""
    f = CACHE / "asks" / f"{hashlib.sha1(f'{LLM}|{name}|{description}'.encode()).hexdigest()}.json"
    if not f.exists():
        text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content": ASKS.format(
            name=name, description=description)}]})["choices"][0]["message"]["content"] or ""
        try:
            got = [str(x) for x in json.loads(text[text.index("{"):text.rindex("}") + 1])["requests"]][:8]
        except Exception:
            got = []
        f.parent.mkdir(parents=True, exist_ok=True)
        json.dump(got, open(f, "w"))
    return json.load(open(f))


def add_asks(store):
    """t.asks on every tool of a store, and the full-text index over it (the WASM page loads it from graph.json)."""
    db = relate.connect(str(store))
    rows = list(db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d", {}))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda r: asks(r["n"], r["d"] or ""), rows))
    db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.n}) SET x.asks = t.a", {"t": [{"n": r["n"], "a": " ; ".join(a)} for r, a in zip(rows, got)]})
    db.execute("DROP INDEX tool_text IF EXISTS")
    db.execute(TEXT_INDEX)
    db.close()
    print(f"{store}: asks on {sum(bool(a) for a in got)} of {len(rows)} tools")
WORDS = "MATCH (t:Tool) SET t.words = replace(replace(replace(t.name, '.', ' '), '_', ' '), '-', ' ')"

MAIN = """Which ONE of these tools performs the main action of the user's request (not a lookup or check that runs
before it)?

Tools (name: description):
{tools}

User request: {task}

Reply with JSON only: {{"tool": "name"}}"""


MAIN_OR_NONE = MAIN.replace("Reply with JSON only", 'If none of them can do it, reply {{"tool": null}}.\nReply with JSON only')
# (:Meta).nomatch = 'any-part': a request of several parts ("read X, write it to a file") is no match only if no tool
# does any part of it (the check above answers null when no single tool does the whole request)
MAIN_OR_NONE_PART = MAIN.replace("Reply with JSON only", 'If the request has several parts, a tool that does one part is enough (the agent '
                                 'gets the other parts\' tools separately): pick the tool of the main part. Only if none of them can do '
                                 'even one part of the request, reply {{"tool": null}}.\nReply with JSON only')


def pick_main(task, hits, describe, none_ok=False, servers=None):
    """The LLM picks the main tool among the search hits; falls back to the top hit. none_ok: the LLM may answer that
    no hit can do the request (an explicit null), and then this returns None ("part": no hit does any part of it). servers ({server: what it works on},
    server_notes): listed above the tools, so the pick sees which system each tool's server works on."""
    prompt = (MAIN_OR_NONE_PART if none_ok == "part" else MAIN_OR_NONE if none_ok else MAIN).format(task=task, tools="\n".join(f"- {h}: {describe[h][:150]}" for h in hits))
    if servers:  # the server first (which one holds what the request is about), then its tool
        prompt = prompt.replace("Tools (name: description):", "Servers (what each one works on):\n" + "\n".join(
            f"- {s}: {a}" for s, a in servers.items()) + "\n\nTools (name: description):", 1).replace(
            "User request: {}".format(task), "User request: {}\n\nFirst decide which server holds or acts on what the request is "
            "about (by what each server works on), then pick that server's tool.".format(task), 1)
    text = api("/chat/completions", {"model": LLM, "temperature": 0, "messages": [{"role": "user", "content": prompt}]}
               )["choices"][0]["message"]["content"] or ""
    try:
        reply = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except Exception:
        reply = {}
    if none_ok and "tool" in reply and reply["tool"] is None:
        return None
    if reply.get("tool") not in hits:  # find_tools tells the agent (PICK_NOTE), not only this process
        global PICK_NOTE
        PICK_NOTE = "the model named no tool among the search hits: the top search hit is the main tool"
        return hits[0]
    return reply["tool"]


def search(db, task, n=20, scores=False):
    """Vector hits from Relate (full-text hits when there is no API key): {name: description}, or {name: score}."""
    global SEARCH_NOTE
    SEARCH_NOTE = None
    dims = list(db.execute("MATCH (t:Tool) WHERE t.emb IS NOT NULL RETURN size(t.emb) AS n LIMIT 1", {}))
    try:
        q = os.environ.get("OPENAI_API_KEY") and dims and api("/embeddings", {"model": EMBEDDER, "input": [task]})["data"][0]["embedding"]
    except (Exception, SystemExit) as e:  # wrong provider/model/key/base URL: say so, then search like without a key
        print(f"embedding call failed ({str(e)[:120]}); using the full-text index", file=sys.stderr)
        SEARCH_NOTE = f"full-text: the embedding call failed ({str(e)[:80]})"
        q = None
    if q and len(q) != dims[0]["n"]:
        print(f"the embedder returns {len(q)} dimensions, the store holds {dims[0]['n']}: using the full-text index "
              "(re-index the store with this embedder for vector search)", file=sys.stderr)
        SEARCH_NOTE = f"full-text: the embedder returns {len(q)} dimensions, the store holds {dims[0]['n']}"
    if q and len(q) == dims[0]["n"]:
        # the Cypher 25 SEARCH clause: a WHERE after it narrows the candidates before the LIMIT window
        rows = db.execute("MATCH (node:Tool) SEARCH node IN (VECTOR INDEX tool_emb FOR $q LIMIT $n) SCORE AS score "
                          "WHERE $s IS NULL OR node.server IN $s RETURN node.name AS n, node.description AS d, score ORDER BY score DESC",
                          {"q": q, "n": n, "s": HOST_SERVERS})
    else:  # no key, or vectors from another embedder: full-text index
        # lower case: AND/OR/NOT are not operators; _ splits words, so "git_commit" matches the indexed name words
        words = " ".join(re.findall(r"[^\W_]+", task.lower())) or "tool"
        rows = db.execute("MATCH (node:Tool) SEARCH node IN (FULLTEXT INDEX tool_text FOR $q LIMIT $k) SCORE AS score "
                          "WHERE $s IS NULL OR node.server IN $s RETURN node.name AS n, node.description AS d, score ORDER BY score DESC",
                          {"q": words, "k": n, "s": HOST_SERVERS})
    return {r["n"]: r["score"] if scores else r["d"] or "" for r in rows}


MODES = ("graph", "graph+actions", "actions")  # decompose.choose stores one per catalog; no :Meta node = graph


def store_mode(db):
    """The retrieval mode decompose.choose stored; graph without one, or without a key (actions need the LLM)."""
    m = next(iter(db.execute("MATCH (m:Meta) RETURN m.mode AS m LIMIT 1", {})), {}).get("m")
    return m if m and os.environ.get("OPENAI_API_KEY") else "graph"


def config(db):
    """How find() walks the graph. Stored in the graph's :Meta node (closure, hops, fill, optional); without one, the
    settings measured on ToolLinkOS: plain closure over 4 hops (tier3 vote order when the edges carry votes), and the
    slots left after the main tool's chain filled with the next hits and their prerequisites. optional (OPTIONAL_RULES,
    unset: every optional edge is followed, as measured): which optional DEPENDS_ON edges a chain follows. actions
    ("in-context"; unset: as measured): per-action mode searches and picks each action with the request appended.
    Fix v2 (gaps.py; unset: as measured): pick ("servers": the main-tool pick sees what each hit's server works on,
    server_notes), alternatives ("per-server": find_tools' main entry adds the pick among the other servers' hits,
    serve.other_servers), nomatch ("any-part": the no-match check answers null only if no hit does any part)."""
    m = next(iter(db.execute("MATCH (m:Meta) RETURN m.closure AS c, m.hops AS h, m.fill AS f, m.optional AS o, m.actions AS a, "
                             "m.pick AS p, m.alternatives AS alt, m.nomatch AS nm LIMIT 1", {})), {})
    votes = m.get("c") is None and bool(list(db.execute("MATCH ()-[r:DEPENDS_ON]->() WHERE r.votes IS NOT NULL RETURN 1 LIMIT 1", {})))
    return {"closure": m.get("c") or ("tier3" if votes else "plain"), "hops": m.get("h") or 4,
            "fill": True if m.get("f") is None else m.get("f"), "optional": m.get("o"), "actions": m.get("a"),
            "pick": m.get("p"), "alternatives": m.get("alt"), "nomatch": m.get("nm")}


def server_notes(db, hits):
    """(:Meta).pick = 'servers' (gaps.py servers wrote a (:Server) sentence each): {server: what it works on} for the
    servers of these hits, in hit order, for pick_main. Unset: None, the pick as measured."""
    if config(db)["pick"] != "servers":
        return None
    about = {r["n"]: r["a"] for r in db.execute("MATCH (s:Server) WHERE s.name IN $s RETURN s.name AS n, s.about AS a",
                                                 {"s": sorted({h.split(".", 1)[0] for h in hits})})}
    return {s: about[s] for s in dict.fromkeys(h.split(".", 1)[0] for h in hits) if about.get(s)} or None


STOP = set("""the and for you your can could would please with from this that what when how are was will have has
need want like help make sure know tell show find get set check current status tool user use any all some just about
into out now there them they their its also then than but not""".split())


def words(text):
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", (text or "").lower().replace("_", " "))} - STOP


def weak_match(task, main_text):
    """Keyless search matches words: a main tool sharing under a fifth of the request's words may not do it at all
    (7 of 8 off-catalog requests on demo.rl and large.rl; 1 of 24 and 7 of 54 in-catalog ones, the sets the 0.2 was
    set on). site/find.js does the same with graph.json's stop words."""
    w = words(task)
    return not w or len(w & words(main_text)) / len(w) < 0.2  # no content word at all ("a"): nothing matched either


def contested(task, main_text, main, scores):
    """Keyless: the main tool holds under half of the request's words, and a tool of another server among the top 10
    full-text hits scores at least 0.6 of it: word search can't tell which server does the task ("Add a product ... to
    the shop database": memory.add_observations, with sqlite close behind). Set after the fact on the 110 demo.rl
    requests of data/keyless-requests.demo.json and data/near-off-requests.demo.json, with weak_match: flagged right
    picks 11 -> 14 of 52, wrong picks 13 -> 18 of 28, off-catalog requests 24 -> 27 of 30. site/find.js does the same."""
    w = words(task)
    if not w or main not in scores or len(w & words(main_text)) / len(w) >= 0.5:
        return False
    return other_server_close(main, scores)


def other_server_close(main, scores):
    """A tool of another server among the top 10 full-text hits scores at least 0.6 of the main tool."""
    server = main.split(".")[0]
    return any(n.split(".")[0] != server and v >= 0.6 * scores[main] for n, v in list(scores.items())[:10])


QUESTION = {"what", "which", "who", "whom", "whose", "how", "when", "where", "why", "is", "are", "was", "were", "do", "doe", "did"}


def action(task):
    """The request's action: its first word that is a verb of contracts.READ_VERBS or WRITE_VERBS ("Commit my staged
    changes" -> commit, "show commit abc123" -> show), words split as contracts.words splits tool names. None for a
    question ("what did I commit yesterday?"): its verb is not an order. site/find.js does the same."""
    import contracts
    w = contracts.words(task or "")
    if (task or "").strip().endswith("?") or (w and w[0] in QUESTION):
        return None
    return next((x for x in w if x in contracts.READ_VERBS or x in contracts.WRITE_VERBS), None)


def order(task):
    """The request's action when it is an order: action() if it is the request's first word ("Merge my branch into main"
    -> merge; "Run a Cypher query" -> None: "query" is a noun there). site/find.js does the same."""
    import contracts
    a = action(task)
    return a if a and contracts.words(task or "")[:1] == [a] else None


def named(task):
    """The request's words that name things the user gave, not what a tool does: capitalized after the first word, or
    inside quotes ("Add the Graph Mug to the shop" -> graph, mug), as words() splits them."""
    caps = [t for t in re.findall(r"[A-Za-z]+", task or "")[1:] if t[0].isupper()]
    quoted = [a or b for a, b in re.findall(r"(?<!\w)'([^']+)'(?!\w)|(?<!\w)\"([^\"]+)\"(?!\w)", task or "")]
    return words(" ".join(caps + quoted))


def rivals(task, main, hits):
    """Keyless: the request's action is a write verb the main tool's name lacks, and tools of the main tool's own
    server among the top 10 hits have it in theirs ("Commit my staged changes": git_diff_staged, with git_commit 3rd):
    those tools, best first. A read verb names no single act (show, get, list, read are used for one another). Set
    after the fact (judge panel 10): on the demo.rl sets of contested(), wrong picks flagged 18 -> 21 of 28, right picks
    14 of 52 and off-catalog 27 of 30 unchanged. site/find.js does the same."""
    import contracts
    a = action(task)
    if a not in contracts.WRITE_VERBS or a in contracts.words(main.split(".", 1)[-1]):
        return []
    server = main.split(".")[0]
    return [h for h in list(hits)[:10] if h != main and h.split(".")[0] == server and a in contracts.words(h.split(".", 1)[-1])]


def off_object(task, main_text, main, scores):
    """Keyless: the main tool shares the request's action but none of the words for what it acts on (the request's
    other words, names left out), and a tool of another server scores close ("Add the Graph Mug to the shop":
    memory.add_observations matches add, and graph only through the product's name): -> those object words. Set after
    seeing that request; it flags nothing more on the demo.rl sets. site/find.js does the same."""
    a = action(task)
    obj = words(task) - {a, (a or "").rstrip("s")} - named(task)
    if a is None or not obj or obj & words(main_text) or main not in scores or not other_server_close(main, scores):
        return set()
    return obj


# Keyless: each tool's words as the full-text index holds them (name words, description, doc2query requests). One
# statement per store (serve.Once keeps its rows per served store); _TEXTS keeps what was computed from those rows.
TEXTS = "MATCH (t:Tool) WHERE $s IS NULL OR t.server IN $s RETURN t.name AS n, t.words AS w, t.description AS d, t.asks AS a"
_TEXTS = {}


def tool_words(db):
    """({tool: its words}, {word: how many tools hold it}) over the tools search can return (words(), as weak_match)."""
    rows = db.execute(TEXTS, {"s": HOST_SERVERS})
    rows = rows if isinstance(rows, list) else list(rows)
    got = _TEXTS.get(id(rows))
    if got is None or got[0] is not rows:
        texts = {r["n"]: words(f"{r['w'] or ''} {r['d'] or ''} {r['a'] or ''}") for r in rows}
        df = {}
        for ws in texts.values():
            for w in ws:
                df[w] = df.get(w, 0) + 1
        while len(_TEXTS) >= 8:  # a plain connection reads new rows each call: keep the last few only
            _TEXTS.pop(next(iter(_TEXTS)))
        got = _TEXTS[id(rows)] = (rows, texts, df)
    return got[1], got[2]


def keyless_main(db, task, scores):
    """Keyless: the main tool among the full-text hits ({name: score}, best first). The top hit, unless a hit among the
    top 10 holds every request word the top hit holds and more (and names the request's order verb, order(), if the top
    hit's name does: "Merge my branch into main" stays git_merge, not a PR tool whose requests say "main"): then, of those, the one whose request words are rarest
    in the catalog (sum of log((N+1)/(df+1))), then the higher score. Full-text scores add up term frequency, so a tool
    that repeats two of the request's words beats one that has all of them ("Show me the schema of my Neo4j database":
    export_to_neo4j_graphrag_pkg_schema says neo4j and schema 5 times each, get_neo4j_schema also says database). Set
    after judge panel 12, post hoc; on data/keyless-requests.demo.json top-1 dev 27 -> 27, test 25 -> 27.
    A read order (its verb in contracts.READ_VERBS) never moves to a hit whose name says it changes state when the top
    hit's doesn't (contracts.mutates_by_name): "Show me the schema of my database" on large.rl stays on describe_table,
    not create_table, whose description says schema and database (judge panel 13, post hoc).
    site/find.js does the same."""
    import contracts
    names = list(scores)
    if not names:
        return None
    texts, df = tool_words(db)
    w, n, a = words(task), len(texts), order(task)
    have = lambda h: w & texts.get(h, set())
    says = lambda h: a in contracts.words(h.split(".", 1)[-1])
    reads = a in contracts.READ_VERBS and not contracts.mutates_by_name(names[0])
    top = have(names[0])
    more = [h for h in names[:10] if have(h) > top and (not says(names[0]) or says(h)) and not (reads and contracts.mutates_by_name(h))]
    if not more:
        return names[0]
    rare = lambda h: round(sum(math.log((n + 1) / (df.get(x, 0) + 1)) for x in sorted(have(h))), 9)
    return min(more, key=lambda h: (-rare(h), -scores[h], names.index(h)))


PARTS = re.compile(r"\s*(?:[,;]|\band then\b|\bthen\b|\band\b)\s+", re.I)


def keyless_actions(db, task, main):
    """Keyless: the request's actions in order when it asks for several ("Create a branch and switch to it"). The
    request split at "and", "then", commas; each part's keyless_main, kept when it changes state (by name:
    contracts.mutates_by_name), holds at least half of the part's words and is not the main tool or in its chain. ->
    [the main tool and the kept tools in the order of their parts] (the main tool at its own part, else first), or []
    when none is kept. The key's per-action mode (decompose.py) asks the LLM instead. site/find.js does the same."""
    import contracts
    parts = [x for x in PARTS.split(task or "") if words(x)]
    if len(parts) < 2:
        return []
    texts, chain = tool_words(db)[0], set(rank_tools(db, [main], 50, {**config(db), "fill": False}))
    seq = []
    for x in parts:
        pick = keyless_main(db, x, search(db, x, scores=True))
        w = words(x)
        if pick == main or (pick and pick not in chain and contracts.mutates_by_name(pick) and 2 * len(w & texts.get(pick, set())) >= len(w)):
            seq.append(pick)
    seq = list(dict.fromkeys(seq if main in seq else [main] + seq))
    return seq if len(seq) > 1 else []


def no_fit(db, task):
    """Keyless: the request's words (names in capitals or quotes left out) when no tool's words hold any of them, as typed,
    sorted ("Book a flight to Berlin" on large.rl: book, flight); else []. Word match then has nothing to go on: find() answers
    [] (no tool fits) instead of a tool that shares only "to" or a city name. site/find.js does the same."""
    w = words(task) - named(task)
    if not w or any(tool_words(db)[1].get(x) for x in w):
        return []
    return sorted({t for t in re.findall(r"[a-z]{3,}", (task or "").lower().replace("_", " ")) if t.rstrip("s") in w})  # as typed


def same_operation(task, main, hits):
    """Keyless: tools of other servers among the top 5 hits whose name says the same operation as the main tool's (its
    name words without its server's words: gitlab.create_branch, github.create_branch, git.git_create_branch), when the
    request names none of those servers ("Create a new branch called feature-x"): the main tool and those tools, in hit
    order; else []. Word search can't tell which server the user means. site/find.js does the same."""
    import contracts
    op = lambda h: set(contracts.words(h.split(".", 1)[-1])) - set(contracts.words(h.split(".")[0]))
    same = [h for h in list(hits)[:5] if h != main and h.split(".")[0] != main.split(".")[0] and op(h) and op(h) == op(main)]
    servers = {w for h in [main] + same for w in contracts.words(h.split(".")[0])}
    return [main] + same if same and not servers & set(contracts.words(task or "")) else []


# the tools that take a tool's result as an argument (parameter edges into it)
TAKES = ("MATCH (t:Tool)-[:DEPENDS_ON {kind: 'parameter'}]->(:Tool {name: $m}) WHERE $s IS NULL OR t.server IN $s "
         "RETURN DISTINCT t.name AS t ORDER BY t")


def generator(db, task, main, hits):
    """Keyless: the request is an order whose verb (its first word) is a write verb, the main tool's name says it changes nothing (a read verb first,
    contracts.mutates_by_name), and tools that change state take its result as an argument (parameter edges): it only
    produces an input for the change ("Create a uniqueness constraint ... in the Neo4j database":
    get_constraints_cypher_queries writes the statement; write_neo4j_cypher and relate.write_cypher run it). -> those
    tools, search hits first (in hit order), then by name; else []. site/find.js does the same."""
    import contracts
    if order(task) not in contracts.WRITE_VERBS or contracts.mutates_by_name(main):
        return []
    hits = list(hits)
    got = [r["t"] for r in db.execute(TAKES, {"m": main, "s": HOST_SERVERS}) if contracts.mutates_by_name(r["t"])]
    got = [t for t in got if not instead(db, task, t)]  # a store fact says it fails on this request (panel 13, post hoc)
    return sorted(got, key=lambda t: (hits.index(t) if t in hits else len(hits), t))


# A store fact on a fix edge (eval/neo4j3_agent.py facts): the edge's target does the source's operation where the source
# was measured to fail, for requests holding one of instead_for's words ('*': any request), with instead_why citing the
# measurement. neo4j3.rl: get_neo4j_schema -> relate.get_schema ('*': no APOC on Relate), write_neo4j_cypher ->
# relate.write_cypher (constraint, index: it refuses schema statements). Unset on every other store.
INSTEAD = """MATCH (:Tool {name: $m})-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE d.instead_for IS NOT NULL
AND ($s IS NULL OR b.server IN $s) RETURN b.name AS b, d.instead_for AS w, d.instead_why AS why ORDER BY b"""
INSTEAD_OF = {}  # the last find()'s swaps: {tool put in: (the picked tool, why)}


def instead(db, task, main):
    """(tool, why): the tool a store fact puts in place of the picked main tool for this request (INSTEAD), else None.
    Set after judge panel 13, post hoc: keyless and with a key, "Show me the schema of my Neo4j database" picked
    get_neo4j_schema and "Create a uniqueness constraint ..." write_neo4j_cypher, the two tools the Neo4j runs measured
    failing on Relate. site/find.js does the same."""
    w = words(task)
    for r in db.execute(INSTEAD, {"m": main, "s": HOST_SERVERS}):
        if "*" in (r["w"] or []) or w & words(" ".join(r["w"] or [])):
            return r["b"], r["why"]
    return None


# Store facts (eval/neo4j3_agent.py facts, from results/schema-probe.json, PREREG "Probe: schema statements on Relate"):
# the schema statements each tool ran on this database ("CREATE INDEX", "SHOW CONSTRAINTS"). Unset on every other store.
RAN = """MATCH (t:Tool) WHERE t.ran_statements IS NOT NULL AND ($s IS NULL OR t.server IN $s)
RETURN t.name AS t, t.ran_statements AS s ORDER BY t"""


def route(db, task, hits=()):
    """The tools measured running the statement a request asks for: it names the statement's object (constraint, index)
    and has a verb of the statement's kind (a write verb: CREATE; a read verb: SHOW; "creating" counts as create), a
    write verb first ("ensure ... by creating a uniqueness constraint, and verify it": the write); in search-hit order;
    else []. A question is not an order. Set after judge panel 14 ("Create an index on Person name" picked
    neo4j-memory.create_entities, "Show me the constraints in my database" sqlite.list_tables); the read side is post
    hoc (PREREG's use rule named the write side: one tool ran it). site/find.js: the stores it loads carry no such facts."""
    import contracts
    many = "how many" in " ".join(str(task or "").lower().split())  # "How many Person nodes ...?" asks for a count
    if (task or "").strip().endswith("?") and not many:
        return []
    verbs = contracts.WRITE_VERBS | contracts.READ_VERBS
    as_verb = lambda x: x if x in verbs else next((v for v in (x[:-3], x[:-3] + "e") if x.endswith("ing") and v in verbs), None)
    said = {v for v in map(as_verb, contracts.words(task or "")) if v} | ({"count"} if many else set())
    stem = lambda s: {x[:-1] if x.endswith("xe") else x for x in words(s)}  # words() keeps "indexe" from "indexes"
    w, hits = stem(task), list(hits)
    rows = [r for r in db.execute(RAN, {"s": HOST_SERVERS}) if {"t", "s"} <= set(r.keys())]
    for kind in [k for k, on in ((contracts.WRITE_VERBS, said & contracts.WRITE_VERBS), (contracts.READ_VERBS, said & contracts.READ_VERBS)) if on]:
        got = [r["t"] for r in rows if any(s.split()[0].lower() in kind and stem(s) - stem(s.split()[0]) <= w for s in r["s"] or [])]
        if got:
            return sorted(got, key=lambda t: (hits.index(t) if t in hits else len(hits), t))
    return []


def put_instead(db, task, mains):
    """The picked main tools with each one a store fact replaces swapped (instead()), in order, without repeats; the swaps
    go to INSTEAD_OF."""
    INSTEAD_OF.clear()
    out = []
    for m in mains:
        got = instead(db, task, m)
        if got:
            INSTEAD_OF[got[0]] = (m, got[1])
        n = got[0] if got else m
        if n not in out:
            out.append(n)
    return out


def by_server(hits, per=3, servers=5, task=None):
    """The search hits grouped by server, best first: up to `per` tools of each of the first `servers` servers. When
    the request's action is a write verb, each server's hits are ordered first by that verb in the tool's name, then
    by whether the name says it changes something (contracts.mutates_by_name), then by score: a write request lists
    the server's write tools ("Add a product ... to the shop database": sqlite's create_table, append_insight and
    write_query, not read_query)."""
    import contracts
    a = action(task) if task else None
    out = {}
    for h in hits:
        s = h.split(".")[0]
        if s in out or len(out) < servers:
            out.setdefault(s, []).append(h)
    if a in contracts.WRITE_VERBS:
        rank = lambda h: (a not in contracts.words(h.split(".", 1)[-1]), not contracts.mutates_by_name(h))
        out = {s: sorted(hs, key=rank) for s, hs in out.items()}
    return {s: hs[:per] for s, hs in out.items()}


def prereqs(db, name, closure="plain", hops=4, task=None, hits=(), optional=None):
    """A tool's prerequisites, nearest first, then reached by more paths. required_tail: beyond the first hop, required
    edges only (the demo store). tier3: edges at least 3 builder graphs agree on first, then the rest (vote_rank.py).
    Suffixes (tldev.py, dev trials): +ask / +hits walk optional edges the request matches first (+ask: a request word
    in the target's name or description or the edge's reason; +hits: the target is among the search hits), then the
    rest; +askdrop / +hitsdrop never follow the unmatched ones; +conv appends the tool's CONVENTION targets last."""
    base, *mods = closure.split("+")
    cond = next((m for m in mods if m.startswith(("ask", "hits"))), None)
    rows = walk(db, name, base, hops, optional=optional)
    if cond:
        req = words(task)
        ok = [f"{r['a']}>{r['b']}" for r in db.execute(
            f"MATCH (:Tool {{name: $n}})-[:DEPENDS_ON*0..{hops - 1}]->(a:Tool)-[r:DEPENDS_ON]->(b:Tool) WHERE NOT r.required "
            "RETURN DISTINCT a.name AS a, b.name AS b, b.description AS d, r.reason AS why", {"n": name})
              if (r["b"] in hits if cond.startswith("hits") else req & words(f"{r['b']} {r['d']} {r['why']}"))]
        first = walk(db, name, base, hops, " AND all(r IN relationships(p) WHERE r.required OR startNode(r).name + '>' + endNode(r).name IN $ok)", ok)
        rows = first if cond.endswith("drop") else first + [n for n in rows if n not in first]
    if "conv" in mods:
        rows += [r["b"] for r in db.execute("MATCH (:Tool {name: $n})-[:CONVENTION]->(b:Tool) RETURN b.name AS b ORDER BY b", {"n": name})
                 if r["b"] not in rows and r["b"] != name]
    return rows


# a walk's order: nearest first, then reached by more paths; tiered (tier3): tools with a path whose every edge has 3+
# builder votes first, ordered by those paths alone, then the rest
ORDER_TIERS = """WITH d, p, $tiered AND all(r IN relationships(p) WHERE r.votes >= 3) AS strong
WITH d, min(CASE WHEN strong THEN length(p) END) AS sh, sum(CASE WHEN strong THEN 1 ELSE 0 END) AS sp,
     min(length(p)) AS h, count(p) AS c
RETURN d.name AS d ORDER BY sh IS NULL, coalesce(sh, h), CASE WHEN sh IS NULL THEN c ELSE sp END DESC, d
"""


# (:Meta).optional: which optional DEPENDS_ON edges a chain follows (required edges always). Unset: all of them.
# "same-server": an optional edge only between two tools of one server, or a fix edge (a step that runs only if its
# check reports a problem). An optional edge to another server's tool says that tool *can* produce an argument (a
# generator, a converter); the agent can write the argument itself, and each such edge pulls in that server's own
# optional subtree (neo4j.rl: the Cypher write tools -> the data-modeling query generators -> their validators,
# converters and file reads filled every write chain to the 15-tool cap).
OPTIONAL_RULES = {None: "", "same-server": "r.required OR r.kind = 'fix' OR a.server = b.server",
                  "required": "r.required OR r.kind = 'fix'"}  # serve.other_servers: another server's tool, its required steps


def path_pattern(closure, hops, optional=None):
    """The quantified path pattern of a walk: the closure is the rule each DEPENDS_ON edge on the path must meet
    (required_tail: every edge after the first is required), optional (OPTIONAL_RULES) one more rule for every edge."""
    edge = {"plain": "", "tier3": " WHERE r.votes >= 3", "min2": " WHERE r.votes >= 2", "tier3min2": " WHERE r.votes >= 3"}
    rest = {"tier3": "plain", "tier3min2": "min2"}.get(closure)  # tier3min2 (tldev.py): edges of a single builder never followed
    rule = OPTIONAL_RULES[optional]
    if rule:  # the same walks, each edge also meeting the rule (a pattern over both ends of the edge)
        cond = {"plain": "", "min2": "r.votes >= 2 AND "}
        if closure == "required_tail":
            return f"((a)-[r:DEPENDS_ON]->(b) WHERE {rule}){{1}}((a2)-[r2:DEPENDS_ON WHERE r2.required]->(b2)){{0,{hops - 1}}}"
        return f"((a)-[r:DEPENDS_ON]->(b) WHERE {cond[rest or closure]}({rule})){{1,{hops}}}"
    if closure == "required_tail":
        return f"-[:DEPENDS_ON]->(:Tool)(()-[r:DEPENDS_ON WHERE r.required]->()){{0,{hops - 1}}}"
    if rest:  # tiers in one walk: tools reached over edges 3+ builders agree on first (by those paths), then the rest
        return f"(()-[r:DEPENDS_ON{edge[rest]}]->()){{1,{hops}}}"
    return f"(()-[r:DEPENDS_ON{edge[closure]}]->()){{1,{hops}}}"


def walk(db, name, closure, hops, extra="", ok=(), optional=None):
    """A tool's prerequisites up to `hops` edges away, nearest first, as one quantified path pattern (path_pattern)."""
    path = path_pattern(closure, hops, optional)
    rest = {"tier3": "plain", "tier3min2": "min2"}.get(closure)
    # a host that runs only some of the graph's servers: no path through a tool it can't call
    return [r["d"] for r in db.execute(f"MATCH p = (t:Tool {{name: $n}}){path}(d:Tool) WHERE d <> t{extra} "
                                       "AND ($s IS NULL OR all(x IN nodes(p) WHERE x.server IN $s)) " + ORDER_TIERS,
                                       {"n": name, "ok": list(ok), "s": HOST_SERVERS, "tiered": bool(rest)})]


def walk_many(db, names, closure, hops, optional=None):
    """walk() for several tools in one statement: {tool: its prerequisites, nearest first}. rank_tools reads the chains
    of all the hits it may need at once instead of one query per hit. A db with a `walks` dict (serve.Once, one
    find_tools call) keeps the chains it read, so a later walk of the same tools runs no statement."""
    path = path_pattern(closure, hops, optional)
    rest = {"tier3": "plain", "tier3min2": "min2"}.get(closure)  # as walk(): then the edges fewer builders agree on
    known = getattr(db, "walks", {}).setdefault((closure, hops, optional, tuple(HOST_SERVERS or ()) or None), {})
    todo = [n for n in dict.fromkeys(names) if n not in known]
    if todo:
        got = {r["n"]: r["pre"] for r in db.execute(
            "UNWIND $ns AS n MATCH (t:Tool {name: n}) CALL (t) { "
            f"OPTIONAL MATCH p = (t){path}(d:Tool) WHERE d <> t AND ($s IS NULL OR all(x IN nodes(p) WHERE x.server IN $s)) "
            + ORDER_TIERS.replace("RETURN d.name AS d", "WITH d").replace(", d\n", ", d.name\n") + " RETURN collect(d.name) AS pre } "
            "RETURN t.name AS n, pre", {"ns": todo, "s": HOST_SERVERS, "tiered": bool(rest)})}
        known.update({n: got.get(n) for n in todo})  # None: no such tool
    return {n: known[n] for n in names if known[n] is not None}


FED_BY = """MATCH (a:Tool)-[f:FEEDS WHERE f.rank = 0]->(b:Tool) WHERE b.name IN $n
RETURN b.name AS b, b.schema AS schema, f.to_param AS param, a.name AS a ORDER BY b, param"""


def fed_by(db, names, hops=3):
    """The best FEEDS source (gaps.py feeds) of each required argument of these tools, then of those sources, nearest
    first: login before the app's tools, the password list before login."""
    out, todo = [], list(names)
    for _ in range(hops):
        rows = [r for r in db.execute(FED_BY, {"n": todo}) if r["param"] in json.loads(r["schema"] or "{}").get("required", [])]
        todo = [a for a in dict.fromkeys(r["a"] for r in rows) if a not in out and a not in names]
        out += todo
    return out


def rank_tools(db, ranking, k=15, cfg=None, task=None):
    """The tools find() returns for a ranking of candidate main tools (best first): each one followed by its
    prerequisites until k tools, or only the first one's chain when the store says fill=false. task: the request text,
    read only by the closures that match optional edges to the request (+ask, +hits)."""
    cfg = cfg or config(db)
    hits = ranking if cfg["fill"] else ranking[:1]
    batch = "+" not in cfg["closure"]  # closures that read the request (+ask, +hits, +conv: dev trials) walk per hit
    pre, out = {}, []
    for i, hit in enumerate(hits):
        if batch and hit not in pre:  # the main tool's chain first; then, in one statement, as many next hits as slots left
            # (walking the first k hits at once read chains the list never reached: reproduce.py 46 s instead of 15 s)
            pre.update(walk_many(db, hits[i:i + (1 if i == 0 else k - len(out))], cfg["closure"], cfg["hops"], cfg.get("optional")))
        chain = pre[hit] if hit in pre else prereqs(db, hit, cfg["closure"], cfg["hops"], task, ranking[:20], cfg.get("optional"))
        if FEEDS:  # then the tools whose results the chain's required arguments come from
            chain = chain + [x for x in fed_by(db, [hit] + chain) if x not in chain and x != hit]
        for n in [hit] + chain:
            if n not in out:
                out.append(n)
            if len(out) == k:
                return out
    return out


def find(db, task, k=15, mode=None, cfg=None, mains=None, none_ok=False):  # product default: 15 tools (K sweep: test complete@15 0.705 vs @10 0.618); evals use K
    """The main tool for a task, then its prerequisites from the graph (nearest first), then the next candidates.
    Stores whose 20 labelled requests chose per-action retrieval (decompose.py choose) use decompose.find instead.
    none_ok: [] when no search hit can do the task: with a key the LLM says so; keyless, when no tool's words hold
    any of the request's words (no_fit)."""
    global PICK_NOTE
    PICK_NOTE = None
    INSTEAD_OF.clear()
    mode = mode or store_mode(db)
    if mode != "graph":
        hits = None
        if none_ok and os.environ.get("OPENAI_API_KEY"):  # the same no-match check on the whole request, then per action
            hits = search(db, task)
            try:
                none = "part" if config(db)["nomatch"] == "any-part" else True
                if not hits:
                    return []
                if pick_main(task, list(hits)[:10], hits, none, server_notes(db, list(hits)[:10])) is None:
                    # the check saw the whole request's 10 nearest tools, which for a request of several parts ("fetch the
                    # CSV and import it into the shop database") can miss every part's tool: ask once more with each
                    # action's main tool among the candidates; still none (book a flight to Paris): no match.
                    # Set after the graph-removed run (24 of 109 find_tools calls answered [], post hoc)
                    import decompose
                    acts = []
                    names = decompose.find(db, task, k, mode, acts, hits)
                    cands = list(dict.fromkeys(acts + list(hits)))[:10]
                    desc = {**hits, **{r["n"]: r["d"] or "" for r in db.execute(
                        "MATCH (t:Tool) WHERE t.name IN $n RETURN t.name AS n, t.description AS d", {"n": acts})}}
                    if not acts or pick_main(task, cands, desc, none, server_notes(db, cands)) is None:
                        return []
                    if mains is not None:
                        mains.extend(acts)
                    return names
            except (Exception, SystemExit) as e:
                print(f"main-tool pick failed ({str(e)[:120]}); no no-match check", file=sys.stderr)
        import decompose
        return decompose.find(db, task, k, mode, mains, hits)  # the same hits: no second embedding call and SEARCH
    hits = search(db, task)
    if not hits:
        return []
    main = next(iter(hits))
    if not os.environ.get("OPENAI_API_KEY"):  # keyless: no tool holds a request word -> no fit; else keyless_main
        if none_ok and no_fit(db, task):
            return []
        main = keyless_main(db, task, search(db, task, scores=True))
    else:
        try:
            none = "part" if none_ok and config(db)["nomatch"] == "any-part" else none_ok
            main = pick_main(task, list(hits)[:10], hits, none, server_notes(db, list(hits)[:10]))
        except (Exception, SystemExit) as e:
            print(f"main-tool pick failed ({str(e)[:120]}); using the top search hit", file=sys.stderr)
            PICK_NOTE = f"the main-tool pick failed ({str(e)[:80]}): the top search hit is the main tool"
        if main is None:
            return []
    main = put_instead(db, task, [main])[0]
    acts = keyless_actions(db, task, main) if mains is not None and not os.environ.get("OPENAI_API_KEY") else []
    if acts:  # several actions: each one's tool is a main tool too, in request order (serve.tool_entries then=True)
        mains.extend(acts)
        return rank_tools(db, [main] + [a for a in acts if a != main] + [h for h in hits if h not in acts], k, cfg, task)
    return rank_tools(db, [main] + [h for h in hits if h != main], k, cfg, task)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.argv[2:] = map(locate, sys.argv[2:])
    cmd = sys.argv[1]
    if cmd in ("index", "find"):
        V = "v5"  # the final builder and closure
    if cmd == "index":  # index <catalog.json> <store.rl> [labels.json]
        index(*sys.argv[2:5])
    elif cmd == "drift":  # drift <catalog.json|servers.json> <store.rl> [--dry-run]
        drift(sys.argv[2], sys.argv[3], "--dry-run" in sys.argv)
    elif cmd == "impact":  # impact <store.rl> <old tools.json> <new tools.json>: exit 1 if a required edge breaks
        sys.exit(impact(*sys.argv[2:5])["exit"])
    elif cmd == "reindex":  # reindex <catalog.json|servers.json> <store.rl>
        reindex(sys.argv[2], sys.argv[3])
    elif cmd == "refine-checks":  # refine-checks <store.rl> [--dry-run] | --selftest
        refine_checks_selftest() if sys.argv[2] == "--selftest" else refine_checks(sys.argv[2], "--dry-run" in sys.argv)
    elif cmd == "find":
        print(find(relate.connect(sys.argv[2], read_only=True), sys.argv[3]))
    elif cmd == "plan":  # plan "<task>" [store.rl] [--mcpfs[=mount]] [--main=server.tool]
        opt = lambda o, empty=None: next((a.partition("=")[2] or empty for a in sys.argv[3:] if a.split("=")[0] == o), None)
        print(plan(sys.argv[2], next((a for a in sys.argv[3:] if not a.startswith("--")), locate("demo.rl")), opt("--mcpfs", "/tmp/mcp"), opt("--main")))
    else:
        {"build": build, "eval": evaluate}[cmd]()
