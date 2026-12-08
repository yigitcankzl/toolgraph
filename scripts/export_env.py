"""results/layers/large.env.rl as JSON for the page's "Ask the graph" (site/large.env.json): every node with its labels
and properties, every relationship; the page loads it into Relate WebAssembly and runs the two queries there.
tests/test_acts.py checks the file against the store. .venv/bin/python scripts/export_env.py"""
import json, shutil, sys, tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site/large.env.json"


def export(store=ROOT / "results/layers/large.env.rl"):
    with tempfile.TemporaryDirectory() as d:  # a copy: Relate takes a lock even to read
        shutil.copy(store, f"{d}/e.rl")
        db = relate.connect(f"{d}/e.rl", read_only=True)
        nodes = [{"id": r["id"], "labels": r["l"], "p": r["p"]} for r in db.execute(
            "MATCH (n) RETURN elementId(n) AS id, labels(n) AS l, properties(n) AS p ORDER BY id")]
        rels = [{"a": r["a"], "t": r["t"], "p": r["p"], "b": r["b"]} for r in db.execute(
            "MATCH (a)-[r]->(b) RETURN elementId(a) AS a, type(r) AS t, properties(r) AS p, elementId(b) AS b ORDER BY a, t, b")]
        db.close()
    return json.dumps({"source": "results/layers/large.env.rl", "nodes": nodes, "rels": rels}, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"


if __name__ == "__main__":
    OUT.write_text(export())
    print(f"export_env: {OUT.relative_to(ROOT)}", file=sys.stderr)
