"""Does find_tools' `feeds` name the tool a value came from? Keyless, on the recorded 126-tool runs (PREREG "Data flow").

  .venv/bin/python eval/feeds_eval.py
"""
import collections
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import relate  # noqa: E402

import contracts  # noqa: E402
from agent_eval import values  # noqa: E402

FILES = [f"results/large-agent-{v}{m}.jsonl" for v in ("", "v2-", "v3-") for m in ("gpt-oss-120b", "qwen3.6-35b-a3b")]
NEEDS = "MATCH (a:Tool)-[:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n AND b.name IN $n RETURN a.name AS a, b.name AS b"


def run_pairs(db, calls):
    """(how, matched by from_tool, matched by the run's other tools) per pair, and feeds entries whose from_tool never ran before."""
    calls = [c for c in calls if c["tool"] not in ("find_tools", "plan_code", "run_code")]
    step = {}
    for c in calls:
        step.setdefault(c["tool"], len(step) + 1)
    schemas = {r["n"]: json.loads(r["s"] or "{}") for r in db.execute("MATCH (t:Tool) WHERE t.name IN $n RETURN t.name AS n, t.schema AS s",
                                                                       {"n": list(step)})}
    step = {n: s for n, s in step.items() if n in schemas}
    needs = collections.defaultdict(set)
    for r in db.execute(NEEDS, {"n": list(step)}):
        needs[r["a"]].add(r["b"])
    fed = contracts.feeds(db, schemas, step, needs)
    out, unseen = [], 0
    for i, c in enumerate(calls):
        for f in fed.get(c["tool"], []):
            args = c.get("arguments") or {}
            args = json.loads(args, strict=False) if isinstance(args, str) and args.startswith("{") else args  # sent as JSON text
            if not isinstance(args, dict) or f["arg"] not in args:
                continue
            got = values(args[f["arg"]])
            text = lambda keep: " ".join(str(u.get("result", "")).lower() for u in calls[:i] if keep(u["tool"]) and not u.get("error"))
            src = text(lambda t: t == f["from_tool"])
            if not src:
                unseen += 1
                continue
            other = text(lambda t: t not in (f["from_tool"], c["tool"]))
            out.append((f["how"], any(v in src for v in got), any(v in other for v in got), f"{c['tool']}.{f['arg']} <- {f['from_tool']}"))
    return out, unseen


def main():
    db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    pairs, unseen, runs = [], 0, 0
    for f in FILES:
        for line in open(ROOT / f):
            r = json.loads(line)
            if r.get("arm") == "toolgraph" and r.get("done"):
                runs += 1
                p, u = run_pairs(db, r["calls"])
                pairs += p
                unseen += u
    db.close()
    print(f"{runs} done Toolgraph runs, {len(pairs)} pairs ({unseen} feeds entries whose from_tool had not run before)")
    for how in ("type", "name", None):
        ps = [p for p in pairs if how in (None, p[0])]
        if ps:
            print(f"  {how or 'all':5} n={len(ps):3}  value in from_tool's output {sum(p[1] for p in ps)}/{len(ps)} "
                  f"({100 * sum(p[1] for p in ps) / len(ps):.0f}%), in the run's other outputs {sum(p[2] for p in ps)}/{len(ps)} "
                  f"({100 * sum(p[2] for p in ps) / len(ps):.0f}%)")
    for k, n in collections.Counter((p[3], p[1]) for p in pairs).most_common():
        print(f"    {n:3} {'match' if k[1] else 'no match'}: {k[0]}")


if __name__ == "__main__":
    main()
