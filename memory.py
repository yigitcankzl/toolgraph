"""Experience memory: what runs of real tool calls teach about prerequisites. No API calls.

A separate Relate store next to the graph (<store>.memory.rl, git-ignored), so normal use never changes the committed
graph:

  (:Run {id, seq, task, ok, sup, first, alt, checked})-[:STEP {i, ok, error}]->(:Tool {name})
  (dep:Tool)-[:LEARNED {support, contra, runs, valid_from, invalidated_at, verified, accepted}]->(pre:Tool)
  (t:Tool)-[:ALTERNATIVE {support, runs}]->(s:Tool)

Evidence, per run: tool T fails, later T succeeds, and the distinct tools that ran without error in between share one
unit of credit for "T needs X first" (one unit per run at most). Contradiction: a later run where T succeeds although X
had not run before it. A LEARNED edge is promoted (used by find_tools and the recovery hint) when it has credit from at
least 2 runs and more support than contradictions. Edges are never deleted: when contradictions catch up, the edge gets
invalidated_at (a run number), and later evidence starts a new edge. Times are run numbers (seq).

Replay (verified edges): a fail -> X -> success of T can be checked causally in a throwaway sandbox of the same MCP
servers: T alone must fail, X then T must succeed. A verified edge is promoted after 1 run; a replay where X then T still
fails, or T alone succeeds, counts as a contradiction. The run's error-hint tools (a tool the error message points to,
serve.error_producers) that ran later are replay candidates too, even when T was never retried.
Alternative: T fails, is never retried successfully, and S, a tool its error pointed to, then runs without error: one
unit for "S got done what T was asked for" (promoted after 2 runs). Kept apart from prerequisites.

  .venv/bin/python memory.py show <store.rl>                      # the learned edges, promoted or not
  .venv/bin/python memory.py review <store.rl>                    # learned edges and alternatives, with their runs
  .venv/bin/python memory.py accept <store.rl> <tool> <prereq>    # write it into the graph as DEPENDS_ON {kind: learned}
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import relate

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL}),
  (:Run => {id :: STRING NOT NULL, seq :: INTEGER, task :: STRING, ok :: BOOLEAN, sup :: STRING, first :: STRING,
            alt :: STRING, checked :: STRING}),
  (:Run)-[:STEP => {i :: INTEGER, ok :: BOOLEAN, error :: STRING}]->(:Tool),
  (:Tool)-[:LEARNED => {support :: FLOAT, contra :: INTEGER, runs :: LIST<STRING NOT NULL>, valid_from :: INTEGER,
                        invalidated_at :: INTEGER, verified :: BOOLEAN, accepted :: BOOLEAN}]->(:Tool),
  (:Tool)-[:ALTERNATIVE => {support :: INTEGER, runs :: LIST<STRING NOT NULL>}]->(:Tool)
}"""
SAFE = set(os.environ.get("TOOLGRAPH_REPLAY_SERVERS", "filesystem,git,memory,time").split(","))  # servers replayed in a sandbox
MIN_RUNS = 2


def path_of(store):
    return Path(f"{store}.memory.rl")


def open_store(store, path=None):
    db = relate.connect(str(path or path_of(store)))
    db.execute(GRAPH_TYPE)
    return db


class Owned:
    """A Relate connection used from any thread: Relate connections are thread-affine, so the connection is opened on
    one worker thread and every execute runs there (results come back as lists)."""

    def __init__(self, open_fn):
        from concurrent.futures import ThreadPoolExecutor
        self.pool = ThreadPoolExecutor(1)
        self.db = self.pool.submit(open_fn).result()

    def execute(self, q, p=None):
        return self.pool.submit(lambda: list(self.db.execute(q, p) if p is not None else self.db.execute(q))).result()

    def close(self):
        self.pool.submit(self.db.close).result()
        self.pool.shutdown()


