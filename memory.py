"""Experience memory: what runs of real tool calls teach about prerequisites. No API calls.

A separate Relate store next to the graph (<store>.memory.rl, git-ignored), so normal use never changes the committed
graph:

  (:Run {id, seq, task, ok, done})-[:STEP {i, ok, error, hint, args, out}]->(:Tool {name})   evidence: Cypher over STEP; args
      (JSON) and the start of an ok result are what run_workflow replays (workflow.py)
  (:Run)-[:REPLAYED]->(:Replay {verdict})-[:OF]->(t:Tool), (:Replay)-[:NEEDS]->(x:Tool)   a sandbox replay of "t needs x"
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
  .venv/bin/python memory.py asof <store.rl> <run>                # what it had promoted at that run (nothing is deleted)

Outcome: Run.done is what the host reports about the task (record(..., done=) or outcome(); serve.py takes it as the
JSON-RPC request toolgraph/outcome {"done": true|false} at the end of a session). Run.ok is only "the last call worked".
Edges are learned from every run (fail -> fix needs no outcome); skills only from runs whose outcome is done: a run
with no outcome, or done false, is never distilled into a skill.

Skills (procedural memory): a chain of calls that did a task in 2+ done runs becomes a skill candidate (chains() has
the rule), with its provenance and the failures seen on the way as anti-patterns:

  (:Skill {name, description, steps, status})-[:USES {i, reason}]->(:Tool),  (:Skill)-[:DISTILLED_FROM]->(:Run)
  (:Skill)-[:AVOIDS]->(:AntiPattern {tool, before, error})-[:GROUNDED_IN {i}]->(:Run)

  .venv/bin/python memory.py skills <store.rl>                        # distil, then list the candidates
  .venv/bin/python memory.py export-skill <store.rl> <name> <dir>     # <dir>/<name>/SKILL.md
  .venv/bin/python memory.py accept-skill <store.rl> <name> [dir]     # into the graph as a Skill (find_tools returns it)

Fails here (what fails on this setup): a tool whose calls since its last success hold failures with one error class
(error_class: the message with names, paths and numbers blanked) in MIN_RUNS+ runs becomes a proposed fact, with the
error, the count, the first and last time, and the tool that then ran ok after it in each of those runs (the one to use
instead). Derived from the runs on every record; it enters the graph only when accepted, as a store fact on a fix edge
(instead_for ['*'], instead_why "failed here N times ..."), the same shape find_tools already reads:

  (:FailsHere {tool, error, count, runs, since, last, instead, status})

  .venv/bin/python memory.py review <store.rl>                          # also lists the proposed facts
  .venv/bin/python memory.py accept-fact <store.rl> <tool> [instead]    # into the graph (instead: name another tool)

accept-skill refuses a skill (status 'refused', nothing written to the graph) when a step is not a Tool in the graph,
or when a step comes before one of its required prerequisites (DEPENDS_ON {required: true}) that is also a step of the
skill (refusal(): the order rule only; a required prerequisite the skill leaves out is not a refusal, it may already
hold, and find_tools adds prerequisites to its answer anyway).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import relate

GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {
  (:Tool => {name :: STRING NOT NULL}),
  (:Run => {id :: STRING NOT NULL, seq :: INTEGER, task :: STRING, ok :: BOOLEAN, done :: BOOLEAN, at :: STRING}),
  (:Run)-[:STEP => {i :: INTEGER, ok :: BOOLEAN, error :: STRING, hint :: LIST<STRING NOT NULL>, args :: STRING, out :: STRING}]->(:Tool),
  (:Replay => {verdict :: BOOLEAN}),
  (:Run)-[:REPLAYED =>]->(:Replay),
  (:Replay)-[:OF =>]->(:Tool),
  (:Replay)-[:NEEDS =>]->(:Tool),
  (:Tool)-[:LEARNED => {support :: FLOAT, contra :: INTEGER, runs :: LIST<STRING NOT NULL>, valid_from :: INTEGER,
                        invalidated_at :: INTEGER, verified :: BOOLEAN, accepted :: BOOLEAN}]->(:Tool),
  (:Tool)-[:ALTERNATIVE => {support :: INTEGER, runs :: LIST<STRING NOT NULL>}]->(:Tool),
  (:Skill => {name :: STRING NOT NULL, description :: STRING, steps :: LIST<STRING NOT NULL>, status :: STRING}),
  (:Skill)-[:USES => {i :: INTEGER, reason :: STRING}]->(:Tool),
  (:Skill)-[:DISTILLED_FROM =>]->(:Run),
  (:AntiPattern => {tool :: STRING NOT NULL, before :: LIST<STRING NOT NULL>, error :: STRING}),
  (:Skill)-[:AVOIDS =>]->(:AntiPattern),
  (:AntiPattern)-[:GROUNDED_IN => {i :: INTEGER}]->(:Run),
  (:FailsHere => {tool :: STRING NOT NULL, error :: STRING, count :: INTEGER, runs :: LIST<STRING NOT NULL>, since :: STRING,
                  last :: STRING, instead :: STRING, status :: STRING}),
  CONSTRAINT FOR (t:Tool) REQUIRE t.name IS KEY,
  CONSTRAINT FOR (r:Run) REQUIRE r.id IS KEY,
  CONSTRAINT FOR (f:FailsHere) REQUIRE f.tool IS KEY,
  CONSTRAINT FOR (s:Skill) REQUIRE s.name IS KEY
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
        try:
            self.pool.submit(self.db.close).result()
        except RuntimeError:  # at interpreter exit the pool takes no work: nothing to close on it, Relate's WAL has the writes
            pass
        self.pool.shutdown()


def atomic(mem, fn):
    """fn(db) as one Relate transaction (autocommit off, then commit, or rollback on any error): a run and the edges
    relearned from it land together or not at all. On an Owned connection fn runs on its owner thread, so another
    thread's statements can't land in the middle."""
    def run(db):
        if not db.autocommit:  # already inside one
            return fn(db)
        db.autocommit = False
        try:
            out = fn(db)
            db.commit()
            return out
        except BaseException:
            db.rollback()
            raise
        finally:
            db.autocommit = True
    return mem.pool.submit(run, mem.db).result() if isinstance(mem, Owned) else run(mem)


# Evidence, from the runs' STEP edges: T fails at step i, next succeeds at step k; the distinct tools that ran ok in
# between share one unit of credit (per run: the largest share over T's failures)
_CREDIT = """MATCH (r:Run)-[f:STEP {ok: false}]->(t:Tool)
MATCH (r)-[s:STEP {ok: true}]->(t) WHERE s.i > f.i
WITH r, t, f, min(s.i) AS k
MATCH (r)-[y:STEP {ok: true}]->(p:Tool) WHERE f.i < y.i < k AND p <> t
WITH r, t, f, collect(DISTINCT p) AS ps
UNWIND ps AS p
"""
EVIDENCE = _CREDIT + "RETURN r.id AS run, t.name AS t, p.name AS x, max(1.0 / size(ps)) AS credit"
# for each tool's first success in a run, the tools that ran ok before it (a later run contradicts T needs X when T
# succeeds without X among these)
FIRST = """MATCH (r:Run)-[s:STEP {ok: true}]->(t:Tool)
WITH r, t, min(s.i) AS i
OPTIONAL MATCH (r)-[x:STEP {ok: true}]->(p:Tool) WHERE x.i < i AND p <> t
RETURN r.id AS run, t.name AS t, collect(DISTINCT p.name) AS before"""


# Alternative: T failed and never succeeded later in the run; S, the last tool its error pointed to (STEP.hint) that ran
# ok after it, got done what T was asked for
ALTERNATIVES = """MATCH (r:Run)-[f:STEP {ok: false}]->(t:Tool)
WHERE NOT EXISTS { MATCH (r)-[s:STEP {ok: true}]->(t) WHERE s.i > f.i }
MATCH (r)-[x:STEP {ok: true}]->(p:Tool) WHERE x.i > f.i AND p.name IN coalesce(f.hint, [])
WITH r, t, f, max(x.i) AS last
MATCH (r)-[:STEP {i: last}]->(s:Tool)
RETURN DISTINCT r.id AS run, t.name AS t, s.name AS s"""


# Every learned edge's numbers in one query: per (T, X), the runs since its current edge started (or since the last one
# was invalidated) with credit (the run's evidence, else 1 for a verified replay), contradictions (a later run where T's
# first success had no X before it and no evidence for X; a replay that refuted it), whether a replay verified it
RELEARN = """CALL () {
""" + _CREDIT + """RETURN r, t, p AS x, 1.0 / size(ps) AS ev
UNION ALL
MATCH (r:Run)-[:REPLAYED]->(c:Replay {verdict: true}), (c)-[:OF]->(t:Tool), (c)-[:NEEDS]->(x:Tool)
RETURN r, t, x, null AS ev
}
WITH r, t, x, max(ev) AS ev
WITH collect({r: r, t: t, x: x, ev: ev}) AS rows
WITH rows, [w IN rows WHERE w.ev IS NOT NULL | [w.r.id, w.t.name, w.x.name]] AS evs
UNWIND rows AS w
WITH evs, w.r AS r, w.t AS t, w.x AS x, coalesce(w.ev, 1.0) AS c
OPTIONAL MATCH (t)-[e:LEARNED]->(x)
WITH evs, r, t, x, c, max(e.invalidated_at) AS ended, max(CASE WHEN e.invalidated_at IS NULL THEN e.valid_from END) AS cur
WHERE r.seq >= CASE WHEN cur IS NULL THEN coalesce(ended, 0) + 1 ELSE cur END
WITH evs, t, x, cur, r, c ORDER BY r.seq
WITH evs, t, x, cur, collect(r.id) AS runs, sum(c) AS support, min(r.seq) AS start
CALL (evs, t, x, start) {
  MATCH (r:Run)-[s:STEP {ok: true}]->(t) WHERE r.seq > start
  WITH r, min(s.i) AS i
  WHERE NOT EXISTS { MATCH (r)-[y:STEP {ok: true}]->(x) WHERE y.i < i AND x <> t } AND NOT [r.id, t.name, x.name] IN evs
  RETURN count(r) AS later
}
MATCH (last:Run)
WITH t, x, cur, runs, support, start, later, max(last.seq) AS now
WITH t, x, cur, runs, support, start, now,
     later + COUNT { MATCH (r:Run)-[:REPLAYED]->(c:Replay {verdict: false}), (c)-[:OF]->(t), (c)-[:NEEDS]->(x) WHERE r.seq >= start } AS contra,
     EXISTS { MATCH (r:Run)-[:REPLAYED]->(c:Replay {verdict: true}), (c)-[:OF]->(t), (c)-[:NEEDS]->(x) WHERE r.seq >= start } AS verified
