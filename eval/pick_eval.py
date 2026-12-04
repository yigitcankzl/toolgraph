"""The LLM picks the main tool among the top-10 search hits, then the graph expands it (PREREG "Builder v5").
Picks are saved in results/, so the scores reproduce without a key.

  .venv/bin/python eval/pick_eval.py test stores/toollinkos-v5.rl
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import relate

import split
import toolgraph as tg

tg.V = "v3"
part = sys.argv[1] if len(sys.argv) > 1 else "dev"
qs = split.split()[0 if part == "dev" else 1]
rk = tg.rankings()
desc = {t["name"]: t["description"] for t in tg.tools()}
f = tg.ROOT / f"results/main-pick-{part}.json"
picks = json.load(open(f)) if f.exists() else {}
todo = [q["user_query"] for q in qs if q["user_query"] not in picks]
with ThreadPoolExecutor(8) as pool:  # only runs for queries without a saved pick
    for q, m in zip(todo, pool.map(lambda q: tg.pick_main(q, rk[q][:10], desc), todo)):
        picks[q] = m
json.dump(picks, open(f, "w"))
for store in sys.argv[2:] or ["stores/toollinkos-v5.rl"]:
    db = relate.connect(store, read_only=True)
    for name, order in (("search order", lambda q: rk[q]), ("LLM main first", lambda q: [picks[q]] + [x for x in rk[q] if x != picks[q]])):
        c = r = 0
        for q in qs:
            g = set(tg.graph_rank(db, order(q["user_query"]))); w = set(q["golden_function_names"])
            c += w <= g; r += len(w & g) / len(w)
        print(f"{part} {store} {name:15} complete@10 {c / len(qs):.3f}  recall@10 {r / len(qs):.3f}")
print("main@1 search", sum(rk[q["user_query"]][0] == q["main_golden_function_name"] for q in qs) / len(qs),
      "LLM", sum(picks[q["user_query"]] == q["main_golden_function_name"] for q in qs) / len(qs))
