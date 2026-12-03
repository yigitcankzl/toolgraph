"""Experience memory: what runs of real tool calls teach about prerequisites. No API calls.

A separate Relate store next to the graph (<store>.memory.rl, git-ignored), so normal use never changes the committed
graph:

  (:Run {id, seq, task, ok, sup, first})-[:STEP {i, ok, error}]->(:Tool {name})
  (dep:Tool)-[:LEARNED {support, contra, runs, valid_from, invalidated_at}]->(pre:Tool)

Evidence, per run: tool T fails, later T succeeds, and the distinct tools that ran without error in between share one
unit of credit for "T needs X first" (one unit per run at most). Contradiction: a later run where T succeeds although X
had not run before it. A LEARNED edge is promoted (used by find_tools and the recovery hint) when it has credit from at
least 2 runs and more support than contradictions. Edges are never deleted: when contradictions catch up, the edge gets
invalidated_at (a run number), and later evidence starts a new edge. Times are run numbers (seq).

  .venv/bin/python memory.py show <store.rl>     # the learned edges, promoted or not
"""
import json
import sys
from pathlib import Path

import relate

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL}),
  (:Run => {id :: STRING NOT NULL, seq :: INTEGER, task :: STRING, ok :: BOOLEAN, sup :: STRING, first :: STRING}),
  (:Run)-[:STEP => {i :: INTEGER, ok :: BOOLEAN, error :: STRING}]->(:Tool),
  (:Tool)-[:LEARNED => {support :: FLOAT, contra :: INTEGER, runs :: LIST<STRING NOT NULL>, valid_from :: INTEGER,
                        invalidated_at :: INTEGER}]->(:Tool)
}"""
MIN_RUNS = 2


def path_of(store):
    return Path(f"{store}.memory.rl")


def open_store(store, path=None):
    db = relate.connect(str(path or path_of(store)))
    db.execute(GRAPH_TYPE)
    return db


def evidence(steps):
    """steps: [(tool, ok)] of one run, in order. Returns ({(T, X): credit}, {T: tools that ran ok before T's first success})."""
    sup, first = {}, {}
    for i, (t, ok) in enumerate(steps):
        if ok:
            first.setdefault(t, {x for x, o in steps[:i] if o and x != t})
            continue
        k = next((k for k in range(i + 1, len(steps)) if steps[k] == (t, True)), None)
        xs = {x for x, o in steps[i + 1:k] if o and x != t} if k else set()
        for x in xs:
            sup[(t, x)] = max(sup.get((t, x), 0), 1 / len(xs))
    return sup, first


def record(mem, run_id, task, steps):
    """steps: [{"tool", "ok", "error"}]. Writes the run (replacing an earlier write of the same run id), then relearns."""
    sup, first = evidence([(s["tool"], s["ok"]) for s in steps])
    seq = next(iter(mem.execute("MATCH (r:Run {id: $id}) RETURN r.seq AS s", {"id": run_id})), {}).get("s")
    if seq is None:
        seq = next(iter(mem.execute("MATCH (r:Run) RETURN count(r) AS c")))["c"] + 1
    mem.execute("MATCH (r:Run {id: $id}) DETACH DELETE r", {"id": run_id})
    mem.execute("UNWIND $t AS n MERGE (:Tool {name: n})", {"t": sorted({s["tool"] for s in steps} | {x for _, x in sup})})
    mem.execute("CREATE (r:Run {id: $id, seq: $seq, task: $task, ok: $ok, sup: $sup, first: $first}) WITH r "
                "UNWIND $s AS s MATCH (t:Tool {name: s.tool}) CREATE (r)-[:STEP {i: s.i, ok: s.ok, error: s.error}]->(t)",
                {"id": run_id, "seq": seq, "task": task or "", "ok": bool(steps) and steps[-1]["ok"],
                 "sup": json.dumps([[t, x, c] for (t, x), c in sup.items()]),
                 "first": json.dumps({t: sorted(xs) for t, xs in first.items()}),
                 "s": [{"i": i, "tool": s["tool"], "ok": s["ok"], "error": (s.get("error") or "")[:300]} for i, s in enumerate(steps)]})
    relearn(mem)


def relearn(mem):
    runs = [(r["seq"], r["id"], {(t, x): c for t, x, c in json.loads(r["sup"])}, json.loads(r["first"]))
            for r in mem.execute("MATCH (r:Run) RETURN r.seq AS seq, r.id AS id, r.sup AS sup, r.first AS first ORDER BY seq")]
    pairs = sorted({p for _, _, sup, _ in runs for p in sup})
    for t, x in pairs:
        old = list(mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED]->(:Tool {name: $x}) RETURN max(e.invalidated_at) AS end, "
                               "max(CASE WHEN e.invalidated_at IS NULL THEN e.valid_from END) AS cur", {"t": t, "x": x}))[0]
        since = (old["end"] or 0) + 1 if old["cur"] is None else old["cur"]
        sup = [(seq, rid, s[(t, x)]) for seq, rid, s, _ in runs if seq >= since and (t, x) in s]
        if not sup:
            continue
        start = sup[0][0]
        support = sum(c for _, _, c in sup)
        contra = sum(1 for seq, _, s, first in runs if seq > start and t in first and x not in first[t] and (t, x) not in s)
        end = runs[-1][0] if contra >= support else None
        props = {"support": round(support, 3), "contra": contra, "runs": [rid for _, rid, _ in sup], "valid_from": start, "invalidated_at": end}
        if old["cur"] is None:
            mem.execute("MATCH (a:Tool {name: $t}), (b:Tool {name: $x}) CREATE (a)-[:LEARNED $p]->(b)", {"t": t, "x": x, "p": props})
        else:
            mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED {valid_from: $v}]->(:Tool {name: $x}) WHERE e.invalidated_at IS NULL SET e += $p",
                        {"t": t, "x": x, "v": old["cur"], "p": props})


