"""run_workflow: an accepted skill (memory.py) run as a workflow, its steps called in order with no LLM per step.

The steps are the skill's (:Skill)-[:USES {i}]->(:Tool) chain; each step's arguments come from the calls of its
(:Skill)-[:DISTILLED_FROM]->(:Run) runs (STEP.args, and STEP.out: the start of an ok call's result). Per argument:

  - the same value in every run, and not in the run's task text: fixed
  - the same values as a parameter already derived: that parameter (one value used by two steps is one parameter)
  - a string holding an earlier parameter's value with the same text around it in every run: that text with the
    parameter's value put in ("{path}/notes.txt")
  - a value an earlier step's result held under one key in every run (a FEEDS edge names the key, or the key is found
    in the stored result): filled from that step's result at run time, the parameter only overrides it
  - else (it differs between runs, or the task text names it): a parameter named after the argument key (path, table,
    url; the step number added when the name is taken), required when the runs differ, else defaulting to their value

run() checks the parameters first: a required one missing or an unknown name runs nothing and returns the parameters
with their example values. Then it calls each step through call(name, arguments), serve.py's call_tool path, and stops
at the first failed step (with the skill's anti-patterns) or at an argument it could not fill from an earlier result.

  .venv/bin/python workflow.py <store.rl> <skill>     # the derived steps and parameters, as JSON
"""
import ast
import json
import sys

# ponytail: whole-value substitution plus one earlier parameter inside a string; SQL bodies, JSON payloads and lists are
# not templated beyond that (a changed WHERE clause is a new parameter holding the whole query), a result value is
# found only under one key holding one distinct value (a row picked out of many is a parameter), and two runs where an
# argument happens to agree keep it fixed.
NO = object()


def name_of(skill):
    """The memory store's name of a skill: find_tools shows the graph's ('skill.<name>'), either works."""
    return str(skill or "").removeprefix("skill.")


def accepted(mem):
    """The accepted skills of the memory store, by name (run_workflow is offered only when there is one)."""
    return [r["n"] for r in mem.execute("MATCH (s:Skill {status: 'accepted'}) RETURN s.name AS n ORDER BY n")] if mem is not None else []


def leaves(text):
    """[(flattened key, value)] of a result parsed as JSON or a Python literal (sqlite servers answer with repr), else []."""
    data = NO
    for parse in (json.loads, ast.literal_eval):
        try:
            data = parse(text)
            break
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            pass
    out, todo = [], [("", data)]
    while todo:
        k, x = todo.pop(0)
        if isinstance(x, dict):
            todo += [(f"{k}_{a}" if k else str(a), v) for a, v in x.items()]
        elif isinstance(x, (list, tuple)):
            todo += [(k, v) for v in x]
        elif x is not NO and k:
            out.append((k.lower(), x))
    return out


def pick(text, key):
    """The one value a result holds under key (a flattened key equal to it or ending in _key), else NO."""
    vals = {json.dumps(v, sort_keys=True): v for k, v in leaves(text) if k == key or k.endswith("_" + key)}
    return next(iter(vals.values())) if len(vals) == 1 else NO


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def runs_of(mem, name):
    """[(task, [(arguments, result start)] per skill step)] of the skill's source runs whose calls kept their arguments.
    A step is the run's first ok call of the tool, the main tool (the last step) its last ok call."""
    s = next(iter(mem.execute("MATCH (s:Skill {name: $n}) RETURN s.steps AS st, s.status AS status", {"n": name})), None)
    if s is None:
        raise ValueError(f"no skill named {name}")
    rows = mem.execute("MATCH (:Skill {name: $n})-[:DISTILLED_FROM]->(r:Run)-[x:STEP {ok: true}]->(t:Tool) "
                       "RETURN r.id AS run, r.seq AS seq, r.task AS task, x.i AS i, x.args AS args, x.out AS out, t.name AS tool "
                       "ORDER BY seq, i", {"n": name})
    by = {}
    for r in rows:
        by.setdefault((r["seq"], r["run"], r["task"]), []).append(r)
    steps, out = s["st"] or [], []
    for (_, _, task), calls in sorted(by.items()):
        got = []
        for j, t in enumerate(steps):
            mine = [c for c in calls if c["tool"] == t]
            c = (mine[-1] if j == len(steps) - 1 else mine[0]) if mine else None
            got.append((json.loads(c["args"]), c["out"] or "") if c and c["args"] is not None else None)
        if all(got):
            out.append((task or "", got))
    return s, steps, out


