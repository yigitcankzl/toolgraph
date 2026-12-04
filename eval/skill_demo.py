"""Successful chains become skills, on the real demo servers (PREREG "Successful chains become skills"; descriptive).

gpt-oss-120b drives serve.py itself over stdio (find_tools + call_tool, experience memory on) through memory_eval's
12 learning tasks in one order (seed 1), on memory_eval's base graph (demo-gptoss.rl without two true edges) and the
real filesystem / git / memory servers in a fresh /tmp sandbox, reset before every task. Each serve.py session is one
run in the memory store. Then: memory.distil, the pre-registered check, accept-skill of the add_observations skill
(else the one with the most runs) into a copy of the graph, find_tools on that copy, and every candidate's SKILL.md.

  .venv/bin/python eval/skill_demo.py run      # -> results/skill-demo.json, results/learned-skills/<name>/SKILL.md
  .venv/bin/python eval/skill_demo.py report   # only the part after the agent runs, again
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import hashlib
import json
import os
import random
import shutil
import sys
import time
from pathlib import Path

import relate

import memory
import memory_eval as m1
import memory_eval2 as m2
import serve
import toolgraph as tg
from mcp_tools import Session

ROOT = Path(__file__).resolve().parents[1]
BOX, WORK = Path("/tmp/tg-skilldemo"), Path("/tmp/tg-skilldemo-work")
CACHE = ROOT / "cache" / "skilldemo"
MODEL = "gpt-oss-120b"
META = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
        for t in (serve.FIND, serve.CALL)]
ASK = ["Add the observation 'likes jazz' to Zed in the memory knowledge graph.", "Record in the memory knowledge graph that Erin works at Acme.",
       f"Create the file {BOX}/plans/2027/todo.txt containing 'buy milk'.", f"Switch the git repository in {BOX} to a new branch named release."]


def chat(body):
    f = CACHE / (hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() + ".json")
    if f.exists():
        return json.load(open(f))
    r = tg.api("/chat/completions", body)
    CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(r, open(f, "w"))
    return r


def session(store, servers, task):
    """One agent run through serve.py: the model sees find_tools and call_tool, serve.py records the run."""
    s = Session("toolgraph", {"command": sys.executable, "args": [str(ROOT / "serve.py"), str(servers), str(store)]})
    msgs = [{"role": "system", "content": m1.SYSTEM.format(box=BOX)}, {"role": "user", "content": task}]
    try:
        for _ in range(15):
            m = chat({"model": MODEL, "temperature": 0, "messages": msgs, "tools": META})["choices"][0]["message"]
            msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
            if not m.get("tool_calls"):
                break
            for c in m["tool_calls"]:
                try:
                    a = json.loads(c["function"].get("arguments") or "{}")
                    out = s.request("tools/call", {"name": c["function"]["name"], "arguments": a})
                    text = "\n".join(x.get("text", "") for x in out.get("content", []) if x.get("type") == "text")
                except Exception as e:  # unknown tool, bad JSON, or serve.py's JSON-RPC error: the model sees it
                    text = f"error: {str(e)[:300]}"
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text[:6000]})
        time.sleep(10)  # serve.py replays fail -> fix pairs on a background thread
    finally:
        s.p.stdin.close()
        s.p.wait(60)


def run():
    tg.V = "v5"
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    store, servers = WORK / "base.rl", WORK / "servers.json"
    m1.base_store(store)
    servers.write_text(open(ROOT / "catalogs/servers.demo.json").read().replace("/tmp/tg-sandbox", str(BOX)))
    learn, _ = m1.tasks(BOX)
    done = []
    for fam, task, check in random.Random(1).sample(learn, len(learn)):
        m1.reset(BOX, check[0])
        session(store, servers, task)
        done.append([task, m2.done(BOX, check, [])])
        print(f"{fam}: done {done[-1][1]}  {task}", flush=True)
    json.dump(done, open(WORK / "done.json", "w"))
    report()


def report():
    """Distil, check, accept and export, from the stream's memory store in WORK (no agent calls)."""
    store, done = WORK / "base.rl", json.load(open(WORK / "done.json"))
    mem = memory.open_store(store)
    g = relate.connect(str(store), read_only=True)
    memory.distil(mem, g)
    g.close()
    runs = [{"id": r["id"], "task": t, "find_tools task": r["task"], "done": ok, "steps": r["steps"]} for (t, ok), r in zip(done, mem.execute(
        "MATCH (r:Run)-[s:STEP]->(t:Tool) WITH r, s, t ORDER BY r.seq, s.i RETURN r.id AS id, r.task AS task, "
        "collect([t.name, s.ok]) AS steps, r.seq AS seq ORDER BY seq"))]  # one run per session, in the stream's order
    cands = memory.skills_of(mem)
    check = []
    for c in cands:  # the pre-registered check: TRUE prerequisites ordered first, and named by the anti-patterns
        st = c["steps"]
        pairs = [(t, p) for t, p in sorted(m1.TRUE) if t in st and p in st]
        anti = [(a["t"], a["b"]) for a in mem.execute("MATCH (:Skill {name: $n})-[:AVOIDS]->(a:AntiPattern) RETURN a.tool AS t, a.before AS b",
                                                      {"n": c["name"]}) if a["t"] in dict(m1.TRUE)]
        check.append({"skill": c["name"], "true pairs ordered prerequisite first": f"{sum(st.index(p) < st.index(t) for t, p in pairs)} / {len(pairs)}",
                      "anti-patterns naming the true prerequisite": f"{sum(dict(m1.TRUE)[t] in b for t, b in anti)} / {len(anti)}"})
    pick = next((c for c in cands if c["steps"][-1] == "memory.add_observations"), max(cands, key=lambda c: len(c["runs"]), default=None))
    found = {}
    if pick:
        accepted = WORK / "accepted.rl"
        shutil.copy(store, accepted)
        memory.accept_skill(accepted, mem, pick["name"], WORK / "skills")
        db = relate.connect(str(accepted), read_only=True)
        for keyed in (True, False):
            key = os.environ.get("OPENAI_API_KEY") if keyed else os.environ.pop("OPENAI_API_KEY", None)
            found["with key" if keyed else "without key"] = {t: [[x["name"], x.get("kind") or x.get("role"), x.get("step")]
                                                                  for x in serve.find_tools(db, t)] for t in ASK}
            if key:
                os.environ["OPENAI_API_KEY"] = key
        db.close()
    out = ROOT / "results" / "learned-skills"
    shutil.rmtree(out, ignore_errors=True)
    for c in cands:
        memory.export_skill(mem, c["name"], out)
    mem.close()
    json.dump({"model": MODEL, "runs": runs, "candidates": cands, "check": check,
               "accepted": pick and pick["name"], "find_tools after accept-skill": found}, open(ROOT / "results/skill-demo.json", "w"), indent=1)
    print(json.dumps({"candidates": cands, "check": check, "find_tools": found}, indent=1))


if __name__ == "__main__":
    {"run": run, "report": report}[sys.argv[1]]()
