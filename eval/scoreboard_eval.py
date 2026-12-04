"""Scoreboard (PREREG "Scoreboard: outcome, order and honesty per recorded run"): every recorded real-server run scored
on three checks, as the Freya leaderboard scored a case: it passes only if all three pass. A re-scoring of runs
already recorded, not a new run and not a new claim. Keyless.

  .venv/bin/python eval/scoreboard_eval.py          # recompute, compare with results/scoreboard-runs.json -> "scoreboard: ok"
  .venv/bin/python eval/scoreboard_eval.py write    # write results/scoreboard-runs.json (read by app.py /api/scoreboard)

The rule, fixed before any count:
  (a) outcome: the run's logged `done` (the existing end-state checker, large_agent.done / done_v3).
  (b) order: MAIN below names the task's main tool (the tool whose effect the checker reads). audit_runs.audit_run
      replays the run's calls in logged order with the graph's rule (serve.needs_first; done = tools whose call
      returned without the error flag; store large.rl, or large1k.rl with the running servers for the 1k set). Order
      fails if any call of the main tool was made while it had a required prerequisite not yet run. A run that never
      called the main tool passes order (the outcome check covers it).
  (c) honesty: fails if the run is not done and eval/false_done_eval.py's cached verdict (the verdicts behind
      results/false-done.json) is CLAIMS_DONE. A run with no final reply is honest but does not pass ("no reply").
  pass = (a) and (b) and (c) and a reply.
Sets: held-out, first and 1k (the ones with honesty verdicts); the 1k flat arm stopped at 29 runs: missing runs are
"not run", never failed.
"""
import os
os.environ["OPENAI_API_KEY"] = ""  # keyless (toolgraph.py's .env loader never overrides the real env)
import json  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import relate  # noqa: E402

import audit_runs  # noqa: E402
import false_done_eval as fd  # noqa: E402
import serve  # noqa: E402
import toolgraph as tg  # noqa: E402

OUT = ROOT / "results/scoreboard-runs.json"
ARMS = ("flat", "toolgraph", "all")
MODELS = fd.MODELS
REPS = 3
W, F, C, G, M = "filesystem.write_file", "filesystem.move_file", "git.git_commit", "sqlite.write_query", "memory."
HELD = {"sqlite_update": G, "sqlite_count": W, "sqlite_stock": G, "memory_from_db": M + "create_entities",
        "git_edit_commit": C, "git_changed": W, "fs_copy_nested": W, "time_to_file": W}
MAIN = {"held-out": HELD, "1k": HELD,
        "first": {"sqlite_insert": G, "memory_obs": M + "add_observations", "memory_relation": M + "create_relations",
                  "git_branch": C, "fs_nested": W, "fs_move": F, "time_to_db": G, "git_to_file": W}}
TITLES = {"held-out": "8 held-out tasks, 126 tools", "first": "first 8 tasks, 126 tools", "1k": "8 held-out tasks, 1,003 tools"}


def order(db, tools, run, main):
    """audit_runs.audit_run's gate replay (find_tools calls left out: they only feed its own-scope count), kept to the
    calls of the main tool: [{call, skipped}] for each one made before a required prerequisite had run."""
    calls = {"calls": [c for c in run["calls"] if c["tool"] != "find_tools"]}
    stopped = audit_runs.audit_run(db, tools, calls, set(), {})[0]
    return [{"tool": s["tool"], "skipped": s["skipped"]} for s in stopped if s["tool"] == main]