RETURN t.name AS t, x.name AS x, cur, runs, support, start, contra, verified,
       CASE WHEN contra >= support THEN now END AS ended"""


def evidence(mem):
    """({run id: {(T, X): credit}}, {run id: {T: tools that ran ok before T's first success}}), from the STEP edges."""
    sup, first = {}, {}
    for r in mem.execute(EVIDENCE):
        sup.setdefault(r["run"], {})[(r["t"], r["x"])] = r["credit"]
    for r in mem.execute(FIRST):
        first.setdefault(r["run"], {})[r["t"]] = set(r["before"])
    return sup, first


def record(mem, run_id, task, steps, done=None):
    """steps: [{"tool", "ok", "error"}]. Writes the run (replacing an earlier write of the same run id), then relearns,
    in one transaction. done: the task's outcome as the host reports it (None: not reported, an earlier report stays)."""
    atomic(mem, lambda db: _record(db, run_id, task, steps, done))


def outcome(mem, run_id, done):
    """The host's report on a run's task: done True or False (a run with no report is never distilled into a skill)."""
    mem.execute("MERGE (r:Run {id: $id}) SET r.done = $d", {"id": run_id, "d": bool(done)})


def _record(mem, run_id, task, steps, done=None):
    old = next(iter(mem.execute("MATCH (r:Run {id: $id}) RETURN r.seq AS s", {"id": run_id})), {})
    seq = old.get("s")
    if seq is None:
        seq = next(iter(mem.execute("MATCH (r:Run) RETURN coalesce(max(r.seq), 0) + 1 AS c")))["c"]  # max, not count: a deleted run can't make two share one
    mem.execute("MATCH (:Run {id: $id})-[s:STEP]->() DELETE s", {"id": run_id})  # the node stays: skills point to it
    mem.execute("UNWIND $t AS n MERGE (:Tool {name: n})", {"t": sorted({s["tool"] for s in steps})})
    mem.execute("MERGE (r:Run {id: $id}) SET r.seq = $seq, r.task = $task, r.ok = $ok, r.done = coalesce($done, r.done), "
                "r.at = coalesce(r.at, $at) WITH r "
                "UNWIND $s AS s MATCH (t:Tool {name: s.tool}) CREATE (r)-[:STEP {i: s.i, ok: s.ok, error: s.error, hint: s.hint, args: s.args, out: s.out, auto: s.auto}]->(t)",
                {"id": run_id, "seq": seq, "task": task or "", "ok": bool(steps) and steps[-1]["ok"], "done": done,
                 "at": time.strftime("%Y-%m-%d %H:%M"),
                 "s": [{"i": i, "tool": s["tool"], "ok": s["ok"], "error": (s.get("error") or "")[:300],
                        "hint": None if s["ok"] else [str(h) for h in s.get("hint") or []], "args": step_args(s),
                        "out": (s.get("out") or "")[:OUT_MAX] if s["ok"] else None, "auto": bool(s.get("auto"))} for i, s in enumerate(steps)]})
    relearn(mem)


ARGS_MAX, OUT_MAX = 20000, 2000  # a step's arguments as JSON (longer: not kept), and the start of an ok call's result


def step_args(step):
    """A step's arguments as JSON for STEP.args (run_workflow replays them, workflow.py), None when not given or too long."""
    if "args" not in step:
        return None
    a = json.dumps(step["args"] or {}, ensure_ascii=False, sort_keys=True)
    return a if len(a) <= ARGS_MAX else None


def add_check(mem, run_id, t, x, verdict):
    """A replay result for (t needs x) in run run_id: True verified, False refuted, None could not tell. One transaction."""
    atomic(mem, lambda db: _add_check(db, run_id, t, x, verdict))


def _add_check(mem, run_id, t, x, verdict):
    if not list(mem.execute("MATCH (r:Run {id: $id}) RETURN r.id", {"id": run_id})):
        return
    mem.execute("MERGE (:Tool {name: $t}) MERGE (:Tool {name: $x})", {"t": t, "x": x})
    mem.execute("MATCH (:Run {id: $id})-[:REPLAYED]->(c:Replay), (c)-[:OF]->(:Tool {name: $t}), (c)-[:NEEDS]->(:Tool {name: $x}) "
                "DETACH DELETE c", {"id": run_id, "t": t, "x": x})
    mem.execute("MATCH (r:Run {id: $id}), (t:Tool {name: $t}), (x:Tool {name: $x}) "
                "CREATE (r)-[:REPLAYED]->(c:Replay {verdict: $v}), (c)-[:OF]->(t), (c)-[:NEEDS]->(x)",
                {"id": run_id, "t": t, "x": x, "v": verdict})
    relearn(mem)


def checked_pairs(mem, run_id):
    return {(r["t"], r["x"]) for r in mem.execute("MATCH (:Run {id: $id})-[:REPLAYED]->(c:Replay), (c)-[:OF]->(t:Tool), (c)-[:NEEDS]->(x:Tool) "
                                                     "RETURN t.name AS t, x.name AS x",
                                                     {"id": run_id})}


def relearn(mem):
    """Rewrites the learned and alternative edges from the runs: RELEARN's numbers, then two writes."""
    rows = [{"t": r["t"], "x": r["x"], "v": r["cur"], "p": {
        "support": round(r["support"], 3), "contra": r["contra"], "runs": r["runs"], "valid_from": r["start"],
        "invalidated_at": r["ended"], "verified": r["verified"]}} for r in mem.execute(RELEARN)]
    mem.execute("UNWIND $rows AS w MATCH (a:Tool {name: w.t}), (b:Tool {name: w.x}) CREATE (a)-[e:LEARNED]->(b) SET e = w.p",
                {"rows": [w for w in rows if w["v"] is None]})
    mem.execute("UNWIND $rows AS w MATCH (:Tool {name: w.t})-[e:LEARNED {valid_from: w.v}]->(:Tool {name: w.x}) "
                "WHERE e.invalidated_at IS NULL SET e += w.p", {"rows": [w for w in rows if w["v"] is not None]})
    # alternatives are derived from the runs each time (a run stops being one once T succeeds later in it)
    mem.execute("MATCH (:Tool)-[e:ALTERNATIVE]->(:Tool) DELETE e")
    mem.execute("CALL () { " + ALTERNATIVES.replace("RETURN DISTINCT r.id AS run, t.name AS t, s.name AS s", "RETURN DISTINCT r, t, s")
                + " } WITH r, t, s ORDER BY r.seq WITH t, s, collect(r.id) AS runs "
                "CREATE (t)-[:ALTERNATIVE {support: size(runs), runs: runs}]->(s)")
    # fails here: re-derived like the alternatives; an accepted or refused fact keeps its status, its numbers follow the runs
    got = fails_here(mem)
    mem.execute("MATCH (f:FailsHere {status: 'proposed'}) WHERE NOT f.tool IN $t DELETE f", {"t": [f["tool"] for f in got]})
    mem.execute("UNWIND $f AS f MERGE (x:FailsHere {tool: f.tool}) ON CREATE SET x.status = 'proposed' "
                "SET x.error = f.error, x.count = f.count, x.runs = f.runs, x.since = f.since, x.last = f.last, "
                "x.instead = CASE WHEN x.status = 'accepted' THEN x.instead ELSE f.instead END", {"f": got})


def error_class(error):
    """A stored error as a class: its message (message()), lower case, quoted names, paths, hex ids and numbers blanked,
    first 120 characters. Two failures of a tool are the same error when their classes match."""
    import re
    t = message(error).lower()
    for pat, rep in ((r"'[^']*'|\"[^\"]*\"|`[^`]*`", "<v>"), (r"(?:[a-z]:)?[/\\][^\s:,;)]+", "<path>"),
                     (r"\b(?:0x)?[0-9a-f]*\d[0-9a-f]*\b", "<n>"), (r"\s+", " ")):
        t = re.sub(pat, rep, t)
    return t.strip()[:120]


CALLS = """MATCH (r:Run)-[s:STEP]->(t:Tool)
RETURN t.name AS t, r.id AS run, r.at AS at, s.ok AS ok, s.error AS error ORDER BY r.seq, s.i"""


def fails_here(mem):
    """The proposed "fails here" facts: [{tool, error, count, runs, since, last, instead}] for each tool whose calls
    since its last success hold failures of one error class (the latest failure's) in MIN_RUNS+ runs. instead: the first
    tool that ran ok after the tool's last failure in each of those runs (None if no tool did in all of them)."""
    calls, by_run = list(mem.execute(CALLS)), {}
    for k, c in enumerate(calls):
        by_run.setdefault(c["run"], []).append(k)
    out = []
    for t in dict.fromkeys(c["t"] for c in calls):
        mine = [k for k, c in enumerate(calls) if c["t"] == t]
        fails = mine[next((j + 1 for j in range(len(mine) - 1, -1, -1) if calls[mine[j]]["ok"]), 0):]
        same = [k for k in fails if error_class(calls[k]["error"]) == error_class(calls[fails[-1]]["error"])] if fails else []
        runs = list(dict.fromkeys(calls[k]["run"] for k in same))
        if len(runs) < MIN_RUNS:
            continue
        after = []  # per failing run: the tools that ran ok after the tool's last failure in it, in call order
        for r in runs:
            last = max(k for k in same if calls[k]["run"] == r)
            after.append(list(dict.fromkeys(calls[k]["t"] for k in by_run[r] if k > last and calls[k]["ok"] and calls[k]["t"] != t)))
        instead = next((x for x in after[-1] if all(x in a for a in after)), None)
        out.append({"tool": t, "error": message(calls[same[-1]]["error"])[:200], "count": len(same), "runs": runs,
                    "since": calls[same[0]]["at"], "last": calls[same[-1]]["at"], "instead": instead})
    return out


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
                    s_.close()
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
    facts = list(mem.execute("MATCH (f:FailsHere) RETURN f.tool AS tool, f.error AS error, f.count AS count, f.runs AS runs, "
                             "f.since AS since, f.last AS last, f.instead AS instead, f.status AS status ORDER BY tool"))
    return {"learned prerequisites": edges, "alternatives": alts, "fails here": facts}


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


def fact_why(f):
    """A fact's instead_why, as find_tools shows it after "not a step"."""
    when = f["since"] if f["since"] == f["last"] else f"{f['since']} to {f['last']}"
    return f"failed here {f['count']} times in {len(f['runs'])} runs ({when}): {f['error']}"


def accept_fact(store, mem, tool, instead=None):
    """Write a proposed "fails here" fact into the authored graph (explicit command only): on the fix edge tool -> instead
    (created if missing: kind fix, not required, source learned) instead_for ['*'] and instead_why (fact_why), the store
    fact find_tools reads (serve.failing, toolgraph.instead). instead: the tool to use instead, else the fact's own.
    Marks it accepted. Returns (instead, instead_why)."""
    f = next(iter(mem.execute("MATCH (f:FailsHere {tool: $t}) RETURN f.tool AS tool, f.error AS error, f.count AS count, "
                              "f.runs AS runs, f.since AS since, f.last AS last, f.instead AS instead", {"t": tool})), None)
    if f is None:
        raise SystemExit(f"no fails-here fact for {tool} (memory.py review lists them)")
    b, why = instead or f["instead"], fact_why(f)
    if not b:
        raise SystemExit(f"{tool}: no tool ran ok after it in every failing run; name the one to use: accept-fact <store> {tool} <tool>")
    db = relate.connect(str(store))
    try:
        known = {r["n"] for r in db.execute("MATCH (t:Tool) WHERE t.name IN $n RETURN t.name AS n", {"n": [tool, b]})}
        if {tool, b} - known or tool == b:
            raise SystemExit(f"not a tool pair in the graph: {tool} -> {b}")
        p = {"a": tool, "b": b, "why": why, "r": f"learned: {tool} failed here ({len(f['runs'])} runs); {b} ran instead (runs {', '.join(f['runs'][-3:])})"}
        n = next(iter(db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON {kind: 'fix'}]->(:Tool {name: $b}) "
                                 "SET d.instead_for = ['*'], d.instead_why = $why RETURN count(d) AS n", p)))["n"]
        if not n:
            db.execute("MATCH (a:Tool {name: $a}), (b:Tool {name: $b}) CREATE (a)-[:DEPENDS_ON {kind: 'fix', required: false, "
                       "reason: $r, source: 'learned', instead_for: ['*'], instead_why: $why}]->(b)", p)
    finally:
        db.close()
    mem.execute("MATCH (f:FailsHere {tool: $t}) SET f.status = 'accepted', f.instead = $b", {"t": tool, "b": b})
    return b, why


ASOF = """MATCH (t:Tool)-[e:LEARNED]->(p:Tool) WHERE e.valid_from <= $n AND (e.invalidated_at IS NULL OR e.invalidated_at > $n)
OPTIONAL MATCH (r:Run) WHERE r.id IN e.runs AND r.seq <= $n
WITH t, p, e, count(r) AS runs WHERE runs >= $min OR (coalesce(e.verified, false) AND runs >= 1)
RETURN t.name AS tool, p.name AS needs, runs ORDER BY tool, needs"""


def asof(mem, n):
    """The prerequisites the memory had promoted at run n: edges valid then (valid_from <= n < invalidated_at), with
    the runs that backed them by then. Nothing is deleted, so any earlier belief can be read back."""
    return [(r["tool"], r["needs"], r["runs"]) for r in mem.execute(ASOF, {"n": int(n), "min": MIN_RUNS})]


def show(mem):
    return list(mem.execute("MATCH (a:Tool)-[e:LEARNED]->(b:Tool) RETURN a.name AS tool, b.name AS needs, e.support AS support, "
                            "e.contra AS contra, e.runs AS runs, e.valid_from AS valid_from, e.invalidated_at AS invalidated_at ORDER BY tool, needs"))


# Skills: successful chains of calls, distilled from the runs (procedural memory). No API call except the optional
# description.
def chains(runs, changes):
    """Skill candidates from runs [(run id, task, [(tool, ok, error)])]. A run's main tool is its last successful call
    that changes state (changes(tool)), else its last successful call; the run counts if the main tool does not fail
    again later. Its chain: the distinct tools that ran ok before that call, in the order of their first success, then
    the main tool. A chain of 2+ tools seen in MIN_RUNS runs is a candidate. Anti-patterns: the failed calls before the
    main tool in those runs, per tool, with the chain steps before it that had not run yet at any of its failures.
    Returns {chain: {"runs": [(run id, task)], "avoid": {tool: (missing steps, [(run id, i, error)])}}}."""
    groups = {}
    for rid, task, steps in runs:
        ok = [i for i, (_, o, _) in enumerate(steps) if o]
        k = next((i for i in reversed(ok) if changes(steps[i][0])), ok[-1] if ok else None)
        if k is None or any(t == steps[k][0] and not o for t, o, _ in steps[k + 1:]):
            continue
        main = steps[k][0]
        chain = tuple(dict.fromkeys(t for t, o, _ in steps[:k] if o and t != main)) + (main,)
        if len(chain) > 1:
            groups.setdefault(chain, []).append((rid, task, steps[:k]))
    out = {}
    for chain, rs in groups.items():
        if len(rs) < MIN_RUNS:
            continue
        avoid = {}
        for rid, _, steps in rs:
            for i, (t, o, e) in enumerate(steps):
                if not o:
                    ran = {x for x, ok_, _ in steps[:i] if ok_}
                    miss, seen = avoid.get(t, (chain[:chain.index(t) if t in chain else -1], []))
                    avoid[t] = (tuple(x for x in miss if x not in ran), seen + [(rid, i, e)])
        out[chain] = {"runs": [(rid, task) for rid, task, _ in rs], "avoid": avoid}
    return out


def message(error):
    """The text of a stored error (serve stores the tool result's JSON, cut at 300 characters)."""
    import re
    try:
        return " ".join(c.get("text", "") for c in json.loads(error).get("content", [])).strip() or error
    except (ValueError, AttributeError):
        got = re.findall(r'"text": "((?:[^"\\]|\\.)*)', error or "")
        return (got[0] if got else error or "").replace("\\n", " ").strip()


def skill_name(chain):
    return "-then-".join(t.split(".")[-1].replace("_", "-") for t in chain)


DESCRIBE = """Successful tool-call runs of an AI agent were distilled into a reusable skill. Write the skill's description:
one sentence of at most 30 words that starts with "Use when" and says which kind of request it serves (generalise
from the tasks: no names or values from them).

Tool calls, in order: {steps}
Tasks it worked for:
{tasks}
Failures seen before it worked:
{avoid}

Reply with the sentence only."""


def describe(chain, tasks, avoid=()):
    """The skill's description: one LLM sentence (cached), or a template without a key or when the call fails."""
    short = [t.split(".")[-1] for t in chain]
    template = f"Use when a request needs {short[-1]}: run {', then '.join(short)}. Worked in {len(tasks)} runs, e.g. {tasks[0][:80]}"
    import decompose
    import toolgraph as tg  # reads .env
    if not os.environ.get("OPENAI_API_KEY"):
        return template
    try:
        body = DESCRIBE.format(steps=" -> ".join(chain), tasks="\n".join(f"- {t}" for t in sorted(set(tasks))),
                               avoid="\n".join(f"- {t} called before {', '.join(b) or 'nothing missing'}: {message(e)[:150]}" for t, b, e in avoid) or "- none")
        text = decompose._cached("skilldesc", f"{tg.LLM}|{body}", lambda: tg.api("/chat/completions", {
            "model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": body}]})["choices"][0]["message"]["content"] or "")
        return " ".join(text.split()).strip('"') or template
    except (Exception, SystemExit):
        return template


