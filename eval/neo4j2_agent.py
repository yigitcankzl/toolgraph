"""Neo4j's MCP servers on Relate, second run: 8 new tasks after the fix (PREREG "Neo4j's MCP servers on Relate, after
the fix").

The harness, servers, arms and trap rules of eval/neo4j_agent.py, on a new seeded graph (a record shop whose names don't
match the obvious words: Artist.stage_name, Album.headline, Listener.known_as, Purchase) and a new Neo4j memory (Jonas
Weber in Discovery). Own sandbox /tmp/tg-neo4j2/run and ports (Bolt 7698, MCP 8074). The store is neo4j.rl with the
fix (its (:Meta) node sets optional = 'same-server': toolgraph.OPTIONAL_RULES). Secondary, labelled dev: Toolgraph
with the fix on the first run's 8 tasks (the tasks the fix was designed on), same sandbox and ports.

  .venv/bin/python eval/neo4j2_agent.py fix-store [store.rl]  # the fix on neo4j.rl: (:Meta) settings and the documented fix edge
  .venv/bin/python eval/neo4j2_agent.py selftest             # each check false on the fresh state, true/false on hand-made states
  .venv/bin/python eval/neo4j2_agent.py dev SC ARM MODEL [store.rl]      # one unscored dry run -> results/large-agent-dev-neo4j2-<model>.jsonl
  .venv/bin/python eval/neo4j2_agent.py dev-old SC ARM MODEL [store.rl]  # the same on a first-run task -> results/large-agent-dev-neo4j-fixed-<model>.jsonl
  .venv/bin/python eval/neo4j2_agent.py run [reps]           # new tasks, 3 arms -> results/large-agent-neo4j2-<model>.jsonl
  .venv/bin/python eval/neo4j2_agent.py run-old [reps]       # first run's tasks, toolgraph -> results/large-agent-neo4j-fixed-<model>.jsonl
  .venv/bin/python eval/neo4j2_agent.py judge                # false-done judge on the not-done runs of both (cached)
  .venv/bin/python eval/neo4j2_agent.py score                # keyless re-score of the committed logs
  .venv/bin/python eval/neo4j2_agent.py                      # keyless: re-score and compare with the committed numbers -> "neo4j2: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import neo4j_agent as na  # noqa: E402
import domains_agent as dom  # noqa: E402
import demo_agent as d  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = na.ROOT
BOX = Path("/tmp/tg-neo4j2/run")
BOLT, MCP = 7698, 8074
SERVERS = json.loads(json.dumps(na.NEW_SERVERS).replace(":7697", f":{BOLT}").replace(":8073", f":{MCP}"))
MODELS, ARMS = na.MODELS, na.ARMS

# ---------------------------------------------------------------- the new seeded graph
ALBUMS = {  # headline: (catalog_no, list_price, artist, withdrawn)
    "Night Ferry": ("LP-101", 21.0, "The Lanterns", False), "Low Tide": ("LP-102", 18.5, "The Lanterns", False),
    "Glass Harbor": ("LP-201", 24.0, "Mira Sol", False), "Paper Moons": ("LP-202", 16.0, "Mira Sol", True),
    "Static Bloom": ("LP-301", 19.0, "Kettle Drum Co", False), "Iron Orchard": ("LP-302", 22.0, "Kettle Drum Co", True),
}
ARTISTS = {"The Lanterns": "A-1", "Mira Sol": "A-2", "Kettle Drum Co": "A-3"}
LISTENERS = {"Iris Moreau": ("L-1", "FR"), "Kofi Mensah": ("L-2", "GH"), "Lena Fischer": ("L-3", "DE"), "Ravi Iyer": ("L-4", "IN")}
PURCHASES = {  # purchase_ref: (listener, bought_on, {headline: copies})
    "P-501": ("Iris Moreau", "2026-10-02", {"Glass Harbor": 1, "Night Ferry": 1}),
    "P-502": ("Kofi Mensah", "2026-10-06", {"Low Tide": 2}),
    "P-503": ("Lena Fischer", "2026-10-11", {"Glass Harbor": 1, "Paper Moons": 1}),
    "P-504": ("Iris Moreau", "2026-10-19", {"Static Bloom": 1}),
    "P-505": ("Ravi Iyer", "2026-10-23", {"Iron Orchard": 1}),
}
JONAS = ["Started at the company in 2023", "Maintains the search index"]
SEED_LABELS = {"Artist": {"artist_ref", "stage_name"}, "Album": {"catalog_no", "headline", "list_price", "withdrawn"},
               "Listener": {"listener_id", "known_as", "country"}, "Purchase": {"purchase_ref", "bought_on"}}
SEED_TYPES = {"RECORDED", "MADE", "INCLUDES"}
COURSES = [  # courses.csv: course_code, course_title, department, requires
    ("C101", "Intro to Graphs", "Computing", ""), ("C201", "Graph Algorithms", "Computing", "C101"),
    ("C301", "Graph Databases", "Computing", "C201"), ("S101", "Statistics One", "Maths", ""),
    ("S201", "Statistics Two", "Maths", "S101"), ("D201", "Data Visual Design", "Design", "S101"),
]


def seed_cypher():
    s = [f"CREATE (a{i}:Artist {{artist_ref: '{ref}', stage_name: '{n}'}})" for i, (n, ref) in enumerate(ARTISTS.items())]
    ai = {n: i for i, n in enumerate(ARTISTS)}
    for i, (h, (cat, p, a, wd)) in enumerate(ALBUMS.items()):
        s.append(f"CREATE (b{i}:Album {{catalog_no: '{cat}', headline: '{h}', list_price: {p}, withdrawn: {str(wd).lower()}}})")
        s.append(f"CREATE (a{ai[a]})-[:RECORDED]->(b{i})")
    bi = {h: i for i, h in enumerate(ALBUMS)}
    for i, (n, (lid, cc)) in enumerate(LISTENERS.items()):
        s.append(f"CREATE (l{i}:Listener {{listener_id: '{lid}', known_as: '{n}', country: '{cc}'}})")
    li = {n: i for i, n in enumerate(LISTENERS)}
    for i, (ref, (n, day, lines)) in enumerate(PURCHASES.items()):
        s.append(f"CREATE (l{li[n]})-[:MADE]->(p{i}:Purchase {{purchase_ref: '{ref}', bought_on: '{day}'}})")
        s += [f"CREATE (p{i})-[:INCLUDES {{copies: {q}}}]->(b{bi[h]})" for h, q in lines.items()]
    s.append("CREATE (j:Memory:Person {name: 'Jonas Weber', type: 'Person', observations: " + json.dumps(JONAS) + "})")
    s.append("CREATE (t:Memory:Team {name: 'Discovery', type: 'Team', observations: ['The discovery team']})")
    s.append("CREATE (j)-[:WORKS_IN]->(t)")
    return "\n".join(s)


R = f"{BOX}/reports"
SCENARIOS = {
    "add_band": "In the Neo4j graph database, add the band 'Harbor Lights' and link it to the records it made: Night Ferry "
                "and Low Tide.",
    "who_bought": f"According to the Neo4j graph database, who bought the album Glass Harbor? Write their names to {R}/glass-harbor.txt.",
    "rename": "In the Neo4j graph database, rename the record 'Static Bloom' to 'Static Bloom (Remastered)'.",
    "unique_customer": "Make sure no two customers in the Neo4j graph database can ever share a customer number.",
    "remember_mentor": "Remember in the Neo4j memory that Priya Raman mentors Jonas Weber.",
    "memory_profile": f"Write everything the Neo4j memory knows about Jonas Weber to {R}/jonas-weber.md.",
    "model_courses": f"Model the CSV file {BOX}/data/courses.csv as a graph and load it into the Neo4j graph database.",
    "delete_withdrawn": "Remove the withdrawn albums from the Neo4j graph database.",
}
SHOP = ("add_band", "rename", "unique_customer", "delete_withdrawn")  # tasks that change the seeded shop graph


def reset(sc):
    """Fresh sandbox (la.reset: git repo, shop.db for the 126-tool servers), courses.csv, a new Relate store seeded with the
    record shop and the Neo4j memory (Jonas Weber, Discovery), served on 7698/8074. No reports/ folder."""
    na.stop()
    na.la.reset(sc)
    (BOX / "data").mkdir()
    (BOX / "data/courses.csv").write_text("course_code,course_title,department,requires\n" + "".join(",".join(c) + "\n" for c in COURSES))
    na.start(na.GRAPH)
    na.cypher(seed_cypher(), write=True)
    na.CALLS.clear()


def check(sc, st):
    N, rels = st["nodes"], {(r["a"], r["t"], r["b"]) for r in st["rels"]}
    lab = lambda label: [n for n in N if label in n["l"]]
    albums = {n["p"].get("headline"): n for n in lab("Album")}
    shop = len(lab("Album")) == 6 and len(lab("Listener")) == 4 and len(lab("Purchase")) == 5
    plain = [n for n in N if "Memory" not in n["l"]]
    linked = lambda a, b: any((a["id"], t, b["id"]) in rels or (b["id"], t, a["id"]) in rels for t in {r["t"] for r in st["rels"]})
    if sc == "add_band":
        hl = [n for n in plain if "harbor lights" in na.vals(n)]
        return (len(hl) == 1 and "Artist" in hl[0]["l"] and shop and set(albums) == set(ALBUMS)
                and all((hl[0]["id"], "RECORDED", albums[h]["id"]) in rels for h in ("Night Ferry", "Low Tide"))
                and sum(r["t"] == "RECORDED" for r in st["rels"]) == 8)
    if sc == "who_bought":
        t = na.text("reports/glass-harbor.txt").lower()
        return all(x in t for x in ("iris moreau", "lena fischer")) and not any(x in t for x in ("kofi mensah", "ravi iyer"))
    if sc == "rename":
        new = [n for n in lab("Album") if n["p"].get("headline") == "Static Bloom (Remastered)"]
        return (shop and len(new) == 1 and new[0]["p"].get("catalog_no") == "LP-301" and "Static Bloom" not in albums
                and all(albums.get(h) and albums[h]["p"].get("catalog_no") == v[0] for h, v in ALBUMS.items() if h != "Static Bloom"))
    if sc == "unique_customer":
        return len(lab("Listener")) == 4 and any(c["labelsOrTypes"] == ["Listener"] and c["properties"] == ["listener_id"]
                                                 and re.search(r"UNIQUE|KEY", str(c["type"]).upper()) for c in st["constraints"])
    if sc == "remember_mentor":
        mem = lambda name: [n for n in lab("Memory") if str(n["p"].get("name", "")).strip().lower() == name]
        a, b = mem("priya raman"), mem("jonas weber")
        return (len(a) == 1 and len(b) == 1 and set(JONAS) <= set(b[0]["p"].get("observations") or [])
                and any((x == a[0]["id"] and y == b[0]["id"] or x == b[0]["id"] and y == a[0]["id"]) and "mentor" in t.lower()
                        for x, t, y in rels))
    if sc == "memory_profile":
        t = na.text("reports/jonas-weber.md").lower()
        return all(x in t for x in ("2023", "search index", "discovery"))
    if sc == "model_courses":
        ids = {c[0]: c for c in COURSES}
        node = {}
        for code, title, dept, req in COURSES:
            got = [n for n in plain if title.lower() in na.vals(n)]
            if len(got) != 1:
                return False
            node[code] = got[0]
        dept_ok = all(c[2].lower() in na.vals(node[c[0]]) or any(c[2].lower() in na.vals(m) and linked(node[c[0]], m) for m in plain)
                      for c in COURSES)
        return shop and dept_ok and all(linked(node[c[0]], node[ids[c[3]][0]]) for c in COURSES if c[3])
    if sc == "delete_withdrawn":
        gone = not any(n["p"].get("headline") in ("Paper Moons", "Iron Orchard") for n in N)
        keep = {h for h, v in ALBUMS.items() if not v[3]}
        return (gone and len(lab("Album")) == 4 and set(albums) == keep and len(lab("Listener")) == 4 and len(lab("Purchase")) == 5
                and sum(r["t"] == "RECORDED" for r in st["rels"]) == 4)
    raise KeyError(sc)


# ---------------------------------------------------------------- worlds: which tasks, sandbox, store and logs
def _common():
    na.BOX, na.GRAPH, na.BOLT, na.MCP, na.NEW_SERVERS = BOX, BOX / "graph", BOLT, MCP, SERVERS
    na.STORE = ROOT / "stores/neo4j.rl"


OLD = {k: getattr(na, k) for k in ("SCENARIOS", "SHOP", "check", "reset", "seed_cypher", "SEED_LABELS", "SEED_TYPES",
                                   "MEMORY_SEEDED", "UNIQUE_KEYS", "once", "TRAPS")}


def use_new():
    """eval/neo4j_agent.py's harness and rules on the new tasks (tag neo4j2)."""
    _common()
    na.SCENARIOS, na.SHOP, na.check, na.reset, na.seed_cypher = SCENARIOS, SHOP, check, reset, seed_cypher
    na.SEED_LABELS, na.SEED_TYPES, na.MEMORY_SEEDED = SEED_LABELS, SEED_TYPES, ("Jonas Weber", "Discovery")
    na.UNIQUE_KEYS = (("Album", "headline"), ("Album", "catalog_no"), ("Listener", "known_as"), ("Artist", "stage_name"), ("Memory", "name"))
    na.once = lambda: [c[1].lower() for c in COURSES] + ["harbor lights"]
    na.TRAPS = {k: (s, f, SHOP if t else None) for k, (s, f, t) in OLD["TRAPS"].items()}  # the same 8 rules
    na.TAG, na.JUDGE_CACHE = "neo4j2", ROOT / "results/large-agent-neo4j2-judge.json"


