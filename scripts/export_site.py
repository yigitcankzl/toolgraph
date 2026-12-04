"""Exports a Toolgraph store to site/graph.json, the data the in-browser page loads into Relate WASM.

The WASM build of Relate has no .rl file reader, so the page rebuilds the graph in memory from this file.
The store is opened read-only; embeddings are left out (the page searches with the full-text index).

  .venv/bin/python scripts/export_site.py [stores/demo.rl] [site/graph.json]
"""
import json
import sys
from pathlib import Path

import relate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import toolgraph as tg  # noqa: E402


def main(store="stores/demo.rl", out="site/graph.json"):
    db = relate.connect(store, read_only=True)
    graph = {"tools": list(db.execute("MATCH (t:Tool) RETURN t.name AS name, t.server AS server, "
                                      "t.description AS description, t.words AS words, t.asks AS asks, coalesce(t.destructive, false) AS destructive ORDER BY name", {})),
             "deps": list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, "
                                     "d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS source ORDER BY a, b", {})),
             "stop": sorted(tg.STOP)}  # toolgraph.words, for the keyless weak-match flag in find.js
    with open(out, "w") as f:
        json.dump(graph, f, indent=0, ensure_ascii=False)
    print(f"{len(graph['tools'])} tools, {len(graph['deps'])} dependencies -> {out}")


if __name__ == "__main__":
    main(*map(tg.locate, sys.argv[1:2]), *sys.argv[2:3])
