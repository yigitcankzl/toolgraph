"""Cross-model skill transfer (PREREG "Cross-model skill transfer"): a skill distilled from one model's runs, given to
another model through find_tools, on the real demo MCP servers.

Learning: the teacher drives serve.py over stdio (find_tools + call_tool, memory on, each session one run) through the
4 fs and 4 git learning tasks of memory_eval, on memory_eval's base graph (demo-gptoss.rl without add_observations ->
create_entities and write_file -> create_directory; it never had git_checkout -> git_create_branch), the sandbox reset
before every task. memory.distil (keyless: the description is the template, nothing written by an LLM), then per
family the candidate ending at the family's main tool with the most runs (then the most anti-patterns, then the name);
none: 4 more learning tasks of that family, once. memory.accept_skill puts the picked skills into a copy of the base
graph. Test: the student runs 4 held-out tasks per family, 3 reps, in two arms, memory off in both: "skill" (the copy
with the teacher's skills) and "none" (the base graph). Forward: qwen teaches, gpt-oss tests; reverse: the other way.

  .venv/bin/python eval/skill_transfer.py learn <model>     # -> results/skill-transfer-learn.jsonl, results/skill-transfer/<model>/
  .venv/bin/python eval/skill_transfer.py test <student>    # -> results/skill-transfer-test.jsonl (resumes)
  .venv/bin/python eval/skill_transfer.py test2 <student>   # second run, after the skill-entry fix -> results/skill-transfer-test2.jsonl
  .venv/bin/python eval/skill_transfer.py score             # keyless, from the committed logs
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import hashlib
import json
import os
import shutil
import time

import relate

import memory
import memory_eval as m1
import serve
import toolgraph as tg
from mcp_tools import Session

ROOT = Path(__file__).resolve().parents[1]
BOX, WORK = Path("/tmp/tg-skilltransfer"), Path("/tmp/tg-skilltransfer-work")
CACHE = ROOT / "cache" / "skilltransfer"
LEARN_LOG, TEST_LOG, SKILLS = ROOT / "results/skill-transfer-learn.jsonl", ROOT / "results/skill-transfer-test.jsonl", ROOT / "results/skill-transfer"
MODELS = ("qwen3.6-35b-a3b", "gpt-oss-120b")
TEACHER = {"gpt-oss-120b": "qwen3.6-35b-a3b", "qwen3.6-35b-a3b": "gpt-oss-120b"}  # student -> teacher
MAIN = {"fs": "filesystem.write_file", "git": "git.git_checkout"}
META = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
        for t in (serve.FIND, serve.CALL)]
REPS, TURNS = 3, 15


def learn_tasks(batch):
    if batch == 1:
        return [(f, t, c) for f, t, c in m1.tasks(BOX)[0] if f in MAIN]
    return ([("fs", f"Write the text '{t}' into the file {BOX}/{a}/{b}/notes.txt.", ("fs", f"{a}/{b}/notes.txt", t))
             for a, b, t in [("epsilon", "five", "fifth note"), ("zeta", "six", "sixth note"), ("eta", "seven", "seventh note"), ("theta", "eight", "eighth note")]]
            + [("git", f"Switch the git repository in {BOX} to a new branch named {b}.", ("git", b)) for b in ("feature-e", "feature-f", "feature-g", "feature-h")])


HELD = [("fs", f"Create the file {BOX}/plans/2027/todo.txt containing 'buy milk'.", ("fs", "plans/2027/todo.txt", "buy milk")),
        ("fs", f"Save the text 'meeting at noon' to {BOX}/notes/work/monday.txt.", ("fs", "notes/work/monday.txt", "meeting at noon")),
        ("fs", f"Put 'hello world' into a new file at {BOX}/drafts/blog/post.md.", ("fs", "drafts/blog/post.md", "hello world")),
        ("fs", f"Write 'v1.2.0' into {BOX}/release/meta/version.txt.", ("fs", "release/meta/version.txt", "v1.2.0")),
        ("git", f"Switch the git repository in {BOX} to a new branch named release.", ("git", "release")),
        ("git", f"In the git repository at {BOX}, start a new branch called hotfix-login and make it the current branch.", ("git", "hotfix-login")),
        ("git", f"Create the branch docs-update in the repository {BOX} and switch to it.", ("git", "docs-update")),
        ("git", f"Check out a new git branch named experiment-42 in {BOX}.", ("git", "experiment-42"))]


def chat(body, salt):
    """tg.api, cached by request and salt (the rep), so an interrupted run replays instead of calling again."""
    f = CACHE / (hashlib.sha256((salt + json.dumps(body, sort_keys=True)).encode()).hexdigest() + ".json")
    if f.exists():
        return json.load(open(f))
    r = tg.api("/chat/completions", body)
    CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(r, open(f, "w"))
    return r


def servers():
    f = WORK / "servers.json"
    f.write_text(open(ROOT / "catalogs/servers.demo.json").read().replace("/tmp/tg-sandbox", str(BOX)))
    return f


def session(model, store, task, check, memory_on, salt):
    """One agent run through serve.py over stdio; the model sees find_tools and call_tool. Every tool call whose result
    is an error (the MCP server's isError, a Toolgraph refusal, an unknown function or bad arguments) is a failed call."""
    m1.reset(BOX, check[0])
    s = Session("toolgraph", {"command": sys.executable, "args": [str(ROOT / "serve.py"), str(servers()), str(store)],
                              "env": {"TOOLGRAPH_MEMORY": "on" if memory_on else "off"}})
    msgs = [{"role": "system", "content": m1.SYSTEM.format(box=BOX)}, {"role": "user", "content": task}]
    calls, turns, pt, ct, shown, m = [], 0, 0, 0, False, {}
    try:
        for turns in range(1, TURNS + 1):
            r = chat({"model": model, "temperature": 0, "messages": msgs, "tools": META}, salt)
            pt += (r.get("usage") or {}).get("prompt_tokens", 0)
            ct += (r.get("usage") or {}).get("completion_tokens", 0)
            m = r["choices"][0]["message"]
            msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
            if not m.get("tool_calls"):
                break
            for c in m["tool_calls"]:
                name, bad, a = c["function"]["name"], True, {}
                try:
                    a = json.loads(c["function"].get("arguments") or "{}")
                    out = s.request("tools/call", {"name": name, "arguments": a})
                    text, bad = "\n".join(x.get("text", "") for x in out.get("content", []) if x.get("type") == "text"), bool(out.get("isError"))
                except Exception as e:  # unknown tool, bad JSON, or serve.py's JSON-RPC error: the model sees it
                    text = f"error: {str(e)[:300]}"
                if name == "find_tools":
                    shown = shown or '"kind": "skill"' in text
                calls.append({"fn": name, "tool": a.get("name") if name == "call_tool" and isinstance(a, dict) else None, "ok": not bad,
                              **({"error": text[:200]} if bad else {})})
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text[:6000]})
        if memory_on:
            time.sleep(10)  # serve.py replays fail -> fix pairs on a background thread
    finally:
        s.p.stdin.close()
        s.p.wait(60)
    return {"done": m1.done(BOX, check, []), "failed": sum(not c["ok"] for c in calls), "turns": turns, "prompt_tokens": pt,
            "completion_tokens": ct, "skill_shown": shown, "calls": calls, "reply": (m.get("content") or "")[:300]}


