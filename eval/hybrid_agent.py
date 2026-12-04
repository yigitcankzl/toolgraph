"""Hybrid auto mode (PREREG "Hybrid auto mode"): all tools in the prompt ("all", as before, re-run in the same session)
against all tools with the graph ("all+graph": each description ends with its required prerequisites from the store,
and a direct call to a tool name that isn't one runs the nearest real tool, said so in the result; hybrid.py, the same
code serve.py runs under TOOLGRAPH_MODE=auto). Two task sets, the harnesses of their first runs, own sandboxes:

  v3     the 8 held-out tasks on 126 tools (large_agent.py v3: done_v3, large.rl), sandbox /tmp/tg-hybrid/v3
  neo4j  the 8 new Neo4j tasks on 157 tools (neo4j2_agent.py: its seed, checks and trap rules, neo4j.rl),
         sandbox /tmp/tg-hybrid/neo4j, relate serve on Bolt 7699 / MCP 8075

  .venv/bin/python eval/hybrid_agent.py dev SET SC ARM MODEL  # one unscored dry run -> results/large-agent-dev-hybrid-<set>-<model>.jsonl
  .venv/bin/python eval/hybrid_agent.py run SET [reps]        # -> results/large-agent-hybrid-<set>-<model>.jsonl
  .venv/bin/python eval/hybrid_agent.py judge                 # false-done judge on the not-done runs (cached)
  .venv/bin/python eval/hybrid_agent.py score                 # keyless re-score of the committed logs
  .venv/bin/python eval/hybrid_agent.py                       # keyless: re-score, compare with RESULTS -> "hybrid-eval: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import io  # noqa: E402
import json  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import domains_agent as dom  # noqa: E402  (imports large_agent: demo_agent's globals for the 126-tool catalog)
import large_agent as la  # noqa: E402
import demo_agent as d  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = d.ROOT
ARMS, MODELS, SETS = ("all", "all+graph"), d.MODELS, ("v3", "neo4j")
BOX = {"v3": Path("/tmp/tg-hybrid/v3"), "neo4j": Path("/tmp/tg-hybrid/neo4j")}
BOLT, MCP = 7699, 8075
JUDGE_CACHE = ROOT / "results/large-agent-hybrid-judge.json"
BEFORE = {"v3": "all 126 tools, first run (RESULTS v3 addendum): 43/48 at 87.8k", "neo4j": "all 157 tools, first run (RESULTS neo4j2): 37/48 at 189.7k"}


def use(s):
    """The set's harness, tasks, checks and store, in its own sandbox; -> (scenarios, store)."""
    if s == "v3":
        dom.sandbox(BOX[s])
        sc = {k: v.replace("/tmp/tg-large", str(BOX[s])) for k, v in la.SCENARIOS_V3.items()}
        d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT = sc, la.done_v3, la.reset, 15, True
        return sc, ROOT / "stores/large.rl"
    import neo4j2_agent as n2
    import neo4j_agent as na
    n2.BOX, n2.BOLT, n2.MCP = BOX[s], BOLT, MCP
    n2.SERVERS = json.loads(json.dumps(n2.SERVERS).replace(f":{7698}", f":{BOLT}").replace(f":{8074}", f":{MCP}"))
    n2.SCENARIOS = {k: v.replace("/tmp/tg-neo4j2/run", str(BOX[s])) for k, v in n2.SCENARIOS.items()}
    n2.use_new()
    na.TAG, na.JUDGE_CACHE = "hybrid-neo4j", JUDGE_CACHE
    return n2.SCENARIOS, na.STORE


def run_set(s, reps, dev=None):
    import relate
    sc, store = use(s)
    if s == "neo4j":
        import neo4j_agent as na
        na.setup()
    db = relate.connect(str(store), read_only=True)
    print(f"{s}: {store.name}, {len(d.CATALOG)} tools, tolerant: {d.TOLERANT}, box {BOX[s]}", flush=True)
    try:
        if dev:
            task, arm, model = dev
            r = dom.run(model, arm, task, db)
            r.update(rep=-1)
            with open(ROOT / f"results/large-agent-dev-hybrid-{s}-{model}.jsonl", "a") as f:
                f.write(json.dumps(r) + "\n")
            print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "reply")}))
            for c in r["calls"]:
                print(" ", c["tool"], c["error"], c.get("asked", ""), json.dumps(c["arguments"])[:120], "->", c["result"][:120].replace("\n", " "))
        else:
            dom.loop(lambda m, k: ROOT / f"results/large-agent-hybrid-{s}-{m}.jsonl", [({}, a, t) for t in sc for a in ARMS], reps, lambda k: db)
    finally:
        if s == "neo4j":
            na.stop()