def derive(mem, skill, graph=None):
    """{"skill", "steps": [{"tool", "args": {key: (kind, ...)}}], "params": {name: {...}}, "runs"} for an accepted
    skill; raises ValueError when it is not one or no source run kept its calls' arguments. graph: the authored store,
    read for FEEDS edges between the steps (gaps.py feeds)."""
    name = name_of(skill)
    s, steps, runs = runs_of(mem, name)
    if s["status"] != "accepted":
        raise ValueError(f"skill {name} is {s['status'] or 'not accepted'}, not accepted (memory.py accept-skill); "
                         f"accepted: {', '.join(accepted(mem)) or 'none'}")
    if not runs:
        raise ValueError(f"skill {name}: none of its source runs kept the arguments of its calls (recorded before "
                         "STEP.args); it can't be run as a workflow, call its steps with call_tool")
    feeds = {}
    if graph is not None:
        for r in graph.execute("MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WHERE a.name IN $s AND b.name IN $s "
                               "RETURN a.name AS a, b.name AS b, f.to_param AS p, f.from_field AS f ORDER BY f.rank", {"s": steps}):
            feeds.setdefault((r["b"], r["p"]), []).append((r["a"], str(r["f"] or "").lower()))
    params, out = {}, []
    in_task = lambda v: isinstance(v, (str, int, float)) and not isinstance(v, bool) and len(str(v)) >= 3 and any(str(v) in t for t, _ in runs)

    def new(key, vs, s_i, **extra):
        n = key if key not in params else f"{key}_{s_i + 1}"
        while n in params:
            n += "_"
        differ = any(not same(v, vs[0]) for v in vs)
        params[n] = {"step": s_i + 1, "tool": steps[s_i], "argument": key, "required": differ and not extra,
                     "examples": [v for i, v in enumerate(vs) if not any(same(v, w) for w in vs[:i])],
                     **({} if differ else {"default": vs[0]}), **extra, "_runs": vs}
        return n

    for i, tool in enumerate(steps):
        args = {}
        keys = list(dict.fromkeys(k for _, got in runs for k in got[i][0]))
        for k in keys:
            vs = [got[i][0].get(k, NO) for _, got in runs]
            if any(v is NO for v in vs):  # not passed in every run: an optional parameter with no default
                args[k] = ("param", new(k, [v for v in vs if v is not NO], i, optional=True))
                continue
            if all(same(v, vs[0]) for v in vs) and not in_task(vs[0]):
                args[k] = ("fixed", vs[0])
                continue
            whole = {p: d for p, d in params.items() if len(d["_runs"]) == len(vs)}  # an optional one, not in every run: not reused
            p = next((p for p, d in whole.items() if all(same(a, b) for a, b in zip(d["_runs"], vs))), None)
            if p:
                args[k] = ("param", p)
                continue
            fmt = next(((p, vs[0].replace(str(d["_runs"][0]), "\0")) for p, d in whole.items()
                        if all(isinstance(v, str) and isinstance(w, (str, int, float)) and len(str(w)) >= 2 and str(w) in v
                               for v, w in zip(vs, d["_runs"]))
                        and len({v.replace(str(w), "\0") for v, w in zip(vs, d["_runs"])}) == 1), None) if all(isinstance(v, str) for v in vs) else None
            if fmt and fmt[1] != "\0":
                args[k] = ("fmt", fmt[0], fmt[1])
                continue
            src = None
            for j in range(i):  # an earlier step's result held it, under one key, in every run
                keys_j = [f for a, f in feeds.get((tool, k), []) if a == steps[j]]
                keys_j += [lk for lk, lv in leaves(runs[0][1][j][1]) if same(lv, vs[0]) or str(lv) == str(vs[0])]
                src = next(((j, key) for key in dict.fromkeys(keys_j)
                            if all(str(pick(got[j][1], key)) == str(v) and pick(got[j][1], key) is not NO for (_, got), v in zip(runs, vs))), None)
                if src:
                    break
            if src:
                args[k] = ("from", src[0], src[1], new(k, vs, i, filled_from=f"step {src[0] + 1} ({steps[src[0]]}) result's {src[1]}"))
                continue
            args[k] = ("param", new(k, vs, i))
        out.append({"tool": tool, "args": args})
    return {"skill": name, "steps": out, "params": {n: {k: v for k, v in d.items() if k != "_runs"} for n, d in params.items()},
            "runs": len(runs)}


def usage(wf):
    """run_workflow("<skill>", {...}) with each required parameter's first example, and each parameter in one line."""
    call = {n: d["examples"][0] for n, d in wf["params"].items() if d["required"]}
    lines = [f"{n} ({'required' if d['required'] else 'filled from ' + d['filled_from'] if d.get('filled_from') else 'optional'}"
             f"{', default ' + json.dumps(d['default']) if 'default' in d and not d.get('filled_from') else ''}; "
             f"{d['tool']} {d['argument']}, e.g. {', '.join(json.dumps(e)[:80] for e in d['examples'][:3])})" for n, d in wf["params"].items()]
    return f'run_workflow("skill.{wf["skill"]}", {json.dumps(call)})', lines


