"""The page's Acts graph (frontend/src/sections/Acts.jsx EDGES) quotes three edges of stores/large.rl: each is there,
with that relationship, kind and reason, keyless.
.venv/bin/python tests/test_acts.py"""
import re
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
src = (ROOT / "frontend/src/sections/Acts.jsx").read_text()
block = src[src.index("export const EDGES"):src.index("];", src.index("export const EDGES"))]
edges = re.findall(r'\["([\w.]+)", "(\w+)(?: (\w+))?", "([\w.]+)",\s*"([^"]+)"', block)
assert len(edges) == 3, edges
db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
for a, rel, kind, b, why in edges:
    got = list(db.execute(f"MATCH (:Tool {{name: $a}})-[r:{rel}]->(:Tool {{name: $b}}) RETURN r.kind AS k, r.reason AS why", {"a": a, "b": b}))
    assert got and got[0]["why"] == why and (got[0]["k"] or "") == kind, (a, rel, b, got)
db.close()
print("acts: ok")