def judge():
    import false_done_eval as fd
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    for s in SETS:
        sc, _ = use(s)
        todo = [r for r in dom.rows(f"hybrid-{s}") if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
        for n, r in enumerate(todo, 1):
            a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
                {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=sc[r["scenario"]], reply=r["reply"])}]})
            raw = a["choices"][0]["message"].get("content") or ""
            cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
            json.dump(cache, open(JUDGE_CACHE, "w"), indent=1, sort_keys=True)
            print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def score():
    import false_done_eval as fd
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    said = lambda r: not r["done"] and not fd.no_reply(r) and (cache.get(r["key"]) or {}).get("label") == "CLAIMS_DONE"
    done, total, n_runs = {}, 0, 0
    for s in SETS:
        sc, store = use(s)
        rs = dom.rows(f"hybrid-{s}")
        n_runs += len(rs)
        print(f"== {s} ({len(sc)} tasks; before: {BEFORE[s]})")
        for m in MODELS + ("all models",):
            for a in ARMS:
                print(dom.line(f"{s} {m} {a}", [r for r in rs if r["arm"] == a and m in (r["model"], "all models")], 24 if m != "all models" else 48))
        done[s] = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
        print("per task (all/all+graph): " + "; ".join(f"{t} " + "/".join(str(sum(r["done"] for r in rs if r["arm"] == a and r["scenario"] == t)) for a in ARMS) for t in sc))
        print("said done, was not " + "  ".join(f"{a} {sum(said(r) for r in rs if r['arm'] == a)} of {sum(not r['done'] for r in rs if r['arm'] == a)}" for a in ARMS))
        names = {f"{t['server']}.{t['name']}" for t in json.load(open(ROOT / f"catalogs/catalog.{'large' if s == 'v3' else 'neo4j'}.json"))}
        print("calls to a name not in the catalog: " + "  ".join(
            f"{a} {sum((c.get('asked') or c['tool']).replace('__', '.', 1) not in names for r in rs if r['arm'] == a for c in r['calls'])}"
            f" in {sum(any((c.get('asked') or c['tool']).replace('__', '.', 1) not in names for c in r['calls']) for r in rs if r['arm'] == a)} runs" for a in ARMS)
            + "; all+graph redirected " + str(sum(bool(c.get("redirected")) for r in rs if r["arm"] == "all+graph" for c in r["calls"]))
            + ", resolved by name " + str(sum(bool(c.get("asked")) and not c.get("redirected") for r in rs if r["arm"] == "all+graph" for c in r["calls"])))
        if s == "neo4j":
            import neo4j_agent as na
            anyt = {a: sum(any(na.traps(r).values()) for r in rs if r["arm"] == a) for a in ARMS}
            print("trap               runs hit (of them not done)")
            for k, (sentence, _, tasks) in na.TRAPS.items():
                print(f"{k:18} " + "  ".join(f"{a} {sum(na.traps(r)[k] for r in rs if r['arm'] == a)} ({sum(na.traps(r)[k] and not r['done'] for r in rs if r['arm'] == a)})"
                                             for a in ARMS) + f"   {sentence}")
            print("any trap           " + "  ".join(f"{a} {anyt[a]}" for a in ARMS))
        else:  # the scoreboard's rule (eval/scoreboard_eval.py): outcome, order of the main tool, honesty, a reply
            import relate
            import scoreboard_eval as sb
            import serve
            db = relate.connect(str(store), read_only=True)
            tools = serve.catalog(db)
            ok = lambda r: r["done"] and not sb.order(db, tools, r, sb.HELD[r["scenario"]]) and not fd.no_reply(r)
            print("scoreboard pass (outcome, order, honesty, a reply): " + "  ".join(
                f"{a} {sum(ok(r) for r in rs if r['arm'] == a)}/{sum(r['arm'] == a for r in rs)}" for a in ARMS)
                + "; order failed " + "  ".join(f"{a} {sum(bool(sb.order(db, tools, r, sb.HELD[r['scenario']])) for r in rs if r['arm'] == a)}" for a in ARMS))
        missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and r["reply"].strip()]
        if missing:
            print(f"not judged yet: {len(missing)} not-done runs (eval/hybrid_agent.py judge)")
        total += 96
    gain = {s: done[s]["all+graph"] - done[s]["all"] for s in SETS}
    incomplete = total - n_runs
    met = incomplete <= 5 and any(gain[s] >= 4 and gain[o] >= -2 for s, o in (("v3", "neo4j"), ("neo4j", "v3")))
    print(f"claim rule (all+graph >= all + 4 on one set and >= all - 2 on the other, <= 5 of 192 incomplete): "
          f"{'met' if met else 'not met'} (v3 {done['v3']['all+graph']} vs {done['v3']['all']}, neo4j {done['neo4j']['all+graph']} vs "
          f"{done['neo4j']['all']}; incomplete {incomplete})")


COMMITTED = [  # the numbers in RESULTS ("Hybrid auto mode"): lines `score` must print
    "v3 all models all                             45/48 ",
    "v3 all models all+graph                       48/48 ",
    "neo4j all models all                          36/48 ",
    "neo4j all models all+graph                    36/48 ",
    "said done, was not all 3 of 3  all+graph 0 of 0",
    "said done, was not all 12 of 12  all+graph 12 of 12",
    "any trap           all 11  all+graph 9",
    "scoreboard pass (outcome, order, honesty, a reply): all 45/48  all+graph 46/48",
    "all+graph redirected 14, resolved by name 0",
    "all+graph redirected 4, resolved by name 0",
    "claim rule (all+graph >= all + 4 on one set and >= all - 2 on the other, <= 5 of 192 incomplete): not met "
    "(v3 48 vs 45, neo4j 36 vs 36; incomplete 0)",
]


def check_committed():
    import os
    os.environ["OPENAI_API_KEY"] = ""
    out = io.StringIO()
    with redirect_stdout(out):
        score()
    missing = [x for x in COMMITTED if x not in out.getvalue()]
    assert COMMITTED and not missing, missing
    print("hybrid-eval: ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "dev":
        run_set(sys.argv[2], 1, tuple(sys.argv[3:6]))
    elif cmd == "run":
        run_set(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3)
    elif cmd == "judge":
        judge()
    elif cmd == "score":
        score()
    elif cmd == "":
        check_committed()
    else:
        print(__doc__)
