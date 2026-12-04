"""How much each labelled tool buys (PREREG "Label curve"). Builder gpt-oss, f5 recipe; more labels = the union of graphs
built from different sets of 20 labelled tools. No API key needed once the stores exist.

  .venv/bin/python eval/curve_eval.py
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json

import relate

import split
import toolgraph as tg
import union_eval as ue

RAWDEPS = {t["name"]: [d["name"] for d in t.get("depends_on", [])]
           for t in json.load(open(tg.ROOT / "data/tl_core_tools.json")) + json.load(open(tg.ROOT / "data/tl_regular_tools.json"))}
POINTS = [("v5", lambda: []), ("f5n10", lambda: tg.examples(10, 3)[0]), ("f5", lambda: tg.examples(20, 3)[0]),
          ("f5+f5b", lambda: tg.examples(20, 3)[0] + tg.examples(20, 4)[0]),
          ("f5+f5b+f5s5+f5s6", lambda: sum((tg.examples(20, s)[0] for s in (3, 4, 5, 6)), []))]
COMMITTEE = [("f5", 3), ("f5b", 4), ("f5s5", 5), ("f5s6", 6), ("f5qbc", None)]


def store(spec, labelled=()):
    """Union of the graphs in spec; with labelled tools, their prerequisites come from the labels instead."""
    edges = {}
    for p in spec.split("+"):
        edges.update({e: m for e, m in ue.edges(p).items() if e not in edges})
    edges = {(a, b): m for (a, b), m in edges.items() if a not in labelled}
    edges.update({(a, b): {"kind": "label", "required": True, "reason": "hand label"} for a in labelled for b in RAWDEPS[a]})
    path = tg.CACHE / f"curve-{spec}-{len(labelled)}.rl"
    tg.load(tg.tools(), edges, path)
    return path


def complete(path, qs, picks, rk):
    db = relate.connect(str(path), read_only=True)
    c = sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, [picks[q["user_query"]]] + [
        x for x in rk[q["user_query"]] if x != picks[q["user_query"]]])) for q in qs)
    db.close()
    return c / len(qs)


def main():
    tg.V = "f5"
    rk = tg.rankings()
    picks = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    every = set(POINTS[-1][1]()) | set(tg.qbc_pick())
    dev = [q for q in split.split()[0] if not every & set(q["golden_function_names"])]
    test = split.split()[1]
    print(f"Label curve. dev: {len(dev)} requests touching none of the {len(every)} labelled tools; test: all {len(test)}, "
          "labelled tools' prerequisites taken from their labels")
    for spec, lab in POINTS:
        labelled = sorted(set(lab()))
        tg.V = "v5" if spec == "v5" else "f5"  # each graph with its own closure (v5: 2 hops, few-shot graphs: 4)
        print(f"  {len(labelled):3} labels  {spec:18} dev {complete(store(spec), dev, picks, rk):.3f}   "
              f"test {complete(store(spec, labelled), test, picks, rk):.3f}")
    tg.V = "f5"
    print("Which 20 to label (same dev requests): four random sets vs query by committee")
    for spec, seed in COMMITTEE:
        print(f"  {spec:6} {'random seed ' + str(seed) if seed else 'committee':14} dev {complete(store(spec), dev, picks, rk):.3f}")


if __name__ == "__main__":
    main()
