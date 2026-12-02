"""Toolgraph on other benchmarks (PREREG "Generalization"): the same builders and retrieval as on ToolLinkOS, on the
datasets bench_adapters.py writes to data/bench/<name>/.

  .venv/bin/python bench.py toolsandbox build v5      # LLM builds the graph, no labels  -> bench/toolsandbox-v5.rl
  .venv/bin/python bench.py nestful build f5          # + 20 labelled dev tools (needs gold_edges.json)
  .venv/bin/python bench.py toolsandbox eval dev      # embedding vs graphs, complete@10/15, recall@10

Arms: embedding top-K; graph v5 (BUILD_V3 row pass, refine, check -> fix) and f5 (the same + 20 labelled examples, only
dev main tools) with an LLM main pick from the top 20 hits; the benchmark's own graph when it publishes one. Dev/test
split by main tool (seed 5), as on ToolLinkOS. Catalogs over 600 tools: each tool is shown its 40 nearest tools
(embedding) as candidates instead of the whole catalog, and the check -> fix pass is skipped (it lists the catalog).
"""
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import relate

import toolgraph as tg

BIG = 600


def data(name):
    d = tg.ROOT / "data/bench" / name
    ts = json.load(open(d / "catalog.json"))
    qs = json.load(open(d / "instances.json"))
    gold = {tuple(e) for e in json.load(open(d / "gold_edges.json"))} if (d / "gold_edges.json").exists() else None
    return ts, qs, gold


