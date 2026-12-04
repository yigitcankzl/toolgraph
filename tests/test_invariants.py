"""Mutation self-test for contracts.py check --invariants: each bad edge written into a temp copy of large.rl is caught
by its invariant, and no other count moves (a required cycle adds both of its edges).  .venv/bin/python tests/test_invariants.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]  # the modules at the repo root; run from there: .venv/bin/python tests/test_invariants.py
import shutil
import tempfile

import relate

import contracts

STORE = _root / "stores/large.rl"
ADD = """MATCH (a:Tool {name: $a}), (b:Tool {name: $b})
CREATE (a)-[:DEPENDS_ON {kind: $kind, required: $req, reason: $reason, source: $source}]->(b)"""
OK = {"kind": "parameter", "req": False, "reason": "supplies a value", "source": "opus"}
MUTATIONS = [  # (what, invariant that must catch it, rows it adds, the edge)
    ("cross-server, no data flow", "cross-server-dataflow", 1, {"a": "git.git_commit", "b": "time.get_current_time"}),
    ("cross-server validation (data flow, kind precondition)", "cross-server-dataflow", 1,
     {"a": "git.git_diff", "b": "filesystem.list_allowed_directories", "kind": "precondition"}),
    ("empty reason", "reason-and-source", 1, {"a": "git.git_log", "b": "git.git_status", "reason": " "}),
    ("unknown source", "reason-and-source", 1, {"a": "git.git_log", "b": "git.git_status", "source": "made-up"}),
    ("required cycle", "required-acyclic", 2, {"a": "git.git_add", "b": "git.git_commit", "kind": "precondition", "req": True}),
    ("duplicate edge", "one-known-kind", 1, {"a": "git.git_commit", "b": "git.git_add", "kind": "state_read"}),
    ("unknown kind", "one-known-kind", 1, {"a": "git.git_log", "b": "git.git_status", "kind": "parameter|state_read"}),
    ("reason that reads backwards", "reason-direction", 1,
     {"a": "git.git_log", "b": "git.git_status", "reason": "Can be used after git_log to read the state"}),
]

base = {k: len(v) for k, v in contracts.invariants(STORE).items()}
with tempfile.TemporaryDirectory() as d:
    for what, inv, n, edge in MUTATIONS:
        p = Path(d) / "m.rl"
        shutil.copy(STORE, p)
        db = relate.connect(str(p))
        db.execute(ADD, {**OK, **edge})
        db.close()
        got = contracts.invariants(p)
        moved = {k: len(v) - base[k] for k, v in got.items() if len(v) != base[k]}
        assert moved == {inv: n}, (what, moved)
        assert any(r["tool"] == edge["a"] and r["needs"] == edge["b"] for r in got[inv]), (what, got[inv])
        print(f"  caught: {what} ({edge['a']} -> {edge['b']}) by {inv}")
        p.unlink()
print(f"invariants: ok ({len(MUTATIONS)} mutations caught)")
