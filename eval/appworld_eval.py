"""AppWorld, stage 1 (go/no-go before agent runs): its 457 APIs as a Toolgraph catalog, and an offline retrieval check
on the dev split (PREREG "AppWorld stage 2" is written from these numbers; no agent runs here).

AppWorld (github.com/StonyBrookNLP/appworld, Apache-2.0, ACL'24) ships 9 apps + Supervisor + ApiDocs, 457 APIs, and
tasks whose solutions log in to each app with a password from supervisor.show_account_passwords and feed ids from
search/list calls into later calls. Its data is released encrypted with one extra rule: anything derived from it
(API text, graph edges, transcripts) is never redistributed in plain text. So the catalog (catalogs/catalog.appworld.json),
the store (stores/appworld*.rl), the cache and the logs stay out of git (.gitignore); only scores and task ids are
committed. The data is read from $APPWORLD_HOME (default ../extbench/appworld, `appworld download data` there) as
plain JSON and Python source text: nothing from it is imported or run (the solutions are parsed with `ast`).

  .venv/bin/python -I eval/appworld_eval.py catalog       # 457 APIs -> catalogs/catalog.appworld.json (git-ignored)
  .venv/bin/python -I eval/appworld_eval.py retrieval     # dev split: flat top-k vs find_tools, FEEDS off / on
  .venv/bin/python -I eval/appworld_eval.py feeds         # dev split: data-flow arguments explained by a FEEDS edge

Build (the product path, no labels, no hand edges):
  toolgraph.py index catalogs/catalog.appworld.json stores/appworld.rl; toolgraph.py refine-checks stores/appworld.rl;
  contracts.py enrich stores/appworld.rl; gaps.py feeds stores/appworld.rl catalogs/catalog.appworld.json
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
import ast  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("APPWORLD_HOME", ROOT.parent / "extbench/appworld"))
DATA = HOME / "data"
CATALOG_PATH, STORE = ROOT / "catalogs/catalog.appworld.json", ROOT / "stores/appworld.rl"
OUT = ROOT / "results/appworld-stage1.json"  # scores and task ids only
ALWAYS = {"supervisor.complete_task"}  # every AppWorld agent is given it; not a retrieval target


def schema_of(example):
    """AppWorld's response examples ({"id": 1, "items": [{...}]}) as a JSON Schema (MCP's outputSchema)."""
    if isinstance(example, dict):
        return {"type": "object", "properties": {k: schema_of(v) for k, v in example.items()}}
    if isinstance(example, list):
        return {"type": "array", "items": schema_of(example[0]) if example else {}}
    return {"type": {bool: "boolean", int: "integer", float: "number"}.get(type(example), "string")}


def build_catalog():
    out = []
    for f in sorted((DATA / "api_docs/function_calling").glob("*.json")):
        std = json.load(open(DATA / "api_docs/standard" / f.name))
        for d in json.load(open(f)):
            app, api = d["function"]["name"].split("__", 1)
            s = std[api]
            schema = {**d["function"]["parameters"], "required": [p["name"] for p in s["parameters"] if p["required"]]}
            out.append({"server": app, "name": api, "description": d["function"]["description"],
                        "parameters": [{"name": k, "type": v.get("type"), "description": v.get("description", "")}
                                       for k, v in schema["properties"].items()],
                        "input_schema": schema, "output_schema": schema_of(s["response_schemas"]["success"]),
                        "source": "AppWorld api_docs (function_calling + standard response schemas), Apache-2.0, encrypted data"})
    assert len(out) == 457 and len({(t["server"], t["name"]) for t in out}) == 457, "AppWorld has 457 APIs"
    CATALOG_PATH.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(out)} APIs of {len({t['server'] for t in out})} apps -> {CATALOG_PATH.relative_to(ROOT)} (git-ignored)")


def split(name):
    return [x.strip() for x in open(DATA / "datasets" / f"{name}.txt") if x.strip()]


def task(tid):
    """(instruction, required APIs as AppWorld computes them: apis.<app>.<api> in the compiled solution, solution source)."""
    code = (DATA / "tasks" / tid / "ground_truth/compiled_solution.py").read_text()
    spec = json.load(open(DATA / "tasks" / tid / "specs.json"))
    return spec["instruction"], set(re.findall(r"apis\.(\w+\.\w+)", code)), code


# ---------------------------------------------------------------- retrieval: flat top-k vs find_tools
ARMS = ("flat", "toolgraph", "toolgraph+feeds", "actions", "actions+feeds")


def ranked(db, text, arm):
    """The 20 tools an arm returns for a task's instruction, best first."""
    import toolgraph as tg
    if arm == "flat":
        return list(tg.search(db, text, n=20))
    tg.FEEDS = arm.endswith("+feeds")
    return tg.find(db, text, k=20, mode="graph+actions" if arm.startswith("actions") else "graph")


