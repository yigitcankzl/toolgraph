"""Agent test (PREREG "Agent test"): does the agent actually call the main tool and its required prerequisites?

  .venv/bin/python agent_eval.py embedding qwen3.6-35b-a3b
  .venv/bin/python agent_eval.py toolgraph qwen3.6-35b-a3b
  .venv/bin/python agent_eval.py score
"""
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import relate

import split
import toolgraph as tg

tg.V = "v3"
RAW = {t["name"]: t for t in json.load(open(tg.ROOT / "data/tl_core_tools.json")) + json.load(open(tg.ROOT / "data/tl_regular_tools.json"))}
DIRECT = {"TOOL_DIRECTLY_DEPENDS_ON", "PARAMETER_DIRECTLY_DEPENDS_ON"}
OUT = tg.ROOT / "results"

SYSTEM = """You are an assistant that completes the user's request by calling the available tools. Call the tools
needed, including any checks, lookups or validations a tool needs first, then reply to the user with the result.
{extra}"""


def required_chain(main):
    seen, todo = {main}, [main]
    while todo:
        for d in RAW[todo.pop()].get("depends_on", []):
            if d["dependence_type"] in DIRECT and d["name"] not in seen:
                seen.add(d["name"]); todo.append(d["name"])
    return seen


def schema(name):
    t = RAW[name]
    props = {p["name"]: {"type": p.get("type") if p.get("type") in ("string", "number", "integer", "boolean", "array", "object") else "string",
                         "description": p.get("description", "")} for p in t.get("parameters", [])}
    for p in props.values():
        if p["type"] == "array":
            p["items"] = {"type": "string"}
    return {"type": "function", "function": {"name": name, "description": t["description"], "parameters": {
        "type": "object", "properties": props, "required": [p["name"] for p in t.get("parameters", []) if p.get("required")]}}}


def queries():
    return random.Random(13).sample(split.split()[1], 200)


def plans(qs, store):
    """Arm "plan": the final graph's tools, and a run order for the main tool's chain (LLM main pick + closure)."""
    from graphlib import TopologicalSorter, CycleError
    import os
    rk = tg.rankings()
    picks = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    db = relate.connect(str(tg.ROOT / store), read_only=True)
    tg.V = "f5" if "-f" in store else "v5"
    out = {}
    for q in qs:
        main = picks[q["user_query"]]
        r = rk[q["user_query"]]
        tools = tg.graph_rank(db, [main] + [x for x in r if x != main])
        closure = set(tg.closure(db, main)) & set(tools)
        rows = list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n AND b.name IN $n "
                               "RETURN a.name AS a, b.name AS b, d.kind AS kind, d.reason AS reason", {"n": [main, *closure]}))
        hard = {}  # fix edges ("if this check fails, run that") stay out of the run order
        for e in rows:
            if e["kind"] != "fix":
                hard.setdefault(e["a"], []).append(e)
        seen, todo = {main}, [main]
        while todo:
            for e in hard.get(todo.pop(), []):
                if e["b"] not in seen:
                    seen.add(e["b"]); todo.append(e["b"])
        try:
            order = list(TopologicalSorter({n: [e["b"] for e in hard.get(n, []) if e["b"] in seen] for n in seen}).static_order())
        except CycleError:
            order = [main] + [x for x in tg.closure(db, main) if x in seen][::-1]
            order = order[1:] + order[:1]
        why = {e["b"]: e["reason"] for n, es in hard.items() if n in seen for e in es}
        fix = {}
        for e in rows:
            if e["kind"] == "fix" and e["a"] in seen and e["b"] not in seen:
                fix.setdefault(e["a"], []).append(e["b"])
        steps = []
        for i, n in enumerate(order, 1):
            steps.append(f"{i}. {n}" + (" (the main tool)" if n == main else f": {why.get(n) or 'needed first'}"))
            steps += [f"   if {n} reports a problem, call {x} to fix it, then continue" for x in fix.get(n, [])]
        guide = ("Plan from the tool graph. Call these tools in this order, then reply to the user:\n" + "\n".join(steps)
                 if len(order) > 1 else "")
        out[q["user_query"]] = (tools, guide, main)
    return out