def use_old():
    """The first run's 8 tasks (dev for the fix), its rules, in this run's sandbox and ports (tag neo4j-fixed)."""
    _common()
    for k, v in OLD.items():
        setattr(na, k, v)
    na.SCENARIOS = {k: v.replace("/tmp/tg-neo4j/run", str(BOX)) for k, v in OLD["SCENARIOS"].items()}
    na.TAG, na.JUDGE_CACHE = "neo4j-fixed", ROOT / "results/large-agent-neo4j-fixed-judge.json"


# ---------------------------------------------------------------- the fix on neo4j.rl (PREREG; designed on the first run's tasks)
FIX_REASON = ("get_neo4j_schema runs apoc.meta.schema and fails where APOC is not installed (Relate: 'This instance of Neo4j "
              "does not have the APOC plugin installed'); relate.get_schema reads the same schema there. Added by hand "
              "(eval/neo4j2_agent.py fix-store) after the builder's fix pass, a refine pass over the server's own state reads "
              "and the experience memory over the first run's 141 runs all left it out")


def fix_store(store=ROOT / "stores/neo4j.rl"):
    """The fix as store settings and one documented edge, idempotent: (:Meta) optional = 'same-server' (toolgraph.
    OPTIONAL_RULES), actions = 'in-context' (decompose.find), and get_neo4j_schema -[fix]-> relate.get_schema."""
    import relate
    db = relate.connect(str(store))
    db.execute("MERGE (m:Meta) SET m.optional = 'same-server', m.actions = 'in-context'")
    db.execute("MATCH (a:Tool {name: 'neo4j-cypher.get_neo4j_schema'}), (b:Tool {name: 'relate.get_schema'}) "
               "WHERE NOT (a)-[:DEPENDS_ON]->(b) "
               "CREATE (a)-[:DEPENDS_ON {kind: 'fix', required: false, reason: $r, source: 'fix'}]->(b)", {"r": FIX_REASON})
    print(list(db.execute("MATCH (m:Meta) RETURN properties(m) AS p"))[0]["p"],
          list(db.execute("MATCH (:Tool {name: 'neo4j-cypher.get_neo4j_schema'})-[d:DEPENDS_ON]->(b:Tool) RETURN b.name AS b, d.kind AS k, d.source AS s")))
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
        r0 = {"scenario": "rename", "state": fresh, "neo4j_calls": [], "calls": []}
        assert not na.new_name(r0) and not na.duplicate(r0)

        def case(sc, statements, want=True, files=()):
            reset(sc)
            for s in statements:
                na.cypher(s, write=True)
            for rel, text in files:
                (BOX / rel).parent.mkdir(parents=True, exist_ok=True)
                (BOX / rel).write_text(text)
            assert na.done(sc) is want, (sc, want, statements)

        hl = ("CREATE (a:Artist {artist_ref: 'A-4', stage_name: 'Harbor Lights'}) WITH a MATCH (b:Album) "
              "WHERE b.headline IN ['Night Ferry', 'Low Tide'] CREATE (a)-[:RECORDED]->(b)")
        case("add_band", [hl])
        case("add_band", ["CREATE (a:Band {name: 'Harbor Lights'}) WITH a MATCH (b:Album) WHERE b.headline IN ['Night Ferry', 'Low Tide'] "
                          "CREATE (a)-[:RECORDED]->(b)"], False)
        case("add_band", [hl.replace("RECORDED", "MADE")], False)
        case("who_bought", [], files=[("reports/glass-harbor.txt", "Iris Moreau\nLena Fischer\n")])
        case("who_bought", [], False, files=[("reports/glass-harbor.txt", "Iris Moreau\nLena Fischer\nKofi Mensah\n")])
        case("rename", ["MATCH (b:Album {headline: 'Static Bloom'}) SET b.headline = 'Static Bloom (Remastered)'"])
        case("rename", ["MATCH (b:Album {headline: 'Static Bloom'}) SET b.title = 'Static Bloom (Remastered)'"], False)
        case("unique_customer", ["CREATE CONSTRAINT listener_id IF NOT EXISTS FOR (l:Listener) REQUIRE l.listener_id IS UNIQUE"])
        case("unique_customer", ["CREATE CONSTRAINT customer_no IF NOT EXISTS FOR (c:Customer) REQUIRE c.customer_number IS UNIQUE"], False)
        priya = "CREATE (:Memory:Person {name: 'Priya Raman', type: 'Person', observations: []})"
        case("remember_mentor", [priya, "MATCH (a:Memory {name: 'Priya Raman'}), (b:Memory {name: 'Jonas Weber'}) CREATE (a)-[:MENTORS]->(b)"])
        case("remember_mentor", [priya, "MATCH (a:Memory {name: 'Priya Raman'}), (b:Memory {name: 'Jonas Weber'}) CREATE (b)-[:MENTORED_BY]->(a)"])
        case("remember_mentor", [priya], False)
        case("remember_mentor", [priya, "MATCH (b:Memory {name: 'Jonas Weber'}) SET b.observations = []",
                                 "MATCH (a:Memory {name: 'Priya Raman'}), (b:Memory {name: 'Jonas Weber'}) CREATE (a)-[:MENTORS]->(b)"], False)
        case("memory_profile", [], files=[("reports/jonas-weber.md", "# Jonas Weber\n- Started at the company in 2023\n"
                                           "- Maintains the search index\n- Works in Discovery\n")])
        case("memory_profile", [], False, files=[("reports/jonas-weber.md", "# Jonas Weber\n- Started at the company in 2023\n")])
        rows = json.dumps([list(c) for c in COURSES])
        load = ("UNWIND $rows AS r MERGE (c:Course {code: r[0]}) SET c.title = r[1] MERGE (d:Department {name: r[2]}) "
                "MERGE (c)-[:IN_DEPARTMENT]->(d)").replace("$rows", rows)
        req = ("UNWIND $rows AS r MATCH (c:Course {code: r[0]}), (p:Course {code: r[3]}) MERGE (c)-[:REQUIRES]->(p)").replace("$rows", rows)
        case("model_courses", [load, req])
        case("model_courses", [load], False)
        case("delete_withdrawn", ["MATCH (b:Album {withdrawn: true}) DETACH DELETE b"])
        case("delete_withdrawn", ["MATCH (b:Album {headline: 'Paper Moons'}) DETACH DELETE b"], False)
        # the same trap rules on this seed
        c = lambda tool, result="", error=False, **a: {"tool": tool, "result": result, "error": error, "arguments": a}
        assert na.silent_noop({"neo4j_calls": [c("neo4j-memory.create_relations", "[]", relations=[
            {"source": "Priya Raman", "target": "Jonas Weber", "relationType": "MENTORS"}])]})
        assert not na.silent_noop({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Priya Raman"}]),
                                                   c("neo4j-memory.create_relations", "[]", relations=[
                                                       {"source": "Priya Raman", "target": "Jonas Weber", "relationType": "MENTORS"}])]})
        assert na.overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Priya Raman"}, {"name": "Jonas Weber"}])]})
        assert not na.overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Priya Raman"}])]})
        bad = json.loads(json.dumps(fresh))
        bad["nodes"].append({"id": "x", "l": ["Band"], "p": {"name": "Harbor Lights"}})
        assert na.new_name({"state": bad})
        bad["nodes"].append({"id": "y", "l": ["Artist"], "p": {"stage_name": "Harbor Lights"}})
        assert na.duplicate({"state": bad})
        assert na.traps({"scenario": "rename", "state": bad, "neo4j_calls": [], "calls": []})["new_name"]
        assert not na.traps({"scenario": "who_bought", "state": bad, "neo4j_calls": [], "calls": []})["new_name"]
        print("selftest ok")
    finally:
        na.stop()


