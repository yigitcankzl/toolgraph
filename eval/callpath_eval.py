"""The call path on the recorded real-server runs (PREREG "The call path on the recorded real-server runs"), keyless:
how each tool call got from the agent to the real MCP server. Toolgraph arm: through call_tool or direct, names the
resolver changed (first run only: later logs keep the name after the repair), failed calls recovered later in the
same run, and the note serve.checked_call would add to each failure (replayed: the harness never added notes).
Flat and all arms: the names and arguments serve.resolve / serve.coerce would have repaired.

  .venv/bin/python eval/callpath_eval.py          # recompute, compare with results/callpath.json -> "callpath: ok"
  .venv/bin/python eval/callpath_eval.py write    # write results/callpath.json (read by app.py /api/callpath)
"""
import os
os.environ["OPENAI_API_KEY"] = ""
import json  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import relate  # noqa: E402

import serve  # noqa: E402

OUT = ROOT / "results/callpath.json"
M = ("gpt-oss-120b", "qwen3.6-35b-a3b")
SETS = [  # (id, files, store), pinned when the PREREG section was written; the example order is this order
    ("held-out", [f"large-agent-v3-{m}.jsonl" for m in M], "large.rl"),
    ("first-8", [f"large-agent-v2-{m}.jsonl" for m in M], "large.rl"),
    ("1k", [f"large-agent-1k-v3-host-{m}.jsonl" for m in M], "large1k.rl"),
    ("long", ["large-agent-long-gpt-oss-120b.jsonl"], "large.rl"),  # the qwen long file was still being written
    ("first-run", [f"large-agent-{m}.jsonl" for m in M], "large.rl"),  # before the tolerant call_tool: raw names
]
REFUSED = "Toolgraph: not called"


def here():
    """The sets whose store and run logs are on disk: large1k.rl is not in git (208 MB; eval/large_agent.py rebuilds it),
    and a run log may not be committed yet."""
    return {sid for sid, files, store in SETS if (ROOT / store).exists() and all((ROOT / "results" / f).exists() for f in files)}


def name_of(tools, n):
    try:
        return serve.resolve(tools, n)
    except ValueError:
        return None


def replay_note(db, n, c, done):
    """The text serve.checked_call adds after this call today (no memory store): its answer is the recorded one."""
    out = {"content": [{"type": "text", "text": c["result"]}], **({"isError": True} if c["error"] else {})}
    got = serve.checked_call(db, lambda *_: out, n, c.get("arguments"), set(done))
    return got["content"][-1]["text"] if len(got["content"]) > len(out["content"]) else ""


def runs_of(sid, files):
    for f in files:
        for line in open(ROOT / "results" / f):
            yield json.loads(line)


def count(sid, files, db, tools, ex):
    rows = {}
    for r in runs_of(sid, files):
        arm, calls = r["arm"], [c for c in r["calls"] if c["tool"] != "find_tools"]
        x = rows.setdefault(arm, {"set": sid, "arm": arm, "runs": 0, "calls": 0})
        x["runs"] += 1
        x["calls"] += len(calls)
        has_args = any("arguments" in c for c in calls)
        names = [name_of(tools, c["tool"]) for c in calls]
        for c, n in zip(calls, names):  # (b) names and (c) arguments the resolver / coerce change
            if arm != "toolgraph" or sid == "first-run":
                k = "names" if arm != "toolgraph" else "names_sent"
                x.setdefault(k, {"changed": 0, "changed_failed": 0, "refused": 0, "examples": []})
                if n is None:
                    x[k]["refused"] += 1
                elif n != c["tool"]:
                    x[k]["changed"] += 1
                    x[k]["changed_failed"] += bool(c["error"])
                    if f"{c['tool']} -> {n}" not in x[k]["examples"]:
                        x[k]["examples"].append(f"{c['tool']} -> {n}")
            if has_args and n and isinstance(c.get("arguments"), (dict, str)):
                k = "arguments" if arm != "toolgraph" else "arguments_check"
                x.setdefault(k, {"changed": 0, "changed_failed": 0, "examples": []})
                try:
                    fixed = serve.coerce(tools[n], c["arguments"])
                except ValueError:
                    fixed = c["arguments"]
                if fixed != c["arguments"]:
                    x[k]["changed"] += 1
                    x[k]["changed_failed"] += bool(c["error"])
                    if n not in x[k]["examples"]:
                        x[k]["examples"].append(n)
        if arm != "toolgraph":
            continue
        x.setdefault("call_tool", 0)
        x.setdefault("direct", 0)
        x.setdefault("refused", 0)
        x.setdefault("failed", 0)
        x.setdefault("recovered", 0)
        x.setdefault("noted", 0)
        x.setdefault("recovered_note_names_fix", 0)
        done = set()
        for i, (c, n) in enumerate(zip(calls, names)):
            n = n or c["tool"]
            if sid != "first-run":  # (a): the first run did not flag direct calls
                x["direct" if c.get("direct") else "call_tool"] += 1
            if c["result"].startswith(REFUSED):
                x["refused"] += 1
                continue
            if c["error"]:  # (d)
                x["failed"] += 1
                note = replay_note(db, n, c, done)
                x["noted"] += bool(note)
                j = next((j for j in range(i + 1, len(calls)) if (names[j] or calls[j]["tool"]) == n and not calls[j]["error"]), None)
                if j is not None:
                    x["recovered"] += 1
                    between = [(names[k] or calls[k]["tool"]) for k in range(i + 1, j) if not calls[k]["error"]]
                    fix = next((t for t in between if t != n and t in note), None)
                    if fix:
                        x["recovered_note_names_fix"] += 1
                        if "recovered" not in ex:
                            ex["recovered"] = {**where(sid, r, i, c, n, db, done), "kind": "recovered", "sent": sent(c), "tool": n,
                                               "arguments": c.get("arguments"), "answer": c["result"], "note": note,
                                               "then": [{"tool": names[k] or calls[k]["tool"], "error": calls[k]["error"],
                                                         "answer": calls[k]["result"][:120]} for k in range(i + 1, j + 1)],
                                               "fix": fix}
            elif c.get("direct") and "direct" not in ex:
                ex["direct"] = {**where(sid, r, i, c, n, db, done), "kind": "direct", "sent": sent(c), "tool": n, "arguments": c.get("arguments"),
                                "answer": c["result"], "note": replay_note(db, n, c, done)}
            if sid == "first-run" and n != c["tool"] and names[i] and "name" not in ex:
                ex["name"] = {**where(sid, r, i, c, n, db, done), "kind": "name", "sent": c["tool"], "tool": n, "answer": c["result"],
                              "next": next(({"tool": d["tool"], "error": d["error"], "answer": d["result"][:160], "note": replay_note(
                                  db, n, d, done | {names[k] or calls[k]["tool"] for k in range(i, j) if not calls[k]["error"]}),
                                  "hint": [t for t, _ in serve.error_producers(db, n, d["result"])] if d["error"] else []}
                                  for j, d in enumerate(calls) if j > i and d["tool"] == n), None)}
            if not c["error"]:
                done.add(n)
    return list(rows.values())


