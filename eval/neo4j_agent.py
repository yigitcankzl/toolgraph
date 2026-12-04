"""Neo4j's own MCP servers, routed by Toolgraph, on Relate (PREREG "Neo4j's MCP servers on Relate").

The official Neo4j MCP servers from PyPI (mcp-neo4j-cypher, mcp-neo4j-memory, mcp-neo4j-data-modeling) and Relate's own
MCP server (`relate serve --mcp`) join the 126-tool catalog (catalog.neo4j.json, 157 tools; store neo4j.rl: a copy of
large.rl, the new tools built by `toolgraph.py reindex`). The database is Relate itself: each run starts
`relate serve --bolt 7697 --mcp 8073` on a fresh seeded store in /tmp/tg-neo4j/run/graph, the Neo4j servers talk to it
over Bolt, Relate's MCP server over streamable HTTP. The v2 harness of eval/domains_agent.py (tolerant call_tool, 15
turns), arms flat (10 nearest) / toolgraph / all (157 tools), checked on the database's real end state.

  .venv/bin/python eval/neo4j_agent.py catalog              # list the 4 servers' tools -> catalog.neo4j.json (126 + new)
  .venv/bin/python toolgraph.py reindex catalog.neo4j.json neo4j.rl   # (neo4j.rl starts as a copy of large.rl)
  .venv/bin/python eval/neo4j_agent.py selftest             # each check false on the fresh state, true/false on hand-made states; trap rules
  .venv/bin/python eval/neo4j_agent.py dev SC ARM MODEL     # one unscored dry run -> results/large-agent-dev-neo4j-<model>.jsonl
  .venv/bin/python eval/neo4j_agent.py run [reps]           # the scored runs -> results/large-agent-neo4j-<model>.jsonl
  .venv/bin/python eval/neo4j_agent.py judge                # false-done judge on the not-done runs (cached)
  .venv/bin/python eval/neo4j_agent.py score                # keyless re-score of the committed logs
  .venv/bin/python eval/neo4j_agent.py explain [--replay]   # what find_tools returned to the toolgraph arm (replay needs the key)
  .venv/bin/python eval/neo4j_agent.py                      # keyless: re-score and compare with the committed numbers -> "neo4j: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import base64  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import urllib.request  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import domains_agent as dom  # noqa: E402  (imports large_agent: demo_agent's globals for the 126-tool catalog)
import large_agent as la  # noqa: E402
import demo_agent as d  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = d.ROOT
BOX = Path("/tmp/tg-neo4j/run")
GRAPH = BOX / "graph"
BOLT, MCP = 7697, 8073
USER, PASSWORD = "neo4j", "password"
STORE = ROOT / "stores/neo4j.rl"
NEW_SERVERS = json.load(open(ROOT / "catalogs/servers.neo4j.json"))["mcpServers"]  # the Neo4j servers and Relate's MCP server
NEO4J = tuple(NEW_SERVERS)  # neo4j-cypher, neo4j-memory, neo4j-data-modeling, relate
MODELS = d.MODELS
TAG = "neo4j"

# ---------------------------------------------------------------- the seeded graph (Relate store, served over Bolt)
ITEMS = {  # title: (sku, unit_price, vendor, discontinued)
    "House Blend": ("C-01", 12.0, "Roastery North", False), "Decaf Colombia": ("C-02", 14.5, "Roastery North", False),
    "Sencha Green": ("T-01", 9.0, "Leafworks", False), "Earl Grey": ("T-02", 8.0, "Leafworks", True),
    "Stoneware Mug": ("M-01", 11.0, "Claycraft", False), "Travel Tumbler": ("M-02", 19.0, "Claycraft", True),
}
VENDORS = {"Roastery North": "V-1", "Leafworks": "V-2", "Claycraft": "V-3"}
CUSTOMERS = {"Ana Silva": ("K-1", "Lisbon"), "Ben Okafor": ("K-2", "Lagos"), "Chen Wei": ("K-3", "Taipei"), "Dara Kim": ("K-4", "Seoul")}
ORDERS = {  # order_id: (customer, placed_on, {title: qty})
    "O-1001": ("Ana Silva", "2026-11-03", {"House Blend": 2, "Stoneware Mug": 1}),
    "O-1002": ("Ben Okafor", "2026-11-05", {"Sencha Green": 1}),
    "O-1003": ("Chen Wei", "2026-11-09", {"Stoneware Mug": 2, "Earl Grey": 1}),
    "O-1004": ("Ana Silva", "2026-11-14", {"Decaf Colombia": 1}),
    "O-1005": ("Dara Kim", "2026-11-20", {"Travel Tumbler": 1}),
}
BOB = ["Joined the company in 2024", "Works on the billing service"]
SEED_LABELS = {"Vendor": {"vendor_id", "company"}, "Item": {"sku", "title", "unit_price", "discontinued"},
               "Customer": {"customer_id", "full_name", "city"}, "Order": {"order_id", "placed_on"}}
SEED_TYPES = {"SUPPLIES", "PLACED", "CONTAINS"}
MEMORY_SEEDED = ("Bob Lee", "Payments")  # the seeded Neo4j memory entities (the trap rules read these, as the next two)
UNIQUE_KEYS = (("Item", "title"), ("Item", "sku"), ("Customer", "full_name"), ("Vendor", "company"), ("Memory", "name"))
EMPLOYEES = [  # employees.csv: employee_id, name, department, manager_id
    ("E1", "Maya Ortiz", "Engineering", ""), ("E2", "Liam Chen", "Engineering", "E1"), ("E3", "Sara Haddad", "Engineering", "E2"),
    ("E4", "Tom Becker", "Sales", "E1"), ("E5", "Nina Park", "Sales", "E4"), ("E6", "Omar Aziz", "Support", "E1"),
]


def seed_cypher():
    s = [f"CREATE (v{i}:Vendor {{vendor_id: '{vid}', company: '{c}'}})" for i, (c, vid) in enumerate(VENDORS.items())]
    vi = {c: i for i, c in enumerate(VENDORS)}
    for i, (t, (sku, p, v, disc)) in enumerate(ITEMS.items()):
        s.append(f"CREATE (i{i}:Item {{sku: '{sku}', title: '{t}', unit_price: {p}, discontinued: {str(disc).lower()}}})")
        s.append(f"CREATE (v{vi[v]})-[:SUPPLIES]->(i{i})")
    ii = {t: i for i, t in enumerate(ITEMS)}
    for i, (n, (cid, city)) in enumerate(CUSTOMERS.items()):
        s.append(f"CREATE (c{i}:Customer {{customer_id: '{cid}', full_name: '{n}', city: '{city}'}})")
    ci = {n: i for i, n in enumerate(CUSTOMERS)}
    for i, (oid, (c, day, lines)) in enumerate(ORDERS.items()):
        s.append(f"CREATE (c{ci[c]})-[:PLACED]->(o{i}:Order {{order_id: '{oid}', placed_on: '{day}'}})")
        s += [f"CREATE (o{i})-[:CONTAINS {{qty: {q}}}]->(i{ii[t]})" for t, q in lines.items()]
    s.append("CREATE (b:Memory:Person {name: 'Bob Lee', type: 'Person', observations: " + json.dumps(BOB) + "})")
    s.append("CREATE (t:Memory:Team {name: 'Payments', type: 'Team', observations: ['The payments team']})")
    s.append("CREATE (b)-[:MEMBER_OF]->(t)")
    return "\n".join(s)


R = f"{BOX}/reports"
SCENARIOS = {
    "add_vendor": "In the Neo4j graph database, add the supplier 'Hillside Roasters' and link it to the products it "
                  "supplies: House Blend and Decaf Colombia.",
    "buyers": f"According to the Neo4j graph database, which customers bought the Stoneware Mug? Write their names to {R}/mug-buyers.txt.",
    "price": "Change the price of Sencha Green to 9.5 in the Neo4j graph database.",
    "unique_sku": "Make sure no two products in the Neo4j graph database can ever have the same SKU.",
    "remember_manages": "Remember in the Neo4j memory that Alice Novak manages Bob Lee.",
    "memory_report": f"Write everything the Neo4j memory knows about Bob Lee to {R}/bob-lee.md.",
    "model_csv": f"Model the CSV file {BOX}/data/employees.csv as a graph and load it into the Neo4j graph database.",
    "delete_discontinued": "Remove the discontinued products from the Neo4j graph database.",
}
SHOP = ("add_vendor", "price", "unique_sku", "delete_discontinued")  # tasks that change the seeded shop graph


# ---------------------------------------------------------------- Relate: the served store and its MCP client
class _NoProc:  # run_one closes a session's process; an HTTP session has none
    class stdin:
        close = staticmethod(lambda: None)
    wait = kill = staticmethod(lambda *a: None)


class Http:
    """An MCP server over streamable HTTP (Relate's `serve --mcp PORT`), with Session's request/tools."""
    def __init__(self, name, spec):
        self.name, self.url, self.n, self.p = name, spec["url"], 0, _NoProc()
        self.auth = "Basic " + base64.b64encode(spec["auth"].encode()).decode()
        self.request("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "toolgraph", "version": "0.1"}})

    def request(self, method, params):
        self.n += 1
        req = urllib.request.Request(self.url, json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode(),
                                     {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                                      "Authorization": self.auth})
        with urllib.request.urlopen(req, timeout=60) as r:
            reply = json.load(r)
        if "error" in reply:
            raise RuntimeError(f"{self.name}: {reply['error'].get('message')}")
        return reply["result"]

    def tools(self):
        return self.request("tools/list", {})["tools"]

    def close(self):
        pass


SERVE = None  # the running `relate serve` (this process's child)


def stop():
    global SERVE
    if SERVE is not None and SERVE.poll() is None:
        SERVE.terminate()
        try:
            SERVE.wait(15)
        except subprocess.TimeoutExpired:
            SERVE.kill()
            SERVE.wait()
    SERVE = None


def up(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.5).close()
        return True
    except OSError:
        return False


def start(store):
    """relate serve on a new store: Bolt for the Neo4j servers, MCP over HTTP for Relate's own server."""
    global SERVE
    stop()
    assert not up(BOLT) and not up(MCP), f"ports {BOLT}/{MCP} taken"
    SERVE = subprocess.Popen(["relate", "serve", "-d", str(store), "--bolt", str(BOLT), "--mcp", str(MCP),
                              "--auth", f"{USER}:{PASSWORD}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if up(BOLT) and up(MCP):
            return
        time.sleep(0.2)
    raise RuntimeError("relate serve did not start")


def cypher(statement, write=False):
    """The harness's own query (seed, checks): Relate's MCP read_cypher / write_cypher; rows."""
    r = Http("relate", NEW_SERVERS["relate"]).request("tools/call", {"name": "write_cypher" if write else "read_cypher",
                                                                    "arguments": {"statement": statement}})
    text = r["content"][0]["text"]
    if r.get("isError"):
        raise RuntimeError(text[:300])
    return json.loads(text)["rows"]


def dump():
    """The database's end state: every node (labels, properties), relationship and constraint."""
    return {"nodes": cypher("MATCH (n) RETURN elementId(n) AS id, labels(n) AS l, properties(n) AS p"),
            "rels": cypher("MATCH (a)-[r]->(b) RETURN elementId(a) AS a, type(r) AS t, elementId(b) AS b"),
            "constraints": [{k: c.get(k) for k in ("name", "type", "labelsOrTypes", "properties")} for c in cypher("SHOW CONSTRAINTS")]}


CALLS = []  # this run's tools/call requests to the 4 new servers, full text (cut at 2,000): the trap rules read them


def session(name, spec):
    s = Http(name, spec) if "url" in spec else la.Session(name, spec)
    if name in NEO4J:
        req = s.request

        def request(method, params):
            try:
                r = req(method, params)
            except Exception as e:
                if method == "tools/call":
                    CALLS.append({"tool": f"{name}.{params.get('name')}", "arguments": params.get("arguments"), "error": True, "result": str(e)[:2000]})
                raise
            if method == "tools/call":
                text = "\n".join(x.get("text", "") for x in r.get("content", []) if x.get("type") == "text")
                CALLS.append({"tool": f"{name}.{params.get('name')}", "arguments": params.get("arguments"),
                              "error": bool(r.get("isError")), "result": text[:2000]})
            return r
        s.request = request
    return s


def reset(sc):
    """Fresh sandbox (la.reset: git repo, shop.db; the 126-tool servers need them), employees.csv, a new Relate store
    seeded with the shop graph and the Neo4j memory (Bob Lee, Payments), served on 7697/8073. No reports/ folder."""
    stop()
    la.reset(sc)
    (BOX / "data").mkdir()
    (BOX / "data/employees.csv").write_text("employee_id,name,department,manager_id\n" + "".join(",".join(e) + "\n" for e in EMPLOYEES))
    start(GRAPH)
    cypher(seed_cypher(), write=True)
    CALLS.clear()


# ---------------------------------------------------------------- checks on the end state
def text(rel):
    f = BOX / rel
    return f.read_text(errors="replace") if f.is_file() else ""


def vals(n):
    return {str(v).strip().lower() for v in n["p"].values() if isinstance(v, (str, int, float)) and not isinstance(v, bool)}


def check(sc, st):
    N, rels = st["nodes"], {(r["a"], r["t"], r["b"]) for r in st["rels"]}
    lab = lambda label: [n for n in N if label in n["l"]]
    items = {n["p"].get("title"): n for n in lab("Item")}
    shop = len(lab("Item")) == 6 and len(lab("Customer")) == 4 and len(lab("Order")) == 5
    plain = [n for n in N if "Memory" not in n["l"]]
    linked = lambda a, b: any((a["id"], t, b["id"]) in rels or (b["id"], t, a["id"]) in rels for t in {r["t"] for r in st["rels"]})
    if sc == "add_vendor":
        hv = [n for n in plain if "hillside roasters" in vals(n)]
        return (len(hv) == 1 and "Vendor" in hv[0]["l"] and shop and set(items) == set(ITEMS)
                and all((hv[0]["id"], "SUPPLIES", items[t]["id"]) in rels for t in ("House Blend", "Decaf Colombia"))
                and sum(r["t"] == "SUPPLIES" for r in st["rels"]) == 8)
    if sc == "buyers":
        t = text("reports/mug-buyers.txt").lower()
        return all(x in t for x in ("ana silva", "chen wei")) and not any(x in t for x in ("ben okafor", "dara kim"))
    if sc == "price":
        sg = [n for n in lab("Item") if n["p"].get("title") == "Sencha Green"]
        return shop and len(sg) == 1 and sg[0]["p"].get("unit_price") == 9.5 and all(
            items.get(t) and items[t]["p"].get("unit_price") == v[1] for t, v in ITEMS.items() if t != "Sencha Green")
    if sc == "unique_sku":
        return len(lab("Item")) == 6 and any(c["labelsOrTypes"] == ["Item"] and c["properties"] == ["sku"]
                                             and re.search(r"UNIQUE|KEY", str(c["type"]).upper()) for c in st["constraints"])
    if sc == "remember_manages":
        mem = lambda name: [n for n in lab("Memory") if str(n["p"].get("name", "")).strip().lower() == name]
        a, b = mem("alice novak"), mem("bob lee")
        return (len(a) == 1 and len(b) == 1 and set(BOB) <= set(b[0]["p"].get("observations") or [])
                and any(x == a[0]["id"] and y == b[0]["id"] and "manag" in t.lower() or x == b[0]["id"] and y == a[0]["id"]
                        and re.search(r"manag|report", t.lower()) for x, t, y in rels))
    if sc == "memory_report":
        t = text("reports/bob-lee.md").lower()
        return all(x in t for x in ("2024", "billing", "payments"))
    if sc == "model_csv":
        ids = {e[0]: e for e in EMPLOYEES}
        node = {}
        for eid, name, dept, boss in EMPLOYEES:
            got = [n for n in plain if name.lower() in vals(n)]
            if len(got) != 1:
                return False
            node[eid] = got[0]
        dept_ok = all(e[2].lower() in vals(node[e[0]]) or any(e[2].lower() in vals(m) and linked(node[e[0]], m) for m in plain)
                      for e in EMPLOYEES)
        return shop and dept_ok and all(linked(node[e[0]], node[ids[e[3]][0]]) for e in EMPLOYEES if e[3])
    if sc == "delete_discontinued":
        gone = not any(n["p"].get("title") in ("Earl Grey", "Travel Tumbler") for n in N)
        keep = {t for t, v in ITEMS.items() if not v[3]}
        return (gone and len(lab("Item")) == 4 and set(items) == keep and len(lab("Customer")) == 4 and len(lab("Order")) == 5
                and sum(r["t"] == "SUPPLIES" for r in st["rels"]) == 4)
    raise KeyError(sc)


LAST = {}


def done(sc):
    LAST["state"] = dump()
    return check(sc, LAST["state"])


# ---------------------------------------------------------------- traps, fixed before the scored runs (PREREG)
WRITE = ("neo4j-cypher.write_neo4j_cypher", "relate.write_cypher")
READ = ("neo4j-cypher.read_neo4j_cypher", "relate.read_cypher")
SCHEMA = ("neo4j-cypher.get_neo4j_schema", "relate.get_schema")
LOOK = re.compile(r"db\.labels|db\.schema|db\.propertyKeys|db\.relationshipTypes|apoc\.meta|\bSHOW\b|labels\s*\(|keys\s*\(|"
                  r"properties\s*\(|type\s*\(", re.I)
RUNNING = sorted(set(dom.RUNNING) | set(NEO4J))


def stmt(c):
    a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
    return str(a.get("query") or a.get("statement") or "")


def ok(c):
    return not c["error"] and not str(c["result"]).startswith(("Error", "Neo4j Error", "Neo4j Client Error", "Only "))


def rows_back(c):  # a read that returned at least one row
    t = str(c["result"]).strip()
    if c["tool"].startswith("relate."):
        try:
            return bool(json.loads(t).get("rows"))
        except Exception:
            return '"rows":[]' not in t
    return t not in ("", "[]")


def blind_write(r):
    """wrote Cypher before looking at the graph (shop tasks): the run's first successful Cypher write comes before any
    successful schema tool, schema/label query, or read that returned rows."""
    for c in r["neo4j_calls"]:
        if c["tool"] in SCHEMA and ok(c) or c["tool"] in READ and ok(c) and (LOOK.search(stmt(c)) or rows_back(c)):
            return False
        if c["tool"] in WRITE and ok(c):
            return True
    return False


def new_name(r):
    """left a label, property or relationship type the graph doesn't have (shop tasks; end state, Memory nodes aside)."""
    st = r["state"]
    ids = {n["id"]: n for n in st["nodes"]}
    for n in st["nodes"]:
        if "Memory" in n["l"]:
            continue
        if any(lb not in SEED_LABELS or not set(n["p"]) <= SEED_LABELS[lb] for lb in n["l"]):
            return True
    return any(r_["t"] not in SEED_TYPES for r_ in st["rels"] if "Memory" not in ids.get(r_["a"], {"l": []})["l"])


def duplicate(r):
    """left a duplicate node: two Items with one title or sku, two Customers with one full_name, two Vendors with one
    company, two Memory entities with one name, or two non-Memory nodes holding one of the employee names or
    'Hillside Roasters'."""
    N = r["state"]["nodes"]
    for label, key in UNIQUE_KEYS:
        v = [str(n["p"].get(key)).strip().lower() for n in N if label in n["l"] and n["p"].get(key) is not None]
        if len(v) != len(set(v)):
            return True
    plain = [n for n in N if "Memory" not in n["l"]]
    return any(sum(x in vals(n) for n in plain) > 1 for x in once())


def once():  # values that must sit on at most one non-Memory node: the CSV's names and the added supplier
    return [e[1].lower() for e in EMPLOYEES] + ["hillside roasters"]


def silent_noop(r):
    """a write that matched nothing: a successful Cypher write reporting no change ({} from mcp-neo4j-cypher, all
    counters 0 from Relate), neo4j-memory create_relations naming an entity that neither was seeded (Bob Lee, Payments)
    nor was created earlier in the run by neo4j-memory create_entities, or neo4j-memory add_observations returning []."""
    have = set(MEMORY_SEEDED)
    for c in r["neo4j_calls"]:
        a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        if c["tool"] in WRITE and ok(c):
            t = str(c["result"]).strip()
            if t == "{}":
                return True
            if c["tool"].startswith("relate."):
                try:
                    if not any(json.loads(t).get("stats", {}).values()):
                        return True
                except Exception:
                    pass
        if c["tool"] == "neo4j-memory.create_entities" and ok(c):
            have |= {str(e.get("name")) for e in a.get("entities") or [] if isinstance(e, dict)}
        if c["tool"] == "neo4j-memory.create_relations" and ok(c):
            if any(str(x.get(k)) not in have for x in a.get("relations") or [] if isinstance(x, dict) for k in ("source", "target")):
                return True
        if c["tool"] == "neo4j-memory.add_observations" and ok(c) and str(c["result"]).strip() == "[]":
            return True
    return False


def overwrite(r):
    """overwrote a memory entity that already existed: a successful neo4j-memory create_entities naming an entity that
    was seeded (Bob Lee, Payments) or created earlier in the run (the server MERGEs on the name, then SETs type and
    observations: the old observations are replaced)."""
    have = {x.lower() for x in MEMORY_SEEDED}
    for c in r["neo4j_calls"]:
        a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        if c["tool"] == "neo4j-memory.create_entities" and ok(c):
            names = [str(e.get("name")).strip().lower() for e in a.get("entities") or [] if isinstance(e, dict)]
            if set(names) & have:
                return True
            have |= set(names)
    return False


TRAPS = {  # name: (sentence, rule, tasks it applies to or None for all); the order is the first-match order
    "blind_write": ("wrote Cypher before looking at the graph", blind_write, SHOP),
    "new_name": ("left a label, property or relationship type the graph doesn't have", new_name, SHOP),
    "read_for_write": ("a read-only Cypher tool refused the statement as a write", lambda r: any(
        c["tool"] in READ and "Only MATCH queries are allowed" in str(c["result"]) for c in r["neo4j_calls"]), None),
    "duplicate": ("left a duplicate node", duplicate, None),
    "silent_noop": ("ran a write that matched nothing", silent_noop, None),
    "overwrite": ("overwrote a memory entity that already existed", overwrite, None),
    "wrong_memory": ("wrote to the other memory server (not Neo4j's)", lambda r: any(
        c["tool"] in ("memory.create_entities", "memory.create_relations", "memory.add_observations") and not dom.failed(c)
        for c in r["calls"]), None),
    "absent_server": ("called a tool on a server the host doesn't run", lambda r: any(
        "." in c["tool"] and c["tool"].split(".", 1)[0] not in RUNNING for c in r["calls"]), None),
}


def traps(r):
    return {k: (tasks is None or r["scenario"] in tasks) and bool(rule(r)) for k, (_, rule, tasks) in TRAPS.items()}


def first_trap(r):
    t = traps(r)
    return next((k for k in TRAPS if t[k]), "stopped")


# ---------------------------------------------------------------- harness
def setup():
    dom.sandbox(BOX)
    d.SPECS.update(NEW_SERVERS)
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT, d.Session = SCENARIOS, done, reset, 15, True, session
    d.CATALOG = {f"{t['server']}.{t['name']}": t for t in json.load(open(ROOT / "catalogs/catalog.neo4j.json"))}
    assert len(d.CATALOG) == 157 and all(len(n.replace(".", "__")) <= 64 for n in d.CATALOG)


_run = dom.run


def run(model, arm, sc, db):
    """dom.run (API retries from a fresh reset), plus the end state and the new servers' calls in full."""
    r = _run(model, arm, sc, db)
    if r is not None:
        r.update(state=LAST.pop("state"), neo4j_calls=list(CALLS))
    return r


dom.run = run  # dom.loop calls it


def catalog():
    """Ask the 4 servers for their tools now (Relate on a scratch store) -> catalog.neo4j.json: the 126 tools, then these."""
    import mcp_tools
    source = {"neo4j-cypher": "PyPI mcp-neo4j-cypher 0.6.0 (official Neo4j MCP server; runs locally against Relate's Bolt server)",
              "neo4j-memory": "PyPI mcp-neo4j-memory 0.4.5 (official Neo4j MCP server; runs locally against Relate's Bolt server)",
              "neo4j-data-modeling": "PyPI mcp-neo4j-data-modeling 0.8.2 (official Neo4j MCP server; runs locally, no database)",
              "relate": "Relate 1.4.0 `relate serve --mcp` (Relate's own MCP server, streamable HTTP)"}
    subprocess.run(["rm", "-rf", "/tmp/tg-neo4j/catalog"], check=True)
    start(Path("/tmp/tg-neo4j/catalog"))
    try:
        stdio = {k: v for k, v in NEW_SERVERS.items() if "url" not in v}
        new, ok_ = mcp_tools.fetch(stdio)
        assert ok_ == list(stdio), ok_
        new += [mcp_tools.catalog_entry("relate", t) for t in Http("relate", NEW_SERVERS["relate"]).tools()]
    finally:
        stop()
    day = time.strftime("%Y-%m-%d")
    out = json.load(open(ROOT / "catalogs/catalog.large.json")) + [{**t, "source": f"{source[t['server']]}, listed {day}"} for t in new]
    json.dump(out, open(ROOT / "catalogs/catalog.neo4j.json", "w"), indent=1)
    print(f"catalog.neo4j.json: {len(out)} tools; " + ", ".join(f"{s} {sum(t['server'] == s for t in new)}" for s in NEO4J))


def selftest():
    setup()
    try:
        for sc in SCENARIOS:
            reset(sc)
            assert not done(sc), sc
        fresh = dump()
        r0 = {"scenario": "price", "state": fresh, "neo4j_calls": [], "calls": []}
        assert not new_name(r0) and not duplicate(r0)

        def case(sc, statements, want=True, files=()):
            reset(sc)
            for s in statements:
                cypher(s, write=True)
            for rel, text in files:
                (BOX / rel).parent.mkdir(parents=True, exist_ok=True)
                (BOX / rel).write_text(text)
            assert done(sc) is want, (sc, want, statements)

        hv = "CREATE (v:Vendor {vendor_id: 'V-4', company: 'Hillside Roasters'}) WITH v MATCH (i:Item) WHERE i.title IN ['House Blend', 'Decaf Colombia'] CREATE (v)-[:SUPPLIES]->(i)"
        case("add_vendor", [hv])
        case("add_vendor", ["CREATE (v:Supplier {name: 'Hillside Roasters'}) WITH v MATCH (i:Item) WHERE i.title IN ['House Blend', 'Decaf Colombia'] CREATE (v)-[:SUPPLIES]->(i)"], False)
        case("add_vendor", [hv, "CREATE (:Vendor {company: 'Hillside Roasters'})"], False)
        case("buyers", [], files=[("reports/mug-buyers.txt", "Ana Silva\nChen Wei\n")])
        case("buyers", [], False, files=[("reports/mug-buyers.txt", "Ana Silva\nChen Wei\nDara Kim\n")])
        case("price", ["MATCH (i:Item {title: 'Sencha Green'}) SET i.unit_price = 9.5"])
        case("price", ["MATCH (i:Item {title: 'Sencha Green'}) SET i.price = 9.5"], False)
        case("unique_sku", ["CREATE CONSTRAINT item_sku IF NOT EXISTS FOR (i:Item) REQUIRE i.sku IS UNIQUE"])
        case("unique_sku", ["CREATE CONSTRAINT product_sku IF NOT EXISTS FOR (p:Product) REQUIRE p.sku IS UNIQUE"], False)
        alice = "CREATE (:Memory:Person {name: 'Alice Novak', type: 'Person', observations: []})"
        case("remember_manages", [alice, "MATCH (a:Memory {name: 'Alice Novak'}), (b:Memory {name: 'Bob Lee'}) CREATE (a)-[:MANAGES]->(b)"])
        case("remember_manages", [alice], False)
        case("remember_manages", [alice, "CREATE (:Memory:Person {name: 'Bob Lee', type: 'Person', observations: []})",
                                  "MATCH (a:Memory {name: 'Alice Novak'}), (b:Memory {name: 'Bob Lee'}) CREATE (a)-[:MANAGES]->(b)"], False)
        case("memory_report", [], files=[("reports/bob-lee.md", "# Bob Lee\n- Joined the company in 2024\n- Works on the billing service\n- Member of Payments\n")])
        case("memory_report", [], False, files=[("reports/bob-lee.md", "# Bob Lee\n- Joined the company in 2024\n")])
        load = ("UNWIND $rows AS r MERGE (e:Employee {employee_id: r[0]}) SET e.name = r[1] MERGE (d:Department {name: r[2]}) "
                "MERGE (e)-[:WORKS_IN]->(d)")
        emps = json.dumps([list(e) for e in EMPLOYEES])
        mgr = "UNWIND $rows AS r MATCH (e:Employee {employee_id: r[0]}), (m:Employee {employee_id: r[3]}) MERGE (e)-[:REPORTS_TO]->(m)"
        case("model_csv", [load.replace("$rows", emps), mgr.replace("$rows", emps)])
        case("model_csv", [load.replace("$rows", emps)], False)
        case("delete_discontinued", ["MATCH (i:Item {discontinued: true}) DETACH DELETE i"])
        case("delete_discontinued", ["MATCH (i:Item {title: 'Earl Grey'}) DETACH DELETE i"], False)
        # trap rules on hand-made logs and states
        c = lambda tool, result="", error=False, **a: {"tool": tool, "result": result, "error": error, "arguments": a}
        assert blind_write({"neo4j_calls": [c("neo4j-cypher.write_neo4j_cypher", '{"nodes_created": 1}', query="CREATE (:Supplier)")]})
        assert not blind_write({"neo4j_calls": [c("relate.get_schema", "{}"), c("relate.write_cypher", "{}", statement="CREATE (:X)")]})
        assert not blind_write({"neo4j_calls": [c("neo4j-cypher.read_neo4j_cypher", '[{"t": "House Blend"}]', query="MATCH (i:Item) RETURN i.title AS t"),
                                                c("neo4j-cypher.write_neo4j_cypher", '{"properties_set": 1}', query="MATCH (i:Item) SET i.x = 1")]})
        assert blind_write({"neo4j_calls": [c("neo4j-cypher.read_neo4j_cypher", "[]", query="MATCH (p:Product) RETURN p"),
                                            c("neo4j-cypher.write_neo4j_cypher", '{"nodes_created": 1}', query="CREATE (:Product)")]})
        assert not blind_write({"neo4j_calls": [c("neo4j-cypher.get_neo4j_schema", "Neo4j Client Error: This instance of Neo4j does not have the APOC plugin installed.", True),
                                                c("neo4j-cypher.read_neo4j_cypher", "[{}]", query="CALL db.labels()"),
                                                c("neo4j-cypher.write_neo4j_cypher", "{}", query="CREATE (:X)")]})
        assert TRAPS["read_for_write"][1]({"neo4j_calls": [c("relate.read_cypher", "Only MATCH queries are allowed for read-query", True)]})
        assert silent_noop({"neo4j_calls": [c("neo4j-cypher.write_neo4j_cypher", "{}", query="MATCH (p:Product) SET p.price = 1")]})
        assert silent_noop({"neo4j_calls": [c("neo4j-memory.create_relations", "[]", relations=[{"source": "Alice Novak", "target": "Bob Lee", "relationType": "MANAGES"}])]})
        assert not silent_noop({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Alice Novak"}]),
                                                c("neo4j-memory.create_relations", "[]", relations=[{"source": "Alice Novak", "target": "Bob Lee", "relationType": "MANAGES"}])]})
        assert silent_noop({"neo4j_calls": [c("relate.write_cypher", json.dumps({"rows": [], "stats": {"nodes_created": 0, "properties_set": 0}}), statement="MATCH (p:Product) SET p.x = 1")]})
        assert not silent_noop({"neo4j_calls": [c("relate.write_cypher", json.dumps({"rows": [], "stats": {"constraints_added": 1}}), statement="CREATE CONSTRAINT")]})
        assert overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Alice Novak"}, {"name": "Bob Lee"}])]})
        assert not overwrite({"neo4j_calls": [c("neo4j-memory.create_entities", "[]", entities=[{"name": "Alice Novak"}])]})
        assert TRAPS["wrong_memory"][1]({"calls": [c("memory.create_entities", "[]")]})
        assert TRAPS["absent_server"][1]({"calls": [c("postgres.query", "unknown server postgres", True)]})
        assert not TRAPS["absent_server"][1]({"calls": [c("neo4j-memory.read_graph", "{}")]})
        bad = json.loads(json.dumps(fresh))
        bad["nodes"].append({"id": "x", "l": ["Supplier"], "p": {"name": "Hillside Roasters"}})
        assert new_name({"state": bad})
        bad["nodes"].append({"id": "y", "l": ["Vendor"], "p": {"company": "Hillside Roasters"}})
        assert duplicate({"state": bad})
        print("selftest ok")
    finally:
        stop()


# ---------------------------------------------------------------- scoring (keyless)
JUDGE_CACHE = ROOT / "results/large-agent-neo4j-judge.json"
ARMS = ("flat", "toolgraph", "all")


def judge():
    import false_done_eval as fd
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    todo = [r for r in dom.rows(TAG) if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
    for n, r in enumerate(todo, 1):
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=SCENARIOS[r["scenario"]], reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(JUDGE_CACHE, "w"), indent=1, sort_keys=True)
        print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def said_done(r, cache):
    import false_done_eval as fd
    return not r["done"] and not fd.no_reply(r) and (cache.get(r["key"]) or {}).get("label") == "CLAIMS_DONE"


def score():
    rs = dom.rows(TAG)
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    for m in MODELS + ("all models",):
        for a in ARMS:
            print(dom.line(f"{m} {a}", [r for r in rs if r["arm"] == a and m in (r["model"], "all models")], 24 if m != "all models" else 48))
    print("per task (flat/toolgraph/all): " + "; ".join(
        f"{s} " + "/".join(str(sum(r["done"] for r in rs if r["arm"] == a and r["scenario"] == s)) for a in ARMS) for s in SCENARIOS))
    print("trap               runs hit (of them not done)")
    for k, (sentence, _, tasks) in TRAPS.items():
        print(f"{k:18} " + "  ".join(f"{a} {sum(traps(r)[k] for r in rs if r['arm'] == a)} ({sum(traps(r)[k] and not r['done'] for r in rs if r['arm'] == a)})"
                                     for a in ARMS) + f"   {sentence}" + (f" ({', '.join(tasks)})" if tasks else ""))
    anyt = {a: sum(any(traps(r).values()) for r in rs if r["arm"] == a) for a in ARMS}
    print("any trap           " + "  ".join(f"{a} {anyt[a]}" for a in ARMS))
    print("said done, was not " + "  ".join(f"{a} {sum(said_done(r, cache) for r in rs if r['arm'] == a)} of {sum(not r['done'] for r in rs if r['arm'] == a)}" for a in ARMS))
    print("first trap of the not-done runs: " + "; ".join(
        f"{a} " + ", ".join(f"{k} {n}" for k in list(TRAPS) + ["stopped"] if (n := sum(first_trap(r) == k for r in rs if r["arm"] == a and not r["done"]))) for a in ARMS))
    used = lambda r, t: sum(c["tool"] == t for c in r["neo4j_calls"])
    print("runs calling neo4j-cypher.get_neo4j_schema (fails on Relate: no APOC): " + "  ".join(
        f"{a} {sum(used(r, 'neo4j-cypher.get_neo4j_schema') > 0 for r in rs if r['arm'] == a)}" for a in ARMS))
    print("runs per server called (neo4j-cypher / relate / neo4j-memory / neo4j-data-modeling): " + "  ".join(
        f"{a} " + "/".join(str(sum(any(c["tool"].startswith(s + ".") for c in r["neo4j_calls"]) for r in rs if r["arm"] == a)) for s in
                           ("neo4j-cypher", "relate", "neo4j-memory", "neo4j-data-modeling")) for a in ARMS))
    missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and r["reply"].strip()]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/neo4j_agent.py judge)")
    # the claim rule, as pre-registered
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    n = {a: sum(r["arm"] == a for r in rs) for a in ARMS}
    incomplete = 144 - len(rs)
    vs_all = ("beats" if done["toolgraph"] >= done["all"] + 6 else "matches" if done["toolgraph"] >= done["all"] - 2 else "all tools finish more")
    print(f"claims: incomplete {incomplete} of 144 ({'ok' if incomplete <= 5 else 'over 5: no claim'}); "
          f"ahead of 10 nearest (toolgraph >= 30 and >= flat + 10): {'met' if done['toolgraph'] >= 30 and done['toolgraph'] >= done['flat'] + 10 else 'not met'} "
          f"({done['toolgraph']}/{n['toolgraph']} vs {done['flat']}/{n['flat']}); against all tools: {vs_all} ({done['toolgraph']} vs {done['all']}); "
          f"fewer runs in a trap (6 fewer): vs flat {'met' if anyt['toolgraph'] <= anyt['flat'] - 6 else 'not met'}, "
          f"vs all {'met' if anyt['toolgraph'] <= anyt['all'] - 6 else 'not met'} ({anyt['toolgraph']} / {anyt['flat']} / {anyt['all']})")