def toolsets(qs):
    rk = tg.rankings()
    db = relate.connect(str(tg.ROOT / "toollinkos-v3.rl"), read_only=True)
    out = {}
    for q in qs:
        ranking = rk[q["user_query"]]
        g = tg.graph_rank(db, ranking)
        needs = {r["a"]: r["needs"] for r in db.execute(
            "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n AND b.name IN $n "
            "RETURN a.name AS a, collect({tool: b.name, reason: d.reason}) AS needs", {"n": g})}
        notes = [f"- {n} needs: " + "; ".join(f"{x['tool']} ({x['reason']})" for x in needs[n]) for n in g if needs.get(n)]
        guide = ("Tool graph notes. Before calling a tool, call the tools it needs first:\n" + "\n".join(notes)) if notes else ""
        out[q["user_query"]] = {"embedding": (ranking[:tg.K], ""), "toolgraph": (g, guide)}
    return out


def run_one(model, q, tools, extra, main=None):
    """main: the tool Toolgraph picked as the main one; if given, an agent that stops before calling it is told once to
    finish the plan (arm "plan-nudge")."""
    msgs = [{"role": "system", "content": SYSTEM.format(extra=extra)}, {"role": "user", "content": q["user_query"]}]
    called = []
    for _ in range(15):
        r = tg.api("/chat/completions", {"model": model, "temperature": 0, "messages": msgs, "tools": [schema(t) for t in tools]})
        m = r["choices"][0]["message"]
        msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
        if not m.get("tool_calls"):
            if main and main not in called and not any(x["role"] == "user" and x["content"].startswith("Finish the plan") for x in msgs):
                msgs.append({"role": "user", "content": f"Finish the plan: call {main}, the last step, then reply."})
                continue
            if len(called) == 0 or "?" in (m.get("content") or "")[-200:]:
                if sum(1 for x in msgs if x["role"] == "user") < 3:
                    msgs.append({"role": "user", "content": "Proceed with reasonable assumptions."})
                    continue
            break
        for c in m["tool_calls"]:
            called.append(c["function"]["name"])
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(
                {"status": "ok", "tool": c["function"]["name"], "result": f"{c['function']['name']} completed successfully"})})
    chain = required_chain(q["main_golden_function_name"])
    return {"query": q["user_query"], "main": q["main_golden_function_name"], "loaded": tools, "called": called,
            "chain": sorted(chain), "chain_done": chain <= set(called), "main_called": q["main_golden_function_name"] in called}


def run(arm, model):
    qs = queries()
    if arm.startswith("plan"):  # plan-<store stem> or plan-nudge-<store stem>, e.g. plan-nudge-toollinkos-f5
        nudge = arm.startswith("plan-nudge-")
        store = arm[len("plan-nudge-" if nudge else "plan-"):] + ".rl"
        sets = {k: {arm: v if nudge else v[:2]} for k, v in plans(qs, store).items()}
    else:
        sets = toolsets(qs)
    OUT.mkdir(exist_ok=True)
    f = OUT / f"agent-{arm}-{model}.jsonl"
    done = {json.loads(l)["query"] for l in open(f)} if f.exists() else set()
    todo = [q for q in qs if q["user_query"] not in done]

    def go(q):
        try:
            return run_one(model, q, *sets[q["user_query"]][arm])
        except Exception as e:
            print("failed:", str(e)[:150], flush=True)

    with ThreadPoolExecutor(6) as pool:
        for r in pool.map(go, todo):
            if r:
                with open(f, "a") as fh:
                    fh.write(json.dumps(r) + "\n")


def score():
    for f in sorted(OUT.glob("agent-*.jsonl")):
        rs = [json.loads(l) for l in open(f)]
        print(f"{f.stem:40} n={len(rs):3}  chain done {sum(r['chain_done'] for r in rs) / len(rs):.3f}  "
              f"main called {sum(r['main_called'] for r in rs) / len(rs):.3f}  "
              f"chain tools loaded {sum(set(r['chain']) <= set(r['loaded']) for r in rs) / len(rs):.3f}")


if __name__ == "__main__":
    score() if sys.argv[1] == "score" else run(sys.argv[1], sys.argv[2])
