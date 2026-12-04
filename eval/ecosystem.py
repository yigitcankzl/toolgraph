"""What 1,003 real MCP tools depend on: graph analytics in Cypher over large1k.rl (large.rl, the 126 tools of the 15
official servers, for comparison). Keyless, deterministic, read-only; after the fact, descriptive, no claim.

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

OUT, HAND = ROOT / "results/ecosystem.json", ROOT / "data/ecosystem-handcheck.json"
STORES = {"large1k": "large1k.rl", "large": "large.rl"}
SEED, SAMPLE = 2026, 30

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
    got = contracts.invariants(ROOT / store)
    pairs = {(r["tool"], r["needs"]) for k, rows in got.items() if k != "server-prefix" for r in rows}
    return sorted(pairs), {k: len(v) for k, v in got.items()}


def run(store):
    pairs, by = flagged(store)
    db = relate.connect(str(ROOT / store), read_only=True)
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


def compute():
    big, pairs, by = run(STORES["large1k"])
    small, _, _ = run(STORES["large"])
    hand, chain_hand = handcheck(big["required"])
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

    ck = big["checks"][0]
    out = {
        "about": "eval/ecosystem.py: graph analytics in Cypher over large1k.rl (1,003 real MCP tools), large.rl for "
                 "comparison. Descriptive, after the fact; the edges are LLM-built, not ground truth.",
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
    n, s = out["need_first"], out["large"]["need_first"]
    h = out["handcheck"]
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
