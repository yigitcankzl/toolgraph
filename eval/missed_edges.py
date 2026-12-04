"""Where the 15-tool gap to the hand-made graph comes from (dev only, no API calls): for dev requests (without the
20 labelled tools) that graph f5e does not complete at K=15, which needed tools are missing, how the dataset links
them to the chain (dependence type), and whether a per-request pass could see them (in the embedding top 20 / among
the common optional prerequisites).

  .venv/bin/python eval/missed_edges.py [store.rl]   # default stores/toollinkos-f5e.rl
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import collections
import json
import sys

import relate

import split
import toolgraph as tg

raw = json.load(open(tg.ROOT / "data/tl_core_tools.json")) + json.load(open(tg.ROOT / "data/tl_regular_tools.json"))
dtype = {(t["name"], d["name"]): d["dependence_type"] for t in raw for d in t.get("depends_on", [])}
picked = set(tg.examples(20, 3)[0])
dev = [q for q in split.split()[0] if not picked & set(q["golden_function_names"])]
rk = tg.rankings()
pk = json.load(open(tg.ROOT / "results/main-pick-dev.json"))
tg.V, tg.K = "f5", 15
db = relate.connect(str(tg.ROOT / (sys.argv[1] if len(sys.argv) > 1 else "stores/toollinkos-f5e.rl")), read_only=True)

# how often each tool is an optional (INDIRECTLY) prerequisite in the dataset: the "common optional" pool
opt = collections.Counter(b for (a, b), t in dtype.items() if "INDIRECTLY" in t)
pool = {n for n, c in opt.most_common(15)}

fail, why, types, missing, seen20, inpool = 0, collections.Counter(), collections.Counter(), collections.Counter(), 0, 0
nmiss = 0
for q in dev:
    p = pk[q["user_query"]]
    got = set(tg.graph_rank(db, [p] + [x for x in rk[q["user_query"]] if x != p]))
    need = set(q["golden_function_names"])
    if need <= got:
        continue
    fail += 1
    if p != q["main_golden_function_name"]:
        why["wrong main"] += 1
        continue
    closure = set(tg.closure(db, p)) | {p}
    why["needed tool not in closure" if need - closure else "closure longer than 15"] += 1
    for m in need - got:
        nmiss += 1
        missing[m] += 1
        # the dataset edge that brings m into this chain (from any chain tool to m)
        t = [dtype[(a, m)] for a in sorted(need) if (a, m) in dtype]  # sorted: the same edge type on every run
        types[t[0] if t else "no direct edge"] += 1
        seen20 += m in rk[q["user_query"]][:20]
        inpool += m in pool

print(f"dev requests {len(dev)}, not complete at 15: {fail}; {dict(why)}")
print(f"missing tools (right main tool): {nmiss}; by dataset edge type: {dict(types.most_common())}")
print(f"  in the request's embedding top 20: {seen20} ({seen20 / max(1, nmiss):.0%}); "
      f"among the 15 most common optional prerequisites: {inpool} ({inpool / max(1, nmiss):.0%})")
print("most often missing:", missing.most_common(15))
print("15 most common optional prerequisites:", sorted(pool))