def where(sid, r, i, c, n, db, done):
    """Where the call sits in its run, and what serve.py does around it: the graph's prerequisites (needs_first, with
    what had run), the find_tools calls before it, and the step serve.main records in the experience memory."""
    import large_agent as la  # the task texts
    task = {**la.SCENARIOS, **la.SCENARIOS_V3, **la.SCENARIOS_LONG}[r["scenario"]]
    return {"set": sid, "model": r["model"], "scenario": r["scenario"], "task": task, "rep": r.get("rep"), "done": r["done"],
            "call": i + 1, "find_calls_before": sum(x["tool"] == "find_tools" for x in r["calls"][:r["calls"].index(c)]),
            "needs": [{"tool": p, "required": req, "ran": ran} for p, _, req, ran in serve.needs_first(db, n, done)],
            "record": {"tool": n, "ok": not c["error"],
                       "hint": [t for t, _ in serve.error_producers(db, n, c["result"])] if c["error"] else []}}


def sent(c):
    return "direct" if c.get("direct") else "call_tool"


def measure():
    rows, ex = [], {}
    for sid, files, store in SETS:
        if sid not in here():
            continue
        db = relate.connect(str(ROOT / store), read_only=True)
        rows += count(sid, files, db, serve.catalog(db), ex)
        db.close()
    tg = [r for r in rows if r["arm"] == "toolgraph"]
    s = lambda k, rs=tg: sum(r.get(k, 0) for r in rs)
    later = [r for r in tg if r["set"] != "first-run"]
    other = [r for r in rows if r["arm"] != "toolgraph"]
    first = next(r for r in tg if r["set"] == "first-run")["names_sent"]
    summary = {
        "toolgraph_calls": s("calls", later), "via_call_tool": s("call_tool", later), "direct": s("direct", later),
        "refused_names": s("refused", later), "run_code": 0,
        "first_run_names_changed": first["changed"], "first_run_names_changed_failed": first["changed_failed"],
        "first_run_names_refused": first["refused"],
        "failed": s("failed"), "recovered": s("recovered"), "noted": s("noted"), "recovered_note_names_fix": s("recovered_note_names_fix"),
        "failed_later": s("failed", later), "recovered_later": s("recovered", later), "noted_later": s("noted", later),
        "recovered_note_names_fix_later": s("recovered_note_names_fix", later),
        "other_arms_calls": s("calls", other),
        "other_arms_names_changed": sum(r["names"]["changed"] for r in other), "other_arms_names_changed_failed": sum(r["names"]["changed_failed"] for r in other),
        "other_arms_args_calls": sum(r["calls"] for r in other if "arguments" in r),
        "other_arms_args_changed": sum(r["arguments"]["changed"] for r in other if "arguments" in r),
        "other_arms_args_changed_failed": sum(r["arguments"]["changed_failed"] for r in other if "arguments" in r),
        "toolgraph_args_check_changed": sum(r["arguments_check"]["changed"] for r in tg if "arguments_check" in r),
    }
    return {"summary": summary, "rows": rows, "examples": [ex[k] for k in ("recovered", "direct", "name") if k in ex],
            "logs": "Toolgraph arm, v2 onwards: name and arguments logged after serve.tolerant (what the agent sent is not kept); "
                    "the harness calls the servers directly, so no Toolgraph note is in any logged result: notes here are replayed."}


def show(a):
    for r in a["rows"]:
        print(r["set"], r["arm"], {k: v for k, v in r.items() if k not in ("set", "arm")})
    for k, v in a["summary"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    a = measure()
    show(a)
    if sys.argv[1:2] == ["write"]:
        json.dump(a, open(OUT, "w"), indent=1)
        sys.exit()
    old = json.load(open(OUT))
    if len(here()) == len(SETS):
        assert a == old, "results/callpath.json differs: run eval/callpath_eval.py write and review the diff"
    else:
        print(f"not here (large1k.rl or an uncommitted run log): sets {', '.join(s for s, *_ in SETS if s not in here())} not recomputed")
        assert a["rows"] == [r for r in old["rows"] if r["set"] in here()]
    print("callpath: ok")
