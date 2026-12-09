"""A kept environment graph as JSON for the page's "Ask Relate" (site/large.env.json): every node with its labels and
properties, every relationship; plus, from the tool graph (stores/large.rl), the DEPENDS_ON and VERIFIED_BY edges of
the tools it names (a refused tool, a tool that wrote, a tool that read back, a listing tool), with those tools as Tool
nodes. The page loads it into Relate WebAssembly, so one query joins a guard's decision to the edge it acted on.
The graph is the run PREREG "Refusals in real runs" fixed for the tab (RESULTS): gpt-oss-120b, db_price, rep 1. Its
row in the run's log goes with it ("run": the task, the model's calls and whether it was done), since the harness keeps
listings and refusals in the graph but not the writes that followed (RESULTS). tests/test_acts.py checks the file
against the stores and the log. .venv/bin/python scripts/export_env.py"""
import json, shutil, sys, tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site/large.env.json"
STORE = ROOT / "results/refusal-env/gpt-oss-120b-toolgraph-db_price-1.rl"
LOG = ROOT / "results/refusal-agent-gpt-oss-120b.jsonl"


def run_row(store=STORE, log=LOG):
    """The log row whose kept graph is store: the task, each call (tool, its SQL or arguments, failed or not) and done."""
    sys.path.insert(0, str(ROOT / "eval"))
    import refusal_agent
    r = next(json.loads(x) for x in open(log) if json.loads(x).get("env") == str(store.relative_to(ROOT)))
    arg = lambda a: a.get("query") or a.get("task") or json.dumps(a) if isinstance(a, dict) else str(a)
    return {"model": r["model"], "scenario": r["scenario"], "rep": r["rep"], "task": refusal_agent.SCENARIOS[r["scenario"]],
            "log": str(log.relative_to(ROOT)), "done": r["done"],
            "calls": [{"tool": c["tool"], "input": arg(c.get("arguments") or {}), "failed": c["error"]} for c in r["calls"]]}


def export(store=STORE, tools=ROOT / "stores/large.rl"):
    with tempfile.TemporaryDirectory() as d:  # copies: Relate takes a lock even to read
        shutil.copy(store, f"{d}/e.rl")
        shutil.copy(tools, f"{d}/t.rl")
        db = relate.connect(f"{d}/e.rl", read_only=True)
        nodes = [{"id": r["id"], "labels": r["l"], "p": r["p"]} for r in db.execute(
            "MATCH (n) RETURN elementId(n) AS id, labels(n) AS l, properties(n) AS p ORDER BY id")]
        rels = [{"a": r["a"], "t": r["t"], "p": r["p"], "b": r["b"]} for r in db.execute(
            "MATCH (a)-[r]->(b) RETURN elementId(a) AS a, type(r) AS t, properties(r) AS p, elementId(b) AS b ORDER BY a, t, b")]
        named = {r["n"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n UNION MATCH ()-[c:CHANGED]->() RETURN c.tool AS n "
                                             "UNION MATCH ()-[c:CHANGED]->() WHERE c.verified_by IS NOT NULL RETURN c.verified_by AS n")}
        db.close()
        tg = relate.connect(f"{d}/t.rl", read_only=True)
        edges = list(tg.execute("MATCH (a:Tool)-[e:DEPENDS_ON|VERIFIED_BY]->(b:Tool) WHERE a.name IN $n "
                                "RETURN a.name AS a, type(e) AS t, properties(e) AS p, b.name AS b ORDER BY a, t, b", {"n": sorted(named)}))
        tg.close()
    ids = {n["p"]["name"]: n["id"] for n in nodes if "Tool" in n["labels"]}
    for name in sorted({e["a"] for e in edges} | {e["b"] for e in edges} - ids.keys()):
        if name not in ids:
            ids[name] = f"tg:{name}"
            nodes.append({"id": ids[name], "labels": ["Tool"], "p": {"name": name, "server": name.split(".")[0]}})
    rels += [{"a": ids[e["a"]], "t": e["t"], "p": e["p"], "b": ids[e["b"]]} for e in edges]
    return json.dumps({"source": str(store.relative_to(ROOT)), "tool_edges": "stores/large.rl", "run": run_row(store),
                       "nodes": nodes, "rels": rels},
                      ensure_ascii=False, separators=(",", ":"), default=str) + "\n"


if __name__ == "__main__":
    OUT.write_text(export())
    print(f"export_env: {OUT.relative_to(ROOT)}", file=sys.stderr)
