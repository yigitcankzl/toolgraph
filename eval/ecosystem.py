"""What 1,003 real MCP tools depend on: graph analytics in Cypher over large1k-checked.rl, the 1,003-tool store after
the refine-checks pass, with the same facts on large1k.rl (before the pass) and large.rl (the 126 tools of the 15
official servers) for comparison. Keyless, deterministic, read-only; after the fact, descriptive.

The pass (toolgraph.py refine-checks, PREREG "Check steps marked required") demotes required check and sign-in steps
that feed the tool nothing to optional. This script checks that large1k-checked.rl is large1k.rl with exactly those
edges demoted, and scores the pass on a fresh hand-checked sample (data/checks-handcheck.json) by the claim rule
written before the pass ran on it; the first sample (data/ecosystem-handcheck.json) is the one the rule was designed on.

The edges were written by an LLM (gpt-oss-120b, its refine pass and the check-then-fix pass), not by the servers'
authors: this describes the graph the builder made, not ground truth. Every query skips the edges that
`contracts.py check --invariants` flags (RESULTS "Known violations the invariants find"), passed in as $flagged, and
fix edges (a tool to run after a failure, not before). A random sample of 30 required steps, and each step of the
longest chain, were checked by hand against the two tools' descriptions and schemas (data/ecosystem-handcheck.json);
the counts below come from that file.

  .venv/bin/python eval/ecosystem.py          # recompute, compare with results/ecosystem.json -> "ecosystem: ok"
  .venv/bin/python eval/ecosystem.py write    # write results/ecosystem.json (read by app.py /api/ecosystem)
"""
import json
import random
import sys
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import contracts  # noqa: E402

import toolgraph  # noqa: E402

OUT, HAND, FRESH = ROOT / "results/ecosystem.json", ROOT / "data/ecosystem-handcheck.json", ROOT / "data/checks-handcheck.json"
STORES = {"large1k": "large1k-checked.rl", "before": "large1k.rl", "large": "large.rl"}
SEED, SAMPLE = 2026, 30
FRESH_SEED, FRESH_N = 2027, 40

# one required step that must run first: required, not a fix, not flagged by an invariant
REQ = "r.required AND r.kind <> 'fix' AND NOT [startNode(r).name, endNode(r).name] IN $flagged"

Q = {
    "totals": """MATCH (t:Tool) WITH count(t) AS tools, count(DISTINCT t.server) AS servers
MATCH ()-[d:DEPENDS_ON]->() RETURN tools, servers, count(d) AS edges""",
    "sources": """MATCH ()-[d:DEPENDS_ON]->()
RETURN d.source AS source, count(*) AS edges ORDER BY edges DESC, source""",
    # how many steps in a row must run before each tool (0: none)
    "need_first": f"""MATCH (t:Tool)
OPTIONAL MATCH p = (t) (()-[r:DEPENDS_ON WHERE {REQ}]->()){{1,12}} ()
WITH t, max(length(p)) AS depth
RETURN coalesce(depth, 0) AS steps, count(t) AS tools ORDER BY steps""",
    # the longest run of required steps, in run order, with the reason on each step
    "longest": f"""MATCH p = (t:Tool) (()-[r:DEPENDS_ON WHERE {REQ}]->()){{1,12}} (:Tool)
WITH collect(p) AS paths, max(length(p)) AS longest
UNWIND [p IN paths WHERE length(p) = longest] AS p
RETURN [n IN reverse(nodes(p)) | n.name] AS run_order,
       [r IN reverse(relationships(p)) | r.reason] AS reasons ORDER BY run_order[-1]""",
    # contracts.py blast (what breaks if a tool changes), required chains only: the tools that reach it
    "blast": f"""MATCH (u:Tool) (()-[r:DEPENDS_ON WHERE {REQ}]->()){{1,6}} (t:Tool)
WHERE u <> t
RETURN t.name AS tool, count(DISTINCT u) AS tools, count(DISTINCT u.server) AS servers
ORDER BY tools DESC, tool LIMIT 5""",
    # servers with no step to or from another server's tool (any edge, flagged ones aside)
    "islands": """MATCH (t:Tool) WITH t.server AS server
WITH DISTINCT server
RETURN count(server) AS servers, sum(CASE WHEN COUNT {
  MATCH (:Tool {server: server})-[d:DEPENDS_ON]-(b:Tool)
  WHERE b.server <> server AND NOT [startNode(d).name, endNode(d).name] IN $flagged } = 0
  THEN 1 ELSE 0 END) AS islands""",
    # the tools other servers' tools use, and the arguments they fill (PRODUCES -> CONSUMES types)
    "bridges": """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE a.server <> b.server AND NOT [a.name, b.name] IN $flagged
WITH b, count(d) AS edges, count(DISTINCT a.server) AS servers
OPTIONAL MATCH (b)-[:PRODUCES]->(v:Type)-[:FITS]-{0,1}(:Type)<-[:CONSUMES]-(a:Tool)-[:DEPENDS_ON]->(b)
WHERE a.server <> b.server AND NOT [a.name, b.name] IN $flagged
WITH b, edges, servers, v.name AS arg, count(DISTINCT a) AS n ORDER BY n DESC, arg
RETURN b.name AS tool, edges, servers, collect(arg)[..3] AS fills
ORDER BY edges DESC, servers DESC, tool LIMIT 5""",
    "cross": """MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool)
WHERE a.server <> b.server AND NOT [a.name, b.name] IN $flagged RETURN count(d) AS edges""",
    # required steps whose reason is a status or sign-in check (keywords, not a judgement)
    "checks": f"""MATCH (a:Tool)-[r:DEPENDS_ON WHERE {REQ}]->(b:Tool)
RETURN count(r) AS steps, sum(CASE WHEN toLower(r.reason) =~ $check THEN 1 ELSE 0 END) AS checks""",
    # every required step, for the hand-check sample
    "required": f"""MATCH (a:Tool)-[r:DEPENDS_ON WHERE {REQ}]->(b:Tool)
RETURN a.name AS tool, b.name AS needs, r.kind AS kind, r.reason AS reason ORDER BY tool, needs""",
}
CHECK = ".*(auth|token|log ?in|logged in|credential|api key|sign(ed)? in|running|health|reachable|connected|connection|alive).*"
SHOWN = ("need_first", "longest", "blast", "islands", "bridges", "checks")  # the Cypher the page shows, one per fact


