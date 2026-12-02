"""Tool graph: an LLM reads plain tool definitions and writes their dependencies into Relate; retrieval follows them.

  .venv/bin/python toolgraph.py build      # LLM builds the dependency graph -> toollinkos.rl (no dataset labels)
  .venv/bin/python toolgraph.py eval       # embedding top-10 vs auto graph vs gold graph on all queries
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
STORE = ROOT / "toollinkos.rl"
K = 10
V = os.environ.get("BUILDER", "v1")  # v1: first builder (pre-registered run); v2: dev-split improvement
STORE = ROOT / ("toollinkos.rl" if V == "v1" else f"toollinkos-{V}.rl")
PREFIX = "dep" if V == "v1" else f"dep{V}"
REQUIRED_ONLY = os.environ.get("REQUIRED_ONLY") == "1"


def api(path, body):
    req = urllib.request.Request(os.environ["OPENAI_API_BASE"].rstrip("/") + path, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r)
        except Exception:
            if attempt == 4:
                raise
            import time; time.sleep(5 * (attempt + 1))


def tools():
    """Plain definitions only: the dataset's depends_on labels and core/regular flag are dropped here."""
    raw = json.load(open(ROOT / "data/tl_core_tools.json")) + json.load(open(ROOT / "data/tl_regular_tools.json"))
    return [{"name": t["name"], "description": t["description"],
             "parameters": [{k: p.get(k) for k in ("name", "type", "description")} for p in t.get("parameters", [])]}
            for t in raw]


def gold_edges():
    raw = json.load(open(ROOT / "data/tl_core_tools.json")) + json.load(open(ROOT / "data/tl_regular_tools.json"))
    return {(t["name"], d["name"]) for t in raw for d in t.get("depends_on", [])}


def embed(texts, name):
    f = CACHE / f"emb-{name}.json"
    if f.exists():
        return json.load(open(f))
    out = []
    for i in range(0, len(texts), 64):
        out += [d["embedding"] for d in api("/embeddings", {"model": "qwen3-embedding-8b", "input": texts[i:i + 64]})["data"]]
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


def infer_edges(ts, prompt, prefix):
    """Ask the LLM, tool by tool, which catalog tools must run first. Cached per tool."""
    names = {t["name"] for t in ts}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
    CACHE.mkdir(exist_ok=True)

    def deps(t):
        f = CACHE / f"{prefix}-{t['name']}.json"
        if f.exists():
            return json.load(open(f))
        text = api("/chat/completions", {"model": "gpt-oss-120b", "temperature": 0, "messages": [
            {"role": "user", "content": prompt.format(tool=json.dumps(t), catalog=catalog)}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("depends_on", [])
        except Exception:
            got = []
        got = [d if isinstance(d, dict) else {"tool": d} for d in got]
        got = [{"tool": d["tool"], "kind": d.get("kind"), "required": d.get("required") is not False,
                "reason": d.get("reason") or ""} for d in got if d.get("tool") in names and d.get("tool") != t["name"]]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(8) as pool:
        return {(t["name"], d["tool"] if isinstance(d, dict) else d): (d if isinstance(d, dict) else {})
                for t, ds in zip(ts, pool.map(deps, ts)) for d in ds}


def build():
    ts = tools()
    edges = infer_edges(ts, {"v1": BUILD, "v2": BUILD_V2, "v3": BUILD_V3}[V], PREFIX)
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
    meta = edges if isinstance(edges, dict) else {}
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) "
               "CREATE (a)-[:DEPENDS_ON {kind: e.kind, required: e.required, reason: e.reason}]->(b)",
               {"e": [{"a": a, "b": b, "kind": meta.get((a, b), {}).get("kind"),
                       "required": meta.get((a, b), {}).get("required", True),
                       "reason": meta.get((a, b), {}).get("reason", "")} for a, b in edges]})
    db.close()


def closure(db, name):
    """Prerequisites in breadth-first order (nearest first)."""
    if V == "v1":  # the pre-registered first run, kept as it was
        rows = db.execute("MATCH p = (t:Tool {name: $n})-[:DEPENDS_ON*1..4]->(d:Tool) "
                          "RETURN d.name AS d, min(length(p)) AS hops ORDER BY hops, d", {"n": name})
    elif REQUIRED_ONLY:
        rows = db.execute("MATCH p = (t:Tool {name: $n})-[:DEPENDS_ON*1..2]->(d:Tool) "
                          "WHERE all(r IN relationships(p) WHERE r.required) "
                          "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths "
                          "ORDER BY hops, paths DESC, d", {"n": name})
    else:  # chosen on the dev split: two hops, prerequisites reached by more paths first
        rows = db.execute("MATCH p = (t:Tool {name: $n})-[:DEPENDS_ON*1..2]->(d:Tool) "
                          "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths "
                          "ORDER BY hops, paths DESC, d", {"n": name})
    return [r["d"] for r in rows]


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


def index(catalog_path, store_path):
    """Any MCP catalog (from mcp_tools.py) -> Relate store with tools, dependencies and a vector index."""
    ts = [{**t, "name": f"{t['server']}.{t['name']}"} for t in json.load(open(catalog_path))]
    store = Path(store_path)
    edges = infer_edges(ts, BUILD_V3, f"idx3-{store.stem}")
    embs = embed([f"{t['name']}: {t['description']}" for t in ts], f"idx-{store.stem}")
    load(ts, edges, store)
    db = relate.connect(str(store))
    db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.name}) SET x.server = t.server, x.emb = t.emb, x.schema = t.schema",
               {"t": [{"name": t["name"], "server": t["server"], "emb": e, "schema": json.dumps(t.get("input_schema") or {})}
                      for t, e in zip(ts, embs)]})
    db.execute("CREATE VECTOR INDEX tool_emb IF NOT EXISTS FOR (t:Tool) ON t.emb OPTIONS {indexConfig: "
               f"{{`vector.dimensions`: {len(embs[0])}, `vector.similarity_function`: 'cosine'}}}}", {})
    db.close()
    print(f"{len(ts)} tools, {len(edges)} dependencies -> {store}")


def find(db, task, k=K):
    """Tools for a task: vector hits from Relate, each followed by its prerequisites from the graph."""
    q = api("/embeddings", {"model": "qwen3-embedding-8b", "input": [task]})["data"][0]["embedding"]
    hits = [r["n"] for r in db.execute("CALL db.index.vector.queryNodes('tool_emb', 20, $q) YIELD node "
                                       "RETURN node.name AS n", {"q": q})]
    return graph_rank(db, hits)[:k]


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd in ("index", "find"):
        V = "v2"  # the final builder and closure
    if cmd == "index":
        index(sys.argv[2], sys.argv[3])
    elif cmd == "find":
        print(find(relate.connect(sys.argv[2], read_only=True), sys.argv[3]))
    else:
        {"build": build, "eval": evaluate}[cmd]()
