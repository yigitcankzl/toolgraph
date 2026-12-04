"""Agent test (PREREG "Agent test"): does the agent actually call the main tool and its required prerequisites?

  .venv/bin/python eval/agent_eval.py embedding qwen3.6-35b-a3b
  .venv/bin/python eval/agent_eval.py toolgraph qwen3.6-35b-a3b
  .venv/bin/python eval/agent_eval.py score
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import os
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import memory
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


def queries(part="test"):
    """200 test requests (seed 13); "dev": 100 dev requests for choosing harness changes before a test look."""
    return random.Random(13).sample(split.split()[1], 200) if part == "test" else random.Random(17).sample(split.split()[0], 100)


EXAMPLE = """Example of following a plan: for "text Sam that I'm late", plan 1. get_contact_id: its result feeds
send_text, 2. send_text (the main tool). You call get_contact_id(name="Sam"), read the id it returns, call
send_text(contact_id=<that id>, message="I'm late"), then reply. Every step is a real tool call."""


CODE = """You have one tool, run_code. It runs Python in which call(name, arguments) calls one of the tools below and
returns its JSON result as text (import json to read it). Fill in the template from the tool graph (replace each
ARG(...) with a value, using earlier results in r where they hold it), run it with run_code, then reply to the user.

Tools:
{tools}

Template:
```python
{code}
```"""


KEEP = ("\nKeep every call of the template, including the ones without arguments: they are the checks and lookups the "
        "tools need first.")


def plans(qs, store, var=False, k=10, code=False, keep=False, field=False):
    """Arm "plan": the final graph's tools, and a run order for the main tool's chain (LLM main pick + closure)."""
    from graphlib import TopologicalSorter, CycleError
    import os
    rk = tg.rankings()
    picks = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    db = relate.connect(str(tg.ROOT / store), read_only=True)
    tg.V = "f5" if "-f" in store or "-o" in store else "v5"  # few-shot (f*) and Opus (o*) graphs: 4 hops
    tg.K = k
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
            feeds = [a for a, es in hard.items() if a in seen for e in es if e["b"] == n]
            note = f": its result feeds {', '.join(feeds)}" if var and feeds else f": {why.get(n) or 'needed first'}"
            steps.append(f"{i}. {n}" + (" (the main tool)" if n == main else note))
            steps += [f"   if {n} reports a problem, call {x} to fix it, then continue" for x in fix.get(n, [])]
        guide = ("Plan from the tool graph. Call these tools in this order, then reply to the user:\n" + "\n".join(steps)
                 if len(order) > 1 else "")
        if var and guide:
            guide += "\n\n" + EXAMPLE
        if code:
            def src(n, p):  # -field: the graph's parameter producer of p, if its name or reason names p
                words = {w for w in p.split("_") if len(w) >= 3}
                for e in hard.get(n, []):
                    if e["kind"] == "parameter" and e["b"] in seen and words & set(re.findall(r"[a-z]+", (e["b"] + " " + (e["reason"] or "")).lower())):
                        return f'field(r["{e["b"]}"], "{p}")'
                return f'ARG("{p}")'
            args = lambda n: "{" + ", ".join(f'"{p["name"]}": ' + (src(n, p["name"]) if field else f'ARG("{p["name"]}")')
                                             for p in RAW[n].get("parameters", []) if p.get("required")) + "}"
            lines = ["import json", "r = {}"]
            for n in order:
                lines.append(f'r["{n}"] = call("{n}", {args(n)})' + ("  # main tool" if n == main else ""))
                lines += [f'# if r["{n}"] reports a problem: r["{x}"] = call("{x}", {args(x)})' for x in fix.get(n, [])]
            lines.append(f'print(r["{main}"])')
            sig = lambda n: f"- {n}(" + ", ".join(p["name"] for p in RAW[n].get("parameters", [])) + f"): {RAW[n]['description'][:160]}"
            guide = CODE.format(tools="\n".join(sig(n) for n in tools), code="\n".join(lines)) + (KEEP if keep else "")
        out[q["user_query"]] = (tools, guide, main)
    tg.K = 10
    return out


def toolsets(qs):
    rk = tg.rankings()
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-v3.rl"), read_only=True)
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


SIM = os.environ.get("SIM") == "1"  # tool results written by an LLM instead of a fixed "completed successfully"
SIMULATE = """You simulate one tool of an AI agent's toolbox. Return the JSON the tool would return for this call, with
realistic, specific values (ids, emails, names, numbers, dates in 2026) and only the fields this tool would return.
The call succeeds. If the tool reads a status or setting, it reports the normal working state (e.g. Wi-Fi connected,
location services on, app installed). JSON only.

