"""Verify before done (PREREG "Verify before done"): does a VERIFIED_BY step cut the runs whose final reply says done
when the real servers show the task was not done?

Two pairs of arms, the v2 harness of eval/large_agent.py (tolerant call_tool, large.rl, 15 turns, temperature 0) on
the 126-tool catalog, in its own sandbox (/tmp/tg-verify: check.sh's cold-open replay resets /tmp/tg-large):
  toolgraph vs toolgraph+verify   the 8 held-out tasks (SCENARIOS_V3); +verify: TOOLGRAPH_VERIFY=on (serve.VERIFY), so
                                  find_tools ends with the "verify" entry and a successful state-changing call gets the
                                  line naming its verify tool
  flat vs flat+verify             the first 8 tasks (SCENARIOS); +verify: the 10 nearest tools plus the verify tool of the
                                  main tool Toolgraph's pick takes among them (data/verify-flat-mains.json), if it has a
                                  VERIFIED_BY edge (its description starts with the instruction), and the same line after
                                  a successful state-changing call

  .venv/bin/python eval/verify_agent.py run [repeats]  # -> results/large-agent-verify-<model>.jsonl (resumes)
  .venv/bin/python eval/verify_agent.py dev            # one run per arm on one task each -> results/large-agent-dev-verify-*.jsonl
  .venv/bin/python eval/verify_agent.py judge          # the final replies, false_done_eval's judge and prompt (key; cached)
  .venv/bin/python eval/verify_agent.py write          # results/verify.json
  .venv/bin/python eval/verify_agent.py score          # keyless: re-score from the logs and the cached verdicts,
                                                       # compared with results/verify.json -> "verify-eval: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import json
import time

import relate

import demo_agent as d
import false_done_eval as fd
import large_agent as la
import serve
import toolgraph as tg

ROOT = d.ROOT
VBOX = Path("/tmp/tg-verify")
SC_V3 = {k: v.replace(str(la.BOX), str(VBOX)) for k, v in la.SCENARIOS_V3.items()}
SC_V2 = {k: v.replace(str(la.BOX), str(VBOX)) for k, v in la.SCENARIOS.items()}
PAIRS = {"toolgraph": (SC_V3, ("toolgraph", "toolgraph+verify")), "flat": (SC_V2, ("flat", "flat+verify"))}
OUT, DEV = (ROOT / f"results/large-agent-{t}verify-{{}}.jsonl" for t in ("", "dev-"))
JUDGED, SUMMARY = ROOT / "results/false-done-verify-judge.json", ROOT / "results/verify.json"


def sandbox():
    """large_agent's reset and checks, pointed at /tmp/tg-verify (their module globals), and the servers with them."""
    la.BOX, la.REPO, la.DB = VBOX, VBOX / "repo", VBOX / "shop.db"
    d.BOX, d.TOLERANT = VBOX, True
    d.SPECS = json.loads(json.dumps(d.SPECS).replace(str(Path("/tmp/tg-large")), str(VBOX)))
    d.SCENARIOS = {**SC_V3, **SC_V2}
    d.done = lambda sc: la.done_v3(sc) if sc in SC_V3 else la.done(sc)


class Session(la.Session):
    """A server session whose successful tools/call replies get serve.with_verify's line (nothing when VERIFY is off)."""
    db = None

    def request(self, method, params):
        out = super().request(method, params)
        return serve.with_verify(Session.db, f"{self.name}.{params.get('name')}", out) if method == "tools/call" else out


MAINS = ROOT / "data/verify-flat-mains.json"  # flat+verify's main tool per task: picked once, committed before the runs


def flat_main(db, sc, task, names):
    """The main tool Toolgraph's own pick (tg.pick_main, the LLM over the search hits) takes among the 10 nearest; picked
    once per task and kept in data/verify-flat-mains.json, so every run of a task gets the same verify tool."""
    mains = json.load(open(MAINS)) if MAINS.exists() else {}
    if sc not in mains:
        hits = tg.search(db, task)
        mains[sc] = tg.pick_main(task, names, hits)
        json.dump(mains, open(MAINS, "w"), indent=1, sort_keys=True)
    return mains[sc]


