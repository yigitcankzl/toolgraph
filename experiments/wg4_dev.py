"""Work group 4 retrieval trials on dev (PREREG "Work group 4"). No test-split look.

  .venv/bin/python wg4_dev.py rrf      # W2: RRF of embedding and full-text ranks after the saved main pick
  .venv/bin/python wg4_dev.py hedge    # W4: brand hedge
"""
import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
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
    shutil.copy(tg.ROOT / "stores/toollinkos-o5e.rl", tmp)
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


def seeded(rank_fn, ranking, seeds):
    """rank_fn's output with the first `seeds` hits placed first (W4b), then the usual hit + chain order."""
    out = list(ranking[:seeds])
    return (out + [x for x in rank_fn(ranking) if x not in out])


def score(order, label, seeds=lambda q: 0):
    """order(q) -> ranking with the main pick first. o5e plain closure and o5v4 tier3, complete@10/@15."""
    tg.V = "f5"
    out = []
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5e.rl"), read_only=True)
    for k in (10, 15):
        tg.K = k
        out.append(sum(set(q["golden_function_names"]) <= set(seeded(lambda r: tg.graph_rank(db, r), order(q), seeds(q))[:k]) for q in DEV) / len(DEV))
    db.close()
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5v4.rl"), read_only=True)
    for k in (10, 15):
        out.append(sum(set(q["golden_function_names"]) <= set(seeded(lambda r: vote_rank.rank(db, r, "tier3", k), order(q), seeds(q))[:k]) for q in DEV) / len(DEV))
    db.close()
    print(f"{label:28} dev ({len(DEV)})  o5e {out[0]:.3f} / {out[1]:.3f}   o5v4 tier3 {out[2]:.3f} / {out[3]:.3f}")
    return out


def main_first(main, ranking):
    return [main] + [x for x in ranking if x != main]


VERBS = {"get", "set", "add", "remove", "delete", "update", "create", "list", "check", "find", "search", "book", "cancel",
         "start", "stop", "log", "track", "send", "read", "write", "open", "close", "enable", "disable", "is", "fetch"}


def brand(a, b):
    """The pick's brand part if a and b are brand siblings (same name around a 1-2 token middle), else None."""
    x, y = a.split("_"), b.split("_")
    i = 0
    while i < min(len(x), len(y)) and x[i] == y[i]:
        i += 1
    j = 0
    while j < min(len(x), len(y)) - i and x[-1 - j] == y[-1 - j]:
        j += 1
    mx, my = x[i:len(x) - j], y[i:len(y) - j]
    return mx if 1 <= len(mx) <= 2 and 1 <= len(my) <= 2 and i + j >= 2 and not VERBS & set(mx + my) else None


def hedged(q):
    pick, r = PK[q["user_query"]], RK[q["user_query"]]
    text = q["user_query"].lower().replace("'", "").replace(" ", "")
    for s in r[:10]:
        mid = s != pick and brand(pick, s)
        if mid and "".join(mid) not in text:
            return [pick, s] + [x for x in r if x not in (pick, s)]
    return main_first(pick, r)


if __name__ == "__main__":
    assert rrf(["a", "b"], ["b", "c"]) == ["b", "a", "c"]
    assert brand("add_google_calendar_reminder", "add_microsoft_calendar_reminder") == ["google"]
    assert brand("set_alexa_thermostat_temperature", "set_google_home_thermostat_temperature") == ["alexa"]
    assert brand("opentable_search_restaurants", "resy_search_restaurants") == ["opentable"]
    assert brand("get_wifi_status", "set_wifi_status") is None and brand("log_workout_session", "golds_gym_track_workout") is None
    if sys.argv[1] == "hedge":
        n = sum(hedged(q)[1] != main_first(PK[q["user_query"]], RK[q["user_query"]])[1] for q in DEV)
        print(f"hedged requests: {n} of {len(DEV)}")
        score(lambda q: main_first(PK[q["user_query"]], RK[q["user_query"]]), "baseline (embedding)")
        score(hedged, "W4 brand hedge")
    if sys.argv[1] == "hedge2":
        base = lambda q: main_first(PK[q["user_query"]], RK[q["user_query"]])
        hit = {q["user_query"] for q in DEV if hedged(q)[1] != base(q)[1]}
        score(base, "baseline (embedding)")
        score(hedged, "W4b sibling second", seeds=lambda q: 2 if q["user_query"] in hit else 0)
    if sys.argv[1] == "rrf":
        ft = fulltext_ranks(DEV)
        score(lambda q: main_first(PK[q["user_query"]], RK[q["user_query"]]), "baseline (embedding)")
        score(lambda q: main_first(PK[q["user_query"]], rrf(RK[q["user_query"]][:50], ft[q["user_query"]]) + RK[q["user_query"]]), "W2 rrf(embedding, full-text)")