def alternatives(steps):
    """steps: [{"tool", "ok", "hint"}]. {(T, S)}: T failed and never succeeded later in the run, and S, a tool its error
    pointed to (step["hint"], serve.error_producers), ran without error after it: S got done what T was asked for."""
    out = set()
    for i, s in enumerate(steps):
        if s["ok"] or any(x["tool"] == s["tool"] and x["ok"] for x in steps[i + 1:]):
            continue
        later = [x["tool"] for x in steps[i + 1:] if x["ok"] and x["tool"] in s.get("hint", [])]
        if later:
            out.add((s["tool"], later[-1]))
    return out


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
    alt = alternatives(steps)
    old = next(iter(mem.execute("MATCH (r:Run {id: $id}) RETURN r.seq AS s, r.checked AS c", {"id": run_id})), {})
    seq, checked = old.get("s"), old.get("c") or "[]"
    if seq is None:
        seq = next(iter(mem.execute("MATCH (r:Run) RETURN count(r) AS c")))["c"] + 1
    mem.execute("MATCH (r:Run {id: $id}) DETACH DELETE r", {"id": run_id})
    mem.execute("UNWIND $t AS n MERGE (:Tool {name: n})", {"t": sorted({s["tool"] for s in steps} | {x for _, x in sup})})
    mem.execute("CREATE (r:Run {id: $id, seq: $seq, task: $task, ok: $ok, sup: $sup, first: $first, alt: $alt, checked: $checked}) WITH r "
                "UNWIND $s AS s MATCH (t:Tool {name: s.tool}) CREATE (r)-[:STEP {i: s.i, ok: s.ok, error: s.error}]->(t)",
                {"id": run_id, "seq": seq, "task": task or "", "ok": bool(steps) and steps[-1]["ok"],
                 "sup": json.dumps([[t, x, c] for (t, x), c in sup.items()]),
                 "first": json.dumps({t: sorted(xs) for t, xs in first.items()}), "alt": json.dumps(sorted(alt)), "checked": checked,
                 "s": [{"i": i, "tool": s["tool"], "ok": s["ok"], "error": (s.get("error") or "")[:300]} for i, s in enumerate(steps)]})
    relearn(mem)


def add_check(mem, run_id, t, x, verdict):
    """A replay result for (t needs x) in run run_id: True verified, False refuted, None could not tell."""
    r = next(iter(mem.execute("MATCH (r:Run {id: $id}) RETURN r.checked AS c", {"id": run_id})), None)
    if r is None:
        return
    c = [k for k in json.loads(r["c"] or "[]") if k[:2] != [t, x]] + [[t, x, verdict]]
    mem.execute("MATCH (r:Run {id: $id}) SET r.checked = $c", {"id": run_id, "c": json.dumps(c)})
    mem.execute("MERGE (:Tool {name: $t}) MERGE (:Tool {name: $x})", {"t": t, "x": x})
    relearn(mem)


def checked_pairs(mem, run_id):
    r = next(iter(mem.execute("MATCH (r:Run {id: $id}) RETURN r.checked AS c", {"id": run_id})), None)
    return {(t, x) for t, x, _ in json.loads((r or {}).get("c") or "[]")}


def relearn(mem):
    runs = [(r["seq"], r["id"], {(t, x): c for t, x, c in json.loads(r["sup"])}, json.loads(r["first"]),
             {(t, x): v for t, x, v in json.loads(r["checked"] or "[]")}, [tuple(p) for p in json.loads(r["alt"] or "[]")])
            for r in mem.execute("MATCH (r:Run) RETURN r.seq AS seq, r.id AS id, r.sup AS sup, r.first AS first, "
                                 "r.checked AS checked, r.alt AS alt ORDER BY seq")]
    pairs = sorted({p for _, _, sup, _, chk, _ in runs for p in list(sup) + [k for k, v in chk.items() if v is True]})
    for t, x in pairs:
        old = list(mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED]->(:Tool {name: $x}) RETURN max(e.invalidated_at) AS end, "
                               "max(CASE WHEN e.invalidated_at IS NULL THEN e.valid_from END) AS cur", {"t": t, "x": x}))[0]
        since = (old["end"] or 0) + 1 if old["cur"] is None else old["cur"]
        # credit: the run's own evidence, or 1 for a verified replay of an error-hint candidate
        sup = [(seq, rid, s.get((t, x)) or 1.0) for seq, rid, s, _, chk, _ in runs
               if seq >= since and ((t, x) in s or chk.get((t, x)) is True)]
        if not sup:
            continue
        start = sup[0][0]
        support = sum(c for _, _, c in sup)
        contra = sum(1 for seq, _, s, first, _, _ in runs if seq > start and t in first and x not in first[t] and (t, x) not in s)
        contra += sum(1 for seq, _, _, _, chk, _ in runs if seq >= start and chk.get((t, x)) is False)
        verified = any(chk.get((t, x)) is True for seq, _, _, _, chk, _ in runs if seq >= start)
        end = runs[-1][0] if contra >= support else None
        props = {"support": round(support, 3), "contra": contra, "runs": [rid for _, rid, _ in sup], "valid_from": start,
                 "invalidated_at": end, "verified": verified}
        if old["cur"] is None:
            mem.execute("MATCH (a:Tool {name: $t}), (b:Tool {name: $x}) CREATE (a)-[:LEARNED $p]->(b)", {"t": t, "x": x, "p": props})
        else:
            mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED {valid_from: $v}]->(:Tool {name: $x}) WHERE e.invalidated_at IS NULL SET e += $p",
                        {"t": t, "x": x, "v": old["cur"], "p": props})
    alts = {}  # derived from the runs each time (a run stops being an alternative once T succeeds later in it)
    for _, rid, _, _, _, alt in runs:
        for p in alt:
            alts.setdefault(p, []).append(rid)
    mem.execute("MATCH (:Tool)-[e:ALTERNATIVE]->(:Tool) DELETE e")
    mem.execute("UNWIND $a AS a MERGE (x:Tool {name: a.t}) MERGE (y:Tool {name: a.s}) CREATE (x)-[:ALTERNATIVE {support: a.n, runs: a.r}]->(y)",
                {"a": [{"t": t, "s": x, "n": len(r), "r": r} for (t, x), r in alts.items()]})


