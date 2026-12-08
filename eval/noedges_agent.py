"""Graph removed: the same search, no edges (PREREG "Graph removed: the same search, no edges"). eval/domains_agent.py's
8 new-domain tasks, checks and traps; arms toolgraph on stores/large.rl and toolgraph-noedges on a copy with every
relationship deleted.

  .venv/bin/python eval/noedges_agent.py build                # /tmp/tg-noedges/large-noedges.rl (no key)
  .venv/bin/python eval/noedges_agent.py dev SC ARM MODEL     # one unscored run -> results/large-agent-dev-noedges-<model>.jsonl
  .venv/bin/python eval/noedges_agent.py run [reps]           # 96 runs -> results/large-agent-noedges-<model>.jsonl
  .venv/bin/python eval/noedges_agent.py score                # keyless re-score of the logs and the pre-registered rule

TG_TAG=noedges2 (PREREG "Graph removed, second run after the no-match fix") writes and scores
results/large-agent-noedges2-<model>.jsonl instead. TG_TAG=guards TG_GUARDS=1 (PREREG "Guards and the environment graph
on, graph removed") runs call_tool through serve.guarded_call with a fresh environment graph per run, both arms.
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402

import domains_agent as dom  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = dom.ROOT
STORE = Path("/tmp/tg-noedges/large-noedges.rl")
ARMS = ("toolgraph", "toolgraph-noedges")
TAG = os.environ.get("TG_TAG", "noedges")


def build(src="large.rl", store=STORE):
    import relate
    store.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "stores" / src, store)  # a .rl store is one file
    db = relate.connect(str(store))
    nodes = list(db.execute("MATCH (n) RETURN count(n) AS n", {}))[0]["n"]
    db.execute("MATCH ()-[r]->() DELETE r", {})
    left = list(db.execute("MATCH ()-[r]->() RETURN count(r) AS n", {}))[0]["n"]
    assert left == 0 and list(db.execute("MATCH (n) RETURN count(n) AS n", {}))[0]["n"] == nodes
    db.close()
    print(f"{store}: {src}, {nodes} nodes, no relationships")


def score():
    rs = dom.rows(TAG)
    for m in dom.MODELS + ("all models",):
        for a in ARMS:
            g = [r for r in rs if r["arm"] == a and m in (r["model"], "all models")]
            print(dom.line(f"{m} {a}", g, 24 if m != "all models" else 48))
    for fam in ("web", "reports", "import"):
        tasks = [s for s in dom.SCENARIOS_NEW if dom.FAMILY[s] == fam]
        print(f"family {fam}: " + "; ".join(
            f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in tasks)}/{sum(r['arm'] == a and r['scenario'] in tasks for r in rs)}" for a in ARMS))
    print("per task: " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in dom.SCENARIOS_NEW))
    for k, (sentence, _) in dom.TRAPS.items():
        print(f"trap {k:18} " + "  ".join(f"{a} {sum(dom.traps(r)[k] for r in rs if r['arm'] == a)}" for a in ARMS) + f"   {sentence}")
    finds = {a: [c for r in rs if r["arm"] == a for c in r["calls"] if c["tool"] == "find_tools"] for a in ARMS}
    print("find_tools answered []: " + "; ".join(f"{a} {sum(c['result'].strip() == '[]' for c in fs)} of {len(fs)}" for a, fs in finds.items()))
    if TAG == "guards":  # results are logged to 200 characters: a note after a long result is not seen
        notes = ("Toolgraph ran", "Toolgraph: not called", "from the environment graph", "Toolgraph checked", "is not in")
        print("results with a guard note: " + "; ".join(
            f"{a} {sum(any(n in c['result'] for n in notes) for r in rs if r['arm'] == a for c in r['calls'])}" for a in ARMS))
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    per = {m: tuple(sum(r["done"] for r in rs if r["arm"] == a and r["model"] == m) for a in ARMS) for m in dom.MODELS}
    incomplete = 96 - len(rs)
    met = done["toolgraph"] >= done["toolgraph-noedges"] + 6 and all(a >= b for a, b in per.values()) and incomplete <= 5
    print(f"claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): {'met' if met else 'not met'} "
          f"(toolgraph {done['toolgraph']}, toolgraph-noedges {done['toolgraph-noedges']}; "
          + ", ".join(f"{m} {a} vs {b}" for m, (a, b) in per.items()) + f"; incomplete {incomplete})")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "build":
        build()
    elif cmd == "score":
        score()
    elif cmd in ("run", "dev"):
        import relate
        if not STORE.exists():
            build()
        dom.setup_new()
        dom.d.GUARDED = os.environ.get("TG_GUARDS") == "1"
        print(f"guards {'on' if dom.d.GUARDED else 'off'}", flush=True)
        srv = dom.web()
        dbs = {a: relate.connect(str(ROOT / "stores/large.rl" if a == "toolgraph" else STORE), read_only=True) for a in ARMS}
        print(f"retrieval mode {tg.store_mode(dbs['toolgraph'])} / {tg.store_mode(dbs['toolgraph-noedges'])}", flush=True)
        try:
            if cmd == "dev":
                sc, arm, model = sys.argv[2:5]
                r = dom.run(model, arm, sc, dbs[arm])
                r.update(rep=-1, traps=dom.traps(r))
                with open(ROOT / f"results/large-agent-dev-{TAG}-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                dom.loop(lambda m, k: ROOT / f"results/large-agent-{TAG}-{m}.jsonl",
                         [({"store": a}, a, sc) for sc in dom.SCENARIOS_NEW for a in ARMS], reps, lambda k: dbs[k["store"]])
        finally:
            srv.shutdown()
    else:
        print(__doc__)
