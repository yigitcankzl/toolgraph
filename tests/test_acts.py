"""The page's Acts graph (frontend/src/sections/Acts.jsx EDGES) quotes three edges of stores/large.rl: each is there,
with that relationship, kind and reason, keyless. The Relate section's decision rows (Relate.jsx REFUSED_ROWS,
CHANGED_ROWS) are the committed recording's (results/layers/large.env.rl), row for row, and site/large.env.json (the
page runs the two queries on it in Relate WebAssembly) is that recording exported (scripts/export_env.py).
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

import json, os, shutil, tempfile
rel = (ROOT / "frontend/src/sections/Relate.jsx").read_text()
def quoted(name):
    out, body = [], rel[rel.index(f"const {name} = [") + len(f"const {name} = ["):]
    for l in body.split("\n"):
        if l.strip() == "];":
            return out
        if l.strip().startswith("["):
            out.append(json.loads(l.strip().rstrip(",")))
with tempfile.TemporaryDirectory() as d:  # a copy: Relate takes a lock even to read
    shutil.copy(ROOT / "results/layers/large.env.rl", f"{d}/e.rl")
    env = relate.connect(f"{d}/e.rl", read_only=True)
    refused = [[r["t"], r["w"]] for r in env.execute("MATCH (:Session)-[r:REFUSED]->(t:Tool) RETURN t.name AS t, r.why AS w")]
    changed = sorted([r["t"], os.path.basename(str(r["x"]).rstrip("/")), r["by"], r["ok"]] for r in env.execute(
        "MATCH (:Session)-[c:CHANGED]->(x) RETURN c.tool AS t, coalesce(x.name, x.path) AS x, c.verified_by AS by, c.verified AS ok"))
    env.close()
page = quoted("REFUSED_ROWS")
assert len(page) == len(refused) and all(t == rt and w.removesuffix(" …") in rw for (t, w), (rt, rw) in zip(page, refused)), (page, refused)
assert sorted(quoted("CHANGED_ROWS"), key=str) == sorted(changed, key=str), (quoted("CHANGED_ROWS"), changed)
import sys
sys.path.insert(0, str(ROOT / "scripts"))
import export_env
assert (ROOT / "site/large.env.json").read_text() == export_env.export(), "site/large.env.json: run scripts/export_env.py"
print("acts: ok")