def distil(mem, graph=None):
    """Writes the skill candidates of chains() into the memory store (rewritten each time; a skill keeps its status and
    description), from the runs whose outcome is done only. graph: the authored store, read for Tool.mutates and the
    DEPENDS_ON reasons of the steps."""
    import contracts
    runs = {}
    for r in mem.execute("MATCH (r:Run)-[s:STEP]->(t:Tool) WHERE r.done = true AND coalesce(s.auto, false) = false RETURN r.seq AS seq, r.id AS id, r.task AS task, s.i AS i, "
                         "s.ok AS ok, s.error AS e, t.name AS t ORDER BY seq, i"):
        runs.setdefault((r["seq"], r["id"], r["task"]), []).append((r["t"], r["ok"], r["e"] or ""))
    m = {r["n"]: r["m"] for r in graph.execute("MATCH (t:Tool) WHERE t.mutates IS NOT NULL RETURN t.name AS n, t.mutates AS m")} if graph else {}
    found = chains([(rid, task, st) for (_, rid, task), st in sorted(runs.items())], lambda t: m[t] if t in m else contracts.mutates_by_name(t))
    for chain, c in found.items():
        name, rids = skill_name(chain), [r for r, _ in c["runs"]]
        old = next(iter(mem.execute("MATCH (s:Skill {name: $n}) RETURN s.description AS d", {"n": name})), {})
        mem.execute("MERGE (s:Skill {name: $n}) ON CREATE SET s.status = 'candidate' SET s.description = $d, s.steps = $st",
                    {"n": name, "d": old.get("d") or describe(chain, [t for _, t in c["runs"]], [(t, b, seen[0][2]) for t, (b, seen) in c["avoid"].items()]), "st": list(chain)})
        mem.execute("MATCH (:Skill {name: $n})-[:AVOIDS]->(a:AntiPattern) DETACH DELETE a", {"n": name})
        mem.execute("MATCH (:Skill {name: $n})-[e:USES|DISTILLED_FROM]->() DELETE e", {"n": name})
        mem.execute("UNWIND $u AS u MATCH (s:Skill {name: $n}), (t:Tool {name: u.t}) CREATE (s)-[:USES {i: u.i, reason: u.r}]->(t)",
                    {"n": name, "u": [{"i": i, "t": t, "r": r} for i, (t, r) in enumerate(zip(chain, reasons(chain, rids, mem, graph)))]})
        mem.execute("UNWIND $r AS id MATCH (s:Skill {name: $n}), (r:Run {id: id}) CREATE (s)-[:DISTILLED_FROM]->(r)", {"n": name, "r": rids})
        for t, (before, seen) in c["avoid"].items():
            mem.execute("MATCH (s:Skill {name: $n}) CREATE (s)-[:AVOIDS]->(a:AntiPattern {tool: $t, before: $b, error: $e}) WITH a "
                        "UNWIND $g AS g MATCH (r:Run {id: g.r}) CREATE (a)-[:GROUNDED_IN {i: g.i}]->(r)",
                        {"n": name, "t": t, "b": list(before), "e": message(seen[0][2])[:200], "g": [{"r": r, "i": i} for r, i, _ in seen]})
    return [skill_name(ch) for ch in found]


