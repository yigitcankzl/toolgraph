"""Step 1: the model sees the whole catalog (arm D), and the same picks expanded through the auto graph (arm E).

  .venv/bin/python eval/fullcat.py qwen3.6-35b-a3b
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import relate

import toolgraph as tg

PICK = """You are choosing which tools an AI agent must have loaded to complete a user's request. Include the main
tool and every tool that must run before it (to get a parameter value or meet a precondition).

Tools (name: description):
{catalog}

User request: {query}

Reply with JSON only: {{"tools": ["up to 10 tool names, most important first"]}}"""


def main(model):
    ts = tg.tools()
    names = {t["name"] for t in ts}
    catalog = "\n".join(f"- {t['name']}: {t['description'][:110]}" for t in ts)
    qs = random.Random(11).sample(json.load(open(tg.ROOT / "data/tl_instances.json")), 300)
    cache = tg.CACHE / f"pick-{model}.json"
    picks = json.load(open(cache)) if cache.exists() else {}

    def pick(q):
        if q["user_query"] in picks:
            return picks[q["user_query"]]
        text = tg.api("/chat/completions", {"model": model, "temperature": 0, "messages": [
            {"role": "user", "content": PICK.format(catalog=catalog, query=q["user_query"])}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tools", [])
        except Exception:
            got = []
        return [g for g in got if g in names][:tg.K]

    with ThreadPoolExecutor(6) as pool:
        out = list(pool.map(pick, qs))
    picks.update({q["user_query"]: o for q, o in zip(qs, out)})
    json.dump(picks, open(cache, "w"))
    db = relate.connect(str(tg.STORE), read_only=True)
    score = {"D full catalog": [0, 0.0], "E full catalog + graph": [0, 0.0]}
    for q, p in zip(qs, out):
        want = set(q["golden_function_names"])
        for arm, lst in (("D full catalog", p), ("E full catalog + graph", tg.graph_rank(db, p))):
            hit = len(want & set(lst))
            score[arm][0] += hit == len(want)
            score[arm][1] += hit / len(want)
    for arm, (c, r) in score.items():
        print(f"{model} {arm:24} complete@10 {c / len(qs):.3f}  recall@10 {r / len(qs):.3f}")


if __name__ == "__main__":
    main(sys.argv[1])