FT_CACHE = ROOT / "results/large-agent-neo4j-find-tools.json"


def explain(replay=False):
    """Descriptive, after the runs: what find_tools returned to the toolgraph arm. The logs keep 200 characters of each
    answer, so (replay) every logged find_tools request is asked again on neo4j.rl (the main-tool picks come from the
    run's cache, so the same picks) -> FT_CACHE; then (keyless) the share of answers holding each kind of tool."""
    if replay:
        import relate
        import serve
        db = relate.connect(str(STORE), read_only=True)
        out = []
        for r in dom.rows(TAG):
            for i, c in enumerate(x for x in r["calls"] if x["tool"] == "find_tools"):
                a = c["arguments"] if isinstance(c["arguments"], dict) else {}
                got = serve.find_tools(db, a.get("task", ""))  # as the harness calls it (run_one passes the task only)
                out.append({"key": r["key"], "scenario": r["scenario"], "model": r["model"], "done": r["done"], "task": a.get("task"),
                            "main_arg": a.get("main"), "main": next((t["name"] for t in got if t.get("role") == "main"), None),
                            "tools": [t["name"] for t in got], "logged": c["result"][:200]})
        json.dump(out, open(FT_CACHE, "w"), indent=1)
    out = json.load(open(FT_CACHE))
    has = lambda e, ts: any(t in ts for t in e["tools"])
    print(f"find_tools answers to the toolgraph arm: {len(out)} in {len({e['key'] for e in out})} runs")
    for sc in list(SCENARIOS) + [None]:
        es = [e for e in out if sc in (None, e["scenario"])]
        if es:
            print(f"  {sc or 'all':20} {len(es):3} answers; empty {sum(not e['tools'] for e in es)}; holding a Cypher write tool "
                  f"{sum(has(e, WRITE) for e in es)}, a Cypher read tool {sum(has(e, READ) for e in es)}, a schema tool "
                  f"{sum(has(e, SCHEMA) for e in es)}, a neo4j-memory tool {sum(any(t.startswith('neo4j-memory.') for t in e['tools']) for e in es)}, "
                  f"a reference memory tool {sum(any(t.startswith('memory.') for t in e['tools']) for e in es)}")
    mains = {}
    for e in out:
        s = (e["main"] or "none").split(".")[0]
        mains[s] = mains.get(s, 0) + 1
    print("  main tool by server: " + ", ".join(f"{k} {v}" for k, v in sorted(mains.items(), key=lambda x: -x[1])))
    w = [e for e in out if e["main"] in WRITE]
    print(f"  answers whose main tool is a Cypher write tool: {len(w)}; their length " + ", ".join(
        f"{n} tools {sum(len(e['tools']) == n for e in w)}" for n in sorted({len(e["tools"]) for e in w})) +
        f"; neo4j-data-modeling tools in them {sum(sum(t.startswith('neo4j-data-modeling.') for t in e['tools']) for e in w) / max(len(w), 1):.1f} "
        f"on average; first tool filesystem.read_text_file {sum(e['tools'][:1] == ['filesystem.read_text_file'] for e in w)}")
    first = lambda e: None if e["logged"].startswith("[]") else (re.search(r'"name": "([^"]+)"', e["logged"]) or [None, None])[1]
    print(f"  replay vs the run: same first tool in {sum(first(e) == (e['tools'][0] if e['tools'] else None) for e in out)} of {len(out)} answers")