def flagged(store):
    """The (tool, needs) pairs contracts.py check --invariants flags, by invariant (server-prefix is about tools)."""
    got = contracts.invariants(ROOT / "stores" / store)
    pairs = {(r["tool"], r["needs"]) for k, rows in got.items() if k != "server-prefix" for r in rows}
    return sorted(pairs), {k: len(v) for k, v in got.items()}


def run(store):
    pairs, by = flagged(store)
    db = relate.connect(str(ROOT / "stores" / store), read_only=True)
    p = {"flagged": [list(x) for x in pairs], "check": CHECK}
    r = {k: list(db.execute(q, p)) for k, q in Q.items()}
    db.close()
    return r, pairs, by


def handcheck(required):
    """The fixed random sample of required steps, judged by hand; fails if the sample no longer matches the store."""
    hand = json.load(open(HAND))
    edges = [(x["tool"], x["needs"]) for x in required]
    sample = random.Random(SEED).sample(edges, SAMPLE)
    judged = [(x["tool"], x["needs"]) for x in hand["sample"]]
    if judged != sample:
        sys.exit(f"ecosystem: the hand-checked sample is not the seed-{SEED} sample of the store's required steps")
    reason = {(x["tool"], x["needs"]): x["reason"] for x in required}
    import re
    rows = [dict(x, check=bool(re.fullmatch(CHECK, reason[(x["tool"], x["needs"])].lower(), re.S))) for x in hand["sample"]]
    tally = {v: sum(x["verdict"] == v for x in rows) for v in ("always", "sometimes", "no")}
    return {"n": len(rows), "seed": SEED, **tally,
            "no_checks": sum(x["verdict"] == "no" and x["check"] for x in rows),
            "checks": sum(x["check"] for x in rows),
            "checks_no": sum(x["verdict"] == "no" for x in rows if x["check"]),
            "rule": hand["rule"], "sample": rows}, {(x["tool"], x["needs"]): x for x in hand["chain"]}


EDGES = "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, d.kind AS kind, d.required AS req, d.reason AS reason, d.source AS source"


def demoted():
    """The edges the pass demoted; fails unless large1k-checked.rl is large1k.rl with exactly the edges the rule picks
    (toolgraph.check_edges on large1k.rl) set to required false, source refine-checks, and nothing else changed."""
    def edges(store):
        db = relate.connect(str(ROOT / "stores" / store), read_only=True)
        out = {(r["a"], r["b"]): (r["kind"], r["req"], r["reason"], r["source"]) for r in db.execute(EDGES, {})}
        db.close()
        return out
    db = relate.connect(str(ROOT / "stores" / STORES["before"]), read_only=True)
    rule = toolgraph.check_edges(db)
    db.close()
    old, new = edges(STORES["before"]), edges(STORES["large1k"])
    picked = {(r["tool"], r["needs"]) for r in rule}
    want = {e: (v[0], False, v[2], "refine-checks") if e in picked else v for e, v in old.items()}
    if new != want:
        sys.exit(f"ecosystem: {STORES['large1k']} is not {STORES['before']} after toolgraph.py refine-checks")
    db = relate.connect(str(ROOT / "stores" / STORES["large"]), read_only=True)
    small = toolgraph.check_edges(db)
    db.close()
    return rule, small