def reasons(chain, rids, mem, graph):
    """Why each step comes where it does: an authored DEPENDS_ON from a later step, else a LEARNED edge, else the runs."""
    q = "MATCH (a:Tool)-[e:{}]->(b:Tool) WHERE a.name IN $n AND b.name IN $n {} RETURN a.name AS a, b.name AS b, {} AS r"
    why = {(r["a"], r["b"]): r["r"] for r in (graph.execute(q.format("DEPENDS_ON", "", "e.reason"), {"n": list(chain)}) if graph else [])}
    for r in mem.execute(q.format("LEARNED", "AND e.invalidated_at IS NULL", "e.runs"), {"n": list(chain)}):
        why.setdefault((r["a"], r["b"]), f"learned: {r['a']} failed until {r['b']} ran (runs {', '.join(r['r'][-3:])})")
    out = []
    for j, t in enumerate(chain[:-1]):
        u = next((u for u in chain[j + 1:] if (u, t) in why), None)
        out.append(f"{u} needs it: {why[(u, t)]}" if u else f"ran before {chain[-1]} in every source run")
    return out + [f"the main tool: the call that did the task in runs {', '.join(rids[-3:])}"]


def skills_of(mem):
    return list(mem.execute("MATCH (s:Skill) OPTIONAL MATCH (s)-[:DISTILLED_FROM]->(r:Run) WITH s, r ORDER BY r.seq WITH s, collect(r.id) AS runs "
                            "OPTIONAL MATCH (s)-[:AVOIDS]->(a:AntiPattern) RETURN s.name AS name, s.status AS status, s.steps AS steps, "
                            "runs, count(a) AS anti_patterns, s.description AS description ORDER BY name"))