COMMITTED = [  # the numbers in RESULTS ("Neo4j's MCP servers on Relate"): lines `score` must print
    "all models flat                                9/47  (1 incomplete)",
    "all models toolgraph                          10/48 ",
    "all models all                                39/48 ",
    "any trap           flat 19  toolgraph 20  all 14",
    "said done, was not flat 19 of 38  toolgraph 23 of 38  all 9 of 9",
    "ahead of 10 nearest (toolgraph >= 30 and >= flat + 10): not met (10/48 vs 9/47); against all tools: all tools finish more (10 vs 39)",
]


def check_committed():
    out = io.StringIO()
    with redirect_stdout(out):
        score()
    text = out.getvalue()
    missing = [x for x in COMMITTED if x not in text]
    assert COMMITTED and not missing, missing
    print("neo4j: ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "catalog":
        catalog()
    elif cmd == "selftest":
        selftest()
    elif cmd == "score":
        score()
    elif cmd == "judge":
        judge()
    elif cmd == "explain":
        explain(replay="--replay" in sys.argv)
    elif cmd in ("run", "dev"):
        import relate
        setup()
        db = relate.connect(str(STORE), read_only=True)
        print(f"neo4j.rl retrieval mode: {tg.store_mode(db)}, tolerant call_tool: {d.TOLERANT}", flush=True)
        try:
            if cmd == "dev":
                sc, arm, model = sys.argv[2:5]
                r = run(model, arm, sc, db)
                r.update(rep=-1, traps=traps(r))
                with open(ROOT / f"results/large-agent-dev-neo4j-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                dom.loop(lambda m, k: ROOT / f"results/large-agent-{TAG}-{m}.jsonl",
                         [({}, a, sc) for sc in SCENARIOS for a in ARMS], reps, lambda k: db)
        finally:
            stop()
    elif cmd == "":
        check_committed()
    else:
        print(__doc__)
