"""Keyless search on everyday wording (PREREG "Keyless search: everyday wording"): is the top full-text hit one of
the request's labelled main tools? 80 requests written blind (data/keyless-requests.demo.json), even indices dev,
odd test. Variants: A as indexed (name words + description), B the query's _ . - read as spaces, C the index also
holds the doc2query requests (t.asks, stored in demo.rl at index time; no key), D both.

  .venv/bin/python eval/keyless_eval.py dev|test
  .venv/bin/python eval/keyless_eval.py pick-vector   # needs the key: vector search, then the LLM's pick
  .venv/bin/python eval/keyless_eval.py pick     # needs a key: the LLM's pick among the top 10 full-text hits (both halves)
  .venv/bin/python eval/keyless_eval.py shown    # no key: the main tool find_tools picks, or one of its other_matches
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
qs = json.load(open(tg.ROOT / "data/keyless-requests.demo.json"))
if part == "pick-vector":  # PREREG addendum: vector search + the LLM's pick (find_tools with the configured key)
    db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
    for name, half in (("dev", slice(0, None, 2)), ("test", slice(1, None, 2))):
        rows = [(q, list(tg.search(db, q["request"]).items())) for q in qs[half]]
        assert tg.SEARCH_NOTE is None, tg.SEARCH_NOTE  # really vector search
        top = sum(bool(h) and h[0][0] in q["main"] for q, h in rows)
        pick = sum(bool(h) and tg.pick_main(q["request"], [n for n, _ in h[:10]], dict(h)) in q["main"] for q, h in rows)
        print(f"{name} ({len(rows)}): top vector hit {top}, LLM pick among top 10 {pick}")
    sys.exit()
if part == "pick":  # PREREG "Keyless search, then the LLM's pick": full-text hits as without a key, then pick_main
    import os
    key, os.environ["OPENAI_API_KEY"] = os.environ.get("OPENAI_API_KEY"), ""  # search() goes full-text
    db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
    hits = [list(tg.search(db, q["request"]).items()) for q in qs]
    os.environ["OPENAI_API_KEY"] = key or sys.exit("pick needs a key")
    for name, half in (("dev", slice(0, None, 2)), ("test", slice(1, None, 2))):
        rows = list(zip(qs[half], hits[half]))
        top = sum(bool(h) and h[0][0] in q["main"] for q, h in rows)
        in10 = sum(any(n in q["main"] for n, _ in h[:10]) for q, h in rows)
        pick = sum(bool(h) and tg.pick_main(q["request"], [n for n, _ in h[:10]], dict(h)) in q["main"] for q, h in rows)
        print(f"{name} ({len(rows)}): top full-text hit {top}, labelled main in top 10 {in10}, LLM pick among top 10 {pick}")
    sys.exit()
if part == "shown":  # PREREG "Keyless: is the right main tool among the five find_tools shows?"
    import os
    import serve
    os.environ["OPENAI_API_KEY"] = ""
    db = serve.served(relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True))
    for name, half in (("dev", slice(0, None, 2)), ("test", slice(1, None, 2))):
        mains = [next((t for t in serve.find_tools(db, q["request"]) if t["role"] == "main"), {}) for q in qs[half]]
        top = sum(m.get("name") in q["main"] for q, m in zip(qs[half], mains))
        shown = sum(any(n in q["main"] for n in [m.get("name")] + m.get("other_matches", [])) for q, m in zip(qs[half], mains))
        print(f"{name} ({len(mains)}): find_tools main tool {top}, main tool or other_matches {shown}")
    sys.exit()
qs = qs[0 if part == "dev" else 1::2]
tmp = Path(tempfile.mkdtemp())


def store(with_asks):
    """A copy of demo.rl with the full-text index over name words + description (A), plus t.asks (C)."""
    p = tmp / f"demo-{with_asks}.rl"
    shutil.copy(tg.ROOT / "stores/demo.rl", p)
    db = relate.connect(str(p))
    if not with_asks:  # demo.rl holds t.asks (toolgraph.add_asks wrote them at index time): no key needed for C/D
        db.execute("MATCH (t:Tool) REMOVE t.asks")
    db.execute("DROP INDEX tool_text IF EXISTS")
    db.execute("CREATE FULLTEXT INDEX tool_text FOR (t:Tool) ON EACH [t.words, t.description" + (", t.asks]" if with_asks else "]"))
    db.close()
    return relate.connect(str(p), read_only=True)


def top(db, q, split_names):
    if split_names:
        q = re.sub(r"[_.\-]", " ", q)
    words = " ".join(re.findall(r"\w+", q.lower())) or "tool"
    rows = list(db.execute("MATCH (t:Tool) SEARCH t IN (FULLTEXT INDEX tool_text FOR $q LIMIT 1) SCORE AS s RETURN t.name AS n", {"q": words}))
    return rows[0]["n"] if rows else None


dbs = {False: store(False), True: store(True)}
print(f"top full-text hit is a labelled main tool, {part} ({len(qs)} requests)")
for name, asks, split_names in (("A as indexed", False, False), ("B names split", False, True),
                                ("C + doc2query", True, False), ("D both", True, True)):
    ok = sum(top(dbs[asks], q["request"], split_names) in q["main"] for q in qs)
    print(f"  {name:16} {ok}/{len(qs)}")
