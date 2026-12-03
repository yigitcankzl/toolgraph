"""Ranking trials on the dev split (PREREG "Ranking settings: conventions and request-conditional optional edges").
No API calls: saved embedding rankings and main picks; every arm runs toolgraph.rank_tools with a config, as the MCP
server would. The dataset labels are used for scoring and for the failure analysis only.

  .venv/bin/python tldev.py why      # failure analysis, o5v4 tier3 and o5e plain
  .venv/bin/python tldev.py trials   # every variant, complete@10 / @15
"""
import collections
import json
import sys

import relate

import split
import toolgraph as tg

PICKED = set(tg.examples(20, 3)[0])
DEV = [q for q in split.split()[0] if not PICKED & set(q["golden_function_names"])]
RK = tg.rankings()
PK = json.load(open(tg.ROOT / "results/main-pick-dev.json"))
STORES = {"o5v4": "stores/toollinkos-o5v4.rl", "o5e": "stores/toollinkos-o5e.rl"}
RAW = json.load(open(tg.ROOT / "data/tl_core_tools.json")) + json.load(open(tg.ROOT / "data/tl_regular_tools.json"))
GOLD = {t["name"]: {d["name"]: d["dependence_type"] for d in t.get("depends_on", [])} for t in RAW}  # diagnosis only
CORE = {t["name"] for t in RAW if t["func_type"] == "core"}


def ranking(q):
    p = PK[q["user_query"]]
    return [p] + [x for x in RK[q["user_query"]] if x != p]


def score(db, cfg, qs=DEV):
    return [sum(set(q["golden_function_names"]) <= set(tg.rank_tools(db, ranking(q), k, cfg, q["user_query"])) for q in qs) / len(qs)
            for k in (10, 15)]


def gold_type(m, x):
    """The dataset's dependence type of the first edge into x on a path from m (diagnosis only)."""
    seen, todo = {m}, [m]
    while todo:
        a = todo.pop(0)
        for b, t in GOLD.get(a, {}).items():
            if b == x:
                return t
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return "none"


def why():
    for name, path in STORES.items():
        db = relate.connect(str(tg.ROOT / path), read_only=True)
        cfg = tg.config(db)
        opt = {(r["a"], r["b"]) for r in db.execute("MATCH (a)-[r:DEPENDS_ON]->(b) WHERE NOT r.required RETURN a.name AS a, b.name AS b", {})}
        for k in (10, 15):
            req, tools, waste = collections.Counter(), collections.Counter(), collections.Counter()
            for q in DEV:
                want, p, m = set(q["golden_function_names"]), PK[q["user_query"]], q["main_golden_function_name"]
                got = tg.rank_tools(db, ranking(q), k, cfg)
                if want <= set(got):
                    req["complete"] += 1
                    continue
                if p != m:
                    req["wrong main pick"] += 1
                    continue
                clo = tg.prereqs(db, m, cfg["closure"], cfg["hops"])
                miss = want - set(got)
                out = miss - set(clo)
                req["edge missing (needed tool not in the main tool's closure)" if out else "budget (in the closure, ranked past k)"] += 1
                for x in miss:
                    kind = "not in closure" if x in out else "past k"
                    tools[(kind, "core" if x in CORE else "regular", gold_type(m, x))] += 1
                # what fills the budget in budget failures: graph tools the labels don't need, via optional edges or not
                if not out:
                    for x in got[1:]:
                        if x not in want:
                            waste["optional edge" if any((a, x) in opt for a in [m] + clo) else "required edge"] += 1
            print(f"\n{name} {cfg['closure']} @{k}: " + ", ".join(f"{v} {c}" for c, v in req.most_common()))
            for (kind, core, t), v in sorted(tools.items(), key=lambda kv: -kv[1]):
                print(f"   missing tool {kind:15} {core:8} {t:33} {v}")
            print("   budget failures, unneeded tools in the list reached by:", dict(waste))
        db.close()


if __name__ == "__main__":
    {"why": why}[sys.argv[1]]()
