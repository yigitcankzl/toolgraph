"""Score retrieval arms on the dev or test split (PREREG amendment 1).

  .venv/bin/python evalsplit.py dev
"""
import json
import sys

import numpy as np
import relate

import split
import toolgraph as tg


def main(part, graphs=("toollinkos.rl", "toollinkos-v2.rl"), seeds=(0, 1, 2)):
    qs = split.split()[0 if part == "dev" else 1]
    ts = tg.tools()
    allq = json.load(open(tg.ROOT / "data/tl_instances.json"))
    pos = {q["user_query"]: i for i, q in enumerate(allq)}
    te = np.array(tg.embed(None, "tools")); te /= np.linalg.norm(te, axis=1, keepdims=True)
    qe = np.array(tg.embed(None, "queries")); qe /= np.linalg.norm(qe, axis=1, keepdims=True)
    rank = {q["user_query"]: [ts[i]["name"] for i in np.argsort(-(qe[pos[q["user_query"]]] @ te.T))] for q in qs}
    arms = {"embedding": lambda r, db, s: r[:tg.K]}
    dbs = {g: relate.connect(str(tg.ROOT / g), read_only=True) for g in graphs if (tg.ROOT / g).exists()}
    rows = [("embedding", None, 0)] + [(f"{g} seeds_first={s}", g, s) for g in dbs for s in seeds]
    for name, g, s in rows:
        c = r = 0.0
        for q in qs:
            got = rank[q["user_query"]][:tg.K] if g is None else tg.graph_rank(dbs[g], rank[q["user_query"]], s)
            want = set(q["golden_function_names"])
            hit = len(want & set(got))
            c += hit == len(want)
            r += hit / len(want)
        print(f"{part} {name:36} complete@10 {c / len(qs):.3f}  recall@10 {r / len(qs):.3f}")


if __name__ == "__main__":
    main(sys.argv[1])