def promoted(mem, tool):
    """[(prerequisite, support, run ids)] that find_tools and the recovery hint use for tool."""
    if mem is None:
        return []
    return [(r["x"], r["s"], r["runs"]) for r in mem.execute(
        "MATCH (:Tool {name: $t})-[e:LEARNED]->(x:Tool) WHERE e.invalidated_at IS NULL "
        "AND (size(e.runs) >= $m OR coalesce(e.verified, false)) AND e.support > e.contra "
        "RETURN x.name AS x, e.support AS s, e.runs AS runs ORDER BY s DESC, x", {"t": tool, "m": MIN_RUNS})]


def alternatives_of(mem, tool):
    """[(tool S, run ids)]: promoted alternatives (2 runs) of tool."""
    if mem is None:
        return []
    return [(r["x"], r["runs"]) for r in mem.execute(
        "MATCH (:Tool {name: $t})-[e:ALTERNATIVE]->(x:Tool) WHERE e.support >= $m RETURN x.name AS x, e.runs AS runs ORDER BY e.support DESC, x",
        {"t": tool, "m": MIN_RUNS})]


def pending(steps, done=()):
    """Replay candidates of one run: [(T, X, args of T, args of X)] for each fail -> X (ran ok) -> success of T, and for
    each error-hint tool X (step["hint"]) that ran ok after T failed. steps: [{"tool", "ok", "args", "hint"}]."""
    out, seen = [], set(done)
    for i, s in enumerate(steps):
        if s["ok"]:
            continue
        t = s["tool"]
        k = next((k for k in range(i + 1, len(steps)) if steps[k]["tool"] == t and steps[k]["ok"]), None)
        later = steps[i + 1:k] if k else steps[i + 1:]
        cands = ([x["tool"] for x in later if x["ok"] and x["tool"] != t] if k else []) + [h for h in s.get("hint", []) if h != t]
        for x in dict.fromkeys(cands):
            xs = [y for y in later if y["tool"] == x and y["ok"]]
            if xs and (t, x) not in seen:
                seen.add((t, x))
                out.append((t, x, (steps[k] if k else s).get("args") or {}, xs[0].get("args") or {}))
    return out


def roots_of(specs):
    """The sandbox directories the servers are configured with (directory args, parents of file env values)."""
    out = set()
    for spec in specs.values():
        for v in list(spec.get("args", [])) + list(spec.get("env", {}).values()):
            if isinstance(v, str) and v.startswith("/"):  # a directory, or a file such as MEMORY_FILE_PATH (env only)
                out.add(str(Path(v).parent) if v in spec.get("env", {}).values() and not Path(v).is_dir() else v.rstrip("/"))
    return out


