"""Learning curve of the experience memory (memory.py) on the real demo MCP servers (PREREG "Experience memory").

The graph is demo-gptoss.rl without three true prerequisites (REMOVED), so the agent hits real failures. A stream of
12 tasks from 3 families (4 each) runs in 3 shuffled orders. Arm "on": find_tools + call_tool with the memory, which
records every run and promotes learned prerequisites; arm "off": no memory (its tasks don't depend on the order: the
servers' state is reset before every task, so each task runs once per model and is lined up with each order).
Held-out families never write to the memory; they run with the empty memory and with each order's final memory.

  .venv/bin/python eval/memory_eval.py run <model>     # -> results/memory-eval-<model>.jsonl
  .venv/bin/python eval/memory_eval.py score
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import hashlib
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import relate

import memory
import serve
import toolgraph as tg
from mcp_tools import Session

ROOT = Path(__file__).resolve().parents[1]
REMOVED = [("memory.add_observations", "memory.create_entities"), ("filesystem.write_file", "filesystem.create_directory")]
ADDED_TRUE = [("git.git_checkout", "git.git_create_branch")]  # true for a new branch; demo-gptoss never had it
TRUE = set(REMOVED + ADDED_TRUE)
SYSTEM = ("You are an agent that completes the user's request with tools. Do it, don't ask questions. To find tools, "
          "call find_tools(task) to get the tools for a task, in run order (step 1 first) with why each is needed, then run "
          "each one with call_tool(name, arguments). Call find_tools again for another part of the request. "
          "The sandbox directory is {box}.")
CACHE = ROOT / "cache" / "memchat"


def tasks(box):
    learn = [("mem", f"Add the observation '{o}' to {n} in the memory knowledge graph.", ("mem", n, o.split()[-1]))
             for n, o in [("Ada", "likes graphs"), ("Bob", "plays chess"), ("Cleo", "writes poems"), ("Dov", "grows tomatoes")]]
    learn += [("fs", f"Write the text '{t}' into the file {box}/{a}/{b}/notes.txt.", ("fs", f"{a}/{b}/notes.txt", t))
              for a, b, t in [("alpha", "one", "first note"), ("beta", "two", "second note"), ("gamma", "three", "third note"), ("delta", "four", "fourth note")]]
    learn += [("git", f"Switch the git repository in {box} to a new branch named {b}.", ("git", b)) for b in ("feature-a", "feature-b", "feature-c", "feature-d")]
    held = [("h-mem", "Record in the memory knowledge graph that Erin works at Acme.", ("mem", "Erin", "Acme")),
            ("h-fs", f"Create the file {box}/plans/2027/todo.txt containing 'buy milk'.", ("fs", "plans/2027/todo.txt", "buy milk")),
            ("h-time", "What time is it in Tokyo right now?", ("time",))]
    return learn, held


def base_store(path):
    """demo-gptoss.rl without REMOVED (vectors and every other edge kept)."""
    if path.exists():
        path.unlink()
    shutil.copy(ROOT / "stores/demo-gptoss.rl", path)
    db = relate.connect(str(path))
    for a, b in REMOVED:
        db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON]->(:Tool {name: $b}) DELETE d", {"a": a, "b": b})
    assert not any(list(db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON]->(:Tool {name: $b}) RETURN d", {"a": a, "b": b})) for a, b in TRUE)
    db.close()


def reset(box, kind):
    subprocess.run(["rm", "-rf", str(box)], check=True)
    box.mkdir()
    if kind == "git":
        for c in (["git", "init", "-q"], ["git", "config", "user.name", "Demo"], ["git", "config", "user.email", "demo@example.com"]):
            subprocess.run(c, cwd=box, check=True)
        (box / "README.md").write_text("# sandbox\n")
        subprocess.run(["git", "add", "README.md"], cwd=box, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=box, check=True, env={"GIT_AUTHOR_DATE": "2026-12-01T00:00:00", "GIT_COMMITTER_DATE": "2026-12-01T00:00:00", "PATH": "/usr/bin:/bin"})


def done(box, check, log):
    if check[0] == "mem":
        f = box / "memory.jsonl"
        rows = [json.loads(line) for line in open(f)] if f.exists() else []
        return any(r.get("type") == "entity" and r.get("name", "").lower() == check[1].lower()
                   and any(check[2].lower() in o.lower() for o in r.get("observations", [])) for r in rows)
    if check[0] == "fs":
        f = box / check[1]
        return f.exists() and check[2] in f.read_text()
    if check[0] == "git":
        return subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=box, capture_output=True, text=True).stdout.strip() == check[1]
    return any(c["tool"].startswith("time.") and not c["error"] for c in log)


def chat(body):
    """tg.api, cached by request (temperature 0), so a rerun replays instead of calling again."""
    f = CACHE / (hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() + ".json")
    if f.exists():
        return json.load(open(f))
    r = tg.api("/chat/completions", body)
    CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(r, open(f, "w"))
    return r


def run_one(model, box, specs, db, mem, task, check, kind):
    reset(box, kind)
    sessions, log, ran = {}, [], set()
    meta = [{"type": "function", "function": {"name": "find_tools", "description": serve.FIND["description"], "parameters": serve.FIND["inputSchema"]}},
            {"type": "function", "function": {"name": "call_tool", "description": serve.CALL["description"], "parameters": serve.CALL["inputSchema"]}}]

    def call(name, args):
        server, tool = name.split(".", 1) if "." in name else (name, "")
        if server not in specs:
            raise ValueError(f"unknown server {server}")
        if server not in sessions:
            sessions[server] = Session(server, specs[server])
        out = sessions[server].request("tools/call", {"name": tool, "arguments": args or {}})
        if not out.get("isError"):
            ran.add(name)
        return out

    msgs = [{"role": "system", "content": SYSTEM.format(box=box)}, {"role": "user", "content": task}]
    turns, tokens, m = 0, 0, {}
    try:
        for turns in range(1, 16):
            r = chat({"model": model, "temperature": 0, "messages": msgs, "tools": meta})
            tokens += (r.get("usage") or {}).get("prompt_tokens", 0)
            m = r["choices"][0]["message"]
            msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
            if not m.get("tool_calls"):
                break
            for c in m["tool_calls"]:
                try:
                    a = json.loads(c["function"].get("arguments") or "{}")
                except Exception:
                    a = {}
                if c["function"]["name"] == "find_tools":
                    res = {"content": [{"type": "text", "text": json.dumps(serve.with_learned(db, mem, serve.find_tools(db, a.get("task", ""))))}]}
                    n = "find_tools"
                else:
                    n, args = a.get("name", ""), a.get("arguments")
                    args = json.loads(args) if isinstance(args, str) and args.strip() else args
                    res = serve.checked_call(db, call, n, args, ran, mem)
                    log.append({"tool": n, "ok": not res.get("isError"), "error": bool(res.get("isError"))})
                text = "\n".join(x.get("text", "") for x in res.get("content", []) if x.get("type") == "text")
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text[:6000]})
    finally:
        for s in sessions.values():
            s.p.stdin.close()
            try:
                s.p.wait(10)
            except subprocess.TimeoutExpired:
                s.p.kill()
    return {"turns": turns, "errors": sum(x["error"] for x in log), "prompt_tokens": tokens, "done": done(box, check, log),
            "calls": [{"tool": x["tool"], "error": x["error"]} for x in log], "reply": (m.get("content") or "")[:200]}


def run(model):
    tg.V = "v5"
    box = Path(f"/tmp/tg-mem-{model.split('-')[0]}")
    specs = json.loads(open(ROOT / "catalogs/servers.demo.json").read().replace("/tmp/tg-sandbox", str(box)))["mcpServers"]
    work = Path(f"/tmp/tg-memwork-{model.split('-')[0]}")
    work.mkdir(exist_ok=True)
    base_store(work / "base.rl")
    db = relate.connect(str(work / "base.rl"), read_only=True)
    learn, held = tasks(box)
    out = open(ROOT / f"results/memory-eval-{model}.jsonl", "w")

    def write(row, **kw):
        row = {"model": model, **kw, **row}
        out.write(json.dumps(row) + "\n")
        out.flush()
        print(f"{model} {kw} done {row['done']} turns {row['turns']} errors {row['errors']}", flush=True)

    for fam, task, check in learn + held:  # off arm and the empty-memory checkpoint: no memory
        write(run_one(model, box, specs, db, None, task, check, check[0]), arm="off", family=fam, task=task)
    for seed in (1, 2, 3):
        order = random.Random(seed).sample(learn, len(learn))
        mpath = work / f"order{seed}.memory.rl"
        if mpath.exists():
            mpath.unlink()
        mem = memory.open_store(None, mpath)
        for pos, (fam, task, check) in enumerate(order):
            row = run_one(model, box, specs, db, mem, task, check, check[0])
            memory.record(mem, f"o{seed}-p{pos}", task, [{"tool": c["tool"], "ok": not c["error"]} for c in row["calls"]])
            write(row, arm="on", order=seed, pos=pos, family=fam, task=task,
                  promoted=sorted({(a, p) for a in {"memory.add_observations", "filesystem.write_file", "git.git_checkout"} for p, _, _ in memory.promoted(mem, a)}))
        for fam, task, check in held:  # final checkpoint: this order's memory, not written to
            write(run_one(model, box, specs, db, mem, task, check, check[0]), arm="on-final", order=seed, family=fam, task=task)
        learned = memory.show(mem)
        out.write(json.dumps({"model": model, "order": seed, "learned": learned}) + "\n")
        mem.close()


def score():
    rows = [json.loads(line) for f in sorted((ROOT / "results").glob("memory-eval-*.jsonl")) for line in open(f)]
    runs = [r for r in rows if "arm" in r]
    off = {(r["model"], r["task"]): r for r in runs if r["arm"] == "off"}
    on = [r for r in runs if r["arm"] == "on"]
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
    print("learning stream, by occurrence of the task's family in the order (1 = first time):")
    for k in range(1, 5):
        sel = [r for r in on if sum(1 for x in on if x["model"] == r["model"] and x["order"] == r["order"] and x["family"] == r["family"] and x["pos"] < r["pos"]) == k - 1]
        o = [off[(r["model"], r["task"])] for r in sel]
        print(f"  occurrence {k}: n={len(sel):2}  errors on {mean([r['errors'] for r in sel]):.2f} / off {mean([r['errors'] for r in o]):.2f}   "
              f"turns {mean([r['turns'] for r in sel]):.1f} / {mean([r['turns'] for r in o]):.1f}   "
              f"tokens {mean([r['prompt_tokens'] for r in sel]):.0f} / {mean([r['prompt_tokens'] for r in o]):.0f}   "
              f"done {sum(r['done'] for r in sel)}/{len(sel)} / {sum(r['done'] for r in o)}/{len(o)}")
    print("held-out families (never written): empty memory vs each order's final memory")
    for fam in ("h-mem", "h-fs", "h-time"):
        a = [r for r in runs if r["arm"] == "off" and r["family"] == fam]
        b = [r for r in runs if r["arm"] == "on-final" and r["family"] == fam]
        print(f"  {fam:6} errors {mean([r['errors'] for r in a]):.2f} -> {mean([r['errors'] for r in b]):.2f}   turns {mean([r['turns'] for r in a]):.1f} -> "
              f"{mean([r['turns'] for r in b]):.1f}   done {sum(r['done'] for r in a)}/{len(a)} -> {sum(r['done'] for r in b)}/{len(b)}")
    finals = [r for r in rows if "learned" in r]
    prom = [(e["tool"], e["needs"]) for r in finals for e in r["learned"] if e["invalidated_at"] is None and len(e["runs"]) >= memory.MIN_RUNS and e["support"] > e["contra"]]
    print(f"promoted learned edges at the end, over {len(finals)} streams: {len(prom)}, true {sum(p in TRUE for p in prom)} "
          f"(precision {sum(p in TRUE for p in prom) / max(1, len(prom)):.2f}); true edges recovered per stream: "
          f"{mean([len({(e['tool'], e['needs']) for e in r['learned'] if e['invalidated_at'] is None and len(e['runs']) >= memory.MIN_RUNS and e['support'] > e['contra']} & TRUE) for r in finals]):.2f} of {len(TRUE)}")
    for p in sorted(set(prom)):
        print(f"  {p[0]} -> {p[1]}: {prom.count(p)} streams{'' if p in TRUE else '  (not a removed/true edge)'}")


if __name__ == "__main__":
    score() if sys.argv[1] == "score" else run(sys.argv[2])