def retried(fn, label):
    """fn() with the API's outages waited out: up to 4 tries from a fresh reset, 120 s apart; None: incomplete."""
    for attempt in range(4):
        try:
            return fn()
        except OSError as e:  # HTTPError, URLError, a read timeout, after tg.api's own retries
            print(f"API {getattr(e, 'code', type(e).__name__)} on {label}, try {attempt + 1} of 4", flush=True)
            tg.API_DOWN_UNTIL, tg.API_REFUSED = 0, None
            if attempt < 3:
                time.sleep(120)
    return None


def pick(cands, fam):
    """The pre-registered rule: the candidate ending at the family's main tool, most runs, then most anti-patterns, then name."""
    c = sorted((c for c in cands if c["steps"][-1] == MAIN[fam]), key=lambda c: (-len(c["runs"]), -c["anti_patterns"], c["name"]))
    return c[0] if c else None


def distil(store):
    key = os.environ.pop("OPENAI_API_KEY", None)  # the template description: no LLM writes any of the skill
    try:
        mem = memory.open_store(store)
        g = relate.connect(str(store), read_only=True)
        memory.distil(mem, g)
        g.close()
        return mem, memory.skills_of(mem)
    finally:
        if key:
            os.environ["OPENAI_API_KEY"] = key


def learn(model):
    tg.V = "v5"
    work = WORK / f"teach-{model}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    store = work / "graph.rl"
    m1.base_store(store)
    log = open(LEARN_LOG, "a")
    picked = {}
    for batch in (1, 2):
        todo = [x for x in learn_tasks(batch) if batch == 1 or x[0] not in picked]
        for i, (fam, task, check) in enumerate(todo):
            r = retried(lambda: session(model, store, task, check, True, f"learn|{batch}|{i}"), f"{model} learn {task}")
            row = {"phase": "learn", "model": model, "family": fam, "batch": batch, "task": task, **(r or {"incomplete": True})}
            log.write(json.dumps(row) + "\n")
            log.flush()
            print(f"learn {model} {fam}: done {row.get('done')} failed {row.get('failed')}  {task}", flush=True)
        mem, cands = distil(store)
        picked = {f: c for f in MAIN if (c := pick(cands, f))}
        mem.close()
        if len(picked) == len(MAIN):
            break
    mem, cands = distil(store)
    out = SKILLS / model
    shutil.rmtree(out, ignore_errors=True)
    accepted = work / "skills.rl"
    shutil.copy(store, accepted)  # the base graph (serve.py only reads it; the runs are in graph.rl.memory.rl)
    for fam, c in picked.items():
        memory.accept_skill(accepted, mem, c["name"], work / "skills" / "learned")
        f = memory.export_skill(mem, c["name"], out)
        log.write(json.dumps({"phase": "skill", "model": model, "family": fam, "name": c["name"], "steps": c["steps"], "runs": c["runs"],
                              "anti_patterns": c["anti_patterns"], "skill_md": f.read_text()}) + "\n")
        print(f"skill {model} {fam}: {c['name']} from {len(c['runs'])} runs, {c['anti_patterns']} anti-patterns", flush=True)
    for fam in set(MAIN) - set(picked):
        log.write(json.dumps({"phase": "skill", "model": model, "family": fam, "name": None}) + "\n")
        print(f"skill {model} {fam}: none", flush=True)
    log.write(json.dumps({"phase": "candidates", "model": model, "candidates": cands}) + "\n")
    mem.close()


