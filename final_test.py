"""One-time test-split report (PREREG amendment 1): embedding vs v1 graph (as pre-registered) vs final v2 graph."""
import importlib
import os

import numpy as np
import relate

import split


def run(builder, store):
    os.environ["BUILDER"] = builder
    import toolgraph as tg
    importlib.reload(tg)
    qs = split.split()[1]
    import json
    allq = json.load(open(tg.ROOT / "data/tl_instances.json"))
    pos = {q["user_query"]: i for i, q in enumerate(allq)}
    ts = tg.tools()
    te = np.array(tg.embed(None, "tools")); te /= np.linalg.norm(te, axis=1, keepdims=True)
    qe = np.array(tg.embed(None, "queries")); qe /= np.linalg.norm(qe, axis=1, keepdims=True)
    db = relate.connect(str(tg.ROOT / store), read_only=True) if store else None
    c = r = 0.0
    for q in qs:
        ranking = [ts[i]["name"] for i in np.argsort(-(qe[pos[q["user_query"]]] @ te.T))]
        got = ranking[:tg.K] if db is None else tg.graph_rank(db, ranking)
        want = set(q["golden_function_names"]); hit = len(want & set(got))
        c += hit == len(want); r += hit / len(want)
    return c / len(qs), r / len(qs), len(qs)


for name, b, store in (("embedding top-10", "v1", None), ("graph v1", "v1", "toollinkos.rl"), ("graph v2", "v2", "toollinkos-v2.rl"),
                       ("graph final (v3)", "v3", "toollinkos-v3.rl")):
    c, r, n = run(b, store)
    print(f"test ({n} queries) {name:18} complete@10 {c:.3f}  recall@10 {r:.3f}")
