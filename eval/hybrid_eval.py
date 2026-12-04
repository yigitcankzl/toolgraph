"""Hybrid search (vector + full-text, reciprocal-rank fusion) for the main tool, on the dev split only. No key: the
vector ranking is the saved one (data/rankings.json), the full-text ranking comes from Relate's full-text index on a
throwaway store of the 573 tools, built the way demo.rl's is (toolgraph.WORDS, TEXT_INDEX).

  .venv/bin/python eval/hybrid_eval.py
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import re
import tempfile

import relate

import split
import toolgraph as tg

dev, rk = split.split()[0], tg.rankings()
db = relate.connect(tempfile.mkdtemp() + "/tl.rl")
db.execute("UNWIND $t AS t CREATE (:Tool {name: t.name, description: t.description})",
           {"t": [{"name": t["name"], "description": t["description"]} for t in tg.tools()]})
db.execute(tg.WORDS)
db.execute(tg.TEXT_INDEX)


def fulltext(q, n=50):
    return [r["n"] for r in db.execute("MATCH (t:Tool) SEARCH t IN (FULLTEXT INDEX tool_text FOR $q LIMIT $k) SCORE AS s "
                                       "RETURN t.name AS n ORDER BY s DESC", {"q": " ".join(re.findall(r"\w+", q.lower())) or "tool", "k": n})]


def rrf(a, b, wa, wb, k=60):
    s = {}
    for w, ranks in ((wa, a), (wb, b)):
        for i, x in enumerate(ranks):
            s[x] = s.get(x, 0) + w / (k + i + 1)
    return sorted(s, key=lambda x: -s[x])


ft = {q["user_query"]: fulltext(q["user_query"]) for q in dev}
arms = {"vector": lambda q: rk[q], "full-text": lambda q: ft[q], "rrf 1/1": lambda q: rrf(rk[q][:50], ft[q], 1, 1),
        "rrf 0.6/0.4": lambda q: rrf(rk[q][:50], ft[q], 0.6, 0.4)}
print(f"main tool in the top N hits, dev split ({len(dev)} requests)")
for name, f in arms.items():
    print(f"{name:12} " + "  ".join(f"top {n}: {sum(q['main_golden_function_name'] in f(q['user_query'])[:n] for q in dev) / len(dev):6.1%}"
                                    for n in (1, 5, 20)))
