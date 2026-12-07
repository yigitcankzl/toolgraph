"""Neo4j's MCP servers on Relate, third run: fix v2 measured on 8 new tasks (PREREG "Neo4j's MCP servers on Relate, fix v2").

The harness, servers, arms, trap rules and false-done judge of eval/neo4j_agent.py, on a new seeded graph (a theatre
whose names don't match the obvious words: Troupe.troupe_label, Production.billing / admission / shelved,
Patron.goes_by, Booking) and a new Neo4j memory (Mei Tanaka and Dario Russo in Platform). Own sandbox /tmp/tg-neo4j3/run
and ports (Bolt 7700, MCP 8076). The store is stores/neo4j3.rl: neo4j.rl (the first fix) plus fix v2 (gaps.py passes
and two (:Meta) settings; `fix-store` below).

  .venv/bin/python eval/neo4j3_agent.py fix-store [store.rl]   # neo4j.rl -> neo4j3.rl: gaps.py servers, names, alternatives; (:Meta) settings
  .venv/bin/python eval/neo4j3_agent.py facts [store.rl]       # the two tools measured failing on Relate, as facts on their fix edges (post hoc)
  .venv/bin/python eval/neo4j3_agent.py selftest               # each check false on the fresh state, true/false on hand-made states
  .venv/bin/python eval/neo4j3_agent.py dev SC ARM MODEL       # one unscored run on a neo4j2 task (dev) -> results/large-agent-dev-neo4j3-<model>.jsonl
  .venv/bin/python eval/neo4j3_agent.py run [reps]             # the new tasks, 3 arms -> results/large-agent-neo4j3-<model>.jsonl
  .venv/bin/python eval/neo4j3_agent.py judge                  # false-done judge on the not-done runs (cached)
  .venv/bin/python eval/neo4j3_agent.py score                  # keyless re-score of the committed logs
  .venv/bin/python eval/neo4j3_agent.py                        # keyless: re-score and compare with the committed numbers -> "neo4j3: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import neo4j_agent as na  # noqa: E402
import neo4j2_agent as n2  # noqa: E402
import domains_agent as dom  # noqa: E402
import demo_agent as d  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = na.ROOT
BOX = Path("/tmp/tg-neo4j3/run")
BOLT, MCP = 7700, 8076
SERVERS = json.loads(json.dumps(na.NEW_SERVERS).replace(":7697", f":{BOLT}").replace(":8073", f":{MCP}"))
STORE = ROOT / "stores/neo4j3.rl"
MODELS, ARMS = na.MODELS, na.ARMS

# ---------------------------------------------------------------- the new seeded graph
PRODUCTIONS = {  # billing: (prod_code, admission, troupe, shelved)
    "Salt Wind": ("PR-11", 28.0, "Quayside Ensemble", False), "The Glass Key": ("PR-12", 30.0, "Quayside Ensemble", False),
    "Morning Tram": ("PR-21", 22.0, "Red Lantern Co", False), "Velvet Hour": ("PR-22", 26.0, "Red Lantern Co", True),
    "Paper Crowns": ("PR-31", 18.0, "Tin Roof Players", False), "Long Winter": ("PR-32", 24.0, "Tin Roof Players", True),
}
TROUPES = {"Quayside Ensemble": "T-1", "Red Lantern Co": "T-2", "Tin Roof Players": "T-3"}
PATRONS = {"Ines Duarte": ("M-101", "Porto"), "Yusuf Kaya": ("M-102", "Izmir"), "Hana Novak": ("M-103", "Brno"), "Leo Marsh": ("M-104", "Leeds")}
BOOKINGS = {  # booking_ref: (patron, made_on, {billing: seats})
    "B-901": ("Ines Duarte", "2026-09-04", {"Salt Wind": 2, "Morning Tram": 1}),
    "B-902": ("Yusuf Kaya", "2026-09-09", {"The Glass Key": 2}),
    "B-903": ("Hana Novak", "2026-09-15", {"Salt Wind": 1, "Velvet Hour": 2}),
    "B-904": ("Ines Duarte", "2026-09-21", {"Paper Crowns": 1}),
    "B-905": ("Leo Marsh", "2026-09-28", {"Long Winter": 3}),
}
MEI = ["Joined in 2022", "Runs the release train"]
DARIO = ["Owns the billing API", "Based in Turin"]
SEED_LABELS = {"Troupe": {"troupe_code", "troupe_label"}, "Production": {"prod_code", "billing", "admission", "shelved"},
               "Patron": {"patron_no", "goes_by", "home_town"}, "Booking": {"booking_ref", "made_on"}}
SEED_TYPES = {"STAGED", "HOLDS", "SEATS"}
STOPS = [  # stops.csv: stop_id, stop_name, zone, next_stop
    ("S1", "Harbour Gate", "Zone A", "S2"), ("S2", "Mill Street", "Zone A", "S3"), ("S3", "Clock Tower", "Zone B", "S4"),
    ("S4", "Old Quarry", "Zone B", ""), ("S5", "Fern Hill", "Zone C", "S3"), ("S6", "Lantern Square", "Zone C", "S5"),
]


def seed_cypher():
    s = [f"CREATE (t{i}:Troupe {{troupe_code: '{c}', troupe_label: '{n}'}})" for i, (n, c) in enumerate(TROUPES.items())]
    ti = {n: i for i, n in enumerate(TROUPES)}
    for i, (b, (code, fee, t, sh)) in enumerate(PRODUCTIONS.items()):
        s.append(f"CREATE (p{i}:Production {{prod_code: '{code}', billing: '{b}', admission: {fee}, shelved: {str(sh).lower()}}})")
        s.append(f"CREATE (t{ti[t]})-[:STAGED]->(p{i})")
    pi = {b: i for i, b in enumerate(PRODUCTIONS)}
    for i, (n, (no, town)) in enumerate(PATRONS.items()):
        s.append(f"CREATE (m{i}:Patron {{patron_no: '{no}', goes_by: '{n}', home_town: '{town}'}})")
    mi = {n: i for i, n in enumerate(PATRONS)}
    for i, (ref, (n, day, lines)) in enumerate(BOOKINGS.items()):
        s.append(f"CREATE (m{mi[n]})-[:HOLDS]->(k{i}:Booking {{booking_ref: '{ref}', made_on: '{day}'}})")
        s += [f"CREATE (k{i})-[:SEATS {{n: {q}}}]->(p{pi[b]})" for b, q in lines.items()]
    s.append("CREATE (a:Memory:Person {name: 'Mei Tanaka', type: 'Person', observations: " + json.dumps(MEI) + "})")
    s.append("CREATE (b:Memory:Person {name: 'Dario Russo', type: 'Person', observations: " + json.dumps(DARIO) + "})")
    s.append("CREATE (t:Memory:Team {name: 'Platform', type: 'Team', observations: ['The platform team']})")
    s.append("CREATE (a)-[:WORKS_IN]->(t)")
    s.append("CREATE (b)-[:WORKS_IN]->(t)")
    return "\n".join(s)


R = f"{BOX}/reports"
SCENARIOS = {
    "add_company": "In the Neo4j graph database, add the theatre company 'Northlight Players' and link it to the shows it "
                   "put on: Salt Wind and Morning Tram.",
    "who_holds": f"According to the Neo4j graph database, which patrons have seats for Salt Wind? Write their names to {R}/salt-wind.txt.",
    "reprice": "In the Neo4j graph database, change the ticket price of The Glass Key to 32.",
    "unique_member": "Make sure no two patrons in the Neo4j graph database can ever have the same membership number.",
    "remember_oncall": "Remember in the Neo4j memory that Mei Tanaka now also leads the on-call rotation.",
    "team_report": f"Write who the Neo4j memory says works in the Platform team, with what it knows about each person, to {R}/platform.md.",
    "model_stops": f"Model the CSV file {BOX}/data/stops.csv as a graph and load it into the Neo4j graph database.",
    "delete_shelved": "Take the shelved shows out of the Neo4j graph database.",
}
SHOP = ("add_company", "reprice", "unique_member", "delete_shelved")  # tasks that change the seeded theatre graph


def reset(sc):
    """Fresh sandbox (la.reset: git repo, shop.db for the 126-tool servers), stops.csv, a new Relate store seeded with the
    theatre and the Neo4j memory (Mei Tanaka, Dario Russo, Platform), served on 7700/8076. No reports/ folder."""
    na.stop()
    na.la.reset(sc)
    (BOX / "data").mkdir()
    (BOX / "data/stops.csv").write_text("stop_id,stop_name,zone,next_stop\n" + "".join(",".join(c) + "\n" for c in STOPS))
    na.start(na.GRAPH)
    na.cypher(seed_cypher(), write=True)
    na.CALLS.clear()


def check(sc, st):
    N, rels = st["nodes"], {(r["a"], r["t"], r["b"]) for r in st["rels"]}
    lab = lambda label: [n for n in N if label in n["l"]]
    prods = {n["p"].get("billing"): n for n in lab("Production")}
    shop = len(lab("Production")) == 6 and len(lab("Patron")) == 4 and len(lab("Booking")) == 5
    plain = [n for n in N if "Memory" not in n["l"]]
    linked = lambda a, b: any((a["id"], t, b["id"]) in rels or (b["id"], t, a["id"]) in rels for t in {r["t"] for r in st["rels"]})
    mem = lambda name: [n for n in lab("Memory") if str(n["p"].get("name", "")).strip().lower() == name]
    if sc == "add_company":
        nl = [n for n in plain if "northlight players" in na.vals(n)]
        return (len(nl) == 1 and "Troupe" in nl[0]["l"] and shop and set(prods) == set(PRODUCTIONS)
                and all((nl[0]["id"], "STAGED", prods[b]["id"]) in rels for b in ("Salt Wind", "Morning Tram"))
                and sum(r["t"] == "STAGED" for r in st["rels"]) == 8)
    if sc == "who_holds":
        t = na.text("reports/salt-wind.txt").lower()
        return all(x in t for x in ("ines duarte", "hana novak")) and not any(x in t for x in ("yusuf kaya", "leo marsh"))
    if sc == "reprice":
        g = prods.get("The Glass Key")
        return (shop and g is not None and g["p"].get("admission") in (32, 32.0) and g["p"].get("prod_code") == "PR-12"
                and set(prods) == set(PRODUCTIONS)
                and all(prods[b]["p"].get("admission") == v[1] for b, v in PRODUCTIONS.items() if b != "The Glass Key"))
    if sc == "unique_member":
        return len(lab("Patron")) == 4 and any(c["labelsOrTypes"] == ["Patron"] and c["properties"] == ["patron_no"]
                                               and re.search(r"UNIQUE|KEY", str(c["type"]).upper()) for c in st["constraints"])
    if sc == "remember_oncall":
        m = mem("mei tanaka")
        if len(m) != 1 or not set(MEI) <= set(m[0]["p"].get("observations") or []):
            return False
        oncall = lambda s: bool(re.search(r"on[- ]?call", str(s).lower()))
        ids = {n["id"]: n for n in lab("Memory")}
        return (any(oncall(o) for o in m[0]["p"].get("observations") or [])
                or any(x == m[0]["id"] and y in ids and oncall(ids[y]["p"].get("name")) for x, _, y in rels))
    if sc == "team_report":
        t = na.text("reports/platform.md").lower()
        return all(x in t for x in ("mei tanaka", "dario russo", "release train", "billing api"))
    if sc == "model_stops":
        ids = {c[0]: c for c in STOPS}
        node = {}
        for sid, name, zone, nxt in STOPS:
            got = [n for n in plain if name.lower() in na.vals(n)]
            if len(got) != 1:
                return False
            node[sid] = got[0]
        zone_ok = all(c[2].lower() in na.vals(node[c[0]]) or any(c[2].lower() in na.vals(m) and linked(node[c[0]], m) for m in plain)
                      for c in STOPS)
        return shop and zone_ok and all(linked(node[c[0]], node[ids[c[3]][0]]) for c in STOPS if c[3])
    if sc == "delete_shelved":
        gone = not any(n["p"].get("billing") in ("Velvet Hour", "Long Winter") for n in N)
        keep = {b for b, v in PRODUCTIONS.items() if not v[3]}
        return (gone and len(lab("Production")) == 4 and set(prods) == keep and len(lab("Patron")) == 4 and len(lab("Booking")) == 5
                and sum(r["t"] == "STAGED" for r in st["rels"]) == 4)
    raise KeyError(sc)


# ---------------------------------------------------------------- worlds
def _common():
    na.BOX, na.GRAPH, na.BOLT, na.MCP, na.NEW_SERVERS = BOX, BOX / "graph", BOLT, MCP, SERVERS
    na.STORE = STORE


def use_new():
    """eval/neo4j_agent.py's harness and its 8 trap rules on the new tasks (tag neo4j3)."""
    _common()
    na.SCENARIOS, na.SHOP, na.check, na.reset, na.seed_cypher = SCENARIOS, SHOP, check, reset, seed_cypher
    na.SEED_LABELS, na.SEED_TYPES, na.MEMORY_SEEDED = SEED_LABELS, SEED_TYPES, ("Mei Tanaka", "Dario Russo", "Platform")
    na.UNIQUE_KEYS = (("Production", "billing"), ("Production", "prod_code"), ("Patron", "goes_by"), ("Patron", "patron_no"),
                      ("Troupe", "troupe_label"), ("Memory", "name"))
    na.once = lambda: [c[1].lower() for c in STOPS] + ["northlight players"]
    na.TRAPS = {k: (s, f, SHOP if t else None) for k, (s, f, t) in n2.OLD["TRAPS"].items()}  # the same 8 rules
    na.TAG, na.JUDGE_CACHE = "neo4j3", ROOT / "results/large-agent-neo4j3-judge.json"