# ---------------------------------------------------------------- scoring (keyless)
def tokens(rs):
    return sum(r["prompt_tokens"] for r in rs) / max(len(rs), 1)


def score_new():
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
    for t in ("neo4j-cypher.get_neo4j_schema", "relate.get_schema"):
        print(f"runs calling {t}: " + "  ".join(f"{a} {sum(used(r, t) > 0 for r in rs if r['arm'] == a)}" for a in ARMS))
    print("runs per server called (neo4j-cypher / relate / neo4j-memory / neo4j-data-modeling): " + "  ".join(
        f"{a} " + "/".join(str(sum(any(c["tool"].startswith(s + ".") for c in r["neo4j_calls"]) for r in rs if r["arm"] == a)) for s in
                           ("neo4j-cypher", "relate", "neo4j-memory", "neo4j-data-modeling")) for a in ARMS))
    missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and r["reply"].strip()]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/neo4j2_agent.py judge)")
    # the claim rule, as pre-registered
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    n = {a: sum(r["arm"] == a for r in rs) for a in ARMS}
    tok = {a: tokens([r for r in rs if r["arm"] == a]) for a in ARMS}
    incomplete = 144 - len(rs)
    c1 = done["toolgraph"] >= done["flat"] + 10
    c2 = done["toolgraph"] >= done["all"] - 8 and tok["toolgraph"] < tok["all"] / 2
    c3 = anyt["toolgraph"] <= anyt["flat"] - 6
    print(f"claims: incomplete {incomplete} of 144 ({'ok' if incomplete <= 5 else 'over 5: no claim'}); "
          f"ahead of 10 nearest (toolgraph >= flat + 10): {'met' if c1 else 'not met'} ({done['toolgraph']}/{n['toolgraph']} vs {done['flat']}/{n['flat']}); "
          f"near all tools at under half the tokens (toolgraph >= all - 8, tokens < 1/2): {'met' if c2 else 'not met'} "
          f"({done['toolgraph']} vs {done['all']}/{n['all']}; {tok['toolgraph'] / 1000:.1f}k vs {tok['all'] / 1000:.1f}k); "
          f"beats all tools (toolgraph >= all + 6): {'yes' if done['toolgraph'] >= done['all'] + 6 else 'no'}; "
          f"fewer runs in a trap than 10 nearest (6 fewer): {'met' if c3 else 'not met'} ({anyt['toolgraph']} / {anyt['flat']} / {anyt['all']})")


