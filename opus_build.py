"""Trial T2 (PREREG): Claude Opus 5.5 writes the first pass of the f5 recipe, through the Claude Code CLI
(`claude -p`, the user's subscription; no API billing). 30 tools per call, same 20 labels and conventions as f5.

  .venv/bin/python opus_build.py build    # cache/opus/batch-*.json, then gpt-oss refine + fixes -> toollinkos-o5.rl, o5e
  .venv/bin/python opus_build.py eval     # dev complete@10/@15 and edge precision/recall (no key)
"""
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
PROMPT = tg.BUILD_FEW.replace("this\ntool.", "each\ntool listed under \"Tools\".").replace(
    "Tool:\n{tool}", "Tools:\n{tool}").replace(
    """Reply with JSON only:
{{"depends_on": [""", """Reply with JSON only, one entry per tool under "Tools" (empty list if none):
{{"tools": {{"tool name": [""").replace("""  "reason": "short reason"}}]}}""", """  "reason": "short reason"}}]}}}}""")


def ask(prompt):
    with tempfile.TemporaryDirectory() as d:  # empty working dir: nothing for the CLI to read
        out = subprocess.run(["claude", "-p", "--model", "claude-opus-5-5", "--output-format", "json", "--max-turns", "1"],
                             input=prompt, capture_output=True, text=True, cwd=d, timeout=1800)
    return json.loads(out.stdout)["result"]


def first_pass(ts, shots):
    names = {t["name"] for t in ts}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
    batches = [ts[i:i + BATCH] for i in range(0, len(ts), BATCH)]
    (tg.CACHE / "opus").mkdir(exist_ok=True)

    def one(i):
        f = tg.CACHE / "opus" / f"batch-{i}.json"
        if f.exists():
            return json.load(open(f))
        text = ask(PROMPT.format(tool="\n".join(json.dumps(t) for t in batches[i]), catalog=catalog, examples=shots))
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
                        edges[(a, d["tool"])] = {"kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or ""}
    return edges


def build():
    ts = tg.tools()
    shots = tg.examples(20, 3)[1].replace("{", "{{").replace("}", "}}")
    edges = first_pass(ts, shots)
    print(f"Opus first pass: {len(edges)} edges")
    store = tg.ROOT / "toollinkos-o5.rl"
    tg.load(ts, edges, store)
    tg.add_vectors(store, ts, tg.embed(None, "tools"))
    edges = tg.fixes(ts, tg.refine(ts, edges, store, "depo5r"), "fixv5b")
    tg.load(ts, edges, store)
    tg.load(ts, {**edges_of(tg.ROOT / "toollinkos-f5e.rl"), **edges}, tg.ROOT / "toollinkos-o5e.rl")
    print(f"o5 {len(edges)} edges")


def evaluate(stores=("toollinkos-f5e.rl", "toollinkos-o5.rl", "toollinkos-o5e.rl")):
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
    for store in ("toollinkos-f5e.rl", "toollinkos-o5.rl", "toollinkos-o5e.rl"):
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
    {"build": build, "eval": evaluate, "test": test}[sys.argv[1]]()
