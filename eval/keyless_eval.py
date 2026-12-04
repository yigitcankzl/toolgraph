"""Keyless search on everyday wording (PREREG "Keyless search: everyday wording"): is the top full-text hit one of
the request's labelled main tools? 80 requests written blind (data/keyless-requests.demo.json), even indices dev,
odd test. Variants: A as indexed (name words + description), B the query's _ . - read as spaces, C the index also
holds the doc2query requests (toolgraph.asks; needs them in the cache or a key), D both.

  .venv/bin/python eval/keyless_eval.py dev|test
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import re
import shutil
import tempfile

import relate

import toolgraph as tg

part = sys.argv[1]
qs = json.load(open(tg.ROOT / "data/keyless-requests.demo.json"))[0 if part == "dev" else 1::2]
tmp = Path(tempfile.mkdtemp())


def store(with_asks):
    """A copy of demo.rl with the full-text index over name words + description (A), plus t.asks (C)."""
    p = tmp / f"demo-{with_asks}.rl"
    shutil.copy(tg.ROOT / "demo.rl", p)
    db = relate.connect(str(p))
    if with_asks:
        rows = list(db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d", {}))
        db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.n}) SET x.asks = t.a",
                   {"t": [{"n": r["n"], "a": " ; ".join(tg.asks(r["n"], r["d"] or ""))} for r in rows]})
    db.execute("DROP INDEX tool_text IF EXISTS")
    db.execute("CREATE FULLTEXT INDEX tool_text FOR (t:Tool) ON EACH [t.words, t.description" + (", t.asks]" if with_asks else "]"))
    db.close()
    return relate.connect(str(p), read_only=True)


def top(db, q, split_names):
    if split_names:
        q = re.sub(r"[_.\-]", " ", q)
    words = " ".join(re.findall(r"\w+", q.lower())) or "tool"
    rows = list(db.execute("CALL db.index.fulltext.queryNodes('tool_text', $q) YIELD node RETURN node.name AS n LIMIT 1", {"q": words}))
    return rows[0]["n"] if rows else None


dbs = {False: store(False), True: store(True)}
print(f"top full-text hit is a labelled main tool, {part} ({len(qs)} requests)")
for name, asks, split_names in (("A as indexed", False, False), ("B names split", False, True),
                                ("C + doc2query", True, False), ("D both", True, True)):
    ok = sum(top(dbs[asks], q["request"], split_names) in q["main"] for q in qs)
    print(f"  {name:16} {ok}/{len(qs)}")