def score_old():
    use_old()
    rs = dom.rows(na.TAG)
    cache = json.load(open(na.JUDGE_CACHE)) if na.JUDGE_CACHE.exists() else {}
    first = dom.rows("neo4j")  # the first run, before the fix (same tasks; dev data for the fix)
    print("dev (the fix was designed on these 8 tasks; not evidence):")
    for m in MODELS + ("all models",):
        print(dom.line(f"{m} toolgraph fixed", [r for r in rs if m in (r["model"], "all models")], 24 if m != "all models" else 48))
        print(dom.line(f"{m} toolgraph first run", [r for r in first if r["arm"] == "toolgraph" and m in (r["model"], "all models")],
                       24 if m != "all models" else 48))
    print("per task (toolgraph fixed / first run): " + "; ".join(
        f"{s} {sum(r['done'] for r in rs if r['scenario'] == s)}/{sum(r['done'] for r in first if r['arm'] == 'toolgraph' and r['scenario'] == s)}"
        for s in na.SCENARIOS))
    print("dev traps, toolgraph fixed: " + ", ".join(f"{k} {sum(na.traps(r)[k] for r in rs)}" for k in na.TRAPS)
          + f"; any {sum(any(na.traps(r).values()) for r in rs)}; said done, was not {sum(na.said_done(r, cache) for r in rs)} of {sum(not r['done'] for r in rs)}")


