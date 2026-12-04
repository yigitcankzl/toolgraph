"""Offline audit of the recorded real-server agent runs (PREREG "Offline audit of the recorded real-server runs"),
keyless: which calls TOOLGRAPH_GATE=block would have stopped (serve.needs_first, as serve.checked_call does), and
which calls TOOLGRAPH_SCOPE=plan would have refused (outside the keyless find_tools answer for the task).

  .venv/bin/python eval/audit_runs.py          # recompute, print, compare with results/audit-runs.json -> "audit: ok"
  .venv/bin/python eval/audit_runs.py write    # write results/audit-runs.json (read by app.py /api/guard)
"""
import os
os.environ["OPENAI_API_KEY"] = ""  # keyless find_tools (toolgraph.py's .env loader never overrides the real env)
import json  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import relate  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root

import app  # noqa: E402
import serve  # noqa: E402
import toolgraph as tg  # noqa: E402

OUT = app.ROOT / "results/audit-runs.json"
STORE = {"first": "large.rl", "held-out": "large.rl", "1k": "large1k.rl"}  # app.runs() set -> the store that run used, in stores/
HOST = sorted(json.load(open(app.ROOT / "catalogs/servers.large.json"))["mcpServers"])  # 1k-v3-host: only the running servers


def scope_of(db, task):
    return sorted(t["name"] for t in serve.find_tools(db, task) if t.get("kind") != "skill")


def audit_run(db, tools, r, scope, answers):
    """One run, in logged order: calls the gate would have stopped; calls outside the task's scope; calls outside the
    run's own last find_tools answer (answers: task -> scope, recomputed keyless)."""
    done, stopped, outside, own, last = set(), [], [], [], None
    for i, c in enumerate(r["calls"]):
        if c["tool"] == "find_tools":
            t = (c.get("arguments") or {}).get("task")
            if t is None:  # the first run (v2) did not log find_tools' arguments: the own scope can't be replayed
                own = None
            elif own is not None:
                last = answers.setdefault(t, set(scope_of(db, t)))
            continue
        try:
            n = serve.resolve(tools, c["tool"])
        except ValueError:
            n = c["tool"]  # not a tool of the store: no prerequisites, outside every scope
        miss = [(p, why) for p, why, req, ran in serve.needs_first(db, n, done) if req and not ran]
        if miss:
            stopped.append({"call": i + 1, "tool": n, "skipped": [p for p, _ in miss], "reason": miss[0][1], "failed": bool(c["error"])})
        if n not in scope:
            outside.append({"tool": n, "failed": bool(c["error"])})
        if own is not None and last is not None and n not in last:
            own.append({"tool": n, "failed": bool(c["error"])})
        if not c["error"]:
            done.add(n)
    return stopped, outside, own


def audit(sets=None):
    rows, examples, sizes, broke = [], [], {}, []
    for s in app.runs():
        if sets and s["id"] not in sets or s["id"] not in STORE:  # the sets the audit was registered on
            continue
        db = relate.connect(str(app.ROOT / "stores" / STORE[s["id"]]), read_only=True)
        tg.HOST_SERVERS = HOST if s["id"] == "1k" else None
        tools = serve.catalog(db)
        scope = {k: scope_of(db, task) for k, task in s["tasks"].items()}
        sizes[s["id"]] = {"catalog": len(tools), "scope": {k: len(v) for k, v in scope.items()}}
        answers = {}
        for arm in sorted({r["arm"] for r in s["runs"]}):
            rs = [r for r in s["runs"] if r["arm"] == arm]
            got = [(r, *audit_run(db, tools, r, set(scope[r["scenario"]]), answers)) for r in rs]
            fired = [r for r, st, *_ in got if st]
            quiet = [r for r, st, *_ in got if not st]
            ok_out = lambda o: [x for x in o if not x["failed"]]
            row = {"set": s["id"], "arm": arm, "runs": len(rs), "calls": sum(len([c for c in r["calls"] if c["tool"] != "find_tools"]) for r in rs),
                   "gate_stops": sum(len(st) for _, st, *_ in got), "fired_runs": len(fired), "fired_done": sum(r["done"] for r in fired),
                   "quiet_runs": len(quiet), "quiet_done": sum(r["done"] for r in quiet), "done_runs": sum(r["done"] for r in rs),
                   "scope_broken_done": sum(1 for r, _, o, _ in got if r["done"] and ok_out(o)),
                   "scope_refused_failed_calls": sum(len(o) - len(ok_out(o)) for _, _, o, _ in got)}
            if arm == "toolgraph":  # of the done runs whose find_tools calls logged their task
                row["own_scope_done_runs"] = sum(1 for r, _, _, w in got if r["done"] and w is not None)
                row["own_scope_broken_done"] = sum(1 for r, _, _, w in got if r["done"] and w is not None and ok_out(w))
            rows.append(row)
            broke += sorted({x["tool"] for r, _, o, _ in got if r["done"] for x in ok_out(o)})
            for r, st, *_ in got:
                examples += [{"set": s["id"], "model": r["model"], "arm": arm, "scenario": r["scenario"], "rep": r.get("rep"),
                              "done": r["done"], **x} for x in st]
        db.close()
    tg.HOST_SERVERS = None
    # examples for the page: runs that failed first, one per (tool, skipped prerequisite)
    seen, picked = set(), []
    for e in sorted(examples, key=lambda e: (e["done"], e["set"] != "held-out", e["arm"], e["scenario"])):
        if (e["tool"], e["skipped"][0]) not in seen:
            seen.add((e["tool"], e["skipped"][0]))
            picked.append(e)
    sum_ = lambda k: sum(r[k] for r in rows)
    fired, quiet = sum_("fired_runs"), sum_("quiet_runs")
    x = 100 * (fired - sum_("fired_done")) / fired if fired else 0
    y = 100 * (quiet - sum_("quiet_done")) / quiet if quiet else 0
    pooled = {"calls": sum_("calls"), "gate_stops": sum_("gate_stops"), "fired_runs": fired, "fired_not_done": fired - sum_("fired_done"),
              "quiet_runs": quiet, "quiet_not_done": quiet - sum_("quiet_done"), "fired_fail_pct": round(x, 1), "quiet_fail_pct": round(y, 1),
              "predicts_failure": fired >= 10 and quiet >= 10 and x - y >= 20,  # the pre-registered rule
              "done_runs": sum_("done_runs"), "scope_broken_done": sum_("scope_broken_done"),
              "scope_tools_outside": sorted(set(broke))}
    return {"rows": rows, "pooled": pooled, "sizes": sizes, "examples": picked[:3], "stops_by_tool": count_by(examples)}