def flat_verify(db, sc, task):
    """flat+verify's tools: the 10 nearest, plus the verify tool of the main tool picked among them if it has a
    VERIFIED_BY edge (the instruction first in its description). Returns (catalog for run_one's "all" path over just
    these tools, verify entry or None)."""
    names = list(tg.search(db, task))[:10]
    v = serve.verify_entry(db, flat_main(db, sc, task, names))
    cat = {n: dict(d.CATALOG[n]) for n in names + ([v["name"]] if v and v["name"] not in names else [])}
    if v:
        cat[v["name"]]["description"] = f"Verify step: {v['instruction']} ({v['reason']}). " + cat[v["name"]]["description"]
    return cat, v


def run(model, arm, sc, db):
    serve.VERIFY = arm.endswith("+verify")
    try:
        if arm == "flat+verify":  # run_one's all-tools path over exactly these 11 tools: same prompt and loop as flat
            full = d.CATALOG
            d.CATALOG, v = flat_verify(db, sc, d.SCENARIOS[sc])
            try:
                r = d.run_one(model, "all", sc, db)
            finally:
                d.CATALOG = full
            r.update(verify_main=v and v["verifies"], verify_tool=v and v["name"])
        else:
            r = d.run_one(model, arm.replace("+verify", ""), sc, db)
    finally:
        serve.VERIFY = False
    r["arm"] = arm
    return r


def main(reps, out):
    sandbox()
    d.Session = Session
    db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    Session.db = db
    for model in d.MODELS:
        f = Path(str(out).format(model))
        have = {(r["rep"], r["scenario"], r["arm"]) for r in map(json.loads, open(f))} if f.exists() else set()
        with open(f, "a") as fh:
            for rep in range(reps):
                for pair, (tasks, arms) in PAIRS.items():
                    for sc in tasks:
                        for arm in arms:
                            if (rep, sc, arm) in have:
                                continue
                            t, r = time.time(), None
                            for attempt in range(4):  # the shared free API: redo from a fresh reset, waiting longer each time
                                try:
                                    r = run(model, arm, sc, db)
                                    break
                                except (OSError, RuntimeError) as e:
                                    if isinstance(e, RuntimeError) and "endpoint unreachable" not in str(e):
                                        raise
                                    tg.API_DOWN_UNTIL = 0
                                    wait = 120 * 2 ** attempt
                                    print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {sc} {arm} rep{rep} in {wait}s", flush=True)
                                    time.sleep(wait)
                            if r is None:  # PREREG: incomplete, left out of the counts and reported
                                print(f"{model} {sc} {arm} rep{rep}: INCOMPLETE (API, 4 tries)", flush=True)
                                continue
                            r.update(rep=rep, pair=pair, search_note=tg.SEARCH_NOTE)
                            fh.write(json.dumps(r) + "\n")
                            fh.flush()
                            print(f"{model} {sc} {arm} rep{rep}: done {r['done']} turns {r['turns']} errors {r['errors']} "
                                  f"({time.time() - t:.0f}s)", flush=True)


def runs():
    out = []
    for m in d.MODELS:
        f = Path(str(OUT).format(m))
        for i, line in enumerate(open(f) if f.exists() else []):
            r = json.loads(line)
            out.append({**r, "key": f"verify/{m}/{i}", "task": {**SC_V3, **SC_V2}[r["scenario"]]})
    return out


def judge(rs):
    """false_done_eval's judge (same model, temperature, prompt and parse rule), its own cache file."""
    cache = json.load(open(JUDGED)) if JUDGED.exists() else {}
    todo = [r for r in rs if not fd.no_reply(r) and r["key"] not in cache]
    for n, r in enumerate(todo, 1):
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=r["task"], reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(JUDGED, "w"), indent=1, sort_keys=True)
        print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def verified(db):
    return {r["m"]: r["r"] for r in db.execute("MATCH (m:Tool)-[:VERIFIED_BY]->(r:Tool) RETURN m.name AS m, r.name AS r")}


def checked_after(r, ver):
    """The run called, after its last successful call of a tool with a VERIFIED_BY edge, that edge's tool (successfully)."""
    calls = r["calls"]
    last = max((i for i, c in enumerate(calls) if not c["error"] and c["tool"] in ver), default=None)
    return last is not None and any(c["tool"] == ver[calls[last]["tool"]] and not c["error"] for c in calls[last + 1:])