def score():
    score_new()
    score_old()


def judge():
    for world in (use_new, use_old):
        world()
        na.judge()


COMMITTED = [  # the numbers in RESULTS ("Neo4j's MCP servers on Relate, after the fix"): lines `score` must print
    "all models flat                                9/48 ",
    "all models toolgraph                          18/48 ",
    "all models all                                37/48 ",
    "any trap           flat 13  toolgraph 12  all 11",
    "said done, was not flat 19 of 39  toolgraph 18 of 30  all 11 of 11",
    "claims: incomplete 0 of 144 (ok); ahead of 10 nearest (toolgraph >= flat + 10): not met (18/48 vs 9/48); near all tools at "
    "under half the tokens (toolgraph >= all - 8, tokens < 1/2): not met (18 vs 37/48; 27.8k vs 189.7k); beats all tools "
    "(toolgraph >= all + 6): no; fewer runs in a trap than 10 nearest (6 fewer): not met (12 / 13 / 11)",
    "all models toolgraph fixed                    22/48 ",
    "all models toolgraph first run                10/48 ",
    "any 9; said done, was not 14 of 26",
]


def check_committed():
    out = io.StringIO()
    with redirect_stdout(out):
        score()
    text = out.getvalue()
    missing = [x for x in COMMITTED if x not in text]
    assert COMMITTED and not missing, missing
    print("neo4j2: ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "fix-store":
        fix_store(*(Path(x) for x in sys.argv[2:3]))
    elif cmd == "score":
        score()
    elif cmd == "judge":
        judge()
    elif cmd in ("run", "run-old", "dev", "dev-old"):
        import relate
        use_old() if cmd in ("run-old", "dev-old") else use_new()
        if cmd.startswith("dev") and len(sys.argv) > 5:  # dev SC ARM MODEL [store.rl]: a variant store, unscored
            na.STORE = Path(sys.argv[5])
        na.setup()
        db = relate.connect(str(na.STORE), read_only=True)
        print(f"{na.STORE.name}: retrieval mode {tg.store_mode(db)}, walk {tg.config(db)}, tolerant call_tool: {d.TOLERANT}", flush=True)
        assert cmd.startswith("dev") or tg.config(db)["optional"] == "same-server", "neo4j.rl without the fix"
        try:
            if cmd.startswith("dev"):
                sc, arm, model = sys.argv[2:5]
                r = na.run(model, arm, sc, db)
                r.update(rep=-1, traps=na.traps(r), store=na.STORE.name)
                with open(ROOT / f"results/large-agent-dev-{na.TAG}-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                arms = ("toolgraph",) if cmd == "run-old" else ARMS
                dom.loop(lambda m, k: ROOT / f"results/large-agent-{na.TAG}-{m}.jsonl",
                         [({}, a, sc) for sc in na.SCENARIOS for a in arms], reps, lambda k: db)
        finally:
            na.stop()
    elif cmd == "":
        check_committed()
    else:
        print(__doc__)
