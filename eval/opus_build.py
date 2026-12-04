"""Trial T2 (PREREG): Claude Opus 5.5 writes the first pass of the f5 recipe, through the Claude Code CLI
(`claude -p`, the user's subscription; no API billing). 30 tools per call, same 20 labels and conventions as f5.

  .venv/bin/python eval/opus_build.py build    # cache/opus/batch-*.json, then gpt-oss refine + fixes -> stores/toollinkos-o5.rl, o5e
  .venv/bin/python eval/opus_build.py eval     # dev complete@10/@15 and edge precision/recall (no key)
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import relate

import split
import toolgraph as tg
from transfer import edges_of

BATCH = 30


def batched(prompt):
    """A one-tool builder prompt (BUILD_V3 family) turned into one for a list of tools."""
    return prompt.replace("this\ntool.", "each\ntool listed under \"Tools\".").replace(
        "Tool:\n{tool}", "Tools:\n{tool}").replace(
        """Reply with JSON only:
{{"depends_on": [""", """Reply with JSON only, one entry per tool under "Tools" (empty list if none):
{{"tools": {{"tool name": [""").replace("""  "reason": "short reason"}}]}}""", """  "reason": "short reason"}}]}}}}""")


PROMPT = batched(tg.BUILD_FEW)


def ask(prompt):
    with tempfile.TemporaryDirectory() as d:  # empty working dir: nothing for the CLI to read
        out = subprocess.run(["claude", "-p", "--model", "claude-opus-5-5", "--output-format", "json", "--max-turns", "1"],
                             input=prompt, capture_output=True, text=True, cwd=d, timeout=1800)
    return json.loads(out.stdout)["result"]


def first_pass(ts, shots, prompt=PROMPT, tag="batch"):
    names = {t["name"] for t in ts}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
    batches = [ts[i:i + BATCH] for i in range(0, len(ts), BATCH)]
    (tg.CACHE / "opus").mkdir(exist_ok=True)

    def one(i):
        f = tg.CACHE / "opus" / f"{tag}-{i}.json"
        if f.exists():
            return json.load(open(f))
        text = ask(prompt.format(tool="\n".join(json.dumps(t) for t in batches[i]), catalog=catalog, examples=shots))
        got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tools", {})
        json.dump(got, open(f, "w"))
        return got

    edges = {}
    with ThreadPoolExecutor(4) as pool:
        for got in pool.map(one, range(len(batches))):
            for a, ds in got.items():
                for d in ds if a in names else []:
                    d = d if isinstance(d, dict) else {"tool": d}
                    if d.get("tool") in names and d["tool"] != a:
                        edges[(a, d["tool"])] = {"kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or "", "source": "opus"}
    return edges


REFINE_BATCH = tg.REFINE.replace("one tool in a catalog", "several tools in a catalog").replace(
    "before this tool", "before each tool").replace("Tools similar to it need", "For each tool, tools similar to it need").replace("apply to this tool itself.", "apply to that tool itself.").replace(
    """Tool:
{tool}

Already listed as prerequisites: {have}

Candidates (name: description, how many similar tools need it):
{cands}

