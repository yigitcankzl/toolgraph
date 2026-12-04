"""How long the graph part of find_tools takes, embedded: keyless find_tools (full-text search, walk, steps) on the
32 test tasks, and one vector top-20 query, per store. large1k.rl is in git (skipped when absent).
With a key, the embedding call and the LLM's main-tool pick (network) come on top.

  .venv/bin/python eval/latency.py
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import os
import statistics
import time
from pathlib import Path

os.environ["OPENAI_API_KEY"] = ""  # before toolgraph reads .env: keyless, nothing leaves the machine
import relate  # noqa: E402

import large_agent  # noqa: E402
import serve  # noqa: E402

TASKS = [t if isinstance(t, str) else t[0] for t in __import__("test_site").TASKS] + list(large_agent.SCENARIOS.values())
VEC = "MATCH (t:Tool) SEARCH t IN (VECTOR INDEX tool_emb FOR $q LIMIT 20) SCORE AS s RETURN t.name AS n"


def timed(f, xs):
    for x in xs[:5]:
        f(x)  # warm
    ms = []
    for x in xs:
        t = time.perf_counter()
        f(x)
        ms.append((time.perf_counter() - t) * 1000)
    return statistics.median(ms)


for store in ["demo.rl", "large.rl", "large1k.rl"]:
    if not Path("stores", store).exists():
        continue
    db = relate.connect(f"stores/{store}", read_only=True)
    n = list(db.execute("MATCH (t:Tool) RETURN count(t) AS n", {}))[0]["n"]
    e = list(db.execute("MATCH ()-[d:DEPENDS_ON]->() RETURN count(d) AS n", {}))[0]["n"]
    vecs = [r["e"] for r in db.execute("MATCH (t:Tool) WHERE t.emb IS NOT NULL RETURN t.emb AS e LIMIT 40", {})]
    find = timed(lambda t: serve.find_tools(db, t), TASKS * 5)
    vec = timed(lambda v: list(db.execute(VEC, {"q": v})), vecs) if vecs else None
    print(f"{store}: {n} tools, {e} edges; keyless find_tools median {find:.1f} ms"
          + (f"; vector top-20 query median {vec:.2f} ms ({len(vecs[0])} dims)" if vec else ""))
    db.close()
