"""The page's Acts graph (frontend/src/sections/Acts.jsx EDGES) quotes three edges of stores/large.rl: each is there,
with that relationship, kind and reason, keyless. The Ask section's presets (Ask.jsx PRESETS) return
those rows on the committed recording (results/layers/large.env.rl), and site/large.env.json (the page runs them on it
in Relate WebAssembly) is that recording exported (scripts/export_env.py).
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

import json, shutil, tempfile
ask = (ROOT / "frontend/src/sections/Ask.jsx").read_text()
body = ask[ask.index("export const PRESETS = [") + len("export const PRESETS = ["):ask.index("\n];", ask.index("export const PRESETS = ["))]
presets = [json.loads(l.strip().rstrip(",")) for l in body.split("\n") if l.strip().startswith("{")]
assert len(presets) == 4, presets
short = lambda v: v.rstrip("/").split("/")[-1] if isinstance(v, str) and v.startswith("/") else v  # Ask.jsx short
with tempfile.TemporaryDirectory() as d:  # a copy: Relate takes a lock even to read
    shutil.copy(ROOT / "results/layers/large.env.rl", f"{d}/e.rl")
    env = relate.connect(f"{d}/e.rl", read_only=True)
    for p in presets:
        rows = list(env.execute(p["query"]))
        assert rows and p["head"] == list(rows[0].keys()), (p["label"], rows)
        if p["rows"] is not None:  # null: drawn from Relate's answer only (paths), no recorded rows to compare
            assert p["rows"] == [[short(v) for v in r.values()] for r in rows], (p["label"], p["rows"], rows)
    assert len(list(env.execute("MATCH (s:Session) RETURN s"))) == 4  # the page says four sessions
    env.close()
import sys
sys.path.insert(0, str(ROOT / "scripts"))
import export_env
assert (ROOT / "site/large.env.json").read_text() == export_env.export(), "site/large.env.json: run scripts/export_env.py"
print("acts: ok")