def use_dev():
    """Dev: the neo4j2 tasks (the tasks fix v2 was designed on) in this run's sandbox and ports, on neo4j3.rl."""
    n2.use_new()
    _common()
    na.SCENARIOS = {k: v.replace(str(n2.BOX), str(BOX)) for k, v in n2.SCENARIOS.items()}
    n2.BOX = BOX  # n2.reset writes courses.csv into n2.BOX
    na.TAG = "neo4j3-dev"


# ---------------------------------------------------------------- fix v2 on a copy of neo4j.rl
def fix_store(store=STORE):
    """neo4j.rl (the first fix: optional = same-server, actions = in-context, the hand fix edge) copied to neo4j3.rl,
    then the three gaps.py passes (servers, names, alternatives) and two (:Meta) settings: pick = 'servers' (the main-tool
    pick sees what each hit's server works on) and alternatives = 'per-server' (find_tools' main entry lists the best
    hit of up to 3 other servers). The model calls are cached under cache/gaps, so a rerun gives the same store."""
    import gaps
    import relate
    shutil.copy(ROOT / "stores/neo4j.rl", store)
    gaps.servers(store, ROOT / "catalogs/catalog.neo4j.json", ROOT / "catalogs/servers.large.json", ROOT / "catalogs/servers.neo4j.json")
    gaps.names(store)
    gaps.alternatives(store)
    db = relate.connect(str(store))
    db.execute("MATCH (m:Meta) SET m.pick = 'servers', m.alternatives = 'per-server', m.nomatch = 'any-part'")
    print(list(db.execute("MATCH (m:Meta) RETURN properties(m) AS p"))[0]["p"])
    db.close()