def promoted(mem, tool):
    """[(prerequisite, support, run ids)] that find_tools and the recovery hint use for tool."""
    if mem is None:
        return []
    return [(r["x"], r["s"], r["runs"]) for r in mem.execute(
        "MATCH (:Tool {name: $t})-[e:LEARNED]->(x:Tool) WHERE e.invalidated_at IS NULL AND size(e.runs) >= $m AND e.support > e.contra "
        "RETURN x.name AS x, e.support AS s, e.runs AS runs ORDER BY s DESC, x", {"t": tool, "m": MIN_RUNS})]


def show(mem):
    return list(mem.execute("MATCH (a:Tool)-[e:LEARNED]->(b:Tool) RETURN a.name AS tool, b.name AS needs, e.support AS support, "
                            "e.contra AS contra, e.runs AS runs, e.valid_from AS valid_from, e.invalidated_at AS invalidated_at ORDER BY tool, needs"))


def _selfcheck():
    s, f = evidence([("a", False), ("x", True), ("a", True)])
    assert s == {("a", "x"): 1.0} and f == {"x": set(), "a": {"x"}}
    s, _ = evidence([("a", False), ("x", True), ("y", True), ("y", True), ("a", True)])
    assert s == {("a", "x"): 0.5, ("a", "y"): 0.5}
    assert evidence([("a", False), ("x", True)])[0] == {}  # never succeeded: no evidence
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        mem = open_store(None, Path(d) / "m.rl")
        fail_fix = [{"tool": "a", "ok": False}, {"tool": "x", "ok": True}, {"tool": "a", "ok": True}]
        record(mem, "r1", "t", fail_fix)
        assert promoted(mem, "a") == []  # one run is not enough
        record(mem, "r2", "t", fail_fix)
        assert [p for p, _, _ in promoted(mem, "a")] == ["x"]
        record(mem, "r3", "t", [{"tool": "a", "ok": True}])
        record(mem, "r4", "t", [{"tool": "a", "ok": True}])  # two contradictions = support 2: invalidated, kept
        assert promoted(mem, "a") == [] and show(mem)[0]["invalidated_at"] == 4
        record(mem, "r5", "t", fail_fix)
        record(mem, "r6", "t", fail_fix)  # new evidence after the invalidation: a new edge
        assert [p for p, _, _ in promoted(mem, "a")] == ["x"] and len(show(mem)) == 2
        mem.close()


if __name__ == "__main__":
    _selfcheck()
    if sys.argv[1:2] == ["show"]:
        print(json.dumps(show(relate.connect(str(path_of(sys.argv[2])), read_only=True)), indent=1))