def replay(specs, t, x, args_t, args_x, timeout=60):
    """Causal check of "t needs x" in fresh sandboxes: t alone must fail and x then t must succeed.
    True verified, False refuted, None not checkable (server not sandboxable, paths outside the sandbox, a crash)."""
    from mcp_tools import Session
    servers = {t.split(".")[0], x.split(".")[0]}
    roots = roots_of({k: v for k, v in specs.items() if k in servers})
    if not servers <= SAFE or not servers <= set(specs) or len(roots) > 1:
        return None
    root = next(iter(roots), None)

    def attempt(calls):
        box = tempfile.mkdtemp(prefix="tg-replay-", dir="/tmp")
        sessions = {}
        try:
            text = json.dumps({k: specs[k] for k in servers})
            text = text.replace(root, box) if root else text
            sub = json.loads(text)
            if "git" in servers:  # a fresh repository with one commit, like the demo sandbox
                env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "GIT_AUTHOR_DATE": "2026-12-01T00:00:00",
                       "GIT_COMMITTER_DATE": "2026-12-01T00:00:00", "HOME": box}
                for c in (["git", "init", "-q"], ["git", "config", "user.name", "Replay"], ["git", "config", "user.email", "replay@example.com"]):
                    subprocess.run(c, cwd=box, check=True, env=env)
                Path(box, "README.md").write_text("# sandbox\n")
                subprocess.run(["git", "add", "README.md"], cwd=box, check=True, env=env)
                subprocess.run(["git", "commit", "-qm", "init"], cwd=box, check=True, env=env)
            out = None
            for name, args in calls:
                a = json.loads(json.dumps(args).replace(root, box)) if root else args
                if any(isinstance(v, str) and v.startswith("/") and not v.startswith(box) for v in leaves(a)):
                    return "skip"
                server, tool = name.split(".", 1)
                if server not in sessions:
                    sessions[server] = Session(server, sub[server])
                out = sessions[server].request("tools/call", {"name": tool, "arguments": a})
                if out.get("isError") and name != calls[-1][0]:
                    return "skip"  # x itself failed in the sandbox: nothing to conclude
            return not out.get("isError")
        except Exception:
            return "skip"
        finally:
            for s_ in sessions.values():
                try:
                    s_.p.stdin.close()
                    s_.p.wait(10)
                except Exception:
                    s_.p.kill()
            shutil.rmtree(box, ignore_errors=True)

    alone = attempt([(t, args_t)])
    after = attempt([(x, args_x), (t, args_t)])
    if "skip" in (alone, after):
        return None
    return (not alone) and after  # verified only if t alone fails and x then t succeeds


def leaves(v):
    if isinstance(v, dict):
        for w in v.values():
            yield from leaves(w)
    elif isinstance(v, list):
        for w in v:
            yield from leaves(w)
    else:
        yield v


def review(mem):
    edges = list(mem.execute("MATCH (a:Tool)-[e:LEARNED]->(b:Tool) RETURN a.name AS tool, b.name AS needs, e.support AS support, "
                             "e.contra AS contra, e.runs AS runs, coalesce(e.verified, false) AS verified, "
                             "coalesce(e.accepted, false) AS accepted, e.invalidated_at AS invalidated_at ORDER BY tool, needs"))
    for e in edges:
        e["promoted"] = e["invalidated_at"] is None and e["support"] > e["contra"] and (len(e["runs"]) >= MIN_RUNS or e["verified"])
    alts = list(mem.execute("MATCH (a:Tool)-[e:ALTERNATIVE]->(b:Tool) RETURN a.name AS tool, b.name AS also_done_by, e.support AS support, "
                            "e.runs AS runs ORDER BY tool"))
    return {"learned prerequisites": edges, "alternatives": alts}