def count_by(examples):
    out = {}
    for e in examples:
        k = f"{e['tool']} before {e['skipped'][0]}"
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def show(a):
    print("set       arm        runs  calls  gate stops  runs fired (done)  runs quiet (done)  scope breaks done runs  (own find_tools)")
    for r in a["rows"]:
        print(f"{r['set']:9} {r['arm']:9} {r['runs']:5} {r['calls']:6} {r['gate_stops']:11} {r['fired_runs']:10} ({r['fired_done']:3})"
              f" {r['quiet_runs']:10} ({r['quiet_done']:3}) {r['scope_broken_done']:10}/{r['done_runs']:<3}"
              + (f" {r['own_scope_broken_done']:12}/{r['own_scope_done_runs']}" if "own_scope_broken_done" in r else ""))
    p = a["pooled"]
    print(f"pooled: the gate would have stopped {p['gate_stops']} of {p['calls']} calls; runs it fires on fail {p['fired_not_done']}/"
          f"{p['fired_runs']} ({p['fired_fail_pct']}%), runs it doesn't {p['quiet_not_done']}/{p['quiet_runs']} ({p['quiet_fail_pct']}%); "
          f"predicts failure (rule: 10+ runs a side, 20+ points): {'yes' if p['predicts_failure'] else 'no'}")
    print(f"scope: done runs broken {p['scope_broken_done']}/{p['done_runs']}; tools outside: {', '.join(p['scope_tools_outside']) or 'none'}")
    for k, v in a["sizes"].items():
        print(f"scope size {k}: {min(v['scope'].values())}-{max(v['scope'].values())} of {v['catalog']} tools")


if __name__ == "__main__":
    # self-check: a call before its required prerequisite is a stop; after it ran, none; a failed call doesn't count as run
    stub = type("DB", (), {"execute": lambda self, q, p: [{"p": "s.a", "why": "w", "req": True}] if p.get("n") == "s.b" else []})()
    calls = lambda *cs: {"calls": [{"tool": t, "error": e} for t, e in cs]}
    cat = {"s.a": {}, "s.b": {}}
    assert [x["tool"] for x in audit_run(stub, cat, calls(("s.b", False), ("s.a", False), ("s.b", False)), {"s.a", "s.b"}, {})[0]] == ["s.b"]
    assert len(audit_run(stub, cat, calls(("s.a", True), ("s.b", False)), {"s.b"}, {})[0]) == 1
    assert audit_run(stub, cat, calls(("s.a", True), ("s.b", False)), {"s.b"}, {})[1] == [{"tool": "s.a", "failed": True}]
    have = os.path.exists(app.ROOT / "stores" / STORE["1k"])  # large1k.rl is in git (46 MB); skipped if absent
    a = audit(None if have else {"first", "held-out"})
    show(a)
    if sys.argv[1:2] == ["write"]:
        json.dump(a, open(OUT, "w"), indent=1)
        sys.exit()
    old = json.load(open(OUT))
    if have:
        assert a == old, "results/audit-runs.json differs: run eval/audit_runs.py write and review the diff"
    else:
        print("large1k.rl not here: the 1,003-tool rows are not recomputed")
        assert a["rows"] == [r for r in old["rows"] if r["set"] != "1k"]
    print("audit: ok")
