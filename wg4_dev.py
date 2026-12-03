"""Work group 4 retrieval trials on dev (PREREG "Work group 4"). No test-split look.

  .venv/bin/python wg4_dev.py rrf      # W2: RRF of embedding and full-text ranks after the saved main pick
"""
import json
import re
import shutil
import sys

import relate

import split
import toolgraph as tg
import vote_rank

picked = set(tg.examples(20, 3)[0])
DEV = [q for q in split.split()[0] if not picked & set(q["golden_function_names"])]
RK = tg.rankings()
PK = json.load(open(tg.ROOT / "results/main-pick-dev.json"))


def fulltext_ranks(qs, n=50):
    """Relate full-text hits per request, from a temporary copy of o5e with the tool_text index (cached)."""
    f = tg.CACHE / "wg4-fulltext-dev.json"
    if f.exists():
        return json.load(open(f))
    tmp = "/tmp/wg4-ft.rl"
    shutil.copy(tg.ROOT / "toollinkos-o5e.rl", tmp)
    db = relate.connect(tmp)
    db.execute(tg.WORDS, {})
    db.execute(tg.TEXT_INDEX, {})
    out = {q["user_query"]: [r["n"] for r in db.execute(
        "CALL db.index.fulltext.queryNodes('tool_text', $q) YIELD node RETURN node.name AS n LIMIT $k",
        {"q": " ".join(re.findall(r"\w+", q["user_query"])) or "tool", "k": n})] for q in qs}
    db.close()
    json.dump(out, open(f, "w"))
    return out


def rrf(*lists, k=60):
    s = {}
    for lst in lists:
        for i, x in enumerate(lst):
            s[x] = s.get(x, 0) + 1 / (k + i + 1)
    return sorted(s, key=lambda x: (-s[x], x))


def score(order, label):
    """order(q) -> ranking with the main pick first. o5e plain closure and o5v4 tier3, complete@10/@15."""
    tg.V = "f5"
    out = []
    db = relate.connect(str(tg.ROOT / "toollinkos-o5e.rl"), read_only=True)
    for k in (10, 15):
        tg.K = k
        out.append(sum(set(q["golden_function_names"]) <= set(tg.graph_rank(db, order(q))) for q in DEV) / len(DEV))
    db.close()
    db = relate.connect(str(tg.ROOT / "toollinkos-o5v4.rl"), read_only=True)
    for k in (10, 15):
        out.append(sum(set(q["golden_function_names"]) <= set(vote_rank.rank(db, order(q), "tier3", k)) for q in DEV) / len(DEV))
    db.close()
    print(f"{label:28} dev ({len(DEV)})  o5e {out[0]:.3f} / {out[1]:.3f}   o5v4 tier3 {out[2]:.3f} / {out[3]:.3f}")
    return out


def main_first(main, ranking):
    return [main] + [x for x in ranking if x != main]


if __name__ == "__main__":
    assert rrf(["a", "b"], ["b", "c"]) == ["b", "a", "c"]
    if sys.argv[1] == "rrf":
        ft = fulltext_ranks(DEV)
        score(lambda q: main_first(PK[q["user_query"]], RK[q["user_query"]]), "baseline (embedding)")
        score(lambda q: main_first(PK[q["user_query"]], rrf(RK[q["user_query"]][:50], ft[q["user_query"]]) + RK[q["user_query"]]), "W2 rrf(embedding, full-text)")
