"""Trial T1 (PREREG "Round after the overnight run"): label transfer. Each unlabelled tool is shown its 2 nearest
labelled tools (embedding) with their labelled prerequisites; the LLM keeps the ones this tool needs for the same
reason. The kept edges are added to graph f5e -> stores/toollinkos-f5t.rl. Same 20 labels as f5e.

  .venv/bin/python eval/transfer.py build      # needs a key (cached in cache/tr1-*.json)
  .venv/bin/python eval/transfer.py eval       # dev complete@10/@15, f5e vs f5t (no key)
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import relate

import split
import toolgraph as tg

TRANSFER = """Hand-checked tools from the same catalog, each with the tools that must run before it:
{examples}

Tool:
{tool}

Which of these candidate prerequisites does this tool need for the same reason as a hand-checked tool above? A
candidate applies only if this tool is the same kind of tool (the same kind of login, booking, calculation, app...)
so that the reason carries over.
Candidates: {cands}

Reply with JSON only: {{"depends_on": [{{"tool": "name", "required": true, "reason": "short"}}]}}. Empty list if none."""


def edges_of(store):
    db = relate.connect(str(store), read_only=True)
    out = {(r["a"], r["b"]): {"kind": r["k"], "required": r["r"], "reason": r["why"], "source": r["s"]} for r in db.execute(
        "MATCH (a:Tool)-[e:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, e.kind AS k, e.required AS r, e.reason AS why, "
        "e.source AS s", {})}
    db.close()
    return out


def transfer(ts, edges, picked, lines, labels, near=2):
    """labels: {labelled tool: [(prerequisite, kind)]}. Returns the edges to add."""
    names = [t["name"] for t in ts]
    e = np.array(tg.embed(None, "tools"))
    e /= np.linalg.norm(e, axis=1, keepdims=True)
    li = [names.index(p) for p in picked]
    have = {}
    for a, b in edges:
        have.setdefault(a, set()).add(b)

    def one(t):
        if t["name"] in labels:
            return []
        i = names.index(t["name"])
        ex = [picked[j] for j in np.argsort(-(e[li] @ e[i]))[:near]]
        kind = {b: k for x in ex for b, k in labels[x]}
        cands = [b for b in kind if b != t["name"] and b not in have.get(t["name"], set())]
        if not cands:
            return []
        f = tg.CACHE / f"tr1-{t['name']}.json"
        if f.exists():
            return json.load(open(f))
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": TRANSFER.format(
            examples="\n".join(lines[x] for x in ex), tool=json.dumps(t), cands=", ".join(cands))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("depends_on", [])
        except Exception:
            got = []
        got = [{"tool": d["tool"], "kind": kind[d["tool"]], "required": d.get("required") is not False, "reason": d.get("reason") or ""}
               for d in got if isinstance(d, dict) and d.get("tool") in cands]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(16) as pool:
        return {(t["name"], d["tool"]): d for t, ds in zip(ts, pool.map(one, ts)) for d in ds}


def service(name):
    return name.split(".")[0] if "." in name else name.split("_")[0]


def own_service(add, examples_of):
    """T1b: drop a transferred prerequisite that belongs to the example's own service, unless the tool does too."""
    return {(a, b): d for (a, b), d in add.items()
            if not any(service(b) == service(x) != service(a) for x in examples_of[a])}


def build():
    ts = tg.tools()
    picked, _, lines = tg.examples(20, 3)
    raw = {t["name"]: t for t in json.load(open(tg.ROOT / "data/tl_regular_tools.json"))}
    labels = {p: [(d["name"], "parameter" if d["dependence_type"].startswith("PARAMETER") else "precondition")
                  for d in raw[p].get("depends_on", [])] for p in picked}
    edges = edges_of(tg.ROOT / "stores/toollinkos-f5e.rl")
    add = transfer(ts, edges, picked, lines, labels)
    tg.load(ts, {**edges, **add}, tg.ROOT / "stores/toollinkos-f5t.rl")
    print(f"f5e {len(edges)} edges + {len(add)} transferred -> stores/toollinkos-f5t.rl")
    names = [t["name"] for t in ts]
    e = np.array(tg.embed(None, "tools"))
    e /= np.linalg.norm(e, axis=1, keepdims=True)
    li = [names.index(p) for p in picked]
    near = {n: [picked[j] for j in np.argsort(-(e[li] @ e[names.index(n)]))[:2]] for n in {a for a, _ in add}}
    kept = own_service(add, near)
    tg.load(ts, {**edges, **kept}, tg.ROOT / "stores/toollinkos-f5tb.rl")
    print(f"T1b: {len(kept)} of {len(add)} transferred edges kept -> stores/toollinkos-f5tb.rl")


def evaluate():
    picked = set(tg.examples(20, 3)[0])
    dev = [q for q in split.split()[0] if not picked & set(q["golden_function_names"])]
    rk, pk = tg.rankings(), json.load(open(tg.ROOT / "results/main-pick-dev.json"))
    tg.V = "f5"
    for store in ("stores/toollinkos-f5e.rl", "stores/toollinkos-f5t.rl", "stores/toollinkos-f5tb.rl"):
        db = relate.connect(str(tg.ROOT / store), read_only=True)
        row = []
        for k in (10, 15):
            tg.K = k
            row.append(sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, [pk[q["user_query"]]] + [
                x for x in rk[q["user_query"]] if x != pk[q["user_query"]]])) for q in dev) / len(dev))
        db.close()
        print(f"{store}: dev ({len(dev)}) complete@10 {row[0]:.3f}  complete@15 {row[1]:.3f}")


if __name__ == "__main__":
    assert own_service({("delta_book", "lufthansa_user_login"): {}, ("lufthansa_x", "lufthansa_user_login"): {}, ("delta_book", "get_wifi"): {}},
                       {"delta_book": ["lufthansa_update"], "lufthansa_x": ["lufthansa_update"]}).keys() == {("lufthansa_x", "lufthansa_user_login"), ("delta_book", "get_wifi")}
    {"build": build, "eval": evaluate}[sys.argv[1]]()