def skill_md(mem, name):
    """SKILL.md text of a distilled skill: front matter, the steps and their reasons, a Don't section, the source runs."""
    s = next(iter(mem.execute("MATCH (s:Skill {name: $n}) RETURN s.description AS d, s.status AS st", {"n": name})), None)
    if s is None:
        raise SystemExit(f"no skill {name}; memory.py skills <store> lists them")
    uses = list(mem.execute("MATCH (:Skill {name: $n})-[u:USES]->(t:Tool) RETURN t.name AS t, u.reason AS r ORDER BY u.i", {"n": name}))
    runs = list(mem.execute("MATCH (:Skill {name: $n})-[:DISTILLED_FROM]->(r:Run) RETURN r.id AS id, r.task AS task ORDER BY r.seq", {"n": name}))
    avoid = list(mem.execute("MATCH (:Skill {name: $n})-[:AVOIDS]->(a:AntiPattern)-[g:GROUNDED_IN]->(r:Run) WITH a, g, r ORDER BY r.seq, g.i "
                             "RETURN a.tool AS t, a.before AS b, "
                             "a.error AS e, collect(r.id + ' step ' + toString(g.i)) AS at ORDER BY t", {"n": name}))
    out = ["---", f"name: {name}", f"description: {json.dumps(s['d'], ensure_ascii=False)}", "---", "", f"# {name}", "",
           f"Distilled by Toolgraph's experience memory from {len(runs)} successful runs (status: {s['st']}). The steps come from",
           "`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.",
           "", "## Steps", ""]
    out += [f"{i}. `{u['t']}`{' (main tool)' if i == len(uses) else ''}: {u['r']}" for i, u in enumerate(uses, 1)]
    if avoid:
        out += ["", "## Don't", ""]
        out += [f"- Don't call `{a['t']}`" + (f" before {', '.join(f'`{b}`' for b in a['b'])}" if a["b"] else " with the arguments used here")
                + f": it failed with \"{a['e']}\" ({', '.join(a['at'])})." for a in avoid]
    out += ["", "## Source runs", ""] + [f"- `{r['id']}`: {r['task']}" for r in runs]
    return "\n".join(out) + "\n"


