"""Dev trial of decomposition (decompose.py) against the current retrieval, on ToolLinkOS and the bench datasets.

  .venv/bin/python eval/decomp_eval.py dev toollinkos toolsandbox taskbench-huggingface ...
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import random
import sys

import numpy as np
import relate

import bench
import decompose
import split as tl_split
import toolgraph as tg


def layers_fn(db, hops, required=False):
    """required=True (trial 5): follow only edges the builder marked required."""
    where = " AND coalesce(e.required, true)" if required else ""

    def layers(name):
        seen, frontier, out = {name}, [name], []
        for _ in range(hops):
            rows = db.execute("MATCH (t:Tool)-[e:DEPENDS_ON]->(d:Tool) WHERE t.name IN $f" + where +
                              " RETURN DISTINCT d.name AS d ORDER BY d", {"f": frontier})
            frontier = [r["d"] for r in rows if r["d"] not in seen]
            if not frontier:
                break
            seen.update(frontier)
            out.append(frontier)
        return out
    return layers


def setup(name, part):
    """(requests, tool names, tool vectors, descriptions, embedding rankings, main picks, graph store, hops, baseline fn)."""
    if name == "toollinkos":
        ts = tg.tools()
        picked = set(tg.examples(20, 3)[0])
        qs = [q for q in tl_split.split()[0 if part == "dev" else 1] if not picked & set(q["golden_function_names"])]
        qs = random.Random(1).sample(qs, min(300, len(qs))) if part == "dev" else qs
        te = np.array(tg.embed(None, "tools"))
        rk = tg.rankings()
        pk = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
        store, hops = tg.ROOT / "stores/toollinkos-f5e.rl", 4
        tg.V = "f5"

        def base(db, q, k):
            tg.K = k
            p = pk[q["user_query"]]
            out = tg.graph_rank(db, [p] + [x for x in rk[q["user_query"]] if x != p])
            tg.K = 10
            return out
    else:
        ts, allq, gold = bench.data(name)
        rk = bench.rankings(name, ts, allq)
        qs = bench.split(allq)[0 if part == "dev" else 1]
        labelled = set(bench.labels(allq, ts, gold)[0]) if gold else set()
        qs = [q for q in qs if not labelled & set(q["golden_function_names"])]
        qs = random.Random(1).sample(qs, min(300, len(qs))) if part == "dev" else qs
        te = bench.tool_vectors(name, ts)
        pk = bench.picks(name, ts, qs, rk)
        store, hops = tg.ROOT / f"bench/{name}-v5.rl", 2

        def base(db, q, k):
            p = pk[q["user_query"]]
            return bench.graph_rank(db, [p] + [x for x in rk[q["user_query"]] if x != p], hops, k)
    te = te / np.linalg.norm(te, axis=1, keepdims=True)
    return qs, [t["name"] for t in ts], te, {t["name"]: t["description"] for t in ts}, rk, pk, store, hops, base


def main(part, names):
    for name in names:
        qs, names_, te, describe, rk, pk, store, hops, base = setup(name, part)
        sd = decompose.prepare([q["user_query"] for q in qs], names_, te, describe, pk)
        db = relate.connect(str(store), read_only=True)
        layers = layers_fn(db, hops)
        req = layers_fn(db, hops, required=True)
        arms = {"current (one main + closure)": lambda q, k: base(db, q, k),
                "decomposed, no graph": lambda q, k: decompose.rank(sd[q["user_query"]], lambda s: [], rk[q["user_query"]], k),
                "decomposed + graph": lambda q, k: decompose.rank(sd[q["user_query"]], layers, rk[q["user_query"]], k),
                "decomposed, main closure first": lambda q, k: decompose.rank_main_first(sd[q["user_query"]], layers, rk[q["user_query"]], k),
                "trial 3: main closure, seeds": lambda q, k: decompose.rank_seeds_next(sd[q["user_query"]], layers, rk[q["user_query"]], k),
                "trial 4: decompose if 3+ acts": lambda q, k: (decompose.rank_main_first(sd[q["user_query"]], layers, rk[q["user_query"]], k)
                                                              if len(decompose.steps(q["user_query"])) >= 3 else base(db, q, k)),
                "current, required edges only": lambda q, k: decompose.rank_main_first([pk[q["user_query"]]], req, rk[q["user_query"]], k),
                "trial 5: trial 2, required only": lambda q, k: decompose.rank_main_first(sd[q["user_query"]], req, rk[q["user_query"]], k)}
        print(f"{name} {part}: {len(qs)} requests; graph {store.name}; mean actions per request "
              f"{np.mean([len(decompose.steps(q['user_query'])) for q in qs]):.2f}")
        for arm, f in arms.items():
            row = []
            for k in (10, 15):
                got = [f(q, k) for q in qs]
                row.append(sum(set(q["golden_function_names"]) <= set(g) for q, g in zip(qs, got)) / len(qs))
            r10 = sum(len(set(q["golden_function_names"]) & set(f(q, 10))) / len(q["golden_function_names"]) for q in qs) / len(qs)
            print(f"  {arm:30} complete@10 {row[0]:.3f}  complete@15 {row[1]:.3f}  recall@10 {r10:.3f}")
        db.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
