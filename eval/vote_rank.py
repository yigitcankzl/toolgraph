"""Dev trial V (PREREG "Dev round"): o5e's edges with a vote count (how many of the builder graphs o5 / f5 / f5q have
the edge); the closure puts edges more builders agree on first. No API calls.

  .venv/bin/python eval/vote_rank.py build     # -> stores/toollinkos-o5v.rl (same edges as o5e, plus e.votes)
  .venv/bin/python eval/vote_rank.py eval dev
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import sys

import relate

import split
import toolgraph as tg
from transfer import edges_of

STORE = tg.ROOT / "stores/toollinkos-o5v.rl"
PARTS = ("stores/toollinkos-o5.rl", "stores/toollinkos-f5.rl", "stores/toollinkos-f5q.rl")
if len(sys.argv) > 1 and sys.argv[1].endswith("4"):  # T4: "build4" / "eval4" add the second Opus run o5b
    STORE, PARTS = tg.ROOT / "stores/toollinkos-o5v4.rl", PARTS + ("stores/toollinkos-o5b.rl",)


def build():
    votes, meta = {}, {}
    for p in PARTS:
        for e, d in edges_of(tg.ROOT / p).items():
            votes[e] = votes.get(e, 0) + 1
            meta.setdefault(e, d)
    tg.load(tg.tools(), meta, STORE)
    db = relate.connect(str(STORE))
    opus = set(edges_of(tg.ROOT / PARTS[0]))
    db.execute("UNWIND $e AS e MATCH (:Tool {name: e.a})-[r:DEPENDS_ON]->(:Tool {name: e.b}) SET r.votes = e.v, r.w = e.w, r.source = 'vote'",
               {"e": [{"a": a, "b": b, "v": v, "w": v + ((a, b) in opus)} for (a, b), v in votes.items()]})
    db.close()
    print(f"{len(votes)} edges; votes " + ", ".join(f"{k}: {sum(v == k for v in votes.values())}" for k in range(1, len(PARTS) + 1)))


def closure(db, name, mode, hops=4):
    if mode == "plain":
        q = ("RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d")
    elif mode == "votes":  # nearest first; among equally near, the best-agreed path first
        q = ("WITH d, p, reduce(m = 9, r IN relationships(p) | CASE WHEN r.votes < m THEN r.votes ELSE m END) AS v "
             "RETURN d.name AS d, min(length(p)) AS hops, max(v) AS v, count(p) AS paths ORDER BY hops, v DESC, paths DESC, d")
    elif mode == "reqvotes":  # nearest first; then paths of required edges only; then the best-agreed path
        q = ("WITH d, p, reduce(m = 9, r IN relationships(p) | CASE WHEN r.votes < m THEN r.votes ELSE m END) AS v, "
             "all(r IN relationships(p) WHERE coalesce(r.required, true)) AS req "
             "RETURN d.name AS d, min(length(p)) AS hops, max(CASE WHEN req THEN 1 ELSE 0 END) AS req, max(v) AS v, "
             "count(p) AS paths ORDER BY hops, req DESC, v DESC, paths DESC, d")
    elif mode == "wvotes":  # as "votes", with Opus edges counted twice (r.w)
        q = ("WITH d, p, reduce(m = 9, r IN relationships(p) | CASE WHEN r.w < m THEN r.w ELSE m END) AS v "
             "RETURN d.name AS d, min(length(p)) AS hops, max(v) AS v, count(p) AS paths ORDER BY hops, v DESC, paths DESC, d")
    else:  # "tier<k>" / "wtier<k>": the closure over edges with >= k votes (w: Opus counted twice) first, then the rest
        prop, k = ("w", int(mode[5:])) if mode.startswith("w") else ("votes", int(mode[4:]))
        strong = closure_where(db, name, hops, f"all(r IN relationships(p) WHERE r.{prop} >= {k})")
        return strong + [n for n in closure(db, name, "plain", hops) if n not in strong]
    return [r["d"] for r in db.execute(f"MATCH p = (t:Tool {{name: $n}})-[:DEPENDS_ON*1..{hops}]->(d:Tool) WHERE d <> t " + q, {"n": name})]


def closure_where(db, name, hops, where):
    return [r["d"] for r in db.execute(
        f"MATCH p = (t:Tool {{name: $n}})-[:DEPENDS_ON*1..{hops}]->(d:Tool) WHERE d <> t AND {where} "
        "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d", {"n": name})]


def rank(db, ranking, mode, k):
    out = []
    for hit in ranking:
        for n in [hit] + closure(db, hit, mode):
            if n not in out:
                out.append(n)
            if len(out) == k:
                return out
    return out


def evaluate(part="dev", modes=("plain", "votes", "tier2", "tier3", "wvotes", "wtier2", "wtier3", "wtier4")):
    picked = set(tg.examples(20, 3)[0])
    qs = [q for q in split.split()[0] if not picked & set(q["golden_function_names"])] if part == "dev" else split.split()[1]
    rk = tg.rankings()
    pk = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    db = relate.connect(str(STORE), read_only=True)
    for mode in modes:
        row = [sum(set(q["golden_function_names"]) <= set(rank(db, [pk[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != pk[q["user_query"]]], mode, k))
                   for q in qs) / len(qs) for k in (10, 15)]
        print(f"o5v {mode:6} {part} ({len(qs)}) complete@10 {row[0]:.3f}  complete@15 {row[1]:.3f}")
    db.close()


if __name__ == "__main__":
    build() if sys.argv[1].startswith("build") else evaluate(*sys.argv[2:3])