def accept(store, mem, tool, prereq):
    """Write a learned edge into the authored graph (explicit command only) and mark it accepted."""
    e = next(iter(mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED]->(:Tool {name: $p}) WHERE e.invalidated_at IS NULL "
                              "RETURN e.runs AS runs, coalesce(e.verified, false) AS v", {"t": tool, "p": prereq})), None)
    if e is None:
        raise SystemExit(f"no current learned edge {tool} -> {prereq}")
    why = f"learned: {tool} failed until {prereq} ran (runs {', '.join(e['runs'][-3:])}" + ("; verified by replay)" if e["v"] else ")")
    db = relate.connect(str(store))
    n = list(db.execute("MATCH (a:Tool {name: $t}), (b:Tool {name: $p}) WHERE NOT (a)-[:DEPENDS_ON]->(b) "
                        "CREATE (a)-[:DEPENDS_ON {kind: 'learned', required: true, reason: $r, source: 'learned'}]->(b) RETURN count(*) AS n",
                        {"t": tool, "p": prereq, "r": why}))
    db.close()
    mem.execute("MATCH (:Tool {name: $t})-[e:LEARNED]->(:Tool {name: $p}) WHERE e.invalidated_at IS NULL SET e.accepted = true", {"t": tool, "p": prereq})
    return n[0]["n"] if n else 0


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
    import threading
    with tempfile.TemporaryDirectory() as d:
        own = Owned(lambda: open_store(None, Path(d) / "o.rl"))
        t = threading.Thread(target=record, args=(own, "r1", "t", [{"tool": "a", "ok": False}, {"tool": "x", "ok": True}, {"tool": "a", "ok": True}]))
        t.start(), t.join()
        assert show(own)[0]["needs"] == "x"
        own.close()
    assert roots_of({"fs": {"args": ["-y", "pkg", "/tmp/box3.6"]}, "m": {"env": {"F": "/tmp/box3.6/memory.jsonl"}}}) == {"/tmp/box3.6"}
    # replay-verified edges promote after one run; a refuting replay is a contradiction
    f = lambda *xs: [{"tool": t, "ok": ok, "hint": h} for t, ok, h in xs]
    assert alternatives(f(("a", False, ["s"]), ("s", True, []), ("r", True, []))) == {("a", "s")}  # r: not pointed to
    assert alternatives(f(("a", False, ["s"]), ("s", True, []), ("a", True, []))) == set() and alternatives(f(("a", False, []), ("s", True, []))) == set()
    st = [{"tool": "a", "ok": False, "args": {"p": 1}, "hint": ["h"]}, {"tool": "x", "ok": True, "args": {"q": 2}},
          {"tool": "h", "ok": True, "args": {"r": 3}}, {"tool": "a", "ok": True, "args": {"p": 9}}]
    assert pending(st) == [("a", "x", {"p": 9}, {"q": 2}), ("a", "h", {"p": 9}, {"r": 3})]
    assert pending(st[:3]) == [("a", "h", {"p": 1}, {"r": 3})]  # never retried: only the hint candidate, failed call's args
    with tempfile.TemporaryDirectory() as d:
        mem = open_store(None, Path(d) / "m.rl")
        record(mem, "r1", "t", [{"tool": "b", "ok": False}, {"tool": "y", "ok": True}, {"tool": "b", "ok": True}])
        assert promoted(mem, "b") == []
        add_check(mem, "r1", "b", "y", True)
        assert [p for p, _, _ in promoted(mem, "b")] == ["y"] and review(mem)["learned prerequisites"][0]["verified"]
        record(mem, "r1", "t", [{"tool": "b", "ok": False}, {"tool": "y", "ok": True}, {"tool": "b", "ok": True}])  # rewrite keeps the check
        assert [p for p, _, _ in promoted(mem, "b")] == ["y"]
        record(mem, "r2", "t", [{"tool": "c", "ok": False}, {"tool": "z", "ok": True}, {"tool": "c", "ok": True}])
        add_check(mem, "r2", "c", "z", False)
        assert promoted(mem, "c") == []  # support 1, contra 1
        record(mem, "r3", "t", [{"tool": "e", "ok": False, "hint": ["s"]}, {"tool": "s", "ok": True}])
        add_check(mem, "r3", "e", "s", True)  # a hint candidate verified although e was never retried
        assert [p for p, _, _ in promoted(mem, "e")] == ["s"] and alternatives_of(mem, "e") == []
        record(mem, "r4", "t", [{"tool": "e", "ok": False, "hint": ["s"]}, {"tool": "s", "ok": True}])
        assert alternatives_of(mem, "e") == [("s", ["r3", "r4"])]
        record(mem, "r4", "t", [{"tool": "e", "ok": False, "hint": ["s"]}, {"tool": "s", "ok": True}, {"tool": "e", "ok": True}])
        assert alternatives_of(mem, "e") == []  # r4 retried e successfully: no longer an alternative
        main = Path(d) / "g.rl"
        g = relate.connect(str(main))
        g.execute("CREATE (:Tool {name: 'b'}), (:Tool {name: 'y'})")
        g.close()
        assert accept(main, mem, "b", "y") == 1 and accept(main, mem, "b", "y") == 0
        assert review(mem)["learned prerequisites"][0]["accepted"]
        mem.close()


if __name__ == "__main__":
    _selfcheck()
    cmd = sys.argv[1:2]
    if cmd == ["show"]:
        print(json.dumps(show(relate.connect(str(path_of(sys.argv[2])), read_only=True)), indent=1))
    elif cmd == ["review"]:
        print(json.dumps(review(relate.connect(str(path_of(sys.argv[2])), read_only=True)), indent=1))
    elif cmd == ["accept"]:
        m = open_store(sys.argv[2])
        print(f"{accept(sys.argv[2], m, sys.argv[3], sys.argv[4])} edge written to {sys.argv[2]}")
