"""The Results table, from the committed stores, through the same code the MCP server uses (toolgraph.rank_tools with
each store's settings, printed after each row; o5e and o5v4 store their hop limit in a (:Meta) node since the
fourteenth test look, PREREG "Ranking settings"). No API key: the embedding ranking and the LLM's main-tool picks were
saved (data/rankings.json, results/main-pick-*.json). Held-out test split, 786 requests; about 30 seconds.

  .venv/bin/python reproduce.py
"""
import json

import relate

import split
import toolgraph as tg

qs = split.split()[1]
rk = tg.rankings()
pk = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
gold = tg.CACHE / "gold.rl"  # the benchmark's own (hand-made) graph, built from its labels
if not gold.exists():
    gold.parent.mkdir(exist_ok=True)
    tg.load(tg.tools(), {e: {} for e in tg.gold_edges()}, gold)

ROWS = [("Embedding search", None),
        ("Toolgraph, no labels (stores/toollinkos-v5.rl)", "stores/toollinkos-v5.rl"),
        ("Toolgraph, 20 labelled tools, two open builder models (stores/toollinkos-f5e.rl)", "stores/toollinkos-f5e.rl"),
        ("Toolgraph, + Claude Opus 5.5 builder (stores/toollinkos-o5e.rl)", "stores/toollinkos-o5e.rl"),
        ("Toolgraph, four builder graphs, vote-ordered (stores/toollinkos-o5v4.rl)", "stores/toollinkos-o5v4.rl"),
        ("Hand-made graph from the benchmark's labels (upper bound)", str(gold))]

print(f"{'all needed tools returned, test split (' + str(len(qs)) + ' requests)':78} 10 tools  15 tools")
for label, store in ROWS:
    db = store and relate.connect(store, read_only=True)
    cfg = db and tg.config(db)
    row = []
    for k in (10, 15):
        got = [tg.rank_tools(db, [pk[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != pk[q["user_query"]]], k, cfg)
               if db else rk[q["user_query"]][:k] for q in qs]
        row.append(sum(set(q["golden_function_names"]) <= set(g) for q, g in zip(qs, got)) / len(qs))
    print(f"{label:78} {row[0]:7.1%}  {row[1]:7.1%}" + (f"   ({cfg['closure']}, {cfg['hops']} hops)" if cfg else ""))  # the store's (:Meta) settings
