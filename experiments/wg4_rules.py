"""Trial W3 (PREREG "Work group 4"): rule labels. Opus turns the 20 labelled tools into general catalog rules; gpt-oss
applies the rules to each tool. Dev only.

  .venv/bin/python wg4_rules.py build    # cache/wg4-rules.json (Opus, claude CLI), cache/wg4-apply-*.json (gpt-oss)
  .venv/bin/python wg4_rules.py eval     # dev complete@10/@15, edge precision / recall (no key)
"""
import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import relate

import toolgraph as tg
import vote_rank
from opus_build import ask
from transfer import edges_of

RULES = """You are given hand-checked tools from one tool catalog, each with the tools that must run before it, and the
whole catalog. Write the general rules these examples follow, so they can be applied to every other tool in the
catalog: which KIND of tool needs which catalog tool first, and why. Prefer rules that cover many tools (every tool
that needs the internet, every login, every booking, every tool that works by region...). A rule's prerequisites
must be catalog tool names. Also add rules for the same kinds of conventions where the examples clearly imply them.

Hand-checked tools (tool: prerequisite (kind, required/optional), ...):
{examples}

Catalog (name: description):
{catalog}

Reply with JSON only:
{{"rules": [{{"id": "R1", "applies_to": "which tools this rule is for", "needs": ["catalog tool", ...],
  "kind": "parameter|precondition", "required": true, "reason": "why"}}]}}"""

APPLY = """Rules for a tool catalog: each says which kind of tool needs which tools to run first.
{rules}

For each tool below, which rules apply to it? A rule applies only if the tool is clearly the kind of tool the rule is
for. A tool can match several rules or none.

Tools:
{tools}

Reply with JSON only: {{"tools": {{"tool name": ["R1", ...]}}}}"""

BATCH = 20


def rules():
    f = tg.CACHE / "wg4-rules.json"
    if f.exists():
        return json.load(open(f))
    names = {t["name"] for t in tg.tools()}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in tg.tools())
    text = ask(RULES.format(examples=tg.examples(20, 3)[1], catalog=catalog))
    got = json.loads(text[text.index("{"):text.rindex("}") + 1])["rules"]
    got = [dict(r, needs=[n for n in r.get("needs", []) if n in names]) for r in got]
    json.dump(got, open(f, "w"), indent=1)
    return got


def apply(rs):
    ts = tg.tools()
    text_rules = "\n".join(f"{r['id']}: {r['applies_to']} -> needs {', '.join(r['needs'])}" for r in rs if r["needs"])
    batches = [ts[i:i + BATCH] for i in range(0, len(ts), BATCH)]

    def one(i):
        f = tg.CACHE / f"wg4-apply-{i}.json"
        if f.exists():
            return json.load(open(f))
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": APPLY.format(
            rules=text_rules, tools="\n".join(f"- {t['name']}: {t['description'][:200]}" for t in batches[i]))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tools", {})
        except Exception:
            got = {}
        json.dump(got, open(f, "w"))
        return got

    by_id = {r["id"]: r for r in rs}
    edges = {}
    with ThreadPoolExecutor(8) as pool:
        for got in pool.map(one, range(len(batches))):
            for a, ids in got.items():
                for rid in ids if isinstance(ids, list) else []:
                    r = by_id.get(rid)
                    for b in (r or {}).get("needs", []):
                        if b != a:
                            edges[(a, b)] = {"kind": r.get("kind"), "required": r.get("required") is not False, "reason": r.get("reason") or ""}
    names = {t["name"] for t in ts}
    return {e: d for e, d in edges.items() if e[0] in names}


