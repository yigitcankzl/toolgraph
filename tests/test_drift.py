"""Self-check for toolgraph.drift on a tiny store: changed, removed and new tools, stale edges, --dry-run,
find_tools' stale flag and contracts.py check.  .venv/bin/python tests/test_drift.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]  # the modules at the repo root; run from there: .venv/bin/python tests/test_drift.py
import json
import tempfile

import relate

import contracts
import serve
import toolgraph as tg


def tool(name, desc, props):
    return {"server": "s", "name": name, "description": desc, "parameters": [{"name": p} for p in props],
            "input_schema": {"type": "object", "properties": {p: {"type": "string"} for p in props}}}


with tempfile.TemporaryDirectory() as d:
    old = [tool("a", "uses b", ["id"]), tool("b", "returns an id", []), tool("c", "checks b", ["x"]), tool("e", "alone", [])]
    store, cat = Path(d) / "t.rl", Path(d) / "catalog.json"
    ts = [{**t, "name": f"s.{t['name']}"} for t in old]
    tg.load(ts, {("s.a", "s.b"): {"kind": "parameter", "reason": "id", "source": "label"},
                 ("s.c", "s.b"): {"kind": "precondition", "reason": "b first"},
                 ("s.e", "s.a"): {"kind": "precondition", "reason": "a first"}}, store)
    db = relate.connect(str(store))
    db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.n}) SET x.def_hash = t.h", {"t": [{"n": t["name"], "h": tg.def_hash(t)} for t in ts]})
    db.close()

    json.dump(old, open(cat, "w"))
    same = tg.drift(cat, store)
    assert same["changed"] == same["removed"] == same["new"] == same["stale"] == [], same

    new = [tool("a", "uses b", ["identifier"]), tool("b", "returns an id", []), tool("e", "alone", []), tool("f", "new one", [])]
    json.dump(new, open(cat, "w"))
    dry = tg.drift(cat, store, dry_run=True)
    assert dry["changed"] == ["s.a"] and dry["removed"] == ["s.c"] and dry["new"] == ["s.f"], dry
    assert dry["stale"] == [("s.a", "s.b"), ("s.c", "s.b"), ("s.e", "s.a")], dry["stale"]
    assert contracts.query(store, contracts.STALE) == []  # dry run wrote nothing

    got = tg.drift(cat, store)
    assert got["stale"] == dry["stale"]
    rows = contracts.query(store, contracts.STALE)
    assert [(r["a"], r["b"]) for r in rows] == dry["stale"] and all(r["since"] for r in rows), rows
    assert tg.drift(cat, store)["stale"] == []  # already stale: not marked twice

    db = relate.connect(str(store), read_only=True)
    a = next(t for t in serve.tool_entries(db, ["s.a", "s.b"]) if t["name"] == "s.a")
    db.close()
    assert a["needs"] == [{"tool": "s.b", "kind": "parameter", "reason": "id", "source": "label", "stale": True, "required": True}], a["needs"]

    for fail, code in ((True, 1), (False, 0)):  # stale edges: a warning, a failure only with --fail-stale
        try:
            contracts.check([store], fail)
        except SystemExit as e:
            assert (e.code or 0) == code, (fail, e.code)
# impact: a server author renames git_add's 'files' to 'paths' and removes git_diff_staged (data/git-tools*.json)
got = tg.impact("stores/demo.rl", "data/git-tools.json", "data/git-tools.changed.json")
assert got["changed"] == {"git.git_diff_staged": ["tool removed"], "git.git_add": ["argument 'files' renamed to 'paths'"]}, got["changed"]
assert [(e["a"], e["b"]) for e in got["stale"] if e["broken"]] == [("git.git_commit", "git.git_add")], got["stale"]
assert len(got["stale"]) == 7 and got["lost_flow"] == [{"from_tool": "git.git_status", "tool": "git.git_add", "arg": "files"}]
assert ["git.git_status", "git.git_add", "git.git_commit"] in [c["tools"] for c in got["chains"]]
assert not tg.impact("stores/demo.rl", "data/git-tools.json", "data/git-tools.json")["stale"]
print("drift: ok")