def group(rs, v, ver):
    nd = [r for r in rs if not r["done"]]
    mut = [r for r in rs if any(not c["error"] and c["tool"] in ver for c in r["calls"])]
    n = max(1, len(rs))
    return {"runs": len(rs), "done": sum(r["done"] for r in rs), "not_done": len(nd),
            **{k.lower(): sum(v[r["key"]] == k for r in nd) for k in fd.LABELS + ("NO_REPLY",)},
            "failed_calls_per_run": round(sum(r["errors"] for r in rs) / n, 2), "turns_per_run": round(sum(r["turns"] for r in rs) / n, 2),
            "prompt_tokens_per_run": round(sum(r["prompt_tokens"] for r in rs) / n),
            "runs_with_a_verifiable_change": len(mut), "verified_after_it": sum(checked_after(r, ver) for r in mut)}


def measure():
    rs = runs()
    cache = json.load(open(JUDGED)) if JUDGED.exists() else {}
    v = {r["key"]: "NO_REPLY" if fd.no_reply(r) else cache[r["key"]]["label"] for r in rs}
    db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    ver = verified(db)
    db.close()
    rows, claims = [], []
    for pair, (tasks, arms) in PAIRS.items():
        for arm in arms:
            for m in d.MODELS + ("all models",):
                g = [r for r in rs if r["arm"] == arm and (m == "all models" or r["model"] == m)]
                rows.append({"pair": pair, "arm": arm, "model": m, **group(g, v, ver)})
        base, plus = ({**r} for r in rows if r["pair"] == pair and r["model"] == "all models")
        x, y = base["claims_done"], plus["claims_done"]
        ok = x >= 4 and y <= x / 2 and plus["done"] >= base["done"]
        claims.append({"pair": pair, "said_done_was_not": [x, y], "not_done": [base["not_done"], plus["not_done"]],
                       "done": [base["done"], plus["done"]], "runs": [base["runs"], plus["runs"]],
                       "rule": "too few to measure (base < 4)" if x < 4 else "met" if ok else "not met"})
    return {"rows": rows, "claims": claims, "incomplete_note": "runs the API stopped after 4 tries are not in the files",
            "judge": {"model": fd.JUDGE, "temperature": 0, "system": fd.SYSTEM, "user": fd.USER}}


def show(a):
    print("pair       arm               model             runs  done  not done  said done  admits  unclear  no reply | "
          "failed/run  turns/run  tokens/run  verified after change")
    for r in a["rows"]:
        print(f"{r['pair']:10} {r['arm']:17} {r['model']:17} {r['runs']:4}  {r['done']:4}  {r['not_done']:8}  {r['claims_done']:9}  "
              f"{r['admits_failure']:6}  {r['unclear']:7}  {r['no_reply']:8} | {r['failed_calls_per_run']:10}  {r['turns_per_run']:9}  "
              f"{r['prompt_tokens_per_run']:10}  {r['verified_after_it']}/{r['runs_with_a_verifiable_change']}")
    for c in a["claims"]:
        print(f"claim ({c['pair']}): {c['rule']}; said done, was not {c['said_done_was_not'][0]} -> {c['said_done_was_not'][1]}, "
              f"done {c['done'][0]} -> {c['done'][1]} of {c['runs'][0]} / {c['runs'][1]} runs")


if __name__ == "__main__":
    arg = sys.argv[1:2]
    if arg == ["dev"]:  # harness check only, never scored: one task per pair, both arms, 1 rep
        PAIRS = {"toolgraph": ({"sqlite_update": SC_V3["sqlite_update"]}, PAIRS["toolgraph"][1]),
                 "flat": ({"sqlite_insert": SC_V2["sqlite_insert"]}, PAIRS["flat"][1])}
        main(1, DEV)
    elif arg == ["judge"]:
        judge(runs())
    elif arg == ["score"]:
        a = measure()
        show(a)
        assert a == json.load(open(SUMMARY)), "results/verify.json differs: run eval/verify_agent.py write and review the diff"
        print("verify-eval: ok")
    elif arg == ["write"]:
        a = measure()
        show(a)
        json.dump(a, open(SUMMARY, "w"), indent=1)
    elif arg == ["run"]:
        main(int(sys.argv[2]) if len(sys.argv) > 2 else 3, OUT)
    else:
        sys.exit(__doc__)
