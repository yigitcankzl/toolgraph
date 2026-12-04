"""complete@K for K = 5..30 (PREREG "K sweep"). No API key needed.

  .venv/bin/python eval/ksweep.py test
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import sys
import json, relate, split, toolgraph as tg
part = sys.argv[1]
picked = set(tg.examples(20, 3)[0])
qs = [q for q in split.split()[0 if part == "dev" else 1] if part == "test" or not picked & set(q["golden_function_names"])]
rk = tg.rankings(); picks = {**json.load(open("results/main-pick-dev.json")), **json.load(open("results/main-pick-test.json"))}
gold = tg.CACHE / "gold.rl"
if not gold.exists(): tg.load(tg.tools(), {e: {} for e in tg.gold_edges()}, gold)
print(part, len(qs), "requests; complete@K for K =", [5, 10, 15, 20, 30])
for name, store, v in [("embedding", None, None), ("v5 no labels", "stores/toollinkos-v5.rl", "v5"), ("f5e 20 labels", "stores/toollinkos-f5e.rl", "f5"), ("hand-made", str(gold), "f5")]:
    db = store and relate.connect(store, read_only=True); tg.V = v or "v1"; row = []
    for K in (5, 10, 15, 20, 30):
        tg.K = K
        c = sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, [picks[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != picks[q["user_query"]]]) if db else rk[q["user_query"]][:K]) for q in qs)
        row.append(f"{c/len(qs):.3f}")
    print(f"  {name:15}", "  ".join(row))
