"""Decomposition (generalization phase, dev trial): one LLM call splits a request into the actions it asks for; each
action (and the request itself) gets an embedding search and an LLM main-tool pick; the returned list is every picked
main tool in step order, then their prerequisites one depth at a time, then the request's own embedding ranking.
"""
import hashlib
import json
import sys
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import toolgraph as tg

DECOMPOSE = """Split this request to an AI agent into the separate actions it asks for, in order (1 to 6 actions). If it
asks for one thing, return exactly one action. Do not add checks, logins or lookups the user did not ask for.

Request: {task}

Reply with JSON only: {{"steps": ["short action", ...]}}"""


def _cached(kind, key, make):
    f = tg.CACHE / "decompose" / f"{kind}-{hashlib.sha1(key.encode()).hexdigest()}.json"
    if f.exists():
        return json.load(open(f))
    v = make()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{threading.get_ident()}.tmp")  # threads may fill the same key at once: write, then rename
    json.dump(v, open(tmp, "w"))
    os.replace(tmp, f)
    return v


def steps(task):
    def make():
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [
            {"role": "user", "content": DECOMPOSE.format(task=task)}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("steps", [])
        except Exception:
            got = []
        return [s for s in got if isinstance(s, str) and s.strip()][:6] or [task]
    return _cached("steps", f"{tg.LLM}|{task}", make)


def embed_one(text):
    return _cached("emb", f"{tg.EMBEDDER}|{text}", lambda: tg.api("/embeddings", {"model": tg.EMBEDDER, "input": [text]})["data"][0]["embedding"])


def pick(task, hits, describe, servers=None):
    key = f"{tg.LLM}|{task}|{'|'.join(hits)}" + (f"|{json.dumps(servers, sort_keys=True)}" if servers else "")
    return _cached("pick", key, lambda: tg.pick_main(task, hits, describe, servers=servers))


def seeds(task, names, tool_vecs, describe, main):
    """Main tools in step order: the request's own pick first (main), then one pick per action."""
    out = [main]
    for s in steps(task):
        v = np.array(embed_one(s))
        hits = [names[i] for i in np.argsort(-(tool_vecs @ (v / np.linalg.norm(v))))[:20]]
        p = pick(s, hits, describe)
        if p not in out:
            out.append(p)
    return out


def rank(seed_list, layers, ranking, k):
    """seed_list, then each seed's prerequisites at depth 1, then depth 2..., then the embedding ranking.
    layers(name) -> [[depth-1 prerequisites], [depth 2], ...]."""
    out = list(dict.fromkeys(seed_list))[:k]
    per = [layers(s) for s in seed_list]
    for d in range(max((len(p) for p in per), default=0)):
        for p in per:
            for n in (p[d] if d < len(p) else []):
                if n not in out:
                    out.append(n)
                if len(out) >= k:
                    return out[:k]
    for n in ranking:
        if n not in out:
            out.append(n)
        if len(out) >= k:
            break
    return out[:k]


def rank_main_first(seed_list, layers, ranking, k):
    """Trial 2: the request's own main tool and its whole closure first (the current retrieval), then each action's
    main tool with its closure, then the embedding ranking."""
    out = []
    for s in list(dict.fromkeys(seed_list)) + list(ranking):
        for n in [s] + [x for layer in layers(s) for x in layer]:
            if n not in out:
                out.append(n)
            if len(out) >= k:
                return out
    return out



def rank_seeds_next(seed_list, layers, ranking, k):
    """Trial 3: the request's own main tool and its whole closure first, then every other action's main tool, then
    their prerequisites one depth at a time, then the embedding ranking."""
    seed_list = list(dict.fromkeys(seed_list))
    out = []
    for n in [seed_list[0]] + [x for layer in layers(seed_list[0]) for x in layer]:
        if n not in out:
            out.append(n)
    return rank(out + seed_list[1:], layers, ranking, k)

def prepare(tasks, names, tool_vecs, describe, mains, threads=16):
    """Fill the caches (decomposition, step embeddings, step picks) in parallel; returns {task: seeds}."""
    with ThreadPoolExecutor(threads) as pool:
        got = list(pool.map(lambda t: seeds(t, names, tool_vecs, describe, mains[t]), tasks))
    return dict(zip(tasks, got))


def find(db, task, k=15, mode="graph+actions", mains=None, hits=None):
    """Product retrieval with per-action picks (toolgraph.find calls this when the store's mode is not "graph").
    graph+actions: the main tool and its prerequisites first, then each action's main tool with its prerequisites.
    actions: the main tools of the request and of each action first, no graph. mains (a list): gets the picked main
    tools, so find_tools can tell them and their prerequisites from the search hits that fill the k slots. hits: the
    request's search hits when the caller already has them."""
    hits = tg.search(db, task) if hits is None else hits
    if not hits:
        return []
    cfg = tg.config(db)
    try:  # as toolgraph.find: a failing model call (wrong key or base URL) falls back to the top search hit
        found = [tg.pick_main(task, list(hits)[:10], hits, servers=tg.server_notes(db, list(hits)[:10]))]
        for s in steps(task):
            # (:Meta).actions = in-context: an action ("Create the node in the graph") is searched and picked with the
            # request it came from, whose words (which system, which store) the split drops
            s = f"{s} (part of: {task})" if cfg["actions"] == "in-context" and s != task else s
            h = tg.search(db, s)
            p = h and pick(s, list(h)[:20], h, tg.server_notes(db, list(h)[:20]))
            if p and p not in found:
                found.append(p)
    except (Exception, SystemExit) as e:
        print(f"per-action pick failed ({str(e)[:120]}); using the top search hit", file=sys.stderr)
        tg.PICK_NOTE = f"the main-tool pick failed ({str(e)[:80]}): the top search hit is the main tool"
        found = [next(iter(hits))]
    found = tg.put_instead(db, task, found)  # a store fact replaces a pick measured to fail on this request (toolgraph.instead)
    if mains is not None:
        mains.extend(found)
    if mode == "actions":
        return rank(found, lambda n: [], list(hits), k)
    # the chains of the picks and of the first k hits in one statement; a tool past them (when the first ones were
    # already in the list) is walked on its own
    ahead = list(dict.fromkeys(found + list(hits)[:k]))
    if cfg["optional"]:  # a store that limits optional edges (toolgraph.OPTIONAL_RULES): its own walk, as find_tools' steps
        pre = tg.walk_many(db, ahead, cfg["closure"], cfg["hops"], cfg["optional"]) if "+" not in cfg["closure"] else {}
        return rank_main_first(found, lambda n: [pre[n] if n in pre else tg.prereqs(db, n, cfg["closure"], cfg["hops"], optional=cfg["optional"])], list(hits), k)
    pre = tg.closure_many(db, ahead)
    return rank_main_first(found, lambda n: [pre[n] if n in pre else tg.closure(db, n)], list(hits), k)


def choose(store, labelled_path, k=10):
    """Index-time step: about 20 labelled requests of this catalog ([{"user_query", "golden_function_names"}]) pick
    the retrieval mode; it is stored on a :Meta node that toolgraph.find reads. Ties go to graph, then graph+actions."""
    import relate
    qs = json.load(open(labelled_path))
    db = relate.connect(str(store), read_only=True)
    score = {m: sum(set(q["golden_function_names"]) <= set(tg.find(db, q["user_query"], k, mode=m)) for q in qs)
             for m in tg.MODES}
    db.close()
    best = max(tg.MODES, key=lambda m: (score[m], -tg.MODES.index(m)))
    db = relate.connect(str(store))
    db.execute("MERGE (m:Meta) SET m.mode = $m", {"m": best})
    db.close()
    print(f"{store}: complete@{k} on {len(qs)} labelled requests " + ", ".join(f"{m} {v}" for m, v in score.items()) + f" -> {best}")
    return best


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["choose"]:  # decompose.py choose <store.rl> <labelled.json>
        tg.V = "v5"
        choose(*map(tg.locate, sys.argv[2:4]))
        sys.exit()
    out = rank(["a", "b"], lambda s: {"a": [["a1"], ["a2"]], "b": [["b1"]]}[s], ["x", "a", "y"], 6)
    assert out == ["a", "b", "a1", "b1", "a2", "x"], out
    out = rank_main_first(["a", "b"], lambda s: {"a": [["a1"], ["a2"]], "b": [["b1"]], "x": []}.get(s, []), ["x"], 5)
    assert out == ["a", "a1", "a2", "b", "b1"], out
    out = rank_seeds_next(["a", "b"], lambda s: {"a": [["a1"], ["a2"]], "b": [["b1"]]}.get(s, []), ["x"], 5)
    assert out == ["a", "a1", "a2", "b", "b1"], out
    print("ok")
