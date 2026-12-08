"""The page's Acts graph (frontend/src/sections/Acts.jsx EDGES) quotes three edges of stores/large.rl: each is there,
with that relationship, kind and reason, keyless. The Ask section's presets (Ask.jsx PRESETS) return
those rows on what the tab loads: site/large.env.json, the committed recording (results/layers/large.env.rl) with the
tool graph's DEPENDS_ON and VERIFIED_BY edges of the tools it names (stores/large.rl), as scripts/export_env.py writes
it; the README's CLI queries run on the recording alone.
.venv/bin/python tests/test_acts.py"""
import re
import sys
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
sys.path.insert(0, str(ROOT / "tests"))
from ask_tab import tab  # noqa: E402  the page's loader: the presets run on what the tab holds
tabdb = tab(ROOT / "site/large.env.json")
for p in presets:
    rows = list(tabdb.execute(p["query"]))
    assert rows and p["head"] == list(rows[0].keys()), (p["label"], rows)
    if p["rows"] is not None:  # null: drawn from Relate's answer only (paths), no recorded rows to compare
        assert p["rows"] == [[short(v) for v in r.values()] for r in rows], (p["label"], p["rows"], rows)
# the README's CLI queries run on the recording alone, with the relate CLI
readme = (ROOT / "README.md").read_text()
cli = re.findall(r'relate --load results/layers/large\.env\.rl "([^"]+)"', readme)
assert len(cli) >= 3, cli
with tempfile.TemporaryDirectory() as d:  # a copy: Relate takes a lock even to read
    shutil.copy(ROOT / "results/layers/large.env.rl", f"{d}/e.rl")
    env = relate.connect(f"{d}/e.rl", read_only=True)
    for q in cli:
        assert list(env.execute(q)), q
    assert len(list(env.execute("MATCH (s:Session) RETURN s"))) == 4  # the page says four sessions
    env.close()
sys.path.insert(0, str(ROOT / "scripts"))
import export_env
assert (ROOT / "site/large.env.json").read_text() == export_env.export(), "site/large.env.json: run scripts/export_env.py"
print("acts: ok")