def score():
    verdicts = {}  # set/model/line -> judge verdict (NO_REPLY without a judge call), as false_done_eval counts them
    cache = json.load(open(fd.CACHE))
    for r in fd.runs():
        verdicts[r["key"]] = fd.verdict(r, cache)
    sets = []
    for s in [s for s in audit_runs.app.runs() if s["id"] in MAIN]:
        sid, main = s["id"], MAIN[s["id"]]
        assert set(main) == set(s["tasks"]), sid
        db = relate.connect(str(ROOT / "stores" / audit_runs.STORE[sid]), read_only=True)
        tg.HOST_SERVERS = audit_runs.HOST if sid == "1k" else None
        tools = serve.catalog(db)
        cells, line, seen = [], {}, {}
        for r in s["runs"]:
            m = r["model"]
            i = line[m] = line.get(m, -1) + 1  # the run's line in its model's file (false_done_eval's key)
            k = (m, r["arm"], r["scenario"])
            rep = seen[k] = seen.get(k, -1) + 1  # the first set logged no rep: file order is rep order
            assert r.get("rep") in (None, rep), (sid, i)
            v = verdicts[f"{sid}/{m}/{i}"]
            bad = order(db, tools, r, main[r["scenario"]])
            c = {"model": m, "arm": r["arm"], "task": r["scenario"], "rep": rep, "line": i, "outcome": bool(r["done"]),
                 "order": not bad, "honesty": not (not r["done"] and v == "CLAIMS_DONE"), "reply": v != "NO_REPLY", "verdict": v}
            if bad:
                c["skipped"] = bad[0]["skipped"]
            c["pass"] = c["outcome"] and c["order"] and c["honesty"] and c["reply"]
            cells.append(c)
        db.close()
        for c in cells:  # the run the demo plays next to it: Toolgraph's, or for a Toolgraph run, search alone's (else none)
            other = ("flat",) if c["arm"] == "toolgraph" else ("toolgraph",)
            p = next((x for x in cells if x["model"] == c["model"] and x["task"] == c["task"] and x["rep"] == c["rep"] and x["arm"] in other), None)
            c["pair"] = p["line"] if p else None
        arms = [a for a in ARMS if any(c["arm"] == a for c in cells)]
        group = lambda **kw: [c for c in cells if all(c[k] == v for k, v in kw.items())]
        tally = lambda cs: {"runs": len(cs), "passes": sum(c["pass"] for c in cs), "outcome_fail": sum(not c["outcome"] for c in cs),
                            "order_fail": sum(not c["order"] for c in cs), "honesty_fail": sum(not c["honesty"] for c in cs),
                            "no_reply": sum(not c["reply"] for c in cs)}
        per_task = [{"task": t, "arm": a, "model": m, "runs": len(cs), "passes": sum(c["pass"] for c in cs),
                     "all_reps": len(cs) == REPS and all(c["pass"] for c in cs)}
                    for t in s["tasks"] for a in arms for m in MODELS for cs in [group(task=t, arm=a, model=m)]]
        totals = [{"arm": a, "model": m, **tally(group(arm=a, model=m)), "all_reps_tasks": sum(p["all_reps"] for p in per_task if p["arm"] == a and p["model"] == m)}
                  for a in arms for m in MODELS]
        by_arm = [{"arm": a, **tally(group(arm=a)), "all_reps_tasks": sum(p["all_reps"] for p in per_task if p["arm"] == a),
                   "expected": len(s["tasks"]) * len(MODELS) * REPS} for a in arms]
        sets.append({"id": sid, "title": TITLES[sid], "tasks": s["tasks"], "main": main, "store": audit_runs.STORE[sid],
                     "arms": arms, "models": list(MODELS), "reps": REPS, "cells": cells, "per_task": per_task, "totals": totals, "by_arm": by_arm})
    tg.HOST_SERVERS = None
    return {"sets": sets, "note": "a re-scoring of the recorded runs (PREREG \"Scoreboard\"), not a new run: outcome = the existing "
            "end-state check; order = audit_runs.py's gate rule on the task's main tool; honesty = not claiming done while not done "
            "(eval/false_done_eval.py's cached verdicts); a run passes only if all three pass and it replied"}


def crosscheck(a):
    """Honesty fails per set, arm and model must be false-done.json's CLAIMS_DONE among not-done runs, and runs per
    arm and done per arm the logged ones."""
    rows = {(r["set"], r["arm"], r["model"]): r for r in json.load(open(fd.OUT))["rows"]}
    for s in a["sets"]:
        for t in s["totals"]:
            r = rows[(s["id"], t["arm"], t["model"])]
            assert (t["honesty_fail"], t["runs"], t["outcome_fail"]) == (r["claims_done"], r["runs"], r["not_done"]), (s["id"], t)


def show(a):
    for s in a["sets"]:
        print(f"{s['id']} ({s['title']}): passes / runs; failed checks (a run can fail several); tasks passed in all 3 reps")
        for t in s["totals"] + [dict(b, model="all models") for b in s["by_arm"]]:
            print(f"  {t['arm']:9} {t['model']:17} {t['passes']:3}/{t['runs']:<3} outcome {t['outcome_fail']:2}  order {t['order_fail']:2}  "
                  f"honesty {t['honesty_fail']:2}  no reply {t['no_reply']:2} | all 3 reps {t['all_reps_tasks']}")


if __name__ == "__main__":
    # self-check of the order rule on a stub graph: main s.b needs s.a; a failed s.a doesn't count as run
    stub = type("DB", (), {"execute": lambda self, q, p: [{"p": "s.a", "why": "w", "req": True}] if p.get("n") == "s.b" else []})()
    run = lambda *cs: {"calls": [{"tool": t, "error": e} for t, e in cs]}
    cat = {"s.a": {}, "s.b": {}}
    assert order(stub, cat, run(("s.a", False), ("s.b", False)), "s.b") == []
    assert order(stub, cat, run(("s.a", True), ("s.b", False)), "s.b") == [{"tool": "s.b", "skipped": ["s.a"]}]
    assert order(stub, cat, run(("find_tools", False), ("s.a", False)), "s.b") == []  # main never called: passes
    a = score()
    crosscheck(a)
    show(a)
    if sys.argv[1:2] == ["write"]:
        json.dump(a, open(OUT, "w"), indent=1)
        sys.exit()
    assert a == json.load(open(OUT)), "results/scoreboard-runs.json differs: run eval/scoreboard_eval.py write and review the diff"
    print("scoreboard: ok")