def mention(mem, found, graph=None):
    """find_tools' note for each accepted skill in its answer: one run_workflow call runs it, with its parameters."""
    have = set(accepted(mem))
    out = []
    for t in found:
        if t.get("kind") == "skill" and name_of(t["name"]) in have:
            try:
                wf = derive(mem, t["name"], graph)
            except ValueError:
                continue
            call, lines = usage(wf)
            out.append(f"Toolgraph: {call} runs skill {t['name']} in one call ({' -> '.join(s['tool'] for s in wf['steps'])}, "
                       f"no call per step; stops at a failed step). Parameters: " + ("; ".join(lines) or "none") + ".")
    return "\n".join(out) or None


def text_of(out):
    return " ".join(c.get("text", "") for c in out.get("content", []) if c.get("type") == "text")


def fill(spec, params, results):
    """A step's arguments from its spec, the given parameters and the earlier steps' results. Raises KeyError(name)
    for a parameter it can't fill."""
    args = {}
    for k, (kind, *x) in spec.items():
        if kind == "fixed":
            args[k] = x[0]
        elif kind == "fmt":
            args[k] = x[1].replace("\0", str(params[x[0]]))
        elif kind == "from" and x[2] in params:
            args[k] = params[x[2]]
        elif kind == "from":
            got = next((v for c in results[x[0]].get("content", []) if c.get("type") == "text"
                        if (v := pick(c.get("text", ""), x[1])) is not NO), NO)
            if got is NO:
                raise KeyError(x[2])
            args[k] = got
        elif x[0] in params:  # a parameter (given, or its default); an optional one not given is left out
            args[k] = params[x[0]]
    return args


def run(mem, skill, params, call, graph=None):
    """The skill's steps through call(tool, arguments) -> MCP result. Returns (report, failed)."""
    try:
        wf = derive(mem, skill, graph)
    except ValueError as e:
        return {"skill": name_of(skill), "error": str(e), "ran": []}, True
    params = dict((json.loads(params) if isinstance(params, str) and params.strip() else params) or {})  # a host may send JSON text
    missing = [n for n, d in wf["params"].items() if d["required"] and n not in params]
    unknown = [n for n in params if n not in wf["params"]]
    example, lines = usage(wf)
    if missing or unknown:
        return {"skill": wf["skill"], "ran": [], **({"missing": missing} if missing else {}), **({"unknown": unknown} if unknown else {}),
                "note": f"nothing was run. Call {example} with the parameters below (examples from the {wf['runs']} runs it was learned from).",
                "params": lines}, True
    for n, d in wf["params"].items():
        if "default" in d and n not in params and not d.get("filled_from"):
            params[n] = d["default"]
    results, report = [], {"skill": wf["skill"], "params": params, "steps": []}
    for i, step in enumerate(wf["steps"]):
        try:
            args = fill(step["args"], params, results)
        except KeyError as e:
            n = e.args[0]
            report.update(stopped=f"step {i + 1} ({step['tool']}): its {wf['params'][n]['argument']} comes from "
                                  f"{wf['params'][n]['filled_from']}, which this run's result doesn't hold under one value; "
                                  f"pass it as the parameter {n} (e.g. {json.dumps(wf['params'][n]['examples'][0])})")
            return report, True
        try:
            out = call(step["tool"], args)
        except Exception as e:  # call_tool's path answers errors as results; a raise here is the server itself
            out = {"content": [{"type": "text", "text": str(e)[:500]}], "isError": True}
        results.append(out)
        report["steps"].append({"step": i + 1, "tool": step["tool"], "arguments": args, "ok": not out.get("isError"),
                                "result": " ".join(text_of(out).split())[:500]})
        if out.get("isError"):
            report["stopped"] = f"step {i + 1} ({step['tool']}) failed; the later steps were not run"
            avoid = [f"{r['t']} failed with \"{r['e']}\"" + (f" when called before {', '.join(r['b'])}" if r["b"] else "")
                     for r in mem.execute("MATCH (:Skill {name: $n})-[:AVOIDS]->(a:AntiPattern) RETURN a.tool AS t, a.before AS b, "
                                          "a.error AS e ORDER BY a.tool <> $t, a.tool", {"n": wf["skill"], "t": step["tool"]})]
            if avoid:
                report["avoid"] = avoid
            return report, True
    return report, False


def result(report, failed):
    """run()'s report as an MCP tool result."""
    return {"content": [{"type": "text", "text": json.dumps(report, indent=1, ensure_ascii=False, default=str)}], **({"isError": True} if failed else {})}


if __name__ == "__main__":
    import memory
    import relate
    m = memory.open_store(sys.argv[1])
    g = relate.connect(sys.argv[1], read_only=True)
    print(json.dumps(derive(m, sys.argv[2], g), indent=1, ensure_ascii=False))