def export_skill(mem, name, out):
    f = Path(out) / name / "SKILL.md"
    text = skill_md(mem, name)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    return f


class Refused(ValueError):
    """accept_skill would write a skill the graph says is broken (refusal() has the rule)."""


def refusal(graph, steps):
    """Why the graph refuses a skill's steps, or None: a step that is not a Tool in the graph, or a step that comes
    before one of its required prerequisites (DEPENDS_ON {required: true}) that is also a step of the skill."""
    known = {r["n"] for r in graph.execute("MATCH (t:Tool) WHERE t.name IN $st RETURN t.name AS n", {"st": list(steps)})}
    why = [f"{t} is not a tool in the graph" for t in steps if t not in known]
    why += [f"{r['a']} runs before its required prerequisite {r['b']}" for r in graph.execute(
        "MATCH (a:Tool)-[e:DEPENDS_ON]->(b:Tool) WHERE a.name IN $st AND b.name IN $st AND e.required = true "
        "RETURN a.name AS a, b.name AS b ORDER BY a, b", {"st": list(steps)}) if steps.index(r["a"]) < steps.index(r["b"])]
    return "; ".join(why) or None


def accept_skill(store, mem, name, out=None):
    """Write a distilled skill into the authored graph (explicit command only), as skills.py does: (:Skill
    {name: 'skill.<name>', description, path})-[:USES {required, reason, i}]->(:Tool), plus its SKILL.md file and the
    search indexes find_tools reads. Marks it accepted in the memory store. Raises Refused (and marks it refused, nothing
    written) when refusal() finds a step the graph doesn't know or an order that breaks a required DEPENDS_ON edge."""
    steps = next(iter(mem.execute("MATCH (s:Skill {name: $n}) RETURN s.steps AS st", {"n": name})), {}).get("st") or []
    g = relate.connect(str(store), read_only=True)
    why = refusal(g, steps)
    g.close()
    if why:
        mem.execute("MATCH (s:Skill {name: $n}) SET s.status = 'refused'", {"n": name})
        raise Refused(f"skill {name} refused: {why}")
    mem.execute("MATCH (s:Skill {name: $n}) SET s.status = 'accepted'", {"n": name})
    f = export_skill(mem, name, out or Path(store).parent / "skills" / "learned")
    import contracts
    import skills
    body = skills.frontmatter(f.read_text())[1]
    d = next(iter(mem.execute("MATCH (s:Skill {name: $n}) RETURN s.description AS d", {"n": name})))["d"]
    uses = list(mem.execute("MATCH (:Skill {name: $n})-[u:USES]->(t:Tool) RETURN t.name AS t, u.reason AS r, u.i AS i ORDER BY u.i", {"n": name}))
    n = f"skill.{name}"
    db = relate.connect(str(store))
    db.execute(contracts.GRAPH_TYPE)
    db.execute("MERGE (s:Skill {name: $n}) SET s.description = $d, s.body = $b, s.path = $p, s.status = 'accepted', s.steps = $st, "
               "s.words = replace(replace(replace($n, '.', ' '), '-', ' '), '_', ' ')",
               {"n": n, "d": d, "b": body[:4000], "p": str(f), "st": [u["t"] for u in uses]})
    db.execute("MATCH (:Skill {name: $n})-[u:USES]->() DELETE u", {"n": n})
    db.execute("UNWIND $u AS u MATCH (s:Skill {name: $n}), (t:Tool {name: u.t}) CREATE (s)-[:USES {i: u.i, required: true, reason: u.r}]->(t)",
               {"n": n, "u": uses})
    db.execute("CREATE FULLTEXT INDEX skill_text IF NOT EXISTS FOR (s:Skill) ON EACH [s.words, s.description]")
    dims = next(iter(db.execute("MATCH (t:Tool) WHERE t.emb IS NOT NULL RETURN size(t.emb) AS d LIMIT 1")), {}).get("d")
    if dims:  # skills.search_any queries skill_emb whenever there is a key
        db.execute("CREATE VECTOR INDEX skill_emb IF NOT EXISTS FOR (s:Skill) ON s.emb OPTIONS {indexConfig: "
                   f"{{`vector.dimensions`: {dims}, `vector.similarity_function`: 'cosine'}}}}")
        import decompose  # reads .env
        if os.environ.get("OPENAI_API_KEY"):
            db.execute("MATCH (s:Skill {name: $n}) SET s.emb = $e", {"n": n, "e": decompose.embed_one(f"{n} | {d} | {body[:8000]}")})
    db.close()
    return n, f


