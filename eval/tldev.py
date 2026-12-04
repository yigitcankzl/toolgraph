"""Ranking trials on the dev split (PREREG "Ranking settings: conventions and request-conditional optional edges").
No API calls: saved embedding rankings and main picks; every arm runs toolgraph.rank_tools with a config, as the MCP
server would. The dataset labels are used for scoring and for the failure analysis only.

  .venv/bin/python eval/tldev.py why      # failure analysis, o5v4 tier3 and o5e plain
  .venv/bin/python eval/tldev.py trials   # every variant, complete@10 / @15
  .venv/bin/python eval/tldev.py d2       # amendment D2
  .venv/bin/python eval/tldev.py test     # the single test look (786 test requests)
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import collections
import json
import shutil
import sys
from pathlib import Path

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


def conventions(path, near=1):
    """A1: a copy of the store with CONVENTION edges learned from the 20 labelled tools (PREREG "Ranking settings")."""
    out = Path(f"/tmp/tldev/{Path(path).stem}-conv{near}.rl")
    if out.exists():
        return out
    out.parent.mkdir(exist_ok=True)
    shutil.copy(tg.ROOT / path, out)
    raw = {t["name"]: t for t in json.load(open(tg.ROOT / "data/tl_regular_tools.json"))}
    lab = {n: {d["name"] for d in raw[n]["depends_on"]} for n in tg.examples(20, 3)[0]}  # the 20 labelled tools only
    seen = collections.Counter(x for v in lab.values() for x in v)
    conv = {x for x, c in seen.items() if c >= 2}
    db = relate.connect(str(out))
    direct = {r["a"]: set(r["b"]) for r in db.execute("MATCH (a:Tool)-[:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, collect(b.name) AS b", {})}
    jac = lambda a, b: len(a & b) / len(a | b) if a | b else 0
    edges = []
    for t in [r["n"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n", {})]:
        mine = direct.get(t, set())
        best = sorted((L for L in lab if L != t and jac(mine, lab[L]) > 0),
                      key=lambda L: (-jac(mine, lab[L]), -jac(set(t.split("_")), set(L.split("_"))), L))[:near]
        got = collections.Counter(x for L in best for x in lab[L] & conv)
        edges += [{"a": t, "b": x} for x, c in got.items() if c >= (1 if near == 1 else 2) and x != t and x not in mine]
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[:CONVENTION]->(b)", {"e": edges})
    db.close()
    print(f"{out.name}: {len(conv)} conventions ({', '.join(sorted(conv))}); {len(edges)} CONVENTION edges")
    return out


BEST_HOPS = {"o5v4": 5, "o5e": 6}  # the better of 5 / 6 hops per store, from the hop sweep before PREREG


def trials():
    for name, path in STORES.items():
        base = tg.config(relate.connect(str(tg.ROOT / path), read_only=True))["closure"]
        arms = [(path, base)] + [(path, base + m) for m in ("+ask", "+askdrop", "+hits", "+hitsdrop")] + \
               [(conventions(path, n), base + "+conv") for n in (1, 3)]
        for hops in (4, 5, 6):
            for i, (store, closure) in enumerate(arms if hops in (4, BEST_HOPS[name]) else arms[:1]):
                db = relate.connect(str(store), read_only=True)
                r = score(db, {"closure": closure, "hops": hops, "fill": True})
                db.close()
                label = closure + (f" (A1-{Path(str(store)).stem[-1]})" if "conv" in closure else "")
                print(f"| {name} | {label} | {hops} | {r[0]:.3f} | {r[1]:.3f} |", flush=True)


def d2():
    """Amendment D2: o5v4, tier3 with single-builder edges never followed in the second walk."""
    db = relate.connect(str(tg.ROOT / STORES["o5v4"]), read_only=True)
    for hops in (4, 5):
        r = score(db, {"closure": "tier3min2", "hops": hops, "fill": True})
        print(f"| o5v4 | tier3min2 | {hops} | {r[0]:.3f} | {r[1]:.3f} |", flush=True)


def test():
    """The single test look (PREREG "Ranking settings"): each store's current setting and the one chosen on dev."""
    qs = split.split()[1]
    pk = json.load(open(tg.ROOT / "results/main-pick-test.json"))
    rank = lambda q: [pk[q["user_query"]]] + [x for x in RK[q["user_query"]] if x != pk[q["user_query"]]]
    arms = [("o5v4", STORES["o5v4"], "tier3", 4), ("o5v4", STORES["o5v4"], "tier3", 5),
            ("o5e", STORES["o5e"], "plain", 4), ("o5e", STORES["o5e"], "plain", 6),
            ("gold (descriptive)", str(tg.CACHE / "gold.rl"), "plain", 4), ("gold (descriptive)", str(tg.CACHE / "gold.rl"), "plain", 5),
            ("gold (descriptive)", str(tg.CACHE / "gold.rl"), "plain", 6)]
    for name, path, closure, hops in arms:
        db = relate.connect(str(tg.ROOT / path), read_only=True)
        cfg = {"closure": closure, "hops": hops, "fill": True}
        r = [sum(set(q["golden_function_names"]) <= set(tg.rank_tools(db, rank(q), k, cfg, q["user_query"])) for q in qs) for k in (10, 15)]
        db.close()
        print(f"| {name} | {closure} | {hops} | {r[0] / len(qs):.3f} ({r[0]}) | {r[1] / len(qs):.3f} ({r[1]}) |", flush=True)


if __name__ == "__main__":
    {"why": why, "trials": trials, "d2": d2, "test": test}[sys.argv[1]]()
