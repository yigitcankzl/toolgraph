"""Fresh runs for the video's cold open: the same model and request in the flat (10 nearest tools) and Toolgraph arms
on the 126-tool catalog, with the large_agent.py v2 harness (real servers, /tmp/tg-large). After each run the
shop database is dumped, so it shows where the row really went (README "Use case"; results/coldopen/).

Don't run while another large_agent.py run uses /tmp/tg-large.

  .venv/bin/python eval/record_coldopen.py [model] [repeats]     # needs a key
  -> results/coldopen/<model>-<arm>-<n>.txt and .json (the calls with their arguments: eval/replay_coldopen.py)
"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import relate  # noqa: E402

import large_agent as L  # noqa: E402  (sets demo_agent's catalog, servers, tasks and checks to the large ones)

d = L.d
d.TOLERANT = True  # v2: the product after the runtime fix
OUT = Path(__file__).resolve().parents[1] / "results/coldopen"
TASK = "sqlite_insert"


def dump():
    c = sqlite3.connect(L.DB)
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tables}


def main(model="qwen3.6-35b-a3b", repeats=1):
    OUT.mkdir(exist_ok=True)
    db = relate.connect(str(L.ROOT / "stores/large.rl"), read_only=True)
    for n in range(int(repeats)):
        for arm in ("flat", "toolgraph"):
            r = d.run_one(model, arm, TASK, db)
            lines = [f"model {model}, arm {arm}, request: {L.SCENARIOS[TASK]}", ""]
            lines += [f"{c['tool']:32} {'ERROR' if c['error'] else 'ok   '} {c['result'][:160]!r}" for c in r["calls"]]
            lines += ["", f"final reply: {r['reply']!r}", f"done (row in items): {r['done']}", "", "sqlite3 shop.db:"]
            lines += [f"  {t}: {rows}" for t, rows in dump().items()]
            f = OUT / f"{model}-{arm}-{n}.txt"
            f.write_text("\n".join(lines) + "\n")
            json.dump({"model": model, "arm": arm, "request": L.SCENARIOS[TASK], "calls": r["calls"], "reply": r["reply"],
                       "done": r["done"], "shop.db": dump()}, open(f.with_suffix(".json"), "w"), indent=1)
            print(f"{f.name}: done {r['done']}, {len(r['calls'])} calls, reply {r['reply'][:60]!r}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
