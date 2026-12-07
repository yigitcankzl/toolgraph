"""Long tasks: does the graph learn the missing step? (PREREG "Long tasks: does the graph learn the missing step?")

The learning step, no agent and no API call (the skill embedding aside, as accept_skill does with a key). The recorded
agent runs on the 126-tool catalog and the real servers go into a fresh experience-memory store next to a copy of
large.rl, in a fixed order, through memory.py unchanged: memory.record per run (each run one session, as serve.py
records it: the calls that reached a running server, the error text as serve.py stores it, the error-hint tools from
serve.error_producers on large.rl), then the run's replay candidates (memory.pending) checked in throwaway sandboxes
(memory.replay, the shipped default servers filesystem, git, memory, time) and stored (memory.add_check). Then
memory.distil without a key (the template description: no LLM writes any of a skill). Fixed accept rule, no human
choice: every LEARNED edge memory.review marks promoted goes into the copy with memory.accept, every distilled skill
candidate with memory.accept_skill. Everything learned and accepted -> results/long-learned-learning.json, the
SKILL.md files -> results/long-learned-skills/. Descriptive, not used by any run: the same procedure on the 34 long
runs alone (key "long_only" in the JSON).

  .venv/bin/python eval/long_learn.py learn     # -> /tmp/tg-long-learned-work/large-learned.rl (+ .memory.rl)
  .venv/bin/python eval/large_agent.py long-learned [repeats]   # then the scored runs on the held-out variants
  .venv/bin/python eval/long_learn.py show      # keyless: what was learned and accepted, from the committed JSON
  .venv/bin/python eval/long_learn.py score     # keyless: the scored runs, the claim rule

`learn` ran with memory.py before 908c53c (skills from any run whose last state-changing call worked); with the
current memory.py it distils no skill, because it reports no outcome. PREREG "Long tasks, learning from done runs only":
the same input with each run's recorded `done` as the host's outcome (memory.record(..., done=)), the same accept rule
through the current accept_skill (which refuses a skill a step of which is not a tool in the graph or which breaks a
required DEPENDS_ON order: memory.refusal), edges accepted before skills, the same judge:

  .venv/bin/python eval/long_learn.py learn2    # -> /tmp/tg-long-learned2-work/large-learned.rl (+ .memory.rl)
  .venv/bin/python eval/large_agent.py long-learned2 [repeats]  # both arms again, own sandbox /tmp/tg-long-learned2
  .venv/bin/python eval/long_learn.py show2     # keyless, from results/long-learned2-learning.json
  .venv/bin/python eval/long_learn.py score2    # keyless: the scored runs, the claim rule
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (memory, serve, ...) at the repo root
import json
import os
import shutil
import time

import relate

import memory
import serve

ROOT = Path(__file__).resolve().parents[1]
WORK = Path("/tmp/tg-long-learned-work")
MODELS = ("gpt-oss-120b", "qwen3.6-35b-a3b")
SETS = ("", "v2-", "v3-", "long-")  # first run, second run, held-out tasks, long tasks: in the order they were run
INPUT = [(s, f"results/large-agent-{s}{m}.jsonl") for s in SETS for m in MODELS]
OUT = ROOT / "results/long-learned-learning.json"
SKILLS_OUT = ROOT / "results/long-learned-skills"
SPECS = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]


def tasks_of(s):
    sys.path.insert(0, str(ROOT / "eval"))
    import large_agent as la
    return {"": la.SCENARIOS, "v2-": la.SCENARIOS, "v3-": la.SCENARIOS_V3, "long-": la.SCENARIOS_LONG}[s]


def steps_of(calls, hdb):
    """A logged run's calls as serve.py's memory trail: only calls that reached a running server (not find_tools, not
    an unknown server, not a Toolgraph refusal); the error as serve.py stores it (the MCP result's JSON, 300 chars)."""
    out = []
    for c in calls:
        name, res = c["tool"], c.get("result") or ""
        if "." not in name or name.split(".", 1)[0] not in SPECS or res.startswith(("unknown server", "Toolgraph: not called")):
            continue
        bad = bool(c["error"])
        out.append({"tool": name, "ok": not bad, "args": c.get("arguments") or {},
                    "error": json.dumps({"content": [{"type": "text", "text": res}], "isError": True})[:300] if bad else "",
                    "hint": [t for t, _ in serve.error_producers(hdb, name, res)] if bad else []})
    return out


def learn_into(store, files, log, outcome=False):
    """Record the runs of files (in order) into store's memory, replay their candidates, distil, accept by the rule.
    outcome: each run's recorded done is reported as the host's outcome (learn2)."""
    for p in (store, memory.path_of(store)):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    shutil.copy(ROOT / "stores/large.rl", store)
    mem = memory.open_store(store)
    hdb = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    runs, replays = 0, []
    for s, f in files:
        tasks = tasks_of(s)
        for i, line in enumerate(open(ROOT / f)):
            r = json.loads(line)
            rid = f"{s or 'v1-'}{r['model']}-{i}-{r['scenario']}-{r['arm']}"
            steps = steps_of(r["calls"], hdb)
            if not steps:
                continue
            memory.record(mem, rid, tasks[r["scenario"]], steps, done=bool(r["done"]) if outcome else None)
            runs += 1
            for t, x, at, ax in memory.pending(steps):
                v = memory.replay(SPECS, t, x, at, ax)
                memory.add_check(mem, rid, t, x, v)
                replays.append({"run": rid, "tool": t, "needs": x, "verdict": v})
            print(f"{log}: {rid} {len(steps)} steps, {sum(not s_['ok'] for s_ in steps)} failed", flush=True)
    hdb.close()
    key = os.environ.pop("OPENAI_API_KEY", None)  # the template description: no LLM writes any of a skill
    try:
        g = relate.connect(str(store), read_only=True)
        memory.distil(mem, g)
        g.close()
    finally:
        if key:
            os.environ["OPENAI_API_KEY"] = key
    review = memory.review(mem)
    skills = memory.skills_of(mem)
    return mem, runs, replays, review, skills


def learn():
    WORK.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    # descriptive: the 34 long runs alone (never accepted into a store any run uses)
    _, n_long, rp_long, rv_long, sk_long = learn_into(WORK / "long-only.rl", [x for x in INPUT if x[0] == "long-"], "long-only")
    long_only = {"runs": n_long, "replays": rp_long, "learned": rv_long, "skills": sk_long}
    store = WORK / "large-learned.rl"
    mem, runs, replays, review, skills = learn_into(store, INPUT, "input")
    accepted_edges = []
    for e in review["learned prerequisites"]:
        if e["promoted"]:  # the rule: every promoted edge
            n = memory.accept(store, mem, e["tool"], e["needs"])
            accepted_edges.append({**e, "written": n})
    shutil.rmtree(SKILLS_OUT, ignore_errors=True)
    accepted_skills = []
    for s in skills:  # the rule: every distilled candidate (chains() already needs 2+ runs)
        name, f = memory.accept_skill(store, mem, s["name"], SKILLS_OUT)
        accepted_skills.append({**s, "graph_name": name, "skill_md": Path(f).read_text()})
    mem.close()
    out = {"input": [f for _, f in INPUT], "runs_recorded": runs, "replays": replays, "learned": review,
           "accepted_edges": accepted_edges, "accepted_skills": accepted_skills, "long_only": long_only,
           "seconds": round(time.time() - t0)}
    json.dump(out, open(OUT, "w"), indent=1, default=str)
    show(out)


WORK2 = Path("/tmp/tg-long-learned2-work")
OUT2 = ROOT / "results/long-learned2-learning.json"
SKILLS_OUT2 = ROOT / "results/long-learned2-skills"


def learn2():
    """PREREG "Long tasks, learning from done runs only": learn's input and accept rule, the outcome reported."""
    WORK2.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    store = WORK2 / "large-learned.rl"
    mem, runs, replays, review, skills = learn_into(store, INPUT, "input", outcome=True)
    done = next(iter(mem.execute("MATCH (r:Run) RETURN count(r) AS n, sum(CASE WHEN r.done THEN 1 ELSE 0 END) AS d")))
    accepted_edges = []
    for e in review["learned prerequisites"]:
        if e["promoted"]:  # the rule: every promoted edge, before any skill (the refusal reads the copy's edges)
            n = memory.accept(store, mem, e["tool"], e["needs"])
            accepted_edges.append({**e, "written": n})
    shutil.rmtree(SKILLS_OUT2, ignore_errors=True)
    accepted_skills, refused_skills = [], []
    for s in skills:  # the rule: every distilled candidate; accept_skill refuses by memory.refusal
        try:
            name, f = memory.accept_skill(store, mem, s["name"], SKILLS_OUT2)
            accepted_skills.append({**s, "graph_name": name, "skill_md": Path(f).read_text()})
        except memory.Refused as e:
            refused_skills.append({**s, "status": "refused", "refused": str(e)})
    mem.close()
    out = {"input": [f for _, f in INPUT], "runs_recorded": runs, "runs_done": done["d"], "replays": replays, "learned": review,
           "candidates": len(skills), "accepted_edges": accepted_edges, "accepted_skills": accepted_skills,
           "refused_skills": refused_skills, "seconds": round(time.time() - t0)}
    json.dump(out, open(OUT2, "w"), indent=1, default=str)
    show2(out)


BEFORE = {"skills": 61, "right": 23, "wrong": 38, "harmful": 8}  # learn's accepted skills, judged (RESULTS)


def show2(out=None):
    out = out or json.load(open(OUT2))
    rv = out["learned"]
    print(f"runs recorded: {out['runs_recorded']} from {len(out['input'])} files, outcome done {out['runs_done']}; replays "
          f"{len(out['replays'])} (verified {sum(r['verdict'] is True for r in out['replays'])}, refuted "
          f"{sum(r['verdict'] is False for r in out['replays'])}, not checkable {sum(r['verdict'] is None for r in out['replays'])})")
    print(f"learned edges: {len(rv['learned prerequisites'])}, promoted and accepted: {len(out['accepted_edges'])}")
    for e in out["accepted_edges"]:
        print(f"  accepted edge {e['tool']} -> {e['needs']}  support {e['support']} contra {e['contra']} runs {len(e['runs'])}"
              f"{' verified' if e['verified'] else ''} (written {e['written']})")
    print(f"skills distilled: {out['candidates']}, accepted {len(out['accepted_skills'])}, refused {len(out['refused_skills'])}")
    verdicts = [judge(s["steps"]) for s in out["accepted_skills"]]
    for s, (v, why) in zip(out["accepted_skills"], verdicts):
        print(f"  skill {s['name']}: {' -> '.join(s['steps'])} ({len(s['runs'])} runs, {s['anti_patterns']} anti-patterns) {v.upper()}: {why}")
    for s in out["refused_skills"]:  # descriptive: what the judge would have said of the refused ones
        v, why = judge(s["steps"])
        print(f"  refused {s['name']}: {' -> '.join(s['steps'])} ({len(s['runs'])} runs) [{s['refused']}] judge: {v.upper()}: {why}")
    wrong_edges = [e for e in out["accepted_edges"] if (e["tool"], e["needs"]) not in EDGES_RIGHT]
    right, wrong, harmful = sum(v == "right" for v, _ in verdicts), sum(v == "wrong" for v, _ in verdicts), sum("harmful" in w for _, w in verdicts)
    print(f"judged: edges right {len(out['accepted_edges']) - len(wrong_edges)}, wrong {len(wrong_edges)}; skills right "
          f"{right}, wrong {wrong} (harmful {harmful}); before (learn): skills {BEFORE['skills']}, right {BEFORE['right']}, "
          f"wrong {BEFORE['wrong']} (harmful {BEFORE['harmful']})")
    print("long-learn2: ok")
    return wrong, harmful


# Hand judgement (PREREG: a skill is wrong if a step is not needed for its main tool or its order would break it),
# written as rules after reading every accepted skill, then checked line by line (RESULTS lists them). Exploration
# calls that neither make a state nor supply a value the later steps use are not needed.
EXPLORE = {"list_allowed_directories", "list_directory", "list_directory_with_sizes", "get_file_info", "git_status", "git_branch",
           "open_nodes", "search_nodes", "read_graph"}
EDGES_RIGHT = {  # every accepted edge, judged by hand
    ("filesystem.move_file", "filesystem.create_directory"): "moving into a folder that doesn't exist fails",
    ("filesystem.write_file", "filesystem.create_directory"): "writing into a folder that doesn't exist fails",
    ("git.git_checkout", "git.git_create_branch"): "checking out a branch that doesn't exist fails (git's error)",
    ("memory.add_observations", "memory.create_entities"): "observations on an entity that doesn't exist fail",
}


def judge(steps):
    """(verdict, why) for a skill's steps: right, or wrong (harmful when following it would break a task)."""
    st = [t.split(".")[1] for t in steps]
    why = []
    if "query" in st:
        why.append("harmful: sqlite.query is not a tool of the server (it answers 'Unknown tool' without an error flag)")
    if "git_commit" in st and "git_create_branch" in st and ("git_checkout" not in st or st.index("git_checkout") > st.index("git_commit")):
        why.append("harmful: creates the branch but commits before any checkout (the commit lands on the current branch)")
    if "git_checkout" in st and "git_create_branch" in st and st.index("git_checkout") < st.index("git_create_branch"):
        why.append("harmful: checkout before the branch exists")
    if st == ["git_show", "git_add"]:
        why.append("extra: git_show is not needed to stage a file")
    ex = [t for t in st[:-1] if t in EXPLORE]
    if ex:
        why.append("extra: " + ", ".join(ex) + " not needed for " + st[-1])
    return ("wrong" if why else "right"), "; ".join(why) or "each step makes a state or supplies a value a later step uses"


def show(out=None):
    out = out or json.load(open(OUT))
    rv = out["learned"]
    print(f"runs recorded: {out['runs_recorded']} from {len(out['input'])} files; replays {len(out['replays'])} "
          f"(verified {sum(r['verdict'] is True for r in out['replays'])}, refuted {sum(r['verdict'] is False for r in out['replays'])}, "
          f"not checkable {sum(r['verdict'] is None for r in out['replays'])})")
    print(f"learned edges: {len(rv['learned prerequisites'])}, promoted and accepted: {len(out['accepted_edges'])}")
    for e in out["accepted_edges"]:
        print(f"  accepted edge {e['tool']} -> {e['needs']}  support {e['support']} contra {e['contra']} runs {len(e['runs'])}"
              f"{' verified' if e['verified'] else ''} (written {e['written']})")
    print(f"skills distilled and accepted: {len(out['accepted_skills'])}")
    verdicts = [judge(s["steps"]) for s in out["accepted_skills"]]
    for s, (v, why) in zip(out["accepted_skills"], verdicts):
        print(f"  skill {s['name']}: {' -> '.join(s['steps'])} ({len(s['runs'])} runs, {s['anti_patterns']} anti-patterns) {v.upper()}: {why}")
    wrong_edges = [e for e in out["accepted_edges"] if (e["tool"], e["needs"]) not in EDGES_RIGHT]
    print(f"judged: edges right {len(out['accepted_edges']) - len(wrong_edges)}, wrong {len(wrong_edges)}; skills right "
          f"{sum(v == 'right' for v, _ in verdicts)}, wrong {sum(v == 'wrong' for v, _ in verdicts)} "
          f"(harmful {sum('harmful' in w for _, w in verdicts)})")
    lo = out["long_only"]
    print(f"long runs alone (descriptive): {lo['runs']} runs, promoted edges "
          + (", ".join(f"{e['tool']} -> {e['needs']}" for e in lo["learned"]["learned prerequisites"] if e["promoted"]) or "none")
          + f"; skills {', '.join(s['name'] for s in lo['skills']) or 'none'}")
    print("long-learn: ok")


def score(tag="long-learned", arms=("toolgraph", "toolgraph-learned")):
    """Keyless, from the scored logs: done per arm, model and task, the requirements, the git steps, calls that named a
    skill as if it were a tool, and the pre-registered claim rule."""
    rows = [json.loads(line) for m in MODELS if (f := ROOT / f"results/large-agent-{tag}-{m}.jsonl").exists() for line in open(f)]
    tasks = ("reorder", "northwind", "bestsellers")
    ok = lambda r, t: [i for i, c in enumerate(r["calls"]) if c["tool"] == t and not c["error"]]
    skillcall = lambda c: "-then-" in c["tool"] or c["tool"].startswith("skill.")
    print("arm                model            done   " + " ".join(f"{t:11}" for t in tasks) + " report main db memory | checkout  checkout<commit  skill-as-tool  failed  turns  prompt")
    for arm in arms:
        for model in MODELS + ("all models",):
            rs = [r for r in rows if r["arm"] == arm and model in (r["model"], "all models")]
            n = 3 * 3 if model != "all models" else 2 * 3 * 3  # 3 tasks x 3 reps per model
            if not rs:
                continue
            per = " ".join(f"{sum(r['done'] for r in rs if r['scenario'] == t)}/{sum(r['scenario'] == t for r in rs):<9}" for t in tasks)
            before = sum(bool(ok(r, "git.git_checkout")) and bool(ok(r, "git.git_commit")) and min(ok(r, "git.git_checkout")) < max(ok(r, "git.git_commit")) for r in rs)
            print(f"{arm:18} {model:16} {sum(r['done'] for r in rs):2}/{len(rs):<2}  {per} " + " ".join(f"{sum(r['parts'][k] for r in rs):>2}" for k in ("report", "main", "db", "memory"))
                  + f"     | {sum(bool(ok(r, 'git.git_checkout')) for r in rs):>2}        {before:>2}               {sum(any(map(skillcall, r['calls'])) for r in rs):>2} runs ({sum(map(skillcall, (c for r in rs for c in r['calls'])))} calls)"
                  + f"  {sum(r['errors'] for r in rs) / len(rs):5.2f}  {sum(r['turns'] for r in rs) / len(rs):5.1f}  {sum(r['prompt_tokens'] for r in rs) / len(rs) / 1000:5.1f}k"
                  + (f"  incomplete {n - len(rs)}" if len(rs) < n else ""))
    d = {a: sum(r["done"] for r in rows if r["arm"] == a) for a in arms}
    if tag != "long-learned":
        return rows, d
    per_model = all(sum(r["done"] for r in rows if r["arm"] == arms[1] and r["model"] == m) >= sum(r["done"] for r in rows if r["arm"] == arms[0] and r["model"] == m) for m in MODELS)
    incomplete = 2 * 2 * 3 * 3 - len(rows)  # 2 arms x 2 models x 3 tasks x 3 reps
    met = d[arms[1]] >= d[arms[0]] + 4 and per_model and incomplete <= 3
    print(f"claim rule (learned >= original + 4, not fewer for either model, <= 3 incomplete): {'met' if met else 'not met'} "
          f"(learned {d[arms[1]]}, original {d[arms[0]]}, incomplete {incomplete})")
    print("long-learned: ok")


def score2():
    """PREREG "Long tasks, learning from done runs only": the table, then the claim rule (all four parts)."""
    rows, d = score("long-learned2")
    arms = ("toolgraph", "toolgraph-learned")
    per = {m: tuple(sum(r["done"] for r in rows if r["arm"] == a and r["model"] == m) for a in arms) for m in MODELS}
    incomplete = 2 * 2 * 3 * 3 - len(rows)
    wrong, harmful = judged2()
    parts = {"harmful skills 0": harmful == 0, f"wrong skills fewer than {BEFORE['wrong']}": wrong < BEFORE["wrong"],
             "learned >= large.rl, pooled and for each model": d[arms[1]] >= d[arms[0]] and all(b >= a for a, b in per.values()),
             "<= 3 of 36 incomplete": incomplete <= 3}
    print(f"skills judged: wrong {wrong}, harmful {harmful}; done: learned {d[arms[1]]}, large.rl {d[arms[0]]} ("
          + ", ".join(f"{m} {b} vs {a}" for m, (a, b) in per.items()) + f"); incomplete {incomplete}")
    print("claim rule (" + ", ".join(f"{k}: {'yes' if v else 'no'}" for k, v in parts.items()) + f"): {'met' if all(parts.values()) else 'not met'}")
    print(f"improvement bar (learned >= large.rl + 4, descriptive here): {'reached' if d[arms[1]] >= d[arms[0]] + 4 else 'not reached'}")
    print("long-learned2: ok")


def judged2():
    """(wrong, harmful) of the accepted skills in results/long-learned2-learning.json, by judge."""
    out = json.load(open(OUT2))
    v = [judge(s["steps"]) for s in out["accepted_skills"]]
    return sum(x == "wrong" for x, _ in v), sum("harmful" in w for _, w in v)


# ---------------------------------------------------------------- PREREG "Long tasks, the git gap closed by hand"
GIT_STORE = ROOT / "stores/large-git.rl"
GIT_EDGES = [  # (tool, prerequisite, kind, reason): the gap RESULTS "Long tasks across four servers" named, by hand
    ("git.git_checkout", "git.git_create_branch", "precondition",
     "A new branch has to exist before it can be checked out: create it first when the task asks for a new branch"),
    ("git.git_commit", "git.git_checkout", "precondition",
     "The commit lands on the checked-out branch: to commit on another branch, a new one included, check it out first"),
]


def git_store():
    """stores/large.rl copied to stores/large-git.rl with the two optional git edges above (source 'hand')."""
    import shutil
    import relate
    shutil.copyfile(ROOT / "stores/large.rl", GIT_STORE)
    db = relate.connect(str(GIT_STORE))
    for a, b, kind, why in GIT_EDGES:
        db.execute("MATCH (a:Tool {name: $a}), (b:Tool {name: $b}) MERGE (a)-[d:DEPENDS_ON]->(b) "
                   "SET d.kind = $k, d.required = false, d.source = 'hand', d.reason = $w", {"a": a, "b": b, "k": kind, "w": why})
    n = list(db.execute("MATCH (:Tool)-[d:DEPENDS_ON {source: 'hand'}]->(:Tool) RETURN count(d) AS n", {}))[0]["n"]
    db.close()
    print(f"{GIT_STORE.name}: large.rl plus {n} hand edges")


def score3():
    """PREREG "Long tasks, the git gap closed by hand": the table, then the claim rule."""
    rows, d = score("long-git", arms=("toolgraph", "toolgraph-git"))
    arms = ("toolgraph", "toolgraph-git")
    per = {m: tuple(sum(r["done"] for r in rows if r["arm"] == a and r["model"] == m) for a in arms) for m in MODELS}
    incomplete = 2 * 2 * 3 * 3 - len(rows)
    met = d[arms[1]] >= d[arms[0]] + 4 and all(b >= a for a, b in per.values()) and incomplete <= 3
    print(f"claim rule (large-git.rl >= large.rl + 4, not fewer for either model, <= 3 of 36 incomplete): {'met' if met else 'not met'} "
          f"(large-git.rl {d[arms[1]]}, large.rl {d[arms[0]]}; " + ", ".join(f"{m} {b} vs {a}" for m, (a, b) in per.items()) + f"; incomplete {incomplete})")


if __name__ == "__main__":
    {"learn": learn, "show": show, "score": score, "learn2": learn2, "show2": show2, "score2": score2,
     "git-store": git_store, "score3": score3}[sys.argv[1]]()