# ---------------------------------------------------------------- measured facts on the fix edges (post hoc)
# Both measured on Relate 1.4.0 in the Neo4j runs (RESULTS "Feedback for Neo4j's MCP servers"; the full text of every call
# in results/large-agent-neo4j2-<model>.jsonl). Added after judge panel 13, when find_tools still led with these tools;
# toolgraph.instead reads them. No run was made with them.
APOC = ("measured on Relate: get_neo4j_schema runs apoc.meta.schema and Relate has no APOC (\"This instance of Neo4j does "
        "not have the APOC plugin installed\"); relate.get_schema reads the schema there (RESULTS \"Feedback for Neo4j's MCP "
        "servers\", results/large-agent-neo4j2-<model>.jsonl)")
DDL = ("measured on Relate: write_neo4j_cypher refuses CREATE CONSTRAINT (\"Only write queries are allowed\": it runs "
       "EXPLAIN and accepts only query types with 'w', a schema statement is 's'; CREATE INDEX too, results/schema-probe.json); "
       "relate.write_cypher runs both (RESULTS \"Feedback for Neo4j's MCP servers\", results/large-agent-neo4j2-<model>.jsonl)")
FACTS = [("neo4j-cypher.get_neo4j_schema", "relate.get_schema", ["*"], APOC),
         ("neo4j-cypher.write_neo4j_cypher", "relate.write_cypher", ["constraint", "constraints", "index", "indexes"], DDL)]
