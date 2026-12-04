"""Why retrieval fails, per dataset (dev, graph v5, cached main picks; no API calls):
wrong main tool / needed tool not in the main tool's closure / closure right but longer than 10.

  .venv/bin/python failure_split.py toolsandbox taskbench-huggingface ...
"""
import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
import collections
import sys

import relate

import bench

for name in sys.argv[1:]:
    ts, allq, gold = bench.data(name)
    rk = bench.rankings(name, ts, allq)
    labelled = set(bench.labels(allq, ts, gold)[0]) if gold else set()
    qs = [q for q in bench.split(allq)[0] if not labelled & set(q["golden_function_names"])]
    pk = bench.picks(name, ts, qs, rk)
    db = relate.connect(str(bench.tg.ROOT / f"bench/{name}-v5.rl"), read_only=True)
    c = collections.Counter()
    for q in qs:
        want, p, m = set(q["golden_function_names"]), pk[q["user_query"]], q["main_golden_function_name"]
        got = bench.graph_rank(db, [p] + [x for x in rk[q["user_query"]] if x != p], 2, 10)
        if want <= set(got):
            c["ok"] += 1
        elif p != m:
            c["wrong main"] += 1
        elif not want <= set([m] + bench.closure(db, m, 2)):
            c["needed tool outside the main tool's closure"] += 1
        else:
            c["closure longer than 10"] += 1
    print(f"{name} dev ({len(qs)}):", dict(c), f"| multi-tool requests {sum(len(q['golden_function_names']) > 1 for q in qs)}")
