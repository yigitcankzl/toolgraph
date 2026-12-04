"""One-off backfills for the committed stores, built before index wrote these properties.

source: d.source on the DEPENDS_ON edges of the demo stores. Each store's
build is replayed from the LLM caches only (no API key, no Claude CLI; a cache miss stops it) through the same index
code that now writes the source; an edge gets the replay's source only if the replay has it with the same kind,
required flag and reason, otherwise 'unknown'. Stores that carry a graph type get the current one. The merged
ToolLinkOS graph stores/toollinkos-o5v4.rl gets 'vote' (vote_rank.py writes every edge of it); the other ToolLinkOS stores
are left without a source.

def_hash: t.def_hash on the tools of the demo stores, from catalog.demo.json, for each tool whose stored description,
parameters and input schema are the catalog's (all 43 in every demo store); a tool that differs gets none.

  .venv/bin/python eval/backfill.py source|def_hash
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["OPENAI_API_KEY"] = ""  # set before toolgraph reads .env: api() exits instead of calling the model

import relate

import contracts
import opus_build as ob
import toolgraph as tg

# committed store: (the store name it was built under, which sets its cache keys; labels; first-pass builder)
STORES = {"stores/demo-gptoss.rl": ("demo.rl", None, "llm"), "stores/demo.rl": ("demo-opus.rl", None, "opus"),
          "skills/demo-skills.rl": ("demo-opus.rl", None, "opus"),  # skills.py copied demo.rl, then added skills
          "stores/demo-labelled.rl": ("demo-labelled.rl", "catalogs/labels.demo.json", "llm"),
          "stores/large.rl": ("large.rl", None, "llm", "catalogs/catalog.large.json")}
EDGES = ("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, d.required AS required, "
         "d.reason AS reason, d.source AS source")


def replay(tmp, name, labels, first, cat="catalogs/catalog.demo.json"):
    out = tmp / name
    if not out.exists():
        infer = tg.infer_edges
        if first == "opus":
            ob.index(tg.ROOT / "catalogs/catalog.demo.json", out)  # swaps in Opus' cached first pass
        else:
            tg.index(tg.ROOT / cat, out, labels and tg.ROOT / labels)
        tg.infer_edges = infer
    db = relate.connect(str(out), read_only=True)
    got = {(r["a"], r["b"]): r for r in db.execute(EDGES, {})}
    db.close()
    return got


def source():
    def no_call(*a, **k):
        raise SystemExit("cache miss: this step would call Claude")
    ob.ask = no_call
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        shutil.copytree(tg.CACHE, tmp / "cache", copy_function=os.symlink)  # a cache miss can't write into the real cache
        tg.CACHE = tmp / "cache"
        for store, spec in STORES.items():
            want = replay(tmp, *spec)
            db = relate.connect(str(tg.ROOT / store))
            if list(db.execute("SHOW CURRENT GRAPH TYPE", {}))[0]["specification"].strip("{}\n "):
                db.execute(contracts.GRAPH_TYPE, {})
            rows, src = list(db.execute(EDGES, {})), {}
            for r in rows:
                w = want.get((r["a"], r["b"]))
                src[(r["a"], r["b"])] = w["source"] if w and all(w[k] == r[k] for k in ("kind", "required", "reason")) else "unknown"
            db.execute("UNWIND $e AS e MATCH (:Tool {name: e.a})-[d:DEPENDS_ON]->(:Tool {name: e.b}) SET d.source = e.s",
                       {"e": [{"a": a, "b": b, "s": s} for (a, b), s in src.items()]})
            db.close()
            count = {}
            for s in src.values():
                count[s] = count.get(s, 0) + 1
            print(f"{store}: {len(rows)} edges, " + ", ".join(f"{s} {n}" for s, n in sorted(count.items(), key=lambda x: -x[1])))
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5v4.rl"))  # vote_rank.py wrote every edge of it, with its votes
    n = list(db.execute("MATCH ()-[d:DEPENDS_ON]->() WHERE d.votes IS NOT NULL SET d.source = 'vote' RETURN count(d) AS n", {}))[0]["n"]
    db.close()
    print(f"stores/toollinkos-o5v4.rl: {n} edges, vote {n}")


def def_hash():
    for store, spec in STORES.items():
        cat = {t["name"]: t for t in tg.catalog(tg.ROOT / (spec[3:] or ["catalogs/catalog.demo.json"])[0])}
        db = relate.connect(str(tg.ROOT / store))
        if list(db.execute("SHOW CURRENT GRAPH TYPE", {}))[0]["specification"].strip("{}\n "):
            db.execute(contracts.GRAPH_TYPE, {})
        rows = list(db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d, t.parameters AS p, t.schema AS s", {}))
        same = [r["n"] for r in rows if r["n"] in cat and cat[r["n"]]["description"] == r["d"]
                and json.dumps(cat[r["n"]]["parameters"]) == r["p"] and cat[r["n"]]["input_schema"] == json.loads(r["s"])]
        db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.n}) SET x.def_hash = t.h", {"t": [{"n": n, "h": tg.def_hash(cat[n])} for n in same]})
        db.close()
        print(f"{store}: def_hash on {len(same)} of {len(rows)} tools")


if __name__ == "__main__":
    {"source": source, "def_hash": def_hash}[sys.argv[1]]()
