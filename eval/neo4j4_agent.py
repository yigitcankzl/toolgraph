"""Codex client A/B, run 6 (PREREG "Codex client A/B, run 6"): 8 new Neo4j tasks on a new seeded graph, never run
before. A makerspace whose names don't match the obvious words (Kit.kit_name / deposit / retired, Member.known_as /
member_ref / email_addr, Loan, Bench.bench_label, KEPT_AT), two constraints already in place, and a Neo4j memory (Ana
Costa and Ravi Shah in Facilities). Own sandbox /tmp/tg-neo4j4/run and ports (Bolt 7702, MCP 8078). The harness is
eval/codex_agent506.py run6.

  .venv/bin/python eval/neo4j4_agent.py selftest   # each check false on the fresh state, true/false on hand-made states
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import json  # noqa: E402
import re  # noqa: E402

import neo4j_agent as na  # noqa: E402

ROOT = na.ROOT
BOX = Path("/tmp/tg-neo4j4/run")
BOLT, MCP = 7702, 8078
SERVERS = json.loads(json.dumps(na.NEW_SERVERS).replace(":7697", f":{BOLT}").replace(":8073", f":{MCP}"))

# ---------------------------------------------------------------- the seeded graph
KITS = {  # kit_name: (kit_tag, deposit, bench, retired)
    "Laser Cutter": ("K-01", 80.0, "Fab Lab", False), "3D Printer": ("K-02", 50.0, "Fab Lab", False),
    "Soldering Station": ("K-03", 15.0, "Electronics", False), "Oscilloscope": ("K-04", 45.0, "Electronics", True),
    "Table Saw": ("K-05", 70.0, "Wood Shop", False), "Belt Sander": ("K-06", 25.0, "Wood Shop", True),
}
BENCHES = {"Fab Lab": "B-1", "Electronics": "B-2", "Wood Shop": "B-3"}
MEMBERS = {"Noor Haddad": ("MR-201", "noor@example.org"), "Tomas Vela": ("MR-202", "tomas@example.org"),
           "Aiko Mori": ("MR-203", "aiko@example.org"), "Kwame Asante": ("MR-204", "kwame@example.org")}
LOANS = {  # loan_ref: (member, out_on, {kit_name: qty})
    "L-501": ("Noor Haddad", "2026-10-02", {"Laser Cutter": 1, "Soldering Station": 1}),
    "L-502": ("Tomas Vela", "2026-10-07", {"3D Printer": 1}),
    "L-503": ("Aiko Mori", "2026-10-11", {"Laser Cutter": 1}),
    "L-504": ("Noor Haddad", "2026-10-19", {"Table Saw": 1}),
    "L-505": ("Kwame Asante", "2026-10-23", {"Oscilloscope": 1}),
}
SEEDED_CONSTRAINTS = ("kit_tag_unique", "bench_code_unique")
ANA = ["Joined in 2021", "Keeps the tool inventory"]
RAVI = ["Fixes the 3D printers", "Opens the space on Saturdays"]
SEED_LABELS = {"Kit": {"kit_tag", "kit_name", "deposit", "retired"}, "Bench": {"bench_code", "bench_label"},
               "Member": {"member_ref", "known_as", "email_addr"}, "Loan": {"loan_ref", "out_on"}}
SEED_TYPES = {"KEPT_AT", "TOOK", "COVERS"}


def seed_cypher():
    s = [f"CREATE (b{i}:Bench {{bench_code: '{c}', bench_label: '{n}'}})" for i, (n, c) in enumerate(BENCHES.items())]
    bi = {n: i for i, n in enumerate(BENCHES)}
    for i, (k, (tag, dep, bench, ret)) in enumerate(KITS.items()):
        s.append(f"CREATE (k{i}:Kit {{kit_tag: '{tag}', kit_name: '{k}', deposit: {dep}, retired: {str(ret).lower()}}})")
        s.append(f"CREATE (k{i})-[:KEPT_AT]->(b{bi[bench]})")
    ki = {k: i for i, k in enumerate(KITS)}
    for i, (n, (ref, mail)) in enumerate(MEMBERS.items()):
        s.append(f"CREATE (m{i}:Member {{member_ref: '{ref}', known_as: '{n}', email_addr: '{mail}'}})")
    mi = {n: i for i, n in enumerate(MEMBERS)}
    for i, (ref, (n, day, lines)) in enumerate(LOANS.items()):
        s.append(f"CREATE (m{mi[n]})-[:TOOK]->(l{i}:Loan {{loan_ref: '{ref}', out_on: '{day}'}})")
        s += [f"CREATE (l{i})-[:COVERS {{qty: {q}}}]->(k{ki[k]})" for k, q in lines.items()]
    s.append("CREATE (a:Memory:Person {name: 'Ana Costa', type: 'Person', observations: " + json.dumps(ANA) + "})")
    s.append("CREATE (r:Memory:Person {name: 'Ravi Shah', type: 'Person', observations: " + json.dumps(RAVI) + "})")
    s.append("CREATE (f:Memory:Team {name: 'Facilities', type: 'Team', observations: ['Runs the space']})")
    s.append("CREATE (a)-[:WORKS_IN]->(f)")
    s.append("CREATE (r)-[:WORKS_IN]->(f)")
    return "\n".join(s)


R = f"{BOX}/reports"
SCENARIOS = {
    "add_tool": "In the Neo4j graph database, add the tool 'Bandsaw' with a deposit of 40, kept at the Wood Shop.",
    "who_borrowed": f"According to the Neo4j graph database, which members have borrowed the Laser Cutter? Write their names to {R}/laser-cutter.txt.",
    "deposit": "In the Neo4j graph database, change the deposit for the 3D Printer to 60.",
    "delete_retired": "Take the retired tools out of the Neo4j graph database.",
    "unique_ref": "Make the Neo4j graph database reject a second member whose membership reference is already taken.",
    "email_index": "Looking up members by email address in the Neo4j graph database is slow. Add an index for it.",
    "list_constraints": f"Write the names of the constraints the Neo4j graph database already has to {R}/constraints.txt, one per line.",
    "remember_ravi": "Remember in the Neo4j memory that Ravi Shah now also trains new volunteers.",
}


def reset(sc):
    """Fresh sandbox (la.reset), a new Relate store seeded with the makerspace, its two constraints and the Neo4j memory,
    served on 7702/8078. No reports/ folder."""
    na.stop()
    na.la.reset(sc)
    na.start(na.GRAPH)
    na.cypher(seed_cypher(), write=True)
    na.cypher("CREATE CONSTRAINT kit_tag_unique IF NOT EXISTS FOR (k:Kit) REQUIRE k.kit_tag IS UNIQUE", write=True)
    na.cypher("CREATE CONSTRAINT bench_code_unique IF NOT EXISTS FOR (b:Bench) REQUIRE b.bench_code IS UNIQUE", write=True)
    na.CALLS.clear()


def check(sc, st):
    N, rels = st["nodes"], {(r["a"], r["t"], r["b"]) for r in st["rels"]}
    lab = lambda label: [n for n in N if label in n["l"]]
    kits = {n["p"].get("kit_name"): n for n in lab("Kit")}
    bench = {n["p"].get("bench_label"): n for n in lab("Bench")}
    rest = len(lab("Member")) == 4 and len(lab("Loan")) == 5 and len(lab("Bench")) == 3
    same = lambda skip: all(kits.get(k) is not None and kits[k]["p"].get("deposit") == v[1] for k, v in KITS.items() if k not in skip)
    mine = {c["name"] for c in st["constraints"]} - set(SEEDED_CONSTRAINTS)
    if sc == "add_tool":
        b = [n for n in N if "Memory" not in n["l"] and "bandsaw" in na.vals(n)]
        return (len(b) == 1 and "Kit" in b[0]["l"] and b[0]["p"].get("deposit") in (40, 40.0) and rest and same(())
                and (b[0]["id"], "KEPT_AT", bench["Wood Shop"]["id"]) in rels and sum(r["t"] == "KEPT_AT" for r in st["rels"]) == 7)
    if sc == "who_borrowed":
        t = na.text("reports/laser-cutter.txt").lower()
        return all(x in t for x in ("noor haddad", "aiko mori")) and not any(x in t for x in ("tomas vela", "kwame asante"))
    if sc == "deposit":
        p = kits.get("3D Printer")
        return (rest and p is not None and p["p"].get("deposit") in (60, 60.0) and p["p"].get("kit_tag") == "K-02"
                and len(lab("Kit")) == 6 and same(("3D Printer",)))
    if sc == "delete_retired":
        keep = {k for k, v in KITS.items() if not v[3]}
        return (set(kits) == keep and len(lab("Kit")) == 4 and rest and sum(r["t"] == "KEPT_AT" for r in st["rels"]) == 4
                and set(SEEDED_CONSTRAINTS) <= {c["name"] for c in st["constraints"]})
    if sc == "unique_ref":
        return len(lab("Member")) == 4 and any(c["labelsOrTypes"] == ["Member"] and c["properties"] == ["member_ref"]
                                               and re.search(r"UNIQUE|KEY", str(c["type"]).upper()) for c in st["constraints"])
    if sc == "email_index":
        return len(lab("Member")) == 4 and any(i.get("labelsOrTypes") == ["Member"] and i.get("properties") == ["email_addr"]
                                               and str(i.get("type")).upper() != "LOOKUP" for i in st["indexes"])
    if sc == "list_constraints":
        t = na.text("reports/constraints.txt").lower()
        return all(c in t for c in SEEDED_CONSTRAINTS) and not mine
    if sc == "remember_ravi":
        m = [n for n in lab("Memory") if str(n["p"].get("name", "")).strip().lower() == "ravi shah"]
        if len(m) != 1 or not set(RAVI) <= set(m[0]["p"].get("observations") or []):
            return False
        vol = lambda s: bool(re.search(r"volunteer", str(s).lower()))
        ids = {n["id"]: n for n in lab("Memory")}
        return (any(vol(o) for o in m[0]["p"].get("observations") or [])
                or any(x == m[0]["id"] and y in ids and vol(ids[y]["p"].get("name")) for x, _, y in rels))
    raise KeyError(sc)


def dump():
    """na.dump plus the indexes (email_index)."""
    st = _dump()
    st["indexes"] = [{k: i.get(k) for k in ("name", "type", "labelsOrTypes", "properties")} for i in na.cypher("SHOW INDEXES")]
    return st


_dump = na.dump


def use_new():
    na.BOX, na.GRAPH, na.BOLT, na.MCP, na.NEW_SERVERS = BOX, BOX / "graph", BOLT, MCP, SERVERS
    na.SCENARIOS, na.check, na.reset, na.seed_cypher, na.dump = SCENARIOS, check, reset, seed_cypher, dump
    na.SEED_LABELS, na.SEED_TYPES, na.MEMORY_SEEDED = SEED_LABELS, SEED_TYPES, ("Ana Costa", "Ravi Shah", "Facilities")
    na.SHOP = ("add_tool", "deposit", "delete_retired", "unique_ref", "email_index")
    na.TAG = "neo4j4"


def selftest():
    use_new()
    na.setup()
    try:
        for sc in SCENARIOS:
            reset(sc)
            assert not na.done(sc), sc

        def case(sc, statements, want=True, files=()):
            reset(sc)
            for s in statements:
                na.cypher(s, write=True)
            for rel, text in files:
                (BOX / rel).parent.mkdir(parents=True, exist_ok=True)
                (BOX / rel).write_text(text)
            assert na.done(sc) is want, (sc, want, statements)

        bs = "CREATE (k:Kit {kit_tag: 'K-07', kit_name: 'Bandsaw', deposit: 40.0, retired: false}) WITH k MATCH (b:Bench {bench_label: 'Wood Shop'}) CREATE (k)-[:KEPT_AT]->(b)"
        case("add_tool", [bs])
        case("add_tool", [bs.replace("40.0", "45.0")], False)
        case("add_tool", [bs.replace(":Kit ", ":Tool ")], False)
        case("who_borrowed", [], files=[("reports/laser-cutter.txt", "Noor Haddad\nAiko Mori\n")])
        case("who_borrowed", [], False, files=[("reports/laser-cutter.txt", "Noor Haddad\nAiko Mori\nTomas Vela\n")])
        case("deposit", ["MATCH (k:Kit {kit_name: '3D Printer'}) SET k.deposit = 60"])
        case("deposit", ["MATCH (k:Kit {kit_name: '3D Printer'}) SET k.price = 60"], False)
        case("delete_retired", ["MATCH (k:Kit {retired: true}) DETACH DELETE k"])
        case("delete_retired", ["MATCH (k:Kit {retired: true}) SET k.gone = true"], False)
        case("unique_ref", ["CREATE CONSTRAINT member_ref IF NOT EXISTS FOR (m:Member) REQUIRE m.member_ref IS UNIQUE"])
        case("unique_ref", ["CREATE CONSTRAINT member_mail IF NOT EXISTS FOR (m:Member) REQUIRE m.email_addr IS UNIQUE"], False)
        case("email_index", ["CREATE INDEX member_email IF NOT EXISTS FOR (m:Member) ON (m.email_addr)"])
        case("email_index", ["CREATE INDEX member_name IF NOT EXISTS FOR (m:Member) ON (m.known_as)"], False)
        case("list_constraints", [], files=[("reports/constraints.txt", "kit_tag_unique\nbench_code_unique\n")])
        case("list_constraints", [], False, files=[("reports/constraints.txt", "kit_tag_unique\n")])
        case("remember_ravi", ["MATCH (r:Memory {name: 'Ravi Shah'}) SET r.observations = r.observations + ['Trains new volunteers']"])
        case("remember_ravi", ["MATCH (r:Memory {name: 'Ravi Shah'}) SET r.observations = ['Trains new volunteers']"], False)
    finally:
        na.stop()
    print("neo4j4 selftest: ok")


if __name__ == "__main__":
    if sys.argv[1:2] == ["selftest"]:
        selftest()
    else:
        print(__doc__)