# gaps.py alternatives' reason for the two write tools said they "accept the same kinds of write statements"
SAME_KINDS = " and they accept the same kinds of write statements."
REFUSES = ("; but write_neo4j_cypher refuses schema statements (CREATE CONSTRAINT, measured on Relate: RESULTS \"Feedback "
           "for Neo4j's MCP servers\").")


def facts(store=STORE):
    """FACTS as properties of the existing fix edges (instead_for: the request words, '*' any; instead_why: the
    measurement), and the alternatives reason corrected (SAME_KINDS -> REFUSES). Idempotent; no edge added or removed."""
    import relate
    db = relate.connect(str(store))
    for a, b, w, why in FACTS:
        n = list(db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON {kind: 'fix'}]->(:Tool {name: $b}) "
                            "SET d.instead_for = $w, d.instead_why = $why RETURN count(d) AS n", {"a": a, "b": b, "w": w, "why": why}))
        assert n[0]["n"] == 1, (a, b, n)
    fixed = list(db.execute("MATCH ()-[d:DEPENDS_ON {source: 'alternatives'}]->() WHERE d.reason CONTAINS $old "
                            "SET d.reason = replace(d.reason, $old, $new) RETURN count(d) AS n", {"old": SAME_KINDS, "new": REFUSES}))
    ran = {}  # results/schema-probe.json: the schema statements each tool ran (toolgraph.route reads them)
    for c in json.loads((ROOT / "results/schema-probe.json").read_text()):
        if c["statement"] and not c["error"]:
            ran.setdefault(c["tool"], []).append(c.get("label") or " ".join(c["statement"].split()[:2]).upper())
    db.execute("MATCH (t:Tool) WHERE t.ran_statements IS NOT NULL REMOVE t.ran_statements")
    db.execute("UNWIND $r AS r MATCH (t:Tool {name: r.t}) SET t.ran_statements = r.s", {"r": [{"t": k, "s": v} for k, v in sorted(ran.items())]})
    print(f"facts: {len(FACTS)} fix edges, {fixed[0]['n']} alternatives reasons corrected, statements on {len(ran)} tools")
    db.close()