def fresh(required, picked):
    """The fresh sample (PREREG "Check steps marked required"), and the pass scored on it and on the design sample."""
    hand, design = json.load(open(FRESH)), json.load(open(HAND))["sample"]
    old = {(x["tool"], x["needs"]) for x in design}
    edges = [(x["tool"], x["needs"]) for x in required if (x["tool"], x["needs"]) not in old]
    if [(x["tool"], x["needs"]) for x in hand["sample"]] != random.Random(FRESH_SEED).sample(edges, FRESH_N):
        sys.exit(f"ecosystem: the fresh sample is not the seed-{FRESH_SEED} sample of the required steps less the first sample")

    def score(rows):
        cut = [x for x in rows if (x["tool"], x["needs"]) in picked]
        n = {v: sum(x["verdict"] == v for x in rows) for v in ("always", "sometimes", "no")}
        d = {v: sum(x["verdict"] == v for x in cut) for v in ("always", "sometimes", "no")}
        kept = len(rows) - len(cut)
        return {"n": len(rows), **n, "demoted": d, "precision_before": round(n["always"] / len(rows), 3),
                "precision_after": round((n["always"] - d["always"]) / kept, 3),
                "demoted_steps": [{k: x[k] for k in ("tool", "needs", "verdict", "note")} for x in cut]}
    f, g = score(hand["sample"]), score(design)
    claim = {"no_demoted": f["demoted"]["no"] >= 0.6 * f["no"], "always_demoted": f["demoted"]["always"] <= 1,
             "precision": f["precision_after"] >= 0.275}
    return {**f, "seed": FRESH_SEED, "claim": claim, "met": all(claim.values()),
            "claim_rule": "of the not-needed steps >= 60% demoted, of the always-needed at most 1, precision (always / "
                          "still required) from 22.5% to >= 27.5% (PREREG \"Check steps marked required\")",
            "sample": hand["sample"]}, g


def compute():
    big, pairs, by = run(STORES["large1k"])
    pre, pre_pairs, pre_by = run(STORES["before"])
    small, _, _ = run(STORES["large"])
    hand, chain_hand = handcheck(pre["required"])  # drawn from the required steps before the pass
    rule, small_rule = demoted()
    picked = {(r["tool"], r["needs"]) for r in rule}
    fr, design = fresh(pre["required"], picked)
    tot = big["totals"][0]

    def need(r):
        rows = r["need_first"]
        n = sum(x["tools"] for x in rows)
        first = sum(x["tools"] for x in rows if x["steps"] > 0)
        return {"tools": n, "need_first": first, "share": round(first / n, 3), "by_steps": rows}

    chains = []
    for c in big["longest"]:
        steps = [{"tool": c["run_order"][i + 1], "needs": c["run_order"][i], "reason": c["reasons"][i]}
                 for i in range(len(c["reasons"]))]
        for s in steps:  # each step of the longest chains was checked by hand
            h = chain_hand.get((s["tool"], s["needs"]))
            if not h:
                sys.exit(f"ecosystem: no hand check for {s['tool']} -> {s['needs']}")
            s.update(verdict=h["verdict"], note=h["note"])
        chains.append({"run_order": c["run_order"], "steps": steps})

    ck, pck = big["checks"][0], pre["checks"][0]
    by_needs = {}
    for r in rule:
        by_needs[r["needs"]] = by_needs.get(r["needs"], 0) + 1
    out = {
        "about": "eval/ecosystem.py: graph analytics in Cypher over large1k-checked.rl (1,003 real MCP tools after the "
                 "refine-checks pass), large1k.rl (before the pass) and large.rl for comparison. Descriptive, after the "
                 "fact; the edges are LLM-built, not ground truth.",
        "store": STORES["large1k"], "tools": tot["tools"], "servers": tot["servers"], "edges": tot["edges"],
        "sources": big["sources"],
        "flagged": {"edges": len(pairs), "by_invariant": {k: v for k, v in by.items() if v},
                    "cypher": "contracts.py INVARIANTS (check --invariants); passed to each query as $flagged"},
        "need_first": need(big),
        "longest": {"steps": len(chains[0]["steps"]), "tools": len(chains[0]["run_order"]), "chains": chains},
        # the sampled steps into each of these tools, as judged by hand
        "blast": [dict(b, hand=[{k: x[k] for k in ("tool", "verdict", "note")} for x in hand["sample"] if x["needs"] == b["tool"]])
                  for b in big["blast"]],
        "islands": dict(big["islands"][0], cross_edges=big["cross"][0]["edges"]),
        "bridges": big["bridges"],
        "checks": {"steps": ck["steps"], "checks": ck["checks"], "pattern": CHECK},
        "handcheck": hand,
        "fix": {"pass": "toolgraph.py refine-checks", "words": sorted(toolgraph.CHECK_WORDS), "cypher": toolgraph.CHECK_EDGES,
                "demoted": len(rule), "required_before": len(pre["required"]), "required_after": len(big["required"]),
                "by_needs": [{"tool": t, "edges": e} for t, e in sorted(by_needs.items(), key=lambda x: (-x[1], x[0]))],
                "large_would_demote": [[r["tool"], r["needs"]] for r in small_rule],
                "fresh": fr, "design": design},
        "before": {"store": STORES["before"], "edges": pre["totals"][0]["edges"], "flagged": len(pre_pairs),
                   "need_first": need(pre),
                   "longest_tools": max(len(c["run_order"]) for c in pre["longest"]),
                   "longest": [c["run_order"] for c in pre["longest"]],
                   "blast": pre["blast"], "checks": {"steps": pck["steps"], "checks": pck["checks"]}},
        "large": {"store": STORES["large"], "need_first": need(small),
                  "longest_tools": max(len(c["run_order"]) for c in small["longest"]),
                  "longest": small["longest"][0]["run_order"],
                  "blast": small["blast"][0], "islands": small["islands"][0]},
        "cypher": {k: Q[k] for k in SHOWN},
    }
    return out


