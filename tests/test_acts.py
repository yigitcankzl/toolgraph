"""The page's Acts graph (frontend/src/sections/Acts.jsx EDGES) quotes three edges of stores/large.rl: each is there,
with that relationship, kind and reason, keyless. The Ask section's presets (Ask.jsx PRESETS) return
those rows on what the tab loads: site/large.env.json, the real run PREREG "Refusals in real runs" fixed for the tab
(results/refusal-env/) with the tool graph's DEPENDS_ON and VERIFIED_BY edges of the tools it names (stores/large.rl)
and the run's log row, as scripts/export_env.py writes it; the README's CLI queries run on the scripted recording
(results/layers/large.env.rl).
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
# the tab's run is the one the rule fixed: the first toolgraph run in log order with a table refusal that ended done
import refusal_agent  # noqa: E402  (eval/ is on the path through export_env)
first = next(r for r in refusal_agent.rows() if r["arm"] == "toolgraph" and refusal_agent.table_refusal(r) and r["done"] and r.get("env"))
assert ROOT / first["env"] == export_env.STORE, (first["env"], export_env.STORE)
# the Codex pair on the page and in the video (Frontier.jsx PAIR): calls, failed calls, calls to the two tools known to
# fail on Relate, and seconds, as the run-6 rows say
fr = (ROOT / "frontend/src/sections/Frontier.jsx").read_text()
pair = {arm: dict(re.findall(r"(calls|failed|known|s): (\d+)", re.search(arm + r": \{([^}]*)\}", fr).group(1))) for arm in ("alone", "with")}
KNOWN = {"neo4j-cypher.get_neo4j_schema", "neo4j-cypher.write_neo4j_cypher"}
for l in (ROOT / "results/codex-agent506-run6.jsonl").read_text().splitlines():
    r = json.loads(l)
    if r["scenario"] == "email_index" and r["rep"] == 1:
        bad = [c for c in r["calls"] if c["error"]]
        got = {"calls": r["mcp_calls"], "failed": len(bad), "known": sum(c["tool"] in KNOWN for c in bad), "s": round(r["wall_s"])}
        want = {k: int(v) for k, v in pair["alone" if r["arm"] == "all" else "with"].items()}
        assert got == want, (r["arm"], got, want)
# the shop pair in the hero (Hero.jsx SHOP): the log line, call count, done, the write and the reply's table, as the rows say
hero = (ROOT / "frontend/src/sections/Hero.jsx").read_text()
rows = (ROOT / "results/refusal-agent-gpt-oss-120b.jsonl").read_text().splitlines()
for arm in ("noedges", "toolgraph"):
    m = re.search(arm + r': \{ line: (\d+), calls: (\d+), done: (true|false), write: "([^"]*)", reply: "added to the `(\w+)` table" \}', hero)
    r = json.loads(rows[int(m.group(1)) - 1])
    assert r["scenario"] == "db_products" and r["arm"] == ("toolgraph-noedges" if arm == "noedges" else "toolgraph"), (arm, r["arm"])
    assert len(r["calls"]) == int(m.group(2)) and r["done"] == (m.group(3) == "true"), (arm, len(r["calls"]), r["done"])
    writes = [c["arguments"]["query"] for c in r["calls"] if c["tool"] in ("sqlite.create_table", "sqlite.write_query")]
    assert writes[0].startswith(m.group(4).replace("(…)", "").replace("…", "").rstrip()), (arm, writes[0])
    assert f"`{m.group(5)}` table" in r["reply"], (arm, r["reply"])
# the hero's foot: over both models, db_products made a new products table in 5 of 6 runs without the edges, wrote into items in 6 of 6 with them
foot = {"toolgraph-noedges": 0, "toolgraph": 0}
for f in ("results/refusal-agent-gpt-oss-120b.jsonl", "results/refusal-agent-qwen3.6-35b-a3b.jsonl"):
    for l in (ROOT / f).read_text().splitlines():
        r = json.loads(l)
        if r["scenario"] != "db_products":
            continue
        qs = [c["arguments"].get("query", "") for c in r["calls"] if c["tool"] in ("sqlite.create_table", "sqlite.write_query")]
        if r["arm"] == "toolgraph-noedges" and any(q.startswith("CREATE TABLE") and " products " in q + " " for q in qs):
            foot["toolgraph-noedges"] += 1
        if r["arm"] == "toolgraph" and r["done"] and any(q.startswith("INSERT INTO items") for q in qs):
            foot["toolgraph"] += 1
assert foot == {"toolgraph-noedges": 5, "toolgraph": 6}, foot
assert "a new <code>products</code> table 5 times without the" in hero and "the real table 6 of 6 with them" in hero.replace("\n        ", " ")
print("acts: ok")