def build():
    rs = rules()
    print(f"{len(rs)} rules")
    add = apply(rs)
    print(f"{len(add)} rule edges")
    json.dump([[a, b, d] for (a, b), d in add.items()], open(tg.CACHE / "wg4-rule-edges.json", "w"))
    ts = tg.tools()
    tg.load(ts, {**edges_of(tg.ROOT / "stores/toollinkos-o5e.rl"), **add}, tg.ROOT / "stores/toollinkos-o5r.rl")
    # o5v4 + the rule edges as a fifth builder's votes
    shutil.copy(tg.ROOT / "stores/toollinkos-o5v4.rl", tg.ROOT / "stores/toollinkos-o5v4r.rl")
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5v4r.rl"))
    old = set(edges_of(tg.ROOT / "stores/toollinkos-o5v4.rl"))
    db.execute("UNWIND $e AS e MATCH (:Tool {name: e.a})-[r:DEPENDS_ON]->(:Tool {name: e.b}) SET r.votes = r.votes + 1, r.w = r.w + 1",
               {"e": [{"a": a, "b": b} for a, b in add if (a, b) in old]})
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[:DEPENDS_ON {kind: e.k, required: e.r, reason: e.why, votes: 1, w: 1}]->(b)",
               {"e": [{"a": a, "b": b, "k": d["kind"], "r": d["required"], "why": d["reason"]} for (a, b), d in add.items() if (a, b) not in old]})
    db.close()


def evaluate():
    import wg4_dev
    gold = tg.gold_edges()
    add = {(a, b) for a, b, _ in json.load(open(tg.CACHE / "wg4-rule-edges.json"))}
    o5e = set(edges_of(tg.ROOT / "stores/toollinkos-o5e.rl"))
    print(f"rule edges {len(add)}: precision {len(add & gold) / max(1, len(add)):.2f}, new (not in o5e) {len(add - o5e)}, "
          f"new and in the labels {len((add - o5e) & gold)}; o5e recall {len(o5e & gold) / len(gold):.2f} -> {len((o5e | add) & gold) / len(gold):.2f}")
    order = lambda q: wg4_dev.main_first(wg4_dev.PK[q["user_query"]], wg4_dev.RK[q["user_query"]])
    tg.V = "f5"
    for store, mode in (("stores/toollinkos-o5r.rl", None), ("stores/toollinkos-o5v4r.rl", "tier3")):
        db = relate.connect(str(tg.ROOT / store), read_only=True)
        row = []
        for k in (10, 15):
            tg.K = k
            row.append(sum(set(q["golden_function_names"]) <= set(
                vote_rank.rank(db, order(q), mode, k) if mode else tg.graph_rank(db, order(q))) for q in wg4_dev.DEV) / len(wg4_dev.DEV))
        db.close()
        print(f"{store} {mode or 'plain'}: dev complete@10 {row[0]:.3f}  @15 {row[1]:.3f}")


def build_c():
    """W3c: o5v4 plus only the rule edges it lacks (1 vote each)."""
    add = {(a, b): d for a, b, d in json.load(open(tg.CACHE / "wg4-rule-edges.json"))}
    old = set(edges_of(tg.ROOT / "stores/toollinkos-o5v4.rl"))
    shutil.copy(tg.ROOT / "stores/toollinkos-o5v4.rl", tg.ROOT / "stores/toollinkos-o5v4c.rl")
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5v4c.rl"))
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[:DEPENDS_ON {kind: e.k, required: e.r, reason: e.why, votes: 1, w: 1}]->(b)",
               {"e": [{"a": a, "b": b, "k": d["kind"], "r": d["required"], "why": d["reason"]} for (a, b), d in add.items() if (a, b) not in old]})
    db.close()


def evaluate_bc():
    import wg4_dev
    order = lambda q: wg4_dev.main_first(wg4_dev.PK[q["user_query"]], wg4_dev.RK[q["user_query"]])
    for store, mode in (("stores/toollinkos-o5v4r.rl", "tier4"), ("stores/toollinkos-o5v4c.rl", "tier3")):
        db = relate.connect(str(tg.ROOT / store), read_only=True)
        row = [sum(set(q["golden_function_names"]) <= set(vote_rank.rank(db, order(q), mode, k)) for q in wg4_dev.DEV) / len(wg4_dev.DEV) for k in (10, 15)]
        db.close()
        print(f"{store} {mode}: dev complete@10 {row[0]:.3f}  @15 {row[1]:.3f}")


if __name__ == "__main__":
    {"build": build, "eval": evaluate, "build_c": build_c, "eval_bc": evaluate_bc}[sys.argv[1]]()