def main():
    out = compute()
    if sys.argv[1:] == ["write"]:
        OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
        print(f"wrote {OUT.relative_to(ROOT)}")
    have = json.loads(OUT.read_text()) if OUT.exists() else None
    if have != json.loads(json.dumps(out, ensure_ascii=False)):
        sys.exit("ecosystem: results/ecosystem.json differs from the stores (run with write)")
    n, s, b = out["need_first"], out["large"]["need_first"], out["before"]["need_first"]
    h, fx = out["handcheck"], out["fix"]
    f, g = fx["fresh"], fx["design"]
    print(f"refine-checks: demoted {fx['demoted']} of {fx['required_before']} required steps of {out['before']['store']} "
          f"(now {fx['required_after']}); large.rl: would demote {len(fx['large_would_demote'])}, not changed")
    for name, x in (("fresh sample", f), ("design sample", g)):
        print(f"{name}, {x['n']} steps (always {x['always']}, sometimes {x['sometimes']}, not needed {x['no']}): demoted "
              f"not needed {x['demoted']['no']} of {x['no']}, sometimes {x['demoted']['sometimes']} of {x['sometimes']}, "
              f"always {x['demoted']['always']} of {x['always']}; precision {x['precision_before']:.1%} -> {x['precision_after']:.1%}")
    c = f["claim"]
    print(f"refine-checks claim (>= 60% of not-needed demoted: {'yes' if c['no_demoted'] else 'no'}, at most 1 always: "
          f"{'yes' if c['always_demoted'] else 'no'}, precision >= 27.5%: {'yes' if c['precision'] else 'no'}): {'met' if f['met'] else 'not met'}")
    print(f"before the pass: need a step first {b['need_first']} of {b['tools']} ({b['share']:.0%}), longest run "
          f"{out['before']['longest_tools']} tools, {out['before']['checks']['checks']} of {out['before']['checks']['steps']} required steps read as checks")
    print(f"{out['tools']} tools, {out['servers']} servers, {out['edges']} edges; {out['flagged']['edges']} flagged by the invariants, left out")
    print(f"need a step first: {n['need_first']} of {n['tools']} ({n['share']:.0%}); large.rl {s['need_first']} of {s['tools']} ({s['share']:.0%})")
    print(f"longest required chain: {out['longest']['tools']} tools: " + "; ".join(" -> ".join(c["run_order"]) for c in out["longest"]["chains"]))
    print("biggest blast radius (required): " + ", ".join(f"{b['tool']} {b['tools']}" for b in out["blast"]))
    print(f"islands: {out['islands']['islands']} of {out['islands']['servers']} servers; {out['islands']['cross_edges']} cross-server edges; "
          "bridges: " + ", ".join(f"{b['tool']} ({b['servers']} servers)" for b in out["bridges"]))
    print(f"status or sign-in checks: {out['checks']['checks']} of {out['checks']['steps']} required steps (keywords)")
    print(f"hand check, {h['n']} random required steps: always {h['always']}, sometimes {h['sometimes']}, not needed {h['no']} "
          f"({h['no_checks']} of those {h['no']} are status or sign-in checks)")
    print("ecosystem: ok")


if __name__ == "__main__":
    main()
