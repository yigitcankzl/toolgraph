"""Second learning-curve trial of the experience memory (PREREG "Experience memory, second trial"): the first trial's
setup (memory_eval.py) plus replay verification, error hints and alternatives. Error hints come from the graph, so
both arms get them; replays run between tasks here (serve.py runs them on a background thread).

  .venv/bin/python eval/memory_eval2.py run <model>     # -> results/memory-eval2-<model>.jsonl
  .venv/bin/python eval/memory_eval2.py score
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import hashlib
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import relate

import memory
import memory_eval as m1
import serve
import toolgraph as tg
from mcp_tools import Session

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "cache" / "memchat2"


def chat(body):
    f = CACHE / (hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() + ".json")
    if f.exists():
        return json.load(open(f))
    for attempt in range(4):  # the endpoint sometimes resets the connection
        try:
            r = tg.api("/chat/completions", body)
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))
    CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(r, open(f, "w"))
    return r


def done(box, check, log):
    """The first trial's check; a memory task also counts when stored as a relation (pre-registered fix)."""
    d = m1.done(box, check, [{"tool": c["tool"], "error": not c["ok"]} for c in log])
    if d or check[0] != "mem":
        return d
    f = box / "memory.jsonl"
    rows = [json.loads(line) for line in open(f)] if f.exists() else []
    w = check[2].lower()
    return any(r.get("type") == "relation" and r.get("from", "").lower() == check[1].lower()
               and (w in r.get("to", "").lower() or w in r.get("relationType", "").lower()) for r in rows)


def run_one(model, box, specs, db, mem, task, check, kind):
    m1.reset(box, kind)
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
        bad = bool(out.get("isError"))
        log.append({"tool": name, "ok": not bad, "args": args or {},
                    "hint": [t for t, _ in serve.error_producers(db, name, serve.error_text(out))] if bad else []})
        if not bad:
            ran.add(name)
        return out

    msgs = [{"role": "system", "content": m1.SYSTEM.format(box=box)}, {"role": "user", "content": task}]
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
                else:
                    n, args = a.get("name", ""), a.get("arguments")
                    args = json.loads(args) if isinstance(args, str) and args.strip() else args
                    k = len(log)
                    res = serve.checked_call(db, call, n, args, ran, mem)
                    if len(log) == k:  # refused or raised before reaching a server: still an error the agent saw
                        log.append({"tool": n, "ok": False, "args": args or {}, "hint": []})
                text = "\n".join(x.get("text", "") for x in res.get("content", []) if x.get("type") == "text")
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text[:6000]})
    finally:
        for s in sessions.values():
            s.p.stdin.close()
            try:
                s.p.wait(10)
            except subprocess.TimeoutExpired:
                s.p.kill()
    return {"turns": turns, "errors": sum(not x["ok"] for x in log), "prompt_tokens": tokens, "done": done(box, check, log),
            "calls": log, "reply": (m.get("content") or "")[:200]}


def run(model):
    tg.V = "v5"
    tag = model.split("-")[0]
    box = Path(f"/tmp/tg-mem2-{tag}")
    specs = json.loads(open(ROOT / "catalogs/servers.demo.json").read().replace("/tmp/tg-sandbox", str(box)))["mcpServers"]
    work = Path(f"/tmp/tg-mem2work-{tag}")
    work.mkdir(exist_ok=True)
    m1.base_store(work / "base.rl")
    db = relate.connect(str(work / "base.rl"), read_only=True)
    learn, held = m1.tasks(box)
    out = open(ROOT / f"results/memory-eval2-{model}.jsonl", "w")

    def write(row, **kw):
        row = {"model": model, **kw, **row}
        out.write(json.dumps(row) + "\n")
        out.flush()
        print(f"{model} {kw} done {row['done']} turns {row['turns']} errors {row['errors']}", flush=True)

    for fam, task, check in learn + held:
        write(run_one(model, box, specs, db, None, task, check, check[0]), arm="off", family=fam, task=task)
    for seed in (1, 2, 3):
        order = random.Random(seed).sample(learn, len(learn))
        mpath = work / f"order{seed}.memory.rl"
        if mpath.exists():
            mpath.unlink()
        mem = memory.open_store(None, mpath)
        for pos, (fam, task, check) in enumerate(order):
            row = run_one(model, box, specs, db, mem, task, check, check[0])
            rid = f"o{seed}-p{pos}"
            memory.record(mem, rid, task, row["calls"])
            row["replays"] = []
            for t, x, at, ax in memory.pending(row["calls"]):
                v = memory.replay(specs, t, x, at, ax)
                memory.add_check(mem, rid, t, x, v)
                row["replays"].append([t, x, v])
            write(row, arm="on", order=seed, pos=pos, family=fam, task=task,
                  promoted=sorted({(a, p) for a in {"memory.add_observations", "filesystem.write_file", "git.git_checkout"} for p, _, _ in memory.promoted(mem, a)}))
        for fam, task, check in held:
            write(run_one(model, box, specs, db, mem, task, check, check[0]), arm="on-final", order=seed, family=fam, task=task)
        out.write(json.dumps({"model": model, "order": seed, "review": memory.review(mem)}) + "\n")
        mem.close()