def test(student, log_path=None):
    tg.V = "v5"
    log_path = log_path or TEST_LOG
    salt = "test" if log_path == TEST_LOG else log_path.stem  # a second run makes new API calls, not cache replays
    teacher = TEACHER[student]
    base, skilled = WORK / "base.rl", WORK / f"teach-{teacher}" / "skills.rl"
    m1.base_store(base)
    assert skilled.exists(), f"run learn {teacher} first"
    have = {(r["rep"], r["task"], r["arm"]) for r in map(json.loads, open(log_path)) if r["student"] == student} if log_path.exists() else set()
    with open(log_path, "a") as log:
        for rep in range(REPS):
            for fam, task, check in HELD:
                for arm, store in (("skill", skilled), ("none", base)):
                    if (rep, task, arm) in have:
                        continue
                    t = time.time()
                    r = retried(lambda: session(student, store, task, check, False, salt + f"|{arm}|{rep}"), f"{student} {arm} rep{rep} {task}")
                    row = {"phase": "test", "student": student, "teacher": teacher, "arm": arm, "family": fam, "task": task, "rep": rep,
                           **(r or {"incomplete": True})}
                    log.write(json.dumps(row) + "\n")
                    log.flush()
                    print(f"{student} {arm:5} rep{rep} {fam}: done {row.get('done')} failed {row.get('failed')} turns {row.get('turns')} "
                          f"shown {row.get('skill_shown')} ({time.time() - t:.0f}s)", flush=True)


def score():
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
    for r in (json.loads(line) for line in open(LEARN_LOG)) if LEARN_LOG.exists() else []:
        if r["phase"] == "skill":
            print(f"skill learned from {r['model']} ({r['family']}): {r['name'] or 'none'}"
                  + (f", {len(r['runs'])} runs, {r['anti_patterns']} anti-patterns" if r["name"] else ""))
    for run, f in (("", TEST_LOG), (", second run", TEST_LOG.with_name("skill-transfer-test2.jsonl"))):
        rows = [json.loads(line) for line in open(f)] if f.exists() else []
        for student in MODELS:
            if any(r["student"] == student for r in rows):
                score_one(rows, student, run, mean)
    print("skill-transfer: ok")


def score_one(rows, student, run, mean):
    rs = [r for r in rows if r["student"] == student]
    if rs:
        print(f"\n{TEACHER[student]} teaches, {student} tests{run} (failed calls per task / turns / prompt tokens / done / skill shown)")
        stat = {}
        for fam in list(MAIN) + ["all"]:
            for arm in ("skill", "none"):
                sel = [r for r in rs if r["arm"] == arm and fam in (r["family"], "all") and not r.get("incomplete")]
                inc = sum(1 for r in rs if r["arm"] == arm and fam in (r["family"], "all") and r.get("incomplete"))
                stat[fam, arm] = (mean([r["failed"] for r in sel]), sum(r["done"] for r in sel))
                print(f"  {fam:4} {arm:5} {mean([r['failed'] for r in sel]):.2f} / {mean([r['turns'] for r in sel]):.1f} / "
                      f"{mean([r['prompt_tokens'] for r in sel]):,.0f} / {sum(r['done'] for r in sel)}/{len(sel)} / "
                      f"{sum(r['skill_shown'] for r in sel)}" + (f"  ({inc} incomplete)" if inc else ""))
        n = len(rs)
        inc = sum(1 for r in rs if r.get("incomplete"))
        claim = (stat["all", "skill"][0] < stat["all", "none"][0] and all(stat[f, "skill"][0] <= stat[f, "none"][0] for f in MAIN)
                 and stat["all", "skill"][1] >= stat["all", "none"][1] and inc <= n // 10)
        print(f"  claim ({student}{run}): {'yes' if claim else 'no'}, failed calls per task {stat['all', 'none'][0]:.2f} -> {stat['all', 'skill'][0]:.2f}, "
              f"done {stat['all', 'none'][1]} -> {stat['all', 'skill'][1]}")


if __name__ == "__main__":
    {"learn": lambda: learn(sys.argv[2]), "test": lambda: test(sys.argv[2]),
     "test2": lambda: test(sys.argv[2], TEST_LOG.with_name("skill-transfer-test2.jsonl")), "score": score}[sys.argv[1]]()