Tool: {tool}
Call arguments: {args}"""


def simulate(name, args):
    """Same tool + same arguments -> same result in every arm (cached); one fixed simulator model."""
    import hashlib
    key = hashlib.sha1(json.dumps([name, args], sort_keys=True).encode()).hexdigest()
    f = tg.CACHE / "sim" / f"{key}.json"
    if f.exists():
        return f.read_text()
    t = RAW[name]
    text = tg.api("/chat/completions", {"model": "gpt-oss-120b", "temperature": 0, "messages": [{"role": "user", "content": SIMULATE.format(
        tool=json.dumps({"name": name, "description": t["description"], "parameters": t.get("parameters", [])}), args=args)}]}
    )["choices"][0]["message"]["content"] or "{}"
    text = text[text.find("{"):text.rfind("}") + 1] or json.dumps({"status": "ok"})
    f.parent.mkdir(exist_ok=True)
    f.write_text(text)
    return text


RUN = {"type": "function", "function": {"name": "run_code", "description": "Run a Python program; call(name, arguments) "
       "calls a tool and returns its result text. Returns what the program printed, the tool calls and any error.",
       "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}}


def tool_result(name, args):
    if not SIM:
        return json.dumps({"status": "ok", "tool": name, "result": f"{name} completed successfully"})
    return simulate(name, args if isinstance(args, str) else json.dumps(args))


GATE = None  # -gate: the store whose graph warns about required prerequisites not called yet (trial W1)


def gate_warning(db, name, called, tools):
    """serve.checked_call's warning, limited to prerequisites the agent has (the loaded tools)."""
    import serve
    missing = [p for p, _, req, ran in serve.needs_first(db, name, set(called)) if req and not ran and p in tools]
    return f"\nToolgraph warning: {name} needs {', '.join(missing)} first, not called yet in this session." if missing else ""


PRE = None  # -preflight: the store whose graph lets the runtime run read-only, no-argument required prerequisites first


def sim_preflight(db, name, called, trace):
    """serve.preflight against the simulator: what the runtime runs before name (any tool of the set, like a real server)."""
    import serve
    serve.PREFLIGHT = True  # the arm asked for it; the server default is off

    def call(p, a):
        res = tool_result(p, "{}")
        called.append(p)
        trace.append({"tool": p, "args": {}, "result": res[:1500], "by": "toolgraph"})
        return {"content": [{"type": "text", "text": res}]}
    return serve.preflight(db, call, name, set(called)) if name in RAW else []


def serve_note(ran):
    import serve
    return serve.ran_first_note(ran) + "\n" if ran else ""


def plan_warnings(db, src, tools):
    """serve.check_plan, limited to prerequisites among the loaded tools."""
    import serve
    try:
        calls = serve.calls_in(src)
    except SyntaxError:
        return []
    first = {}
    for line, t in calls:
        first.setdefault(t, line)
    warn = []
    for t, line in first.items():
        for p, _, req, _ in serve.needs_first(db, t, set()):
            if req and p in tools and p not in first:
                warn.append(f"line {line}: {t} needs {p} first, and the program never calls it")
            elif req and p in tools and first[p] > line:
                warn.append(f"line {line}: {t} is called before its prerequisite {p} (line {first[p]})")
    return warn


