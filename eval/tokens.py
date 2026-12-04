"""Context cost of tool definitions: every tool of the catalog in the prompt vs what find_tools returns. No key.

  .venv/bin/python eval/tokens.py
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "tests"))  # test_site.TASKS
import json
import os

import relate

import serve
import split
import toolgraph as tg
from test_site import TASKS

os.environ.pop("OPENAI_API_KEY", None)  # full-text search: reproducible without a key
try:
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    count, how = (lambda s: len(enc.encode(s))), "tiktoken o200k_base"
except Exception:  # ponytail: rough fallback when tiktoken or its encoding file isn't available
    count, how = (lambda s: len(s) // 4), "characters / 4"


def main():
    cat = json.load(open(tg.ROOT / "catalogs/catalog.demo.json"))
    every = count(json.dumps([{"name": f"{t['server']}.{t['name']}", "description": t["description"], "inputSchema": t["input_schema"]} for t in cat]))
    db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
    got = [count(json.dumps(serve.find_tools(db, t))) for t in TASKS]
    print(f"demo ({how}): all {len(cat)} tool definitions {every} tokens; find_tools on {len(TASKS)} tasks "
          f"{sum(got) / len(got):.0f} on average (max {max(got)}), reasons and steps included")

    raw = {t["name"]: t for t in json.load(open(tg.ROOT / "data/tl_core_tools.json")) + json.load(open(tg.ROOT / "data/tl_regular_tools.json"))}
    defs = {n: json.dumps({"name": n, "description": t["description"], "parameters": t.get("parameters", [])}) for n, t in raw.items()}
    every = count("[" + ",".join(defs.values()) + "]")
    rk = tg.rankings()
    pk = json.load(open(tg.ROOT / "results/main-pick-test.json"))
    tg.V, tg.K = "f5", 15
    db = relate.connect(str(tg.ROOT / "stores/toollinkos-o5e.rl"), read_only=True)
    qs = split.split()[1]
    got = [count("[" + ",".join(defs[n] for n in tg.graph_rank(db, [pk[q["user_query"]]] + [x for x in rk[q["user_query"]] if x != pk[q["user_query"]]])) + "]")
           for q in qs]
    print(f"ToolLinkOS ({how}): all {len(defs)} tool definitions {every} tokens; the 15 tools returned for the "
          f"{len(qs)} test requests {sum(got) / len(got):.0f} on average")


if __name__ == "__main__":
    main()