def score():
    rows = [json.loads(line) for f in sorted((ROOT / "results").glob("memory-eval2-*.jsonl")) for line in open(f)]
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
    for model in sorted({r["model"] for r in rows}):
        runs = [r for r in rows if r["model"] == model and "arm" in r]
        off = {r["task"]: r for r in runs if r["arm"] == "off"}
        on = [r for r in runs if r["arm"] == "on"]
        print(f"{model}: learning stream by occurrence of the family (errors / turns / prompt tokens / done, memory on vs off)")
        for ks in ((1, 2), (3, 4)):
            sel = [r for r in on if sum(1 for x in on if x["order"] == r["order"] and x["family"] == r["family"] and x["pos"] < r["pos"]) + 1 in ks]
            o = [off[r["task"]] for r in sel]
            print(f"  occurrences {ks[0]}-{ks[1]}: n={len(sel)}  on {mean([r['errors'] for r in sel]):.2f} / {mean([r['turns'] for r in sel]):.1f} / "
                  f"{mean([r['prompt_tokens'] for r in sel]):.0f} / {sum(r['done'] for r in sel)}   off {mean([r['errors'] for r in o]):.2f} / "
                  f"{mean([r['turns'] for r in o]):.1f} / {mean([r['prompt_tokens'] for r in o]):.0f} / {sum(r['done'] for r in o)}")
        for fam in ("h-mem", "h-fs", "h-time"):
            a = [r for r in runs if r["arm"] == "off" and r["family"] == fam]
            b = [r for r in runs if r["arm"] == "on-final" and r["family"] == fam]
            print(f"  held-out {fam:6} errors {mean([r['errors'] for r in a]):.2f} -> {mean([r['errors'] for r in b]):.2f}  "
                  f"done {sum(r['done'] for r in a)}/{len(a)} -> {sum(r['done'] for r in b)}/{len(b)}")
        verdicts = [v for r in on for _, _, v in r.get("replays", [])]
        print(f"  replays: {len(verdicts)} (verified {verdicts.count(True)}, refuted {verdicts.count(False)}, not checkable {verdicts.count(None)})")
    finals = [r for r in rows if "review" in r]
    prom = [(e["tool"], e["needs"]) for r in finals for e in r["review"]["learned prerequisites"] if e["promoted"]]
    true = sum(p in m1.TRUE for p in prom)
    print(f"promoted learned edges over {len(finals)} streams: {len(prom)}, true {true} (precision {true / max(1, len(prom)):.2f}); "
          f"true edges recovered per stream: {mean([len({(e['tool'], e['needs']) for e in r['review']['learned prerequisites'] if e['promoted']} & m1.TRUE) for r in finals]):.2f} of {len(m1.TRUE)}")
    for p in sorted(set(prom)):
        print(f"  {p[0]} -> {p[1]}: {prom.count(p)} streams{'' if p in m1.TRUE else '  (not a true edge)'}")
    alts = [(a["tool"], a["also_done_by"], a["support"]) for r in finals for a in r["review"]["alternatives"]]
    print("alternatives seen:", sorted(set(alts)))


if __name__ == "__main__":
    score() if sys.argv[1] == "score" else run(sys.argv[2])
