"""The README's cold open, checked without a key: replays each recorded run's sqlite calls (results/coldopen/*.json,
written by record_coldopen.py with their arguments) against a fresh shop.db on the real sqlite MCP server, then
compares the database with the one recorded after the run. No LLM: the model's calls are replayed as they were.

  .venv/bin/python eval/replay_coldopen.py      # needs uvx (the sqlite server); uses /tmp/tg-large
"""
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import large_agent as L  # noqa: E402

runs = sorted((L.ROOT / "results/coldopen").glob("*.json"))
assert runs, "no recorded runs with arguments in results/coldopen/"
for f in runs:
    rec = json.load(open(f))
    L.reset(None)
    s = L.Session("sqlite", L.d.SPECS["sqlite"])
    try:
        calls = [c for c in rec["calls"] if c["tool"].startswith("sqlite.")]
        for c in calls:
            s.request("tools/call", {"name": c["tool"].split(".", 1)[1], "arguments": c["arguments"] or {}})
    finally:
        s.p.stdin.close()
        s.p.kill()
    db = json.loads(json.dumps({t: L.query(f"SELECT * FROM {t}")
                                for (t,) in L.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")}))
    assert db == rec["shop.db"], (f.name, db, rec["shop.db"])
    assert L.done("sqlite_insert") == rec["done"], f.name
    mug = "the mug is in items" if rec["done"] else "items unchanged, the mug is in " + (
        ", ".join(t for t, rows in db.items() if t != "items" and any("Graph Mug" in map(str, r) for r in rows)) or "no table")
    print(f"{f.stem:32} {len(calls)} sqlite calls replayed, shop.db as recorded: {mug}")
print("coldopen: ok")