def split(qs):
    mains = sorted({q["main_golden_function_name"] for q in qs})
    random.Random(5).shuffle(mains)
    dev = set(mains[: len(mains) // 2])
    return [q for q in qs if q["main_golden_function_name"] in dev], [q for q in qs if q["main_golden_function_name"] not in dev]


def vectors(name, ts, qs):
    te = np.array(tg.embed([f"{t['name']}: {t['description']}" for t in ts], f"bench-{name}-tools"))
    qe = np.array(tg.embed([q["user_query"] for q in qs], f"bench-{name}-queries"))
    te /= np.linalg.norm(te, axis=1, keepdims=True)
    qe /= np.linalg.norm(qe, axis=1, keepdims=True)
    return te, qe


def rankings(name, ts, qs):
    te, qe = vectors(name, ts, qs)
    names = [t["name"] for t in ts]
    return {q["user_query"]: [names[i] for i in np.argsort(-row)] for q, row in zip(qs, qe @ te.T)}


def picks(name, ts, qs, rk):
    """LLM main pick among the top 20 hits, cached in results/bench/<name>-main-picks.json."""
    f = tg.ROOT / f"results/bench/{name}-main-picks.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    got = json.load(open(f)) if f.exists() else {}
    describe = {t["name"]: t["description"] for t in ts}
    todo = [q["user_query"] for q in qs if q["user_query"] not in got]
    with ThreadPoolExecutor(16) as pool:
        for task, p in zip(todo, pool.map(lambda t: tg.pick_main(t, rk[t][:20], describe), todo)):
            got[task] = p
    json.dump(got, open(f, "w"), indent=0)
    return got


def labels(qs, ts, gold, n=20):
    """n dev main tools with their benchmark labels, as few-shot lines (the labels of every other tool stay hidden)."""
    dev = split(qs)[0]
    mains = sorted({q["main_golden_function_name"] for q in dev})
    picked = random.Random(3).sample(mains, min(n, len(mains)))
    need = {}
    for a, b in gold:
        need.setdefault(a, []).append(b)
    return picked, "\n".join(f"- {m}: " + (", ".join(need.get(m, [])) or "none") for m in picked)


def infer(ts, prompt, prefix, catalog_of):
    """toolgraph.infer_edges with a per-tool candidate list (the whole catalog for small catalogs)."""
    names = {t["name"] for t in ts}

    def deps(t):
        f = tg.CACHE / f"{prefix}-{t['name'].replace('/', '_')}.json"
        if f.exists():
            return json.load(open(f))
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [
            {"role": "user", "content": prompt.format(tool=json.dumps(t), catalog=catalog_of(t))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("depends_on", [])
        except Exception:
            got = []
        got = [d if isinstance(d, dict) else {"tool": d} for d in got]
        got = [{"tool": d["tool"], "kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or ""}
               for d in got if d.get("tool") in names and d.get("tool") != t["name"]]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(16) as pool:
        return {(t["name"], d["tool"]): d for t, ds in zip(ts, pool.map(deps, ts)) for d in ds}


def build(name, arm):
    ts, qs, gold = data(name)
    store = tg.ROOT / f"bench/{name}-{arm}.rl"
    store.parent.mkdir(exist_ok=True)
    line = lambda t: f"- {t['name']}: {t['description'][:110]}"
    if len(ts) > BIG:
        te, _ = vectors(name, ts, qs[:1])
        near = np.argsort(-(te @ te.T), axis=1)[:, 1:41]
        idx = {t["name"]: i for i, t in enumerate(ts)}
        catalog_of = lambda t: "\n".join(line(ts[j]) for j in near[idx[t["name"]]])
    else:
        whole = "\n".join(map(line, ts))
        catalog_of = lambda t: whole
    prompt = tg.BUILD_V3
    if arm == "f5":
        shots = labels(qs, ts, gold)[1].replace("{", "{{").replace("}", "}}")
        prompt = tg.BUILD_FEW.replace("{examples}", shots)
    edges = infer(ts, prompt, f"bench-{name}-{arm}", catalog_of)
    tg.load(ts, edges, store)
    tg.add_vectors(store, ts, vectors(name, ts, qs[:1])[0].tolist())
    edges = tg.refine(ts, edges, store, f"bench-{name}-{arm}r")
    if len(ts) <= BIG:
        edges = tg.fixes(ts, edges, f"bench-{name}-{arm}f")
    tg.load(ts, edges, store)
    if gold:
        e = set(edges)
        print(f"{name} {arm}: {len(e)} edges, gold {len(gold)}, precision {len(e & gold) / max(1, len(e)):.2f}, "
              f"recall {len(e & gold) / len(gold):.2f}")
    else:
        print(f"{name} {arm}: {len(edges)} edges (no published graph to compare)")


def evaluate(name, part):
    ts, qs, gold = data(name)
    rk = rankings(name, ts, qs)
    qs = split(qs)[0 if part == "dev" else 1]
    pk = picks(name, ts, qs, rk)
    labelled = set(labels(data(name)[1], ts, gold)[0]) if gold else set()
    arms = [("embedding", None, None)]
    for arm, v in (("v5", "v5"), ("f5", "f5")):
        if (tg.ROOT / f"bench/{name}-{arm}.rl").exists():
            arms.append((f"graph {arm}", tg.ROOT / f"bench/{name}-{arm}.rl", v))
    if gold:
        g = tg.CACHE / f"bench-{name}-gold.rl"
        tg.load(ts, {e: {} for e in gold}, g)
        arms.append(("benchmark's graph", g, "f5"))
    keep = [q for q in qs if not labelled & set(q["golden_function_names"])] if any(a[0] == "graph f5" for a in arms) else qs
    print(f"{name} {part}: {len(keep)} requests" + (f" (left out: {len(qs) - len(keep)} touching the 20 labelled tools)"
                                                    if len(keep) < len(qs) else ""))
    print(f"  {'arm':20} complete@10  complete@15  recall@10")
    for label, store, v in arms:
        db = store and relate.connect(str(store), read_only=True)
        tg.V = v or "v1"
        row = []
        for k in (10, 15):
            tg.K = k
            got = [tg.graph_rank(db, [pk[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != pk[q["user_query"]]])
                   if db else rk[q["user_query"]][:k] for q in keep]
            row.append((sum(set(q["golden_function_names"]) <= set(g) for q, g in zip(keep, got)) / len(keep),
                        sum(len(set(q["golden_function_names"]) & set(g)) / len(q["golden_function_names"]) for q, g in zip(keep, got)) / len(keep)))
        tg.K = 10
        print(f"  {label:20} {row[0][0]:11.3f}  {row[1][0]:11.3f}  {row[0][1]:9.3f}")
        if db:
            db.close()


if __name__ == "__main__":
    name, cmd, what = sys.argv[1:4]
    build(name, what) if cmd == "build" else evaluate(name, what)