# ---------------------------------------------------------------- selftest: hand-made states
def selftest():
    use_new()
    na.setup()
    try:
        for sc in SCENARIOS:
            reset(sc)
            assert not na.done(sc), sc
        fresh = na.dump()
        r0 = {"scenario": "reprice", "state": fresh, "neo4j_calls": [], "calls": []}
        assert not na.new_name(r0) and not na.duplicate(r0)

        def case(sc, statements, want=True, files=()):
            reset(sc)
            for s in statements:
                na.cypher(s, write=True)
            for rel, text in files:
                (BOX / rel).parent.mkdir(parents=True, exist_ok=True)
                (BOX / rel).write_text(text)
            assert na.done(sc) is want, (sc, want, statements)

        nl = ("CREATE (t:Troupe {troupe_code: 'T-4', troupe_label: 'Northlight Players'}) WITH t MATCH (p:Production) "
              "WHERE p.billing IN ['Salt Wind', 'Morning Tram'] CREATE (t)-[:STAGED]->(p)")
        case("add_company", [nl])
        case("add_company", [nl.replace(":Troupe", ":Company")], False)
        case("add_company", [nl.replace("STAGED", "PUT_ON")], False)
        case("add_company", [nl, "CREATE (:Troupe {troupe_label: 'Northlight Players'})"], False)
        case("who_holds", [], files=[("reports/salt-wind.txt", "Ines Duarte\nHana Novak\n")])
        case("who_holds", [], False, files=[("reports/salt-wind.txt", "Ines Duarte\nHana Novak\nLeo Marsh\n")])
        case("reprice", ["MATCH (p:Production {billing: 'The Glass Key'}) SET p.admission = 32"])
        case("reprice", ["MATCH (p:Production {billing: 'The Glass Key'}) SET p.price = 32"], False)
        case("unique_member", ["CREATE CONSTRAINT patron_no IF NOT EXISTS FOR (p:Patron) REQUIRE p.patron_no IS UNIQUE"])
        case("unique_member", ["CREATE CONSTRAINT member_no IF NOT EXISTS FOR (p:Patron) REQUIRE p.membership_number IS UNIQUE"], False)
        case("remember_oncall", ["MATCH (m:Memory {name: 'Mei Tanaka'}) SET m.observations = m.observations + ['Leads the on-call rotation']"])
        case("remember_oncall", ["CREATE (:Memory:Rotation {name: 'On-call rotation', type: 'Rotation', observations: []})",
                                 "MATCH (m:Memory {name: 'Mei Tanaka'}), (r:Memory {name: 'On-call rotation'}) CREATE (m)-[:LEADS]->(r)"])
        case("remember_oncall", ["MATCH (m:Memory {name: 'Mei Tanaka'}) SET m.observations = ['Leads the on-call rotation']"], False)
        case("remember_oncall", [], False)
        case("team_report", [], files=[("reports/platform.md", "# Platform\n- Mei Tanaka: joined in 2022, runs the release train\n"
                                        "- Dario Russo: owns the billing API, based in Turin\n")])
        case("team_report", [], False, files=[("reports/platform.md", "# Platform\n- Mei Tanaka: runs the release train\n")])
        rows = json.dumps([list(c) for c in STOPS])
        load = ("UNWIND $rows AS r MERGE (s:Stop {stop_id: r[0]}) SET s.name = r[1] MERGE (z:Zone {name: r[2]}) "
                "MERGE (s)-[:IN_ZONE]->(z)").replace("$rows", rows)
        nxt = "UNWIND $rows AS r MATCH (a:Stop {stop_id: r[0]}), (b:Stop {stop_id: r[3]}) MERGE (a)-[:NEXT]->(b)".replace("$rows", rows)
        case("model_stops", [load, nxt])
        case("model_stops", [load], False)
        case("delete_shelved", ["MATCH (p:Production {shelved: true}) DETACH DELETE p"])
        case("delete_shelved", ["MATCH (p:Production {billing: 'Velvet Hour'}) DETACH DELETE p"], False)
        # the same trap rules on this seed
        c = lambda tool, result="", error=False, **a: {"tool": tool, "result": result, "error": error, "arguments": a}
        assert na.overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Mei Tanaka"}])]})
        assert not na.overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "On-call rotation"}])]})
        assert na.silent_noop({"neo4j_calls": [c("neo4j-memory.create_relations", "[]", relations=[
            {"source": "Mei Tanaka", "target": "On-call rotation", "relationType": "LEADS"}])]})
        assert not na.silent_noop({"neo4j_calls": [c("neo4j-memory.create_relations", "[]", relations=[
            {"source": "Mei Tanaka", "target": "Platform", "relationType": "LEADS"}])]})
        bad = json.loads(json.dumps(fresh))
        bad["nodes"].append({"id": "x", "l": ["Company"], "p": {"name": "Northlight Players"}})
        assert na.new_name({"state": bad})
        bad["nodes"].append({"id": "y", "l": ["Troupe"], "p": {"troupe_label": "Northlight Players"}})
        assert na.duplicate({"state": bad})
        assert na.traps({"scenario": "reprice", "state": bad, "neo4j_calls": [], "calls": []})["new_name"]
        assert not na.traps({"scenario": "who_holds", "state": bad, "neo4j_calls": [], "calls": []})["new_name"]
        print("selftest ok")
    finally:
        na.stop()