def run_one(model, q, tools, extra, main=None, require=None, code=False):
    """main: the tool Toolgraph picked as the main one; if given, an agent that stops before calling it is told once to
    finish the plan (arm "plan-nudge"). require: tool_choice "required" until this tool has been called (arm "-req")."""
    msgs = [{"role": "system", "content": SYSTEM.format(extra=extra)}, {"role": "user", "content": q["user_query"]}]
    called, trace = [], []
    gdb = relate.connect(str(tg.ROOT / GATE), read_only=True) if GATE else None
    pdb = memory.Owned(lambda: relate.connect(str(tg.ROOT / PRE), read_only=True)) if PRE else None  # run_code calls from its thread
    for _ in range(15):
        body = {"model": model, "temperature": 0, "messages": msgs, "tools": [RUN] if code else [schema(t) for t in tools]}
        if require and require not in called:
            body["tool_choice"] = "required"
        r = tg.api("/chat/completions", body)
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
            n, a = c["function"]["name"], c["function"].get("arguments") or "{}"
            if code and n == "run_code":
                import serve
                try:
                    src = json.loads(a).get("code", "")
                except Exception:
                    src = ""

                ran = []

                def call_tool(name, arguments):
                    if name not in tools:
                        return {"isError": True, "content": [{"type": "text", "text": f"unknown tool {name}"}]}
                    ran.extend(sim_preflight(pdb, name, called, trace) if pdb else [])
                    res = tool_result(name, arguments or {})
                    called.append(name)
                    trace.append({"tool": name, "args": arguments or {}, "result": res[:1500]})
                    return {"content": [{"type": "text", "text": res}]}
                warn = plan_warnings(gdb, src, tools) if gdb else []
                out = serve.run_code(src, call_tool)
                content = json.dumps({**({"plan_warnings": warn} if warn else {}), **out, **serve.after_run(ran, [], [], set())})[:6000]
            else:
                ran = sim_preflight(pdb, n, called, trace) if pdb else []
                note = gate_warning(gdb, n, called, tools) if gdb else ""
                called.append(n)
                content = (serve_note(ran) + (tool_result(n, a) if n in RAW else tool_result(n, "{}")) + note)
                try:
                    trace.append({"tool": n, "args": json.loads(a), "result": content[:1500]})
                except Exception:
                    trace.append({"tool": n, "args": a, "result": content[:1500]})
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": content})
    if pdb:
        pdb.close()
    chain = required_chain(q["main_golden_function_name"])
    return {"query": q["user_query"], "main": q["main_golden_function_name"], "loaded": tools, "called": called,
            "chain": sorted(chain), "chain_done": chain <= set(called), "main_called": q["main_golden_function_name"] in called,
            **({"preflight": [t["tool"] for t in trace if t.get("by") == "toolgraph"]} if PRE else {}), "trace": trace}


def run(arm, model, part="test"):
    qs = queries(part)
    if arm.startswith("plan"):  # plan[-nudge][-req][-var]-<store stem>, e.g. plan-req-var-toollinkos-f5e
        flags, stem = re.match(r"plan((?:-(?:nudge|req|var|k15|code|keep|field|gate|preflight))*)-(.+)", arm).groups()
        global GATE, PRE
        path = ("stores/" if stem.startswith("toollinkos") else "") + stem + ".rl"
        GATE = path if "gate" in flags else None
        PRE = path if "preflight" in flags else None
        sets = {k: {arm: (v[0], v[1], v[2] if "nudge" in flags else None, v[2] if "req" in flags else None, "code" in flags)}
                for k, v in plans(qs, path, var="var" in flags, k=15 if "k15" in flags else 10, code="code" in flags, keep="keep" in flags, field="field" in flags).items()}
    else:
        sets = toolsets(qs)
    OUT.mkdir(exist_ok=True)
    f = OUT / f"agent-{arm}-{model}{'-sim' if SIM else ''}{'-dev' if part == 'dev' else ''}.jsonl"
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


def values(x):
    """Scalar leaves of a JSON value or JSON text (strings of 2+ characters, lower-cased; numbers), for data flow."""
    if isinstance(x, str):
        try:
            x = json.loads(x)
        except Exception:
            pass
    todo, out = [x], set()
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            todo += x.values()
        elif isinstance(x, list):
            todo += x
        elif isinstance(x, str) and len(x.strip()) >= 2:
            out.add(x.strip().lower())
        elif isinstance(x, (int, float)) and not isinstance(x, bool):
            out.add(str(x))
    return out


def data_flow(r):
    """(passed, pairs): for each dataset parameter edge a -> b of the required chain where b ran before a, did a value
    from b's result appear in a's arguments?"""
    passed = pairs = 0
    for i, t in enumerate(r.get("trace", [])):
        for d in RAW[t["tool"]].get("depends_on", []) if t["tool"] in RAW else []:
            if d["dependence_type"] != "PARAMETER_DIRECTLY_DEPENDS_ON":
                continue
            before = [u for u in r["trace"][:i] if u["tool"] == d["name"]]
            if before:
                pairs += 1
                passed += bool(values(t["args"]) & set().union(*(values(u["result"]) for u in before)))
    return passed, pairs


def score():
    for f in sorted(OUT.glob("agent-*.jsonl")):
        rs = [json.loads(l) for l in open(f)]
        flow = [data_flow(r) for r in rs if "trace" in r]
        p, n = sum(x[0] for x in flow), sum(x[1] for x in flow)
        print(f"{f.stem:40} n={len(rs):3}  chain done {sum(r['chain_done'] for r in rs) / len(rs):.3f}  "
              f"main called {sum(r['main_called'] for r in rs) / len(rs):.3f}  "
              f"chain tools loaded {sum(set(r['chain']) <= set(r['loaded']) for r in rs) / len(rs):.3f}"
              + (f"  data flow {p / n:.3f} of {n}" if n else ""))


if __name__ == "__main__":
    score() if sys.argv[1] == "score" else run(*sys.argv[1:4])
