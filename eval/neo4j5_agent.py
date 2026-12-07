"""Neo4j's MCP servers on Relate, open models on the makerspace (PREREG "Neo4j's MCP servers on Relate, open models on the
makerspace"): eval/neo4j_agent.py's harness, arms, models and 8 trap rules (as eval/neo4j3_agent.py runs them) on
eval/neo4j4_agent.py's 8 tasks and seeded graph, with stores/neo4j3.rl as it is now (fix v2, the store facts measured on
Relate, the schema probe's statements). Sandbox /tmp/tg-neo4j4/run, Bolt 7702, MCP 8078.

  .venv/bin/python eval/neo4j5_agent.py dev SC ARM MODEL   # one unscored run on a neo4j2 task (neo4j3's dev set)
  .venv/bin/python eval/neo4j5_agent.py run [reps]         # the 8 tasks, 3 arms -> results/large-agent-neo4j5-<model>.jsonl
  .venv/bin/python eval/neo4j5_agent.py judge              # false-done judge on the not-done runs (cached)
  .venv/bin/python eval/neo4j5_agent.py score              # keyless re-score of the logs and the pre-registered rule
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import json  # noqa: E402
import shutil  # noqa: E402

import neo4j_agent as na  # noqa: E402
import neo4j2_agent as n2  # noqa: E402
import neo4j3_agent as n3  # noqa: E402
import neo4j4_agent as n4  # noqa: E402
import domains_agent as dom  # noqa: E402
import demo_agent as d  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = na.ROOT
COPY = Path("/tmp/tg-neo4j5/neo4j3.rl")  # a copy of stores/neo4j3.rl: app.py may hold the committed one open


def use_new():
    """The makerspace world (neo4j4) under neo4j3's harness settings, tag neo4j5."""
    n4.use_new()
    na.STORE = COPY
    na.UNIQUE_KEYS = (("Kit", "kit_name"), ("Kit", "kit_tag"), ("Member", "known_as"), ("Member", "member_ref"),
                      ("Bench", "bench_label"), ("Bench", "bench_code"), ("Memory", "name"))
    na.once = lambda: ["bandsaw"]
    na.TRAPS = {k: (s, f, na.SHOP if t else None) for k, (s, f, t) in n2.OLD["TRAPS"].items()}  # the same 8 rules
    na.TAG, na.JUDGE_CACHE = "neo4j5", ROOT / "results/large-agent-neo4j5-judge.json"


def use_dev():
    """Dev: neo4j3's dev set (the neo4j2 tasks) in neo4j3's sandbox and ports, on the store copy."""
    n3.use_dev()
    na.STORE = COPY


def fresh_copy():
    COPY.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "stores/neo4j3.rl", COPY)  # a .rl store is one file


def score():
    n3.use_new, n3.SCENARIOS = use_new, n4.SCENARIOS  # neo4j3's score: the same lines and rule, on these rows
    n3.score()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "score":
        score()
    elif cmd == "judge":
        use_new()
        na.judge()
    elif cmd in ("run", "dev"):
        import relate
        fresh_copy()
        use_dev() if cmd == "dev" else use_new()
        na.setup()
        db = relate.connect(str(na.STORE), read_only=True)
        cfg = tg.config(db)
        print(f"{na.STORE}: retrieval mode {tg.store_mode(db)}, walk {cfg}, tolerant call_tool: {d.TOLERANT}", flush=True)
        assert (cfg["pick"], cfg["alternatives"], cfg["nomatch"], cfg["optional"]) == ("servers", "per-server", "any-part", "same-server"), "neo4j3.rl without fix v2"
        try:
            if cmd == "dev":
                sc, arm, model = sys.argv[2:5]
                r = na.run(model, arm, sc, db)
                r.update(rep=-1, traps=na.traps(r), store="neo4j3.rl")
                with open(ROOT / f"results/large-agent-dev-neo4j5-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                dom.loop(lambda m, k: ROOT / f"results/large-agent-{na.TAG}-{m}.jsonl",
                         [({}, a, sc) for sc in na.SCENARIOS for a in n3.ARMS], reps, lambda k: db)
        finally:
            na.stop()
    else:
        print(__doc__)