def retrieval():
    """Per dev task and arm: complete@10, complete@20 (every required API in the first k) and recall@20, with a key
    (vector search, the LLM's main-tool pick) and keyless (full-text, top hit). supervisor.complete_task is left out
    of the required set (an agent always has it). Lists -> results/appworld-retrieval.jsonl (git-ignored: API names);
    counts per task id -> OUT."""
    import relate
    import toolgraph  # noqa: F401  reads .env first
    db = relate.connect(str(STORE), read_only=True)
    key, per, log = os.environ.get("OPENAI_API_KEY", ""), [], open(ROOT / "results/appworld-retrieval.jsonl", "w")
    for tid in split("dev"):
        text, req, _ = task(tid)
        req -= ALWAYS
        row = {"task": tid, "required": len(req)}
        for keyed in (True, False):
            os.environ["OPENAI_API_KEY"] = key if keyed else ""
            for arm in ARMS if keyed else ("flat", "toolgraph", "toolgraph+feeds"):
                got = ranked(db, text, arm)
                name = arm + ("" if keyed else " (keyless)")
                row[name] = [len(req & set(got[:10])), len(req & set(got[:20]))]
                log.write(json.dumps({"task": tid, "arm": name, "got": got}) + "\n")
        os.environ["OPENAI_API_KEY"] = key
        per.append(row)
        print(tid, {k: v for k, v in row.items() if k != "task"}, flush=True)
    table = {a: {"complete@10": sum(r[a][0] == r["required"] for r in per), "complete@20": sum(r[a][1] == r["required"] for r in per),
                 "recall@20": round(sum(r[a][1] / r["required"] for r in per) / len(per), 3)} for a in per[0] if a not in ("task", "required")}
    old = json.load(open(OUT)) if OUT.exists() else {}
    OUT.write_text(json.dumps({**old, "retrieval": {"tasks": len(per), "table": table, "per_task": per}}, indent=1) + "\n")
    print(f"{len(per)} dev tasks (required APIs per task: mean {sum(r['required'] for r in per) / len(per):.1f})")
    for a, t in table.items():
        print(f"  {a:28} complete@10 {t['complete@10']:3}  complete@20 {t['complete@20']:3}  recall@20 {t['recall@20']:.3f}")


# ---------------------------------------------------------------- FEEDS quality: data flow in the solutions
def api_of(call):
    f = call.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Attribute) and isinstance(f.value.value, ast.Name) and f.value.value.id == "apis":
        return f"{f.value.attr}.{f.attr}"