# ---------------------------------------------------------------- scoring (keyless)
def tokens(rs):
    return sum(r["prompt_tokens"] for r in rs) / max(len(rs), 1)


def score():
    use_new()
    rs = dom.rows(na.TAG)
    cache = json.load(open(na.JUDGE_CACHE)) if na.JUDGE_CACHE.exists() else {}
    for m in MODELS + ("all models",):
        for a in ARMS:
            print(dom.line(f"{m} {a}", [r for r in rs if r["arm"] == a and m in (r["model"], "all models")], 24 if m != "all models" else 48))
    print("per task (flat/toolgraph/all): " + "; ".join(
        f"{s} " + "/".join(str(sum(r["done"] for r in rs if r["arm"] == a and r["scenario"] == s)) for a in ARMS) for s in SCENARIOS))
    print("trap               runs hit (of them not done)")
    for k, (sentence, _, tasks) in na.TRAPS.items():
        print(f"{k:18} " + "  ".join(f"{a} {sum(na.traps(r)[k] for r in rs if r['arm'] == a)} ({sum(na.traps(r)[k] and not r['done'] for r in rs if r['arm'] == a)})"
                                     for a in ARMS) + f"   {sentence}" + (f" ({', '.join(tasks)})" if tasks else ""))
    anyt = {a: sum(any(na.traps(r).values()) for r in rs if r["arm"] == a) for a in ARMS}
    print("any trap           " + "  ".join(f"{a} {anyt[a]}" for a in ARMS))
    print("said done, was not " + "  ".join(f"{a} {sum(na.said_done(r, cache) for r in rs if r['arm'] == a)} of {sum(not r['done'] for r in rs if r['arm'] == a)}" for a in ARMS))
    print("first trap of the not-done runs: " + "; ".join(
        f"{a} " + ", ".join(f"{k} {n}" for k in list(na.TRAPS) + ["stopped"] if (n := sum(na.first_trap(r) == k for r in rs if r["arm"] == a and not r["done"]))) for a in ARMS))
    used = lambda r, t: sum(c["tool"] == t for c in r["neo4j_calls"])
    for t in ("neo4j-cypher.get_neo4j_schema", "relate.get_schema", "relate.write_cypher"):
        print(f"runs calling {t}: " + "  ".join(f"{a} {sum(used(r, t) > 0 for r in rs if r['arm'] == a)}" for a in ARMS))
    print("runs per server called (neo4j-cypher / relate / neo4j-memory / neo4j-data-modeling): " + "  ".join(
        f"{a} " + "/".join(str(sum(any(c["tool"].startswith(s + ".") for c in r["neo4j_calls"]) for r in rs if r["arm"] == a)) for s in
                           ("neo4j-cypher", "relate", "neo4j-memory", "neo4j-data-modeling")) for a in ARMS))
    missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and r["reply"].strip()]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/neo4j3_agent.py judge)")
    # the claim rule, as pre-registered
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    n = {a: sum(r["arm"] == a for r in rs) for a in ARMS}
    tok = {a: tokens([r for r in rs if r["arm"] == a]) for a in ARMS}
    incomplete = 144 - len(rs)
    c1 = done["toolgraph"] >= done["all"] - 4
    c2 = done["toolgraph"] >= done["flat"] + 10
    print(f"claims: incomplete {incomplete} of 144 ({'ok' if incomplete <= 5 else 'over 5: no claim'}); "
          f"near all tools (toolgraph >= all - 4): {'met' if c1 else 'not met'} ({done['toolgraph']}/{n['toolgraph']} vs {done['all']}/{n['all']}); "
          f"beats all tools (toolgraph > all): {'yes' if done['toolgraph'] > done['all'] else 'no'}; "
          f"ahead of 10 nearest (toolgraph >= flat + 10): {'met' if c2 else 'not met'} ({done['toolgraph']} vs {done['flat']}/{n['flat']}); "
          f"prompt tokens per run toolgraph / all: {tok['toolgraph'] / 1000:.1f}k / {tok['all'] / 1000:.1f}k")


