"""Dev experiment: count how many builder passes propose each edge; keep edges with enough support."""
import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
import json, collections, sys
import relate, split, toolgraph as tg
C = tg.CACHE
ts = tg.tools(); names = [t["name"] for t in ts]
src = collections.defaultdict(set)
for n in names:
    for d in json.load(open(C / f"depv3-{n}.json")): src[(n, d["tool"])].add("row")
    for d in json.load(open(C / f"depv4-{n}.json")): src[(n, d["tool"])].add("refine")
    if (C / f"verv6-{n}.json").exists():
        for d in json.load(open(C / f"verv6-{n}.json")): src[(n, d["tool"])].add("verify")
for f in C.glob("fixv5b-*.json"):
    for d in json.load(open(f)): src[(f.name[7:-5], d["tool"])].add("fix")
for f in C.glob("hubv6-*.json"):
    hub = f.name[6:].rsplit("-", 1)[0]
    for d in json.load(open(f)): src[(d["tool"], hub)].add("hub")
raw = {t["name"]: t for t in json.load(open("data/tl_core_tools.json")) + json.load(open("data/tl_regular_tools.json"))}
gold = {(t, d["name"]) for t in raw for d in raw[t].get("depends_on", [])}
dev, _ = split.split(); rk = tg.rankings(); picks = json.load(open("results/main-pick-dev.json"))
tg.V = "v3"
for name, keep in [("v5 (row|refine|fix)", lambda s: s & {"row", "refine", "fix"}),
                   ("support>=2", lambda s: len(s) >= 2), ("support>=2 or fix", lambda s: len(s) >= 2 or "fix" in s),
                   ("row|fix|(hub&verify)", lambda s: s & {"row", "fix"} or {"hub", "verify"} <= s),
                   ("v5 + hub&verify&refine", lambda s: s & {"row", "refine", "fix"} or {"hub", "verify", "refine"} <= s)]:
    edges = {e for e, s in src.items() if keep(s)}
    store = C / "support.rl"; tg.load(ts, edges, store)
    db = relate.connect(str(store), read_only=True)
    res = []
    for h in (2, 3):
        tg.HOPS = h; c = 0
        for q in dev:
            p = picks[q["user_query"]]; r = rk[q["user_query"]]
            c += set(q["golden_function_names"]) <= set(tg.graph_rank(db, [p] + [x for x in r if x != p]))
        res.append(f"{h}hop {c / len(dev):.3f}")
    db.close()
    print(f"{name:26} edges {len(edges):5} precision {len(edges & gold) / len(edges):.2f} recall {len(edges & gold) / len(gold):.2f}  " + "  ".join(res))