def flows(code):
    """{(source API, API, argument)}: a keyword argument of an apis.<app>.<api>(...) call in the solution whose value
    derives from an earlier API call's result (taint over the parsed source in statement order, loops once; the code is
    parsed, never run)."""
    env, out = {}, set()

    def bind(t, src, scope):
        if isinstance(t, ast.Name):
            scope[t.id] = set(src)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts:
                bind(e, src, scope)
        elif isinstance(t, (ast.Subscript, ast.Attribute)):  # d[k] = v: d now holds v too
            base = t
            while isinstance(base, (ast.Subscript, ast.Attribute)):
                base = base.value
            if isinstance(base, ast.Name):
                scope[base.id] = scope.get(base.id, env.get(base.id, set())) | set(src)

    def taint(e, local):
        if e is None:
            return set()
        if isinstance(e, ast.Name):
            return local.get(e.id, env.get(e.id, set()))
        if isinstance(e, ast.Call) and (name := api_of(e)):
            for kw in e.keywords:
                out.update((s, name, kw.arg) for s in taint(kw.value, local) if s != name)
            return {name}
        if isinstance(e, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            loc = dict(local)
            for g in e.generators:
                bind(g.target, taint(g.iter, loc), loc)
                for c in g.ifs:
                    taint(c, loc)
            return set().union(*(taint(x, loc) for x in ([e.key, e.value] if isinstance(e, ast.DictComp) else [e.elt])))
        if isinstance(e, ast.Lambda):
            return set()
        return set().union(*(taint(c, local) for c in ast.iter_child_nodes(e) if isinstance(c, ast.expr)))

    def run(body):
        for s in body:
            if isinstance(s, ast.Assign):
                src = taint(s.value, {})
                for t in s.targets:
                    bind(t, src, env)
            elif isinstance(s, (ast.AugAssign, ast.AnnAssign)) and s.value is not None:
                bind(s.target, taint(s.value, {}) | (taint(s.target, {}) if isinstance(s, ast.AugAssign) else set()), env)
            elif isinstance(s, ast.For):
                bind(s.target, taint(s.iter, {}), env)
                run(s.body + s.orelse)
            elif isinstance(s, (ast.If, ast.While)):
                taint(s.test, {})
                run(s.body + s.orelse)
            elif isinstance(s, ast.With):
                run(s.body)
            elif isinstance(s, ast.Try):
                run(s.body + [x for h in s.handlers for x in h.body] + s.orelse + s.finalbody)
            elif isinstance(s, (ast.Expr, ast.Return)):
                taint(s.value, {})

    fn = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name == "solution")
    run(fn.body)
    return {f for f in out if f[1] not in ALWAYS}


def feeds_check():
    """Of the dev solutions' data-flow arguments (flows), how many a FEEDS edge explains: an edge from that source
    into that API for that argument (any rank; rank 0), or any FEEDS edge for that argument. Counts -> OUT; the pairs
    with their edges -> results/appworld-feeds.jsonl (git-ignored) for the hand check."""
    import relate
    db = relate.connect(str(STORE), read_only=True)
    edges = {}
    for r in db.execute("MATCH (a:Tool)-[f:FEEDS]->(b:Tool) RETURN a.name AS a, b.name AS b, f.to_param AS p, f.from_field AS f, f.rank AS i, f.why AS w"):
        edges.setdefault((r["b"], r["p"]), []).append(r)
    gold = {}
    for tid in split("dev"):
        for f in flows(task(tid)[2]):
            gold.setdefault(f, []).append(tid)
    exact = [g for g in gold if any(e["a"] == g[0] for e in edges.get((g[1], g[2]), []))]
    best = [g for g in gold if any(e["a"] == g[0] and e["i"] == 0 for e in edges.get((g[1], g[2]), []))]
    some = [g for g in gold if (g[1], g[2]) in edges]
    with open(ROOT / "results/appworld-feeds.jsonl", "w") as log:
        for g, ts in sorted(gold.items()):
            log.write(json.dumps({"source": g[0], "api": g[1], "arg": g[2], "tasks": ts, "edges": edges.get((g[1], g[2]), [])}) + "\n")
    counts = {"pairs": len(gold), "exact_source": len(exact), "best_source": len(best), "argument_has_edge": len(some),
              "occurrences": sum(map(len, gold.values())), "exact_occurrences": sum(len(gold[g]) for g in exact)}
    old = json.load(open(OUT)) if OUT.exists() else {}
    OUT.write_text(json.dumps({**old, "feeds": counts}, indent=1) + "\n")
    print(f"{len(gold)} distinct (source, API, argument) data flows in the dev solutions ({counts['occurrences']} with repeats): "
          f"a FEEDS edge from that source {len(exact)}, as the best source {len(best)}, any FEEDS edge for the argument {len(some)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "catalog":
        build_catalog()
    elif cmd == "retrieval":
        retrieval()
    elif cmd == "feeds":
        feeds_check()
    elif cmd == "flows":  # the data flows of one task's solution (to check the taint by hand)
        print(*sorted(flows(task(sys.argv[2])[2])), sep="\n")
    else:
        sys.exit(__doc__)
