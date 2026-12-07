"""The explorer's three layers (app.py /api/layers; the static site saves it as api/layers.store-<id>.json): the tools,
the environment and the experience memory of a store, joined on the tool's name, read from Relate.

On large.rl, from the recorded session (results/layers/, demos/layers_demo.py on the real sqlite and filesystem
servers) unless serve.py has kept its own next to the store: the environment holds tables LISTED_BY
sqlite.list_tables, the memory a skill that USES the three sqlite tools in order, DISTILLED_FROM two done runs, and
an anti-pattern GROUNDED_IN one of them; every tool they link to is a Tool in the store's graph, and the tool layer
joins those tools by DEPENDS_ON. A store with no layer files answers empty layers, each saying how to fill it.

  .venv/bin/python tests/test_layers.py
"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root), str(_root / "scripts")]
import json

import export_static


def main():
    assert "layers" in export_static.page_paths() and "layers" not in export_static.uncovered()
    assert export_static.recorded_file("layers?store=large") == "api/layers.store-large.json"
    with export_static.Server() as srv:
        got = {k: json.loads(srv.get(f"layers?store={k}")) for k in ("large", "main")}
        graph = json.loads(srv.get("graph?store=large"))
    tools = {n["id"] for n in graph["nodes"] if not n.get("skill")}
    deps = {(e["source"], e["target"]) for e in graph["edges"] if e["kind"] not in ("USES", "REQUIRES", "GUIDED_BY")}

    env, mem = got["large"]["env"], got["large"]["memory"]
    assert env["file"] in ("stores/large.rl.env.rl", "results/layers/large.env.rl"), env["file"]
    assert mem["file"] in ("stores/large.rl.memory.rl", "results/layers/large.memory.rl"), mem["file"]
    linked = {r["tool"] for r in env["listed"]} | {r["tool"] for r in mem["uses"]}
    assert linked and linked <= tools, linked - tools  # the layers join the tool graph on the tool's name
    assert all(c["cypher"] and c["file"] for c in got["large"]["cypher"])
    if env["recorded"]:
        assert {(r["key"], r["tool"]) for r in env["listed"] if r["rel"] == "LISTED_BY"} >= {
            ("products", "sqlite.list_tables"), ("orders", "sqlite.list_tables")}, env["listed"]
        assert next(t for t in env["tables"] if t["name"] == "products")["columns"] == ["id INTEGER", "name TEXT", "price REAL"]
        assert any(r["label"] == "Dir" and r["tool"] == "filesystem.list_directory" for r in env["listed"]) and env["files"]
        assert ("sqlite.write_query", "sqlite.list_tables") in deps and ("sqlite.create_table", "sqlite.list_tables") in deps
    if mem["recorded"]:
        skill = "list-tables-then-create-table-then-write-query"
        assert [r["tool"] for r in mem["uses"] if r["skill"] == skill] == ["sqlite.list_tables", "sqlite.create_table", "sqlite.write_query"]
        runs = {r["id"] for r in mem["runs"] if r["skill"] == "create-directory-then-write-file"}
        assert len(runs) == 2 and all(r["done"] for r in mem["runs"])
        [a] = mem["avoids"]
        assert a["tool"] == "filesystem.write_file" and a["run"] in runs and "Parent directory does not exist" in a["error"], a

    main = got["main"]
    for layer, word in (("env", "serve.py"), ("memory", "memory.py skills")):
        if main[layer]["file"] is None:  # nothing kept for demo.rl here: empty, and how to fill it
            assert not main[layer].get("tables") and not main[layer].get("skills") and word in main[layer]["fill"], main[layer]
    print("layers: ok")


if __name__ == "__main__":
    main()
