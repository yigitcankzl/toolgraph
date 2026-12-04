"""Dev experiment: keep the edges that at least k of several few-shot graphs agree on."""
import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
import collections, json, sys
import relate, split, toolgraph as tg
part = sys.argv[1] if len(sys.argv) > 1 else "dev"
stores = ["stores/toollinkos-f5.rl", "stores/toollinkos-f7r.rl", "stores/toollinkos-f7s.rl"]
picked = set(tg.examples()[0]) | set(tg.examples(40)[0]) | set(tg.examples(40, spread=True)[0])
qs = [q for q in split.split()[0 if part == "dev" else 1] if not picked & set(q["golden_function_names"])]
rk = tg.rankings(); picks = json.load(open(f"results/main-pick-{part}.json"))
raw = {t["name"]: t for t in json.load(open("data/tl_core_tools.json")) + json.load(open("data/tl_regular_tools.json"))}
gold = {(t, d["name"]) for t in raw for d in raw[t].get("depends_on", [])}
votes, meta = collections.Counter(), {}
for s in stores:
    db = relate.connect(s, read_only=True)
    for r in db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, d.required AS required, d.reason AS reason", {}):
        votes[(r["a"], r["b"])] += 1; meta.setdefault((r["a"], r["b"]), {k: r[k] for k in ("kind", "required", "reason")})
    db.close()
tg.V = "f5"
for k in (1, 2, 3):
    edges = {e: meta[e] for e, v in votes.items() if v >= k}
    st = tg.CACHE / f"vote{k}.rl"; tg.load(tg.tools(), edges, st)
    db = relate.connect(str(st), read_only=True); c = 0
    for q in qs:
        p = picks[q["user_query"]]; r = rk[q["user_query"]]
        c += set(q["golden_function_names"]) <= set(tg.graph_rank(db, [p] + [x for x in r if x != p]))
    db.close(); e = set(edges)
    print(f"{part} ({len(qs)}) votes>={k}: edges {len(e)} P {len(e & gold) / len(e):.2f} R {len(e & gold) / len(gold):.2f}  complete@10 {c / len(qs):.3f}")
