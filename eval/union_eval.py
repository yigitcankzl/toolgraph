"""Score graphs and unions of graphs (an edge is kept if any graph has it). Requests whose needed tools include a
labelled example tool of ANY listed graph are left out.

  .venv/bin/python eval/union_eval.py dev f5 f5+f5q f5+f5b
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import sys

import relate

import split
import toolgraph as tg

LABELS = {"f5": lambda: tg.examples(20, 3), "f5q": lambda: tg.examples(20, 3), "f5g": lambda: tg.examples(20, 3), "f5d": lambda: tg.examples(20, 3), "f5b": lambda: tg.examples(20, 4), "f5e": lambda: tg.examples(20, 3), "f8": lambda: tg.examples(20, 3), "f8q": lambda: tg.examples(20, 3), "f5n10": lambda: tg.examples(10, 3), "f5s5": lambda: tg.examples(20, 5), "f5s6": lambda: tg.examples(20, 6), "f5qbc": lambda: tg.examples(20, picked=tg.qbc_pick()), "p9": lambda: tg.examples(20, 3), "p9q": lambda: tg.examples(20, 3),
          "f5e40": lambda: (tg.examples(20, 3)[0] + tg.examples(20, 4)[0],),
          "f7r": lambda: tg.examples(40), "f7s": lambda: tg.examples(40, spread=True)}


def edges(name):
    db = relate.connect(str(tg.ROOT / f"stores/toollinkos-{name}.rl"), read_only=True)
    out = {(r["a"], r["b"]): {k: r[k] for k in ("kind", "required", "reason")} for r in db.execute(
        "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, d.required AS required, "
        "d.reason AS reason", {})}
    db.close()
    return out


def union_store(spec):
    """'f5+f5q' -> path of a store holding the union of their edges."""
    parts = spec.split("+")
    if len(parts) == 1:
        return tg.ROOT / f"stores/toollinkos-{spec}.rl"
    merged = {}
    for p in parts:
        merged.update({e: m for e, m in edges(p).items() if e not in merged})
    store = tg.CACHE / f"union-{spec}.rl"
    tg.load(tg.tools(), merged, store)
    return store


if __name__ == "__main__":
    part, specs = sys.argv[1], sys.argv[2:]
    picked = set().union(*(set(LABELS[p]()[0]) for s in specs for p in s.split("+")))
    qs = [q for q in split.split()[0 if part == "dev" else 1] if not picked & set(q["golden_function_names"])]
    rk = tg.rankings()
    picks = json.load(open(tg.ROOT / f"results/main-pick-{part}.json"))
    tg.V = "f5"
    print(f"{part}: {len(qs)} requests without any example tool ({len(picked)} labelled tools)")
    for spec in specs:
        db = relate.connect(str(union_store(spec)), read_only=True)
        c = sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, [picks[q["user_query"]]] + [
            x for x in rk[q["user_query"]] if x != picks[q["user_query"]]])) for q in qs)
        n_labels = len(set().union(*(set(LABELS[p]()[0]) for p in spec.split("+"))))
        print(f"  {spec:12} labels {n_labels:3}  complete@10 {c / len(qs):.3f}")
        db.close()
