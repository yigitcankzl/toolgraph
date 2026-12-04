"""The no-match answer of find_tools (needs a key): off-catalog requests should get [], in-catalog ones a chain.

demo.rl runs graph mode, large.rl per-action mode (its stored mode). In-catalog requests: the 24 test_site tasks
on both stores, plus the 8 large_agent tasks on large.rl. Off-catalog: 8 requests no tool of either catalog does.

  .venv/bin/python eval/nomatch.py     # -> results/no-match.json
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import os
import sys

import relate

import serve

if not os.environ.get("OPENAI_API_KEY"):
    sys.exit("needs a key: without one, search matches words and there is no no-match answer")
KEY = os.environ["OPENAI_API_KEY"]
TASKS = [t if isinstance(t, str) else t[0] for t in __import__("test_site").TASKS]
os.environ["OPENAI_API_KEY"] = KEY  # test_site drops the key on import
OFF = ["book a flight to Paris", "order a pizza for tonight", "what is the weather in Berlin",
       "translate this paragraph into French", "play some jazz music", "send a text message to my mom", "buy bitcoin",
       "schedule a dentist appointment"]


def run(store, inside):
    db = relate.connect(f"stores/{store}", read_only=True)
    got = {"in": {t: [x["name"] for x in serve.find_tools(db, t)][:3] for t in inside},
           "off": {t: [x["name"] for x in serve.find_tools(db, t)][:3] for t in OFF}}
    db.close()
    print(f"{store}: in-catalog with no match {sum(not v for v in got['in'].values())}/{len(inside)}, "
          f"off-catalog with no match {sum(not v for v in got['off'].values())}/{len(OFF)}")
    return got


if __name__ == "__main__":
    import large_agent
    out = {"demo.rl": run("demo.rl", TASKS), "large.rl": run("large.rl", TASKS + list(large_agent.SCENARIOS.values()))}
    json.dump(out, open("results/no-match.json", "w"), indent=1)
