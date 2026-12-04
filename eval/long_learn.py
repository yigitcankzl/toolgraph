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
SPECS = json.load(open(ROOT / "servers.large.json"))["mcpServers"]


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


def learn_into(store, files, log):
    """Record the runs of files (in order) into store's memory, replay their candidates, distil, accept by the rule."""
    for p in (store, memory.path_of(store)):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    shutil.copy(ROOT / "large.rl", store)
    mem = memory.open_store(store)
    hdb = relate.connect(str(ROOT / "large.rl"), read_only=True)
    runs, replays = 0, []
    for s, f in files:
        tasks = tasks_of(s)
        for i, line in enumerate(open(ROOT / f)):
            r = json.loads(line)
            rid = f"{s or 'v1-'}{r['model']}-{i}-{r['scenario']}-{r['arm']}"
            steps = steps_of(r["calls"], hdb)
            if not steps:
                continue
            memory.record(mem, rid, tasks[r["scenario"]], steps)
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


def score():
    """Keyless, from the scored logs: done per arm, model and task, the requirements, the git steps, calls that named a
    skill as if it were a tool, and the pre-registered claim rule."""
    rows = [json.loads(line) for m in MODELS if (f := ROOT / f"results/large-agent-long-learned-{m}.jsonl").exists() for line in open(f)]
    arms, tasks = ("toolgraph", "toolgraph-learned"), ("reorder", "northwind", "bestsellers")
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
    per_model = all(sum(r["done"] for r in rows if r["arm"] == arms[1] and r["model"] == m) >= sum(r["done"] for r in rows if r["arm"] == arms[0] and r["model"] == m) for m in MODELS)
    incomplete = 2 * 2 * 3 * 3 - len(rows)  # 2 arms x 2 models x 3 tasks x 3 reps
    met = d[arms[1]] >= d[arms[0]] + 4 and per_model and incomplete <= 3
    print(f"claim rule (learned >= original + 4, not fewer for either model, <= 3 incomplete): {'met' if met else 'not met'} "
          f"(learned {d[arms[1]]}, original {d[arms[0]]}, incomplete {incomplete})")
    print("long-learned: ok")


if __name__ == "__main__":
    {"learn": learn, "show": show, "score": score}[sys.argv[1]]()