def _selfcheck():
    import tempfile
    with tempfile.TemporaryDirectory() as d:  # evidence (Cypher over the STEP edges) of single runs
        ev = open_store(None, Path(d) / "e.rl")
        steps = lambda *xs: [{"tool": t, "ok": ok} for t, ok in xs]
        record(ev, "e1", "t", steps(("a", False), ("x", True), ("a", True)))
        record(ev, "e2", "t", steps(("a", False), ("x", True), ("y", True), ("y", True), ("a", True)))
        record(ev, "e3", "t", steps(("a", False), ("x", True)))  # never succeeded: no evidence
        s, f = evidence(ev)
        assert s == {"e1": {("a", "x"): 1.0}, "e2": {("a", "x"): 0.5, ("a", "y"): 0.5}}, s
        assert f["e1"] == {"x": set(), "a": {"x"}}, f
        ev.close()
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
        assert [asof(mem, n) for n in (1, 2, 3, 4, 5, 6)] == [[], [("a", "x", 2)], [("a", "x", 2)], [], [], [("a", "x", 2)]]
        def broken(db):  # a write that fails halfway leaves nothing behind
            _record(db, "r7", "t", fail_fix)
            raise RuntimeError("halfway")
        try:
            atomic(mem, broken)
        except RuntimeError:
            pass
        assert not list(mem.execute("MATCH (r:Run {id: 'r7'}) RETURN r")) and mem.autocommit
        try:  # the graph type's KEY constraint: a second run with the same id is refused by Relate
            mem.execute("CREATE (:Run {id: 'r6'})")
            raise AssertionError("duplicate Run id accepted")
        except relate.Error:
            pass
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
    with tempfile.TemporaryDirectory() as d:  # alternatives (Cypher over STEP edges and their error hints)
        al = open_store(None, Path(d) / "a.rl")
        record(al, "a1", "t", f(("a", False, ["s"]), ("s", True, []), ("r", True, [])))  # r: not pointed to
        record(al, "a2", "t", f(("a", False, ["s"]), ("s", True, []), ("a", True, [])))  # a succeeded later
        record(al, "a3", "t", f(("a", False, []), ("s", True, [])))  # no hint
        assert [(r["run"], r["t"], r["s"]) for r in al.execute(ALTERNATIVES)] == [("a1", "a", "s")]
        al.close()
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
        g.execute("CREATE (:Tool {name: 'b', server: 's', description: 'b'}), (:Tool {name: 'y', server: 's', description: 'y'})")
        g.close()
        assert accept(main, mem, "b", "y") == 1 and accept(main, mem, "b", "y") == 0
        assert review(mem)["learned prerequisites"][0]["accepted"]
        mem.close()
    _factcheck()
    _skillcheck()


def _factcheck():
    err = lambda m: json.dumps({"content": [{"type": "text", "text": m}], "isError": True})
    E1, E2 = err("Error: /usr/bin/pip not found (exit 127)"), err("Error: /opt/pip not found (exit 2)")
    assert error_class(E1) == error_class(E2) == "error: <path> not found (exit <n>)" and error_class(E1) != error_class(err("timeout"))
    call = lambda t, e=None: {"tool": t, "ok": e is None, "error": e or ""}
    with tempfile.TemporaryDirectory() as d:
        mem = open_store(None, Path(d) / "m.rl")
        record(mem, "f1", "t", [call("p", E1), call("p", E2), call("u")])
        assert fails_here(mem) == []  # one run is not enough
        record(mem, "f2", "t", [call("s"), call("p", E2), call("u"), call("s")])
        [f] = review(mem)["fails here"]
        assert {k: f[k] for k in ("tool", "count", "runs", "instead", "status")} == {
            "tool": "p", "count": 3, "runs": ["f1", "f2"], "instead": "u", "status": "proposed"}, f
        assert f["error"] == "Error: /opt/pip not found (exit 2)" and fact_why(f).startswith("failed here 3 times in 2 runs ("), f
        record(mem, "f3", "t", [call("p")])  # p works now: the proposal goes
        assert review(mem)["fails here"] == []
        record(mem, "f4", "t", [call("p", E1)])
        record(mem, "f5", "t", [call("p", err("timeout"))])  # another error: not the same failure
        assert fails_here(mem) == []
        record(mem, "f6", "t", [call("p", err("timeout")), call("q")])
        assert [(f["tool"], f["runs"], f["instead"]) for f in fails_here(mem)] == [("p", ["f5", "f6"], None)]  # f5: nothing ran ok after
        g = relate.connect(str(Path(d) / "g.rl"))
        g.execute("CREATE (:Tool {name: 'p', server: 's', description: 'p'}), (:Tool {name: 'q', server: 's', description: 'q'})")
        g.close()
        try:
            accept_fact(Path(d) / "g.rl", mem, "p")
            raise AssertionError("accepted with no tool to use instead")
        except SystemExit as e:
            assert "name the one to use" in str(e)
        b, why = accept_fact(Path(d) / "g.rl", mem, "p", "q")
        assert b == "q" and why.startswith("failed here 2 times in 2 runs (") and why.endswith("): timeout"), why
        g = relate.connect(str(Path(d) / "g.rl"), read_only=True)
        assert [(r["a"], r["b"], r["w"], r["why"]) for r in g.execute(
            "MATCH (a:Tool)-[d:DEPENDS_ON {kind: 'fix', required: false, source: 'learned'}]->(b:Tool) "
            "RETURN a.name AS a, b.name AS b, d.instead_for AS w, d.instead_why AS why")] == [("p", "q", ["*"], why)]
        g.close()
        record(mem, "f7", "t", [call("p", err("timeout"))])  # an accepted fact keeps its status; its numbers follow the runs
        assert [(f["status"], f["count"], f["instead"]) for f in review(mem)["fails here"]] == [("accepted", 3, "q")]
        mem.close()


