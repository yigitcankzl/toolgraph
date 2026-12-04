"""Convert other tool-use benchmarks to Toolgraph's format (the ToolLinkOS shape), for the generalization runs.

  .venv/bin/python eval/bench_adapters.py toolsandbox ../toolgraph-data/toolsandbox

Writes data/bench/<name>/:
  catalog.json    [{name, description, parameters: [{name, type, description}]}]   (what the builder sees)
  instances.json  [{user_query, main_golden_function_name, golden_function_names}]
  gold_edges.json [[tool, prerequisite], ...]   only when the benchmark publishes a dependency graph
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write(name, catalog, instances, gold_edges=None):
    out = ROOT / "data/bench" / name
    out.mkdir(parents=True, exist_ok=True)
    names = {t["name"] for t in catalog}
    instances = [q for q in instances if set(q["golden_function_names"]) <= names and q["main_golden_function_name"] in names]
    json.dump(catalog, open(out / "catalog.json", "w"), indent=1)
    json.dump(instances, open(out / "instances.json", "w"), indent=1)
    if gold_edges is not None:
        json.dump(sorted(map(list, gold_edges)), open(out / "gold_edges.json", "w"))
    print(f"{name}: {len(catalog)} tools, {len(instances)} requests"
          + (f", {len(gold_edges)} gold edges" if gold_edges is not None else ", no published dependency graph"))


def _const(node):
    """Value of a literal, a string concatenation, or a name we can't resolve (None)."""
    try:
        return ast.literal_eval(node)
    except Exception:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = _const(node.left), _const(node.right)
            return a + b if isinstance(a, str) and isinstance(b, str) else (b if isinstance(b, str) else None)
        return None


