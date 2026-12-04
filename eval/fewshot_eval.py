"""Few-shot builder check (PREREG "Few-shot"): scores exclude every request whose needed tools include one of the
20 labelled example tools, so no request is scored on labels the builder saw.

  .venv/bin/python eval/fewshot_eval.py dev stores/toollinkos-v3.rl stores/toollinkos-f3.rl
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import sys

import relate

import split
import toolgraph as tg

part, stores = sys.argv[1], sys.argv[2:]
picked = set(tg.examples()[0])  # requests touching any example tool of any compared graph are left out
for tag, ex in (("-f6", lambda: tg.examples(50)), ("-f7r", lambda: tg.examples(40)), ("-f7s", lambda: tg.examples(40, spread=True))):
    if any(tag in x for x in stores):
        picked |= set(ex()[0])
qs = [q for q in split.split()[0 if part == "dev" else 1] if not picked & set(q["golden_function_names"])]
rk = tg.rankings()
f = tg.ROOT / f"results/main-pick-{part}.json"
picks = json.load(open(f)) if f.exists() else {}
print(f"{part}: {len(qs)} requests without example tools")
for store in stores:
    db = relate.connect(str(tg.ROOT / store), read_only=True)
    tg.V = "f5" if "-f" in store else "v5"
    out = []
    for name, first in (("search", lambda q: rk[q][0]), ("LLM pick", lambda q: picks.get(q, rk[q][0]))):
        c = 0
        for q in qs:
            p = first(q["user_query"]); r = rk[q["user_query"]]
            c += set(q["golden_function_names"]) <= set(tg.graph_rank(db, [p] + [x for x in r if x != p]))
        out.append(f"{name} {c / len(qs):.3f}")
    print(f"  {store:20} complete@10  " + "   ".join(out))