def _skillcheck():
    import toolgraph  # noqa: F401  reads .env; the check runs without the key (template descriptions)
    key = os.environ.pop("OPENAI_API_KEY", None)
    E = '{"content": [{"type": "text", "text": "Entity with name a1 not found"}], "isError": true}'
    changes = lambda t: t in ("c", "a")  # c and a change state
    r1 = [("a", False, E), ("s", True, ""), ("c", True, ""), ("a", True, ""), ("s", True, "")]  # the trailing read is not part of it
    r2 = [("s", True, ""), ("a", False, E), ("c", True, ""), ("a", True, "")]
    got = chains([("r1", "t1", r1), ("r2", "t2", r2)], changes)
    assert list(got) == [("s", "c", "a")] and got[("s", "c", "a")]["runs"] == [("r1", "t1"), ("r2", "t2")]
    assert got[("s", "c", "a")]["avoid"] == {"a": (("c",), [("r1", 0, E), ("r2", 1, E)])}  # s had run before r2's failure
    assert chains([("r1", "t", r1)], changes) == {}  # one run is not enough
    assert chains([("r1", "t", r1), ("r3", "t", [("s", True, ""), ("c", True, ""), ("a", True, ""), ("a", False, E)])], changes) == {}  # a failed again
    assert chains([("r1", "t", r1), ("r4", "t", [("c", True, ""), ("s", True, ""), ("a", True, "")])], changes) == {}  # another order
    assert list(chains([(r, "t", [("s", True, ""), ("q", True, "")]) for r in ("x1", "x2")], changes)) == [("s", "q")]  # nothing changes state: last call
    assert chains([(r, "t", [("s", False, ""), ("c", True, "")]) for r in ("x1", "x2")], changes) == {}  # one tool is not a chain
    assert message(E) == "Entity with name a1 not found" and message(E[:62]) == "Entity with name a1 not"
    with tempfile.TemporaryDirectory() as d:
        mem = open_store(None, Path(d) / "m.rl")
        for rid, steps in (("r1", r1), ("r2", r2)):  # no outcome reported yet: never a skill
            record(mem, rid, f"task {rid}", [{"tool": t, "ok": o, "error": e} for t, o, e in steps])
        g = relate.connect(str(Path(d) / "g.rl"))
        g.execute("UNWIND [['a', true], ['c', true], ['s', false], ['q', null]] AS t "
                  "CREATE (:Tool {name: t[0], server: 's', description: t[0], mutates: t[1]})")
        g.execute("MATCH (a:Tool {name: 'a'}), (c:Tool {name: 'c'}) CREATE (a)-[:DEPENDS_ON {kind: 'precondition', reason: 'the entity must exist', required: true}]->(c)")
        assert distil(mem, g) == [] and skills_of(mem) == []  # runs without an outcome
        outcome(mem, "r1", True)
        record(mem, "r2", "task r2", [{"tool": t, "ok": o, "error": e} for t, o, e in r2], done=False)
        assert distil(mem, g) == []  # one done run; r2 not done
        record(mem, "r2", "task r2", [{"tool": t, "ok": o, "error": e} for t, o, e in r2], done=True)
        record(mem, "r1", "task r1", [{"tool": t, "ok": o, "error": e} for t, o, e in r1])  # a rewrite without a report keeps r1's
        assert [r["d"] for r in mem.execute("MATCH (r:Run) RETURN r.done AS d ORDER BY r.seq")] == [True, True]
        assert distil(mem, g) == ["s-then-c-then-a"] and distil(mem, g) == ["s-then-c-then-a"]  # rerun: same graph
        assert [(k["name"], k["status"], k["runs"], k["anti_patterns"]) for k in skills_of(mem)] == [("s-then-c-then-a", "candidate", ["r1", "r2"], 1)]
        assert len(list(mem.execute("MATCH (:AntiPattern)-[g:GROUNDED_IN]->(:Run) RETURN g.i AS i"))) == 2
        record(mem, "r1", "task r1", [{"tool": t, "ok": o, "error": e} for t, o, e in r1])  # a rewritten run keeps its provenance
        assert skills_of(mem)[0]["runs"] == ["r1", "r2"]
        md = skill_md(mem, "s-then-c-then-a")
        assert "2. `c`: a needs it: the entity must exist" in md and "3. `a` (main tool)" in md and "description: \"Use when" in md
        assert "- Don't call `a` before `c`: it failed with \"Entity with name a1 not found\" (r1 step 0, r2 step 1)." in md, md
        assert refusal(g, ["s", "c", "a"]) is None and refusal(g, ["s", "a", "c"]) == "a runs before its required prerequisite c"
        assert refusal(g, ["s", "x.query", "a"]) == "x.query is not a tool in the graph"  # an unknown step
        g.close()
        mem.execute("CREATE (:Skill {name: 'a-then-c', steps: ['a', 'c'], status: 'candidate'})")
        try:
            accept_skill(Path(d) / "g.rl", mem, "a-then-c", Path(d) / "out")
            raise AssertionError("a skill against a required edge was accepted")
        except Refused as e:
            assert str(e) == "skill a-then-c refused: a runs before its required prerequisite c", e
        assert next(iter(mem.execute("MATCH (s:Skill {name: 'a-then-c'}) RETURN s.status AS st")))["st"] == "refused"
        assert not (Path(d) / "out" / "a-then-c").exists()
        mem.execute("MATCH (s:Skill {name: 'a-then-c'}) DELETE s")
        n, f = accept_skill(Path(d) / "g.rl", mem, "s-then-c-then-a", Path(d) / "out")
        assert n == "skill.s-then-c-then-a" and f.read_text() == md.replace("status: candidate", "status: accepted") and skills_of(mem)[0]["status"] == "accepted"
        g = relate.connect(str(Path(d) / "g.rl"), read_only=True)
        assert [(r["t"], r["i"]) for r in g.execute("MATCH (:Skill {name: $n})-[u:USES]->(t:Tool) RETURN t.name AS t, u.i AS i ORDER BY i", {"n": n})] == [("s", 0), ("c", 1), ("a", 2)]
        assert [r["n"] for r in g.execute("MATCH (s:Skill) SEARCH s IN (FULLTEXT INDEX skill_text FOR 'then' LIMIT 5) SCORE AS sc RETURN s.name AS n")] == [n]
        g.close()
        mem.close()
    if key:
        os.environ["OPENAI_API_KEY"] = key


if __name__ == "__main__":
    _selfcheck()
    if len(sys.argv) == 1:
        print("memory: ok")
    import toolgraph as tg
    sys.argv[2:3] = map(tg.locate, sys.argv[2:3])  # a bare store name: stores/
    cmd = sys.argv[1:2]
    if cmd == ["show"]:
        print(json.dumps(show(relate.connect(str(path_of(sys.argv[2])), read_only=True)), indent=1))
    elif cmd == ["asof"]:  # memory.py asof <store.rl> <run number>: what it believed then
        print(json.dumps(asof(relate.connect(str(path_of(sys.argv[2])), read_only=True), sys.argv[3]), indent=1))
    elif cmd == ["review"]:
        print(json.dumps(review(relate.connect(str(path_of(sys.argv[2])), read_only=True)), indent=1))
    elif cmd == ["accept"]:
        m = open_store(sys.argv[2])
        print(f"{accept(sys.argv[2], m, sys.argv[3], sys.argv[4])} edge written to {sys.argv[2]}")
    elif cmd == ["accept-fact"]:
        b, why = accept_fact(sys.argv[2], open_store(sys.argv[2]), sys.argv[3], *sys.argv[4:5])
        print(f"{sys.argv[3]} -> {b}: fails here ({why}), written to {sys.argv[2]}")
    elif cmd == ["skills"]:
        m = open_store(sys.argv[2])
        g = relate.connect(sys.argv[2], read_only=True) if Path(sys.argv[2]).exists() else None
        distil(m, g)
        print(json.dumps(skills_of(m), indent=1))
    elif cmd == ["export-skill"]:
        print(export_skill(relate.connect(str(path_of(sys.argv[2])), read_only=True), sys.argv[3], sys.argv[4]))
    elif cmd == ["accept-skill"]:
        try:
            n, f = accept_skill(sys.argv[2], open_store(sys.argv[2]), sys.argv[3], *sys.argv[4:5])
        except Refused as e:
            sys.exit(str(e))
        print(f"{n} written to {sys.argv[2]} (SKILL.md: {f})")
