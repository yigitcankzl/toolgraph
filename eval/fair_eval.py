"""The metrics the ToolLinkOS paper (Graph RAG-Tool Fusion, arXiv 2502.07223) reports, mAP@10 and recall@10, next to
complete@10 (COLT's COMP@10), on all 1569 queries and on the held-out test split. No API key needed.

  .venv/bin/python eval/fair_eval.py
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json

import relate

import split
import toolgraph as tg


def ap(lst, want):
    hits, s = 0, 0.0
    for i, x in enumerate(lst, 1):
        if x in want:
            hits += 1
            s += hits / i
    return s / min(len(want), tg.K)


def main():
    rk = tg.rankings()
    picks = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    gold = tg.CACHE / "gold.rl"
    tg.load(tg.tools(), {e: {} for e in tg.gold_edges()}, gold)
    arms = [("embedding top-10", None, None), ("graph v5, no labels", "stores/toollinkos-v5.rl", "v5"),
            ("graph f5e, 20 labels", "stores/toollinkos-f5e.rl", "f5"), ("dataset's hand-made graph", gold, "f5")]
    parts = {"all 1569": json.load(open(tg.ROOT / "data/tl_instances.json")), "test 786": split.split()[1]}
    print(f"{'':28}" + "".join(f"{p:>30}" for p in parts))
    print(f"{'':28}" + "   complete   recall   mAP@10" * len(parts))
    for name, store, v in arms:
        db = store and relate.connect(str(tg.ROOT / store if isinstance(store, str) else store), read_only=True)
        tg.V = v or "v1"
        row = ""
        for qs in parts.values():
            c = r = m = 0.0
            for q in qs:
                p = picks[q["user_query"]]
                lst = tg.graph_rank(db, [p] + [x for x in rk[q["user_query"]] if x != p]) if db else rk[q["user_query"]][:tg.K]
                want = set(q["golden_function_names"])
                c += want <= set(lst)
                r += len(want & set(lst)) / len(want)
                m += ap(lst, want)
            n = len(qs)
            row += f"   {c / n:8.3f} {r / n:8.3f} {m / n:8.3f}"
        print(f"{name:28}{row}")


if __name__ == "__main__":
    assert ap(["a", "x", "b"], {"a", "b"}) == (1 + 2 / 3) / 2
    main()