Reply with JSON only:
{{"depends_on": [""", """{tools}

Reply with JSON only, one entry per tool (empty list if none):
{{"tools": {{"tool name": [""").replace("""  "reason": "short reason"}}]}}""", """  "reason": "short reason"}}]}}}}""")


def refine(ts, edges, store):
    """Trial T3: tg.refine's candidates (what similar tools need), judged by Opus, 30 tools per call."""
    db = relate.connect(str(store), read_only=True)
    cand_of = {t["name"]: {r["p"]: r for r in db.execute(tg.NEIGHBORS, {"n": t["name"]}) if r["votes"] >= 2} for t in ts}
    db.close()
    have = {}
    for a, b in edges:
        have.setdefault(a, []).append(b)
    todo = [t for t in ts if cand_of[t["name"]]]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]

    def block(t):
        c = cand_of[t["name"]]
        return (f"Tool: {json.dumps(t)}\nAlready listed as prerequisites: {', '.join(have.get(t['name'], [])) or 'none'}\n"
                "Candidates (name: description, how many similar tools need it):\n"
                + "\n".join(f"- {n}: {r['d'][:110]} ({r['votes']})" for n, r in c.items()))

    def one(i):
        f = tg.CACHE / "opus" / f"refine-{i}.json"
        if f.exists():
            return json.load(open(f))
        text = ask(REFINE_BATCH.format(tools="\n\n".join(block(t) for t in batches[i])))
        got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tools", {})
        json.dump(got, open(f, "w"))
        return got

    added = {}
    with ThreadPoolExecutor(4) as pool:
        for got in pool.map(one, range(len(batches))):
            for a, ds in got.items():
                for d in ds if a in cand_of else []:
                    d = d if isinstance(d, dict) else {"tool": d}
                    if d.get("tool") in cand_of[a]:
                        added[(a, d["tool"])] = {"kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or "", "source": "refine"}
    print(f"Opus refine: {len(todo)} tools with candidates, {len(added)} edges added")
    return {**edges, **added}


def build_o6():
    ts = tg.tools()
    edges = first_pass(ts, tg.examples(20, 3)[1].replace("{", "{{").replace("}", "}}"))
    store = tg.ROOT / "stores/toollinkos-o6.rl"
    tg.load(ts, edges, store)
    tg.add_vectors(store, ts, tg.embed(None, "tools"))
    edges = tg.fixes(ts, refine(ts, edges, store), "fixv5b")
    tg.load(ts, edges, store)
    tg.load(ts, {**edges_of(tg.ROOT / "stores/toollinkos-f5e.rl"), **edges}, tg.ROOT / "stores/toollinkos-o6e.rl")
    print(f"o6 {len(edges)} edges")


def index(catalog, store, labels=None):
    """toolgraph.index (any MCP catalog) with Opus writing the first pass; the rest of the pipeline is unchanged."""
    def opus_infer(ts, prompt, prefix, shots=None):
        return first_pass(ts, "", batched(prompt), tag=prefix)
    tg.infer_edges, tg.V = opus_infer, "v5"
    tg.index(catalog, store, labels)


def build_o5b():
    """Trial T4: a second Opus first pass, tools in another order (seed 7), same recipe as o5."""
    import random
    ts = tg.tools()
    order = random.Random(7).sample(ts, len(ts))
    edges = first_pass(order, tg.examples(20, 3)[1].replace("{", "{{").replace("}", "}}"), tag="o5b")
    store = tg.ROOT / "stores/toollinkos-o5b.rl"
    tg.load(ts, edges, store)
    tg.add_vectors(store, ts, tg.embed(None, "tools"))
    edges = tg.fixes(ts, tg.refine(ts, edges, store, "depo5br"), "fixv5b")
    tg.load(ts, edges, store)
    print(f"o5b {len(edges)} edges")


def bench_build(name):
    """bench.py's v5 recipe with Opus writing the first pass -> bench/<name>-o5.rl (catalogs that fit one prompt)."""
    import bench
    bench.infer = lambda ts, prompt, prefix, catalog_of: first_pass(ts, "", batched(prompt), tag=prefix)
    bench.build(name, "o5")


def build():
    ts = tg.tools()
    shots = tg.examples(20, 3)[1].replace("{", "{{").replace("}", "}}")
    edges = first_pass(ts, shots)
    print(f"Opus first pass: {len(edges)} edges")
    store = tg.ROOT / "stores/toollinkos-o5.rl"
    tg.load(ts, edges, store)
    tg.add_vectors(store, ts, tg.embed(None, "tools"))
    edges = tg.fixes(ts, tg.refine(ts, edges, store, "depo5r"), "fixv5b")
    tg.load(ts, edges, store)
    tg.load(ts, {**edges_of(tg.ROOT / "stores/toollinkos-f5e.rl"), **edges}, tg.ROOT / "stores/toollinkos-o5e.rl")
    print(f"o5 {len(edges)} edges")


def evaluate(stores=("stores/toollinkos-f5e.rl", "stores/toollinkos-o5.rl", "stores/toollinkos-o5e.rl")):
    picked = set(tg.examples(20, 3)[0])
    dev = [q for q in split.split()[0] if not picked & set(q["golden_function_names"])]
    rk, pk = tg.rankings(), json.load(open(tg.ROOT / "results/main-pick-dev.json"))
    gold = tg.gold_edges()
    tg.V = "f5"
    for store in stores:
        e = set(edges_of(tg.ROOT / store))
        db = relate.connect(str(tg.ROOT / store), read_only=True)
        row = []
        for k in (10, 15):
            tg.K = k
            row.append(sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, [pk[q["user_query"]]] + [
                x for x in rk[q["user_query"]] if x != pk[q["user_query"]]])) for q in dev) / len(dev))
        db.close()
        print(f"{store}: {len(e)} edges, precision {len(e & gold) / len(e):.2f}, recall {len(e & gold) / len(gold):.2f}; "
              f"dev ({len(dev)}) complete@10 {row[0]:.3f}  complete@15 {row[1]:.3f}")


def test():
    """The round's test look (PREREG): all 786 test requests, as in README; complete@10/@15, recall@10, mAP@10."""
    from fair_eval import ap
    qs = split.split()[1]
    rk = tg.rankings()
    pk = {**json.load(open(tg.ROOT / "results/main-pick-dev.json")), **json.load(open(tg.ROOT / "results/main-pick-test.json"))}
    tg.V = "f5"
    for store in ("stores/toollinkos-f5e.rl", "stores/toollinkos-o5.rl", "stores/toollinkos-o5e.rl"):
        db = relate.connect(str(tg.ROOT / store), read_only=True)
        out = {}
        for k in (10, 15):
            tg.K = k
            got = [tg.graph_rank(db, [pk[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != pk[q["user_query"]]]) for q in qs]
            out[k] = sum(set(q["golden_function_names"]) <= set(g) for q, g in zip(qs, got)) / len(qs)
            if k == 10:
                rec = sum(len(set(q["golden_function_names"]) & set(g)) / len(q["golden_function_names"]) for q, g in zip(qs, got)) / len(qs)
                mp = sum(ap(g, set(q["golden_function_names"])) for q, g in zip(qs, got)) / len(qs)
        db.close()
        print(f"{store}: test ({len(qs)}) complete@10 {out[10]:.3f}  complete@15 {out[15]:.3f}  recall@10 {rec:.3f}  mAP@10 {mp:.3f}")


if __name__ == "__main__":
    if sys.argv[1] == "eval" and len(sys.argv) > 2:
        evaluate(sys.argv[2:])
    else:
        {"build": build, "refine": build_o6, "eval": evaluate, "test": test,
         "index": lambda: index(*sys.argv[2:5]), "o5b": build_o5b, "bench": lambda: [bench_build(n) for n in sys.argv[2:]]}[sys.argv[1]]()