def toolsandbox(src):
    """Apple ToolSandbox (github.com/apple/ToolSandbox). Catalog: every tool registered for the agent role, with its
    docstring. Requests: the first user message of each single / multiple tool call scenario; needed tools = the
    scenario's tool_allow_list plus every tool named in its milestones; main tool = an allowed write tool no milestone
    names (the goal is checked on the database), else the last tool its milestones call (used for the dev/test split).
    Insufficient-information scenarios (a needed tool is deliberately missing) and multi-turn ones are left out."""
    src = Path(src)
    catalog = []
    for f in sorted((src / "tool_sandbox/tools").glob("*.py")):
        for fn in ast.parse(f.read_text()).body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            deco = [d for d in fn.decorator_list if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "register_as_tool"]
            if not deco or "USER" in ast.unparse(deco[0]) and "AGENT" not in ast.unparse(deco[0]):
                continue
            doc = ast.get_docstring(fn) or ""
            head = doc.split("\n\n")[0].replace("\n", " ").strip()
            argdoc = {}
            if "Args:" in doc:
                for line in doc.split("Args:")[1].split("Returns:")[0].split("Raises:")[0].splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        argdoc[k.strip()] = " ".join(v.split())
            args = fn.args.args
            catalog.append({"name": fn.name, "description": head, "parameters": [
                {"name": a.arg, "type": ast.unparse(a.annotation) if a.annotation else "string", "description": argdoc.get(a.arg, "")}
                for a in args]})
    instances = []
    for f in ("single_tool_call_scenarios.py", "multiple_tool_call_scenarios.py"):
        for node in ast.walk(ast.parse((src / "tool_sandbox/scenarios" / f).read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "ScenarioExtension"):
                continue
            kw = {k.arg: k.value for k in node.keywords}
            user = None
            for m in getattr(kw.get("messages"), "elts", []):
                d = {ast.unparse(k).strip("'\""): v for k, v in zip(m.keys, m.values)} if isinstance(m, ast.Dict) else {}
                if ast.unparse(d.get("sender", ast.Constant(""))).endswith("USER") and ast.unparse(d.get("recipient", ast.Constant(""))).endswith("AGENT"):
                    user = _const(d["content"])
                    break
            calls = [_const(c.args[0]) for c in ast.walk(kw["milestones"])
                     if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "dumps"] if "milestones" in kw else []
            called = [c["tool_name"] for c in calls if isinstance(c, dict) and "tool_name" in c]
            allow = _const(kw["tool_allow_list"]) if "tool_allow_list" in kw else []
            if user and called and isinstance(allow, list):
                # the goal is often checked on the database, not as a tool call: an allowed write tool that no milestone
                # names (send_message_with_phone_number, modify_contact...) is then the main tool
                writes = [t for t in allow if t not in called and t.split("_")[0] in ("send", "add", "modify", "remove")]
                instances.append({"user_query": user, "main_golden_function_name": (writes or called)[-1],
                                  "golden_function_names": sorted(set(allow) | set(called)), "scenario": _const(kw.get("name"))})
    write("toolsandbox", catalog, instances)


def taskbench(src, n=600):
    """TaskBench (github.com/microsoft/JARVIS/tree/main/taskbench, MIT): three domains, each with its tool list and
    tool graph (graph_desc.json links: the target can take the source's output). Requests: a seeded sample of n per
    domain; needed tools = the request's task nodes; main tool = the last node with no outgoing task link. Unlike
    ToolLinkOS, TaskBench requests usually name every step, and its graph links mean "can follow", not "must run first"
    (dailylifeapis links almost every pair)."""
    import random
    src = Path(src)
    for dom in ("dailylifeapis", "huggingface", "multimedia"):
        d = src / dom
        catalog = []
        for t in json.load(open(d / "tool_desc.json"))["nodes"]:
            desc = t["desc"]
            if "input-type" in t:
                desc += f" Input: {', '.join(t['input-type'])}. Output: {', '.join(t['output-type'])}."
            catalog.append({"name": t["id"], "description": desc, "parameters": [
                {"name": p["name"], "type": p.get("type", "string"), "description": p.get("desc", "")} for p in t.get("parameters", [])]})
        gold = {(l["target"], l["source"]) for l in json.load(open(d / "graph_desc.json"))["links"]}
        rows = [json.loads(l) for l in open(d / "data.json")]
        rows = [r for r in rows if r["task_nodes"]]
        instances = []
        for r in random.Random(7).sample(rows, min(int(n), len(rows))):
            nodes = [x["task"] for x in r["task_nodes"]]
            sources = {l["source"] for l in r["task_links"]}
            sinks = [x for x in nodes if x not in sources]
            instances.append({"user_query": r["user_request"], "main_golden_function_name": (sinks or nodes)[-1],
                              "golden_function_names": sorted(set(nodes)), "type": r["type"]})
        write(f"taskbench-{dom}", catalog, instances, gold)


def nestful(src):
    """NESTFUL (github.com/IBM/NESTFUL, Hugging Face ibm-research/nestful, Apache-2.0): nested call sequences where one
    call's output feeds the next. Catalog: every tool any sample lists (first definition of each name; output fields
    added to the description). Needed tools = the tools the gold sequence calls; main tool = its last call.
    gold_edges.json: call B uses call A's output ($var) -> [B, A], over all samples."""
    import re
    catalog, seen, instances, gold = [], set(), [], set()
    for line in open(Path(src) / "train.jsonl"):
        r = json.loads(line)
        for t in json.loads(r["tools"]):
            if t["name"] in seen:
                continue
            seen.add(t["name"])
            outs = ", ".join(t.get("output_parameters", {}) or {})
            catalog.append({"name": t["name"], "description": (t.get("description") or "") + (f" Returns: {outs}." if outs else ""),
                            "parameters": [{"name": k, "type": str(v.get("type", "")), "description": v.get("description", "")}
                                           for k, v in (t.get("parameters") or {}).items()]})
        calls = json.loads(r["output"])
        label = {c.get("label"): c["name"] for c in calls}
        for c in calls:
            for v in re.findall(r"\$(var_?\d+)", json.dumps(c.get("arguments", {}))):
                if label.get("$" + v) and label["$" + v] != c["name"]:
                    gold.add((c["name"], label["$" + v]))
        instances.append({"user_query": r["input"], "main_golden_function_name": calls[-1]["name"],
                          "golden_function_names": sorted({c["name"] for c in calls})})
    write("nestful", catalog, instances, gold)


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