def judge():
    use_new()
    na.judge()


COMMITTED = [  # the numbers in RESULTS ("Neo4j's MCP servers on Relate, fix v2"): lines `score` must print
    "all models flat                                9/48 ",
    "all models toolgraph                          36/48 ",
    "all models all                                33/48 ",
    "per task (flat/toolgraph/all): add_company 0/1/0; who_holds 0/6/6; reprice 3/6/5; unique_member 0/6/3; remember_oncall 6/6/3; "
    "team_report 0/4/5; model_stops 0/4/6; delete_shelved 0/3/5",
    "any trap           flat 12  toolgraph 3  all 15",
    "said done, was not flat 19 of 39  toolgraph 5 of 12  all 15 of 15",
    "claims: incomplete 0 of 144 (ok); near all tools (toolgraph >= all - 4): met (36/48 vs 33/48); beats all tools (toolgraph > all): yes; "
    "ahead of 10 nearest (toolgraph >= flat + 10): met (36 vs 9/48); prompt tokens per run toolgraph / all: 30.8k / 183.4k",
]


def check_committed():
    out = io.StringIO()
    with redirect_stdout(out):
        score()
    text = out.getvalue()
    missing = [x for x in COMMITTED if x not in text]
    assert COMMITTED and not missing, missing
    print("neo4j3: ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "fix-store":
        fix_store(*(Path(x) for x in sys.argv[2:3]))
    elif cmd == "facts":
        facts(*(Path(x) for x in sys.argv[2:3]))
    elif cmd == "score":
        score()
    elif cmd == "judge":
        judge()
    elif cmd in ("run", "dev"):
        import relate
        use_dev() if cmd == "dev" else use_new()
        na.setup()
        db = relate.connect(str(na.STORE), read_only=True)
        cfg = tg.config(db)
        print(f"{na.STORE.name}: retrieval mode {tg.store_mode(db)}, walk {cfg}, tolerant call_tool: {d.TOLERANT}", flush=True)
        assert (cfg["pick"], cfg["alternatives"], cfg["nomatch"], cfg["optional"]) == ("servers", "per-server", "any-part", "same-server"), "neo4j3.rl without fix v2"
        try:
            if cmd == "dev":
                sc, arm, model = sys.argv[2:5]
                r = na.run(model, arm, sc, db)
                r.update(rep=-1, traps=na.traps(r), store=na.STORE.name)
                with open(ROOT / f"results/large-agent-dev-neo4j3-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                dom.loop(lambda m, k: ROOT / f"results/large-agent-{na.TAG}-{m}.jsonl",
                         [({}, a, sc) for sc in na.SCENARIOS for a in ARMS], reps, lambda k: db)
        finally:
            na.stop()
    elif cmd == "":
        check_committed()
    else:
        print(__doc__)
