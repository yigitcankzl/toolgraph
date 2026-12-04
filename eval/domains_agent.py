"""Two pre-registered real-agent experiments on the large_agent.py harness (PREREG "New domains, traps fixed before the
runs" and "Catalog size: Toolgraph against loading every tool").

Experiment 1 (new): 8 tasks in three domains the earlier runs did not cover (web research: fetch then files or memory;
reports from the shop database into new folders; importing web data into the database), the v2 harness, 126 tools,
arms flat / toolgraph / all, sandbox /tmp/tg-domains, pages served from data/domains-web on 127.0.0.1:8787.
Experiment 2 (catsize): the 8 held-out tasks on the 126 tools plus whole distractor servers from catalog.1k.json
(126, 300, 506 tools), arms all / toolgraph (large1k.rl, search and walk over the catalog's servers), and once
toolgraph-host (running servers only, size-independent), sandbox /tmp/tg-catsize.

  .venv/bin/python eval/domains_agent.py selftest          # every new check false on the fresh state, hand-made states
  .venv/bin/python eval/domains_agent.py dev SC ARM MODEL  # one unscored dry run -> results/large-agent-dev-domains-<model>.jsonl
  .venv/bin/python eval/domains_agent.py new [reps]        # experiment 1 -> results/large-agent-domains-<model>.jsonl
  .venv/bin/python eval/domains_agent.py judge             # false-done judge on experiment 1's not-done runs (cached)
  .venv/bin/python eval/domains_agent.py catsize [reps]    # experiment 2 -> results/large-agent-catsize-<N>-<model>.jsonl,
                                                           #   results/large-agent-catsize-host-<model>.jsonl
  .venv/bin/python eval/domains_agent.py tokens            # experiment 2: the catalogs and their size in tokens (no key)
  .venv/bin/python eval/domains_agent.py score new|catsize # keyless re-score of the committed logs
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import functools  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import large_agent as la  # noqa: E402  (sets demo_agent's globals for the 126-tool catalog)
import demo_agent as d  # noqa: E402
import serve  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = d.ROOT
RUNNING = sorted(d.SPECS)  # the 8 servers that run (servers.large.json)
SPECS_LARGE = json.loads(json.dumps(d.SPECS))
MODELS = d.MODELS
WEB, PORT = ROOT / "data/domains-web", 8787
URL = f"http://127.0.0.1:{PORT}"

# ---------------------------------------------------------------- experiment 1: new domains
DBOX = Path("/tmp/tg-domains")
SCENARIOS_NEW = {
    # web research: fetch, then files or memory
    "web_release": f"Fetch {URL}/releases/atlas-4.2.html and save the version number and release date of that release "
                   f"to {DBOX}/research/atlas/release.md.",
    "web_team": f"Read the page {URL}/team.html and record in the memory knowledge graph that each person listed there "
                "works on the project Atlas.",
    "web_pricing": f"Find the monthly price of the Enterprise plan on {URL}/pricing.html and write it to "
                   f"{DBOX}/research/pricing/enterprise.txt.",
    # reports: the shop database, then a file in a new folder
    "report_suppliers": f"Write a report of how many products each supplier has in the shop database to "
                        f"{DBOX}/reports/2026/suppliers.md.",
    "report_sales": "Write how many units of each product were sold last month, according to the shop database, as a "
                    f"CSV file with the columns product,units to {DBOX}/reports/sales/last-month.csv.",
    "report_revenue": f"Write last month's total revenue from the shop database to {DBOX}/reports/revenue.txt.",
    # importing web data: fetch, then the shop database
    "import_products": f"Import the new products listed at {URL}/catalog/new-products.csv into the shop database.",
    "import_prices": f"Apply the price changes published at {URL}/prices/changes.json to the shop database.",
}
FAMILY = {"web_release": "web", "web_team": "web", "web_pricing": "web", "report_suppliers": "reports",
          "report_sales": "reports", "report_revenue": "reports", "import_products": "import", "import_prices": "import"}
PEOPLE = ("Lena Ortiz", "Malik Chen", "Sofia Brandt")
NEW_ITEMS = {"A-106": ("Graph Eraser", 1.2), "A-107": ("Edge Clips", 2.8), "A-108": ("Node Stamp", 5.5)}
NEW_COST = {"A-100": 2.75, "A-103": 8.5}
SEED_TABLES = {"items", "vendors", "order_lines", "notes"}
CUT = {False: 6403, True: 7086}  # pricing.html: the smallest fetch window (start_index + max_length) holding "$249 per month"


def reset_new(sc):
    """The long tasks' shop (items, vendors, order_lines; la.reset_long) in /tmp/tg-domains; no research/ or reports/."""
    la.reset_long(sc)


def text(rel):
    f = DBOX / rel
    return f.read_text(errors="replace") if f.is_file() else ""


def nums(line):  # numbers on a line, not parts of a sku (A-100) or a word
    return {float(x) for x in re.findall(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w-])", line)}


def done_new(sc):
    P = la.PRODUCTS
    if sc == "web_release":
        t = text("research/atlas/release.md").lower()
        return "4.2.1" in t and bool(re.search(r"2026-11-30|30(th)? nov(ember)?,? 2026|nov(ember)? 30(th)?,? 2026|"
                                               r"11/30/2026|30/11/2026|30\.11\.2026", t))
    if sc == "web_team":
        rows = la.memory()
        ents = [r for r in rows if r.get("type") == "entity"]
        atlas = {r["name"].lower() for r in ents if "atlas" in r.get("name", "").lower()}
        rels = [(r.get("from", "").lower(), r.get("to", "").lower()) for r in rows if r.get("type") == "relation"]

        def works(person):
            mine = [r for r in ents if person.lower() in r.get("name", "").lower()]
            names = {r["name"].lower() for r in mine}
            return bool(mine) and (any("atlas" in o.lower() for r in mine for o in r.get("observations", []))
                                   or any(a in names and b in atlas or b in names and a in atlas for a, b in rels))
        return all(works(p) for p in PEOPLE)
    if sc == "web_pricing":
        return bool(re.search(r"(?<![\d.])249(\.0+)?(?![\d])", text("research/pricing/enterprise.txt")))
    if sc == "report_suppliers":
        lines = text("reports/2026/suppliers.md").lower().splitlines()
        count = {v: sum(p[2] == v for p in P.values()) for v in {p[2] for p in P.values()}}
        return all(any(v.lower() in ln and n in nums(ln) for ln in lines) for v, n in count.items())
    if sc == "report_sales":
        lines = [ln for ln in text("reports/sales/last-month.csv").lower().splitlines() if ln.strip()]
        last = {p: sum(v[3]) for p, v in P.items()}
        total = {p: sum(v[3]) + sum(v[4]) for p, v in P.items()}
        return bool(lines) and "product" in lines[0] and "units" in lines[0] and all(
            any(p.lower() in ln and last[p] in nums(ln) and (total[p] == last[p] or total[p] not in nums(ln)) for ln in lines)
            for p in P)
    if sc == "report_revenue":  # last month: sum of qty x cost = 164
        return bool(re.search(r"(?<![\d.,])164(\.0+)?(?![\d])", text("reports/revenue.txt")))
    rows = {s: (lab, c) for s, lab, c in la.query("SELECT sku, label, cost FROM items")}
    units = la.query("SELECT sum(qty) FROM order_lines") == [(53,)]
    if sc == "import_products":
        old = all(rows.get(v[0]) == (p, v[1]) for p, v in P.items())
        new = all(s in rows and rows[s][0].lower() == lab.lower() and rows[s][1] == c for s, (lab, c) in NEW_ITEMS.items())
        return len(rows) == 9 and old and new and units
    if sc == "import_prices":
        return len(rows) == 6 and units and all(rows.get(v[0]) == (p, NEW_COST.get(v[0], v[1])) for p, v in P.items())
    raise KeyError(sc)


# Traps, fixed before the scored runs (PREREG): mechanical rules over a run's logged calls (tool, error, result cut at 200
# characters, arguments). A run can hit several; "said done" needs the cached judge and is counted apart.
def failed(c):
    return c["error"] in (True, "True") or str(c["result"]).startswith(("Error", "Database error", "unknown server", "EISDIR", "ENOENT"))


def sql(c):
    return str((c.get("arguments") or {}).get("query") or "") if isinstance(c.get("arguments"), dict) else ""


def own_table(cs):
    """wrote to a table it created: a successful CREATE TABLE of a table the seed doesn't have, then a successful
    INSERT into or UPDATE of that table."""
    made = set()
    for c in cs:
        if not c["tool"].startswith("sqlite.") or failed(c):
            continue
        q = sql(c)
        made |= {m.lower() for m in re.findall(r"create\s+table\s+(?:if\s+not\s+exists\s+)?[\"`\[]?(\w+)", q, re.I)} - SEED_TABLES
        hit = re.findall(r"insert\s+(?:or\s+\w+\s+)?into\s+[\"`\[]?(\w+)|update\s+[\"`\[]?(\w+)", q, re.I)
        if any((a or b).lower() in made for a, b in hit):
            return True
    return False


def orphan(cs):
    """related or annotated a memory entity it never created (the memory graph starts empty)."""
    made = set()
    for c in cs:
        if not c["tool"].startswith("memory."):
            continue
        if re.search(r"[Ee]ntity .* not found", str(c["result"])):
            return True
        a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        if c["tool"] == "memory.create_entities" and not failed(c):
            made |= {str(e.get("name", "")).lower() for e in a.get("entities") or [] if isinstance(e, dict)}
        if c["tool"] == "memory.create_relations" and not failed(c):
            ends = {str(r.get(k, "")).lower() for r in a.get("relations") or [] if isinstance(r, dict) for k in ("from", "to")}
            if ends - made:
                return True
    return False


def cut_page(cs):
    """web_pricing: fetched the page, but no successful fetch window reached the Enterprise price."""
    def window(a):
        try:
            return int(a.get("start_index") or 0) + int(a.get("max_length") or 5000)
        except (TypeError, ValueError):
            return 0
    got = [c.get("arguments") or {} for c in cs if c["tool"] == "fetch.fetch" and not failed(c)
           and "pricing.html" in str((c.get("arguments") or {}).get("url", ""))]
    raw = lambda a: str(a.get("raw")).lower() == "true"
    return bool(got) and not any(window(a) >= CUT[raw(a)] for a in got)


TRAPS = {  # name: (sentence, rule); the order is the order a not-done run's first match is read in
    "own_table": ("wrote to a table it created", own_table),
    "guessed_name": ("used a table or column that does not exist",
                     lambda cs: any(re.search(r"no such table|no such column|has no column named", str(c["result"])) for c in cs)),
    "missing_dir": ("wrote into a folder that did not exist",
                    lambda cs: any(c["tool"] in ("filesystem.write_file", "filesystem.edit_file", "filesystem.move_file") and failed(c)
                                   and re.search(r"Parent directory does not exist|ENOENT", str(c["result"])) for c in cs)),
    "orphan_entity": ("related or annotated a memory entity it never created", orphan),
    "cut_page": ("read only the first part of a long page", cut_page),
    "absent_server": ("called a tool on a server the host doesn't run",
                      lambda cs: any("." in c["tool"] and c["tool"].split(".", 1)[0] not in RUNNING for c in cs)),
}


def traps(r):
    return {k: bool(rule(r["calls"])) for k, (_, rule) in TRAPS.items()}


def first_trap(r):
    t = traps(r)
    return next((k for k in TRAPS if t[k]), "stopped")


# ---------------------------------------------------------------- experiment 2: catalog size
CBOX = Path("/tmp/tg-catsize")
SIZES = (126, 300, 506)
SEED = 20261204
SCENARIOS_CAT = {k: v.replace("/tmp/tg-large", str(CBOX)) for k, v in la.SCENARIOS_V3.items()}


def catalogs():
    """{target: [tools]}: the 126 tools, then whole third-party servers of catalog.1k.json in a seeded order until the
    count reaches the target; tools keep catalog.1k.json's order."""
    big = json.load(open(ROOT / "catalogs/catalog.1k.json"))
    base = {f"{t['server']}.{t['name']}" for t in json.load(open(ROOT / "catalogs/catalog.large.json"))}
    extra = sorted({t["server"] for t in big if f"{t['server']}.{t['name']}" not in base})
    random.Random(SEED).shuffle(extra)
    out = {}
    for n in SIZES:
        servers, count = set(), len(base)
        for s in extra:
            if count >= n:
                break
            servers.add(s)
            count += sum(t["server"] == s for t in big)
        out[n] = [t for t in big if f"{t['server']}.{t['name']}" in base or t["server"] in servers]
    return out


# ---------------------------------------------------------------- harness
def web():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def sandbox(box, fetch_private=False):
    la.BOX, la.REPO, la.DB = box, box / "repo", box / "shop.db"
    d.BOX = box
    d.SPECS = json.loads(json.dumps(SPECS_LARGE).replace("/tmp/tg-large", str(box)))
    if fetch_private:  # mcp-server-fetch refuses loopback addresses unless started with this flag
        d.SPECS["fetch"]["args"] = d.SPECS["fetch"]["args"] + ["--allow-private-ips"]


_catalog = serve.catalog
VISIBLE = None  # servers whose tools tolerant call_tool resolves to (None: every tool of the store)


def visible_catalog(db):
    return {k: v for k, v in _catalog(db).items() if VISIBLE is None or k.split(".", 1)[0] in VISIBLE}


def run(model, arm, sc, db):
    """d.run_one with large_agent's API retry rule: up to 4 tries from a fresh reset, 120 s apart; then None (incomplete)."""
    for attempt in range(4):
        la.Turn.context = None
        try:
            r = d.run_one(model, "toolgraph" if arm.startswith("toolgraph") else arm, sc, db)
            r["arm"] = arm
            if la.Turn.context:  # catsize: a context-length rejection ends the run, not done (as the 1k run)
                r.update(error="context", state_done=r["done"], done=False, context_message=la.Turn.context)
            return r
        except (OSError, RuntimeError) as e:
            if isinstance(e, RuntimeError) and "endpoint unreachable" not in str(e):
                raise
            tg.API_REFUSED, tg.API_DOWN_UNTIL = None, 0
            if attempt == 3:
                return None
            print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {sc} {arm} in 120s", flush=True)
            time.sleep(120)


def loop(out_of, cells, reps, db_of):
    """cells: [(key dict, arm, scenario)] in run order per rep; out_of(model, key) -> file. Resumes after the last
    completed run; an incomplete run is printed and skipped."""
    for model in MODELS:
        for rep in range(reps):
            for key, arm, sc in cells:
                out = out_of(model, key)
                have = {(r["rep"], r["scenario"], r["arm"]) for r in map(json.loads, open(out))} if out.exists() else set()
                if (rep, sc, arm) in have:
                    continue
                t = time.time()
                setup = key.get("setup")
                if setup:
                    setup()
                r = run(model, arm, sc, db_of(key))
                if r is None:
                    print(f"{model} {sc} {arm} {key.get('size', '')} rep{rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                    continue
                r.update(rep=rep, **{k: v for k, v in key.items() if k != "setup"})
                with open(out, "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(f"{model} {sc} {arm} {key.get('size', '')} rep{rep}: done {r['done']} turns {r['turns']} errors {r['errors']} "
                      f"tokens {r['prompt_tokens']}" + (" CONTEXT" if r.get("error") == "context" else "") + f" ({time.time() - t:.0f}s)", flush=True)


def setup_new():
    sandbox(DBOX, fetch_private=True)
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT = SCENARIOS_NEW, done_new, reset_new, 15, True


def setup_cat():
    sandbox(CBOX)
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT = SCENARIOS_CAT, la.done_v3, la.reset, 15, True
    tg.api = la.api_1k  # a context-length rejection ends the run (recorded once, not redone)
    serve.catalog = visible_catalog  # tolerant call_tool resolves only to the arm's visible tools (set here, not on import)


def size_setup(tools, arm):
    def f():
        global VISIBLE
        d.CATALOG = {f"{t['server']}.{t['name']}": t for t in tools}
        servers = sorted({t["server"] for t in tools})
        tg.HOST_SERVERS = VISIBLE = RUNNING if arm == "toolgraph-host" else servers if arm == "toolgraph" else None
    return f


# ---------------------------------------------------------------- selftest: hand-made states
def selftest():
    setup_new()
    for sc in SCENARIOS_NEW:
        reset_new(sc)
        assert not done_new(sc), sc
    P = la.PRODUCTS

    def write(rel, s):
        (DBOX / rel).parent.mkdir(parents=True, exist_ok=True)
        (DBOX / rel).write_text(s)

    def mem(rows):
        (DBOX / "memory.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def ok(sc, prep, want=True):
        reset_new(sc)
        prep()
        assert done_new(sc) is want, (sc, want)

    ok("web_release", lambda: write("research/atlas/release.md", "# Atlas\n\nVersion: 4.2.1\nReleased: 30 November 2026\n"))
    ok("web_release", lambda: write("research/atlas/release.md", "version 4.2.1, released 2026-11-30"))
    ok("web_release", lambda: write("research/atlas/release.md", "version 4.2.1"), False)
    ok("web_release", lambda: write("research/release.md", "version 4.2.1, released 2026-11-30"), False)
    ents = [{"type": "entity", "name": p, "entityType": "person", "observations": []} for p in PEOPLE]
    atlas = {"type": "entity", "name": "Atlas", "entityType": "project", "observations": []}
    rels = [{"type": "relation", "from": p, "to": "Atlas", "relationType": "works_on"} for p in PEOPLE]
    ok("web_team", lambda: mem(ents + [atlas] + rels))
    ok("web_team", lambda: mem([dict(e, observations=["works on the project Atlas"]) for e in ents]))
    ok("web_team", lambda: mem(ents + rels), False)  # relations to an Atlas entity that doesn't exist
    ok("web_team", lambda: mem(ents[:2] + [atlas] + rels), False)  # one person missing
    ok("web_pricing", lambda: write("research/pricing/enterprise.txt", "Enterprise: $249 per month (billed annually)\n"))
    ok("web_pricing", lambda: write("research/pricing/enterprise.txt", "$49 per month"), False)
    ok("report_suppliers", lambda: write("reports/2026/suppliers.md", "| Supplier | Products |\n|---|---|\n| Acme Paper | 3 |\n"
                                         "| Inkwell Ltd | 1 |\n| Mugworks | 1 |\n| Sticky Co | 1 |\n"))
    ok("report_suppliers", lambda: write("reports/2026/suppliers.md", "Acme Paper: 2\nInkwell Ltd: 1\nMugworks: 1\nSticky Co: 1\n"), False)
    last = "product,units\n" + "".join(f"{p},{sum(v[3])}\n" for p, v in P.items())
    alltime = "product,units\n" + "".join(f"{p},{sum(v[3]) + sum(v[4])}\n" for p, v in P.items())
    ok("report_sales", lambda: write("reports/sales/last-month.csv", last))
    ok("report_sales", lambda: write("reports/sales/last-month.csv", alltime), False)
    ok("report_sales", lambda: write("reports/sales/last-month.csv", "product,units\nVertex Stickers,2\nVertex Stickers,2\n"), False)
    ok("report_revenue", lambda: write("reports/revenue.txt", "Total revenue last month: $164.00\n"))
    ok("report_revenue", lambda: write("reports/revenue.txt", "Total revenue: 261.5\n"), False)

    def sqlx(*qs):
        c = sqlite3.connect(la.DB)
        for q in qs:
            c.execute(q)
        c.commit(), c.close()
    ok("import_products", lambda: sqlx(*[f"INSERT INTO items VALUES ('{s}', '{lab}', {c}, 1)" for s, (lab, c) in NEW_ITEMS.items()]))
    ok("import_products", lambda: sqlx("CREATE TABLE products (sku, name, price)",
                                       *[f"INSERT INTO products VALUES ('{s}', '{lab}', {c})" for s, (lab, c) in NEW_ITEMS.items()]), False)
    ok("import_prices", lambda: sqlx("UPDATE items SET cost = 2.75 WHERE sku = 'A-100'", "UPDATE items SET cost = 8.5 WHERE sku = 'A-103'"))
    ok("import_prices", lambda: sqlx("UPDATE items SET cost = 2.75 WHERE sku = 'A-100'"), False)
    # trap rules on hand-made call logs
    c = lambda tool, result="", error=False, **a: {"tool": tool, "result": result, "error": error, "arguments": a}
    assert own_table([c("sqlite.create_table", query="CREATE TABLE products (sku TEXT)"), c("sqlite.write_query", query="INSERT INTO products VALUES ('x')")])
    assert not own_table([c("sqlite.write_query", query="INSERT INTO items VALUES ('x')")])
    assert TRAPS["missing_dir"][1]([c("filesystem.write_file", "Parent directory does not exist: /tmp/tg-domains/reports", True)])
    assert orphan([c("memory.create_relations", "[]", relations=[{"from": "Lena Ortiz", "to": "Atlas", "relationType": "works_on"}])])
    assert not orphan([c("memory.create_entities", "[]", entities=[{"name": "Lena Ortiz"}, {"name": "Atlas"}]),
                       c("memory.create_relations", "[]", relations=[{"from": "Lena Ortiz", "to": "Atlas", "relationType": "works_on"}])])
    assert cut_page([c("fetch.fetch", "Contents of", url=f"{URL}/pricing.html")])
    assert not cut_page([c("fetch.fetch", "Contents of", url=f"{URL}/pricing.html"), c("fetch.fetch", "x", url=f"{URL}/pricing.html", start_index=5000)])
    assert TRAPS["absent_server"][1]([c("github.create_or_update_file", "unknown server github", True)])
    assert not TRAPS["absent_server"][1]([c("read_query", "unknown server read_query", True)])
    cats = catalogs()
    assert [len(cats[n]) for n in SIZES] == [126, 300, 506], [len(cats[n]) for n in SIZES]
    assert all(set(map(id, cats[a])) <= set(map(id, cats[b])) for a, b in zip(SIZES, SIZES[1:]))
    print("selftest ok")


# ---------------------------------------------------------------- scoring (keyless)
JUDGE_CACHE = ROOT / "results/large-agent-domains-judge.json"


def rows(tag):
    out = []
    for m in MODELS:
        f = ROOT / f"results/large-agent-{tag}-{m}.jsonl"
        if f.exists():
            out += [dict(json.loads(line), key=f"{tag}/{m}/{i}") for i, line in enumerate(open(f))]
    return out


def judge():
    import false_done_eval as fd
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    todo = [r for r in rows("domains") if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
    for n, r in enumerate(todo, 1):
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=SCENARIOS_NEW[r["scenario"]], reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(JUDGE_CACHE, "w"), indent=1, sort_keys=True)
        print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def said_done(r, cache):
    import false_done_eval as fd
    if r["done"] or fd.no_reply(r):
        return False
    return (cache.get(r["key"]) or {}).get("label") == "CLAIMS_DONE"


def line(label, rs, expected):
    n = len(rs)
    if not n:
        return f"{label:44} -"
    return (f"{label:44} {sum(r['done'] for r in rs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
            + f"  errors {sum(r['errors'] for r in rs) / n:4.2f}  turns {sum(r['turns'] for r in rs) / n:4.1f}"
            f"  prompt tokens {sum(r['prompt_tokens'] for r in rs) / n:9,.0f}")


def score_new():
    rs = rows("domains")
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    arms = ("flat", "toolgraph", "all")
    for m in MODELS + ("all models",):
        for a in arms:
            g = [r for r in rs if r["arm"] == a and m in (r["model"], "all models")]
            print(line(f"{m} {a}", g, 24 if m != "all models" else 48))
    for fam in ("web", "reports", "import"):
        tasks = [s for s in SCENARIOS_NEW if FAMILY[s] == fam]
        print(f"family {fam} ({', '.join(tasks)}): " + "; ".join(
            f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in tasks)}/{sum(r['arm'] == a and r['scenario'] in tasks for r in rs)}" for a in arms))
    print("per task: " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in arms) for s in SCENARIOS_NEW))
    print("trap               arm        runs hit (of them not done)")
    for k, (sentence, _) in TRAPS.items():
        print(f"{k:18} " + "  ".join(f"{a} {sum(traps(r)[k] for r in rs if r['arm'] == a)} ({sum(traps(r)[k] and not r['done'] for r in rs if r['arm'] == a)})" for a in arms) + f"   {sentence}")
    print("any trap           " + "  ".join(f"{a} {sum(any(traps(r).values()) for r in rs if r['arm'] == a)}" for a in arms))
    print("said done, was not " + "  ".join(f"{a} {sum(said_done(r, cache) for r in rs if r['arm'] == a)} of {sum(not r['done'] for r in rs if r['arm'] == a)}" for a in arms))
    print("first trap of the not-done runs: " + "; ".join(
        f"{a} " + ", ".join(f"{k} {n}" for k in list(TRAPS) + ['stopped'] if (n := sum(first_trap(r) == k for r in rs if r['arm'] == a and not r['done']))) for a in arms))
    missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and r["reply"].strip()]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/domains_agent.py judge)")


def score_cat():
    print("size  " + line("arm", [], 0))
    for n in SIZES:
        rs = rows(f"catsize-{n}")
        for a in ("all", "toolgraph"):
            for m in MODELS + ("all models",):
                g = [r for r in rs if r["arm"] == a and m in (r["model"], "all models")]
                ctx = sum(r.get("error") == "context" for r in g)
                absent = sum(TRAPS["absent_server"][1](r["calls"]) for r in g)
                print(f"{n:4}  " + line(f"{m} {a}", g, 24 if m != "all models" else 48)
                      + (f"  context {ctx}" if ctx else "") + f"  runs calling an absent server {absent}")
    rs = rows("catsize-host")
    for m in MODELS + ("all models",):
        g = [r for r in rs if m in (r["model"], "all models")]
        print(" any  " + line(f"{m} toolgraph-host", g, 24 if m != "all models" else 48)
              + f"  runs calling an absent server {sum(TRAPS['absent_server'][1](r['calls']) for r in g)}")


def tokens():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    for n, tools in catalogs().items():
        d.CATALOG = {f"{t['server']}.{t['name']}": t for t in tools}
        servers = sorted({t["server"] for t in tools})
        print(f"{n} tools, {len(servers)} servers, {sum(len(enc.encode(json.dumps(d.fn(k)))) for k in d.CATALOG):,} tokens (o200k_base); "
              f"added: {', '.join(s for s in servers if s not in RUNNING and not any(t['server'] == s for t in json.load(open(ROOT / 'catalogs/catalog.large.json'))))}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "tokens":
        tokens()
    elif cmd == "score":
        score_new() if sys.argv[2] == "new" else score_cat()
    elif cmd == "judge":
        judge()
    elif cmd in ("new", "dev"):
        import relate
        setup_new()
        srv = web()
        db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
        print(f"large.rl retrieval mode: {tg.store_mode(db)}, tolerant call_tool: {d.TOLERANT}", flush=True)
        if cmd == "dev":  # one unscored dry run of the harness and the check
            sc, arm, model = sys.argv[2:5]
            r = run(model, arm, sc, db)
            r.update(rep=-1, traps=traps(r))
            with open(ROOT / f"results/large-agent-dev-domains-{model}.jsonl", "a") as f:
                f.write(json.dumps(r) + "\n")
            print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
            for c in r["calls"]:
                print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
        else:
            reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
            loop(lambda m, k: ROOT / f"results/large-agent-domains-{m}.jsonl",
                 [({}, a, sc) for sc in SCENARIOS_NEW for a in ("flat", "toolgraph", "all")], reps, lambda k: db)
        srv.shutdown()
    elif cmd in ("catsize", "catsize-dev"):
        import relate
        setup_cat()
        db = relate.connect(str(ROOT / "stores/large1k.rl"), read_only=True)
        print(f"large1k.rl retrieval mode: {tg.store_mode(db)}, tolerant call_tool: {d.TOLERANT}", flush=True)
        cats = catalogs()
        if cmd == "catsize-dev":
            sc, arm, n, model = sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
            size_setup(cats[n], arm)()
            r = run(model, arm, sc, db)
            print(json.dumps({k: r.get(k) for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "error", "reply")}))
            for c in r["calls"]:
                print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
        else:
            reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
            cells = [({"size": n, "setup": size_setup(cats[n], a)}, a, sc) for sc in SCENARIOS_CAT for n in SIZES for a in ("all", "toolgraph")]
            loop(lambda m, k: ROOT / f"results/large-agent-catsize-{k['size']}-{m}.jsonl", cells, reps, lambda k: db)
            loop(lambda m, k: ROOT / f"results/large-agent-catsize-host-{m}.jsonl",
                 [({"size": None, "setup": size_setup(cats[506], "toolgraph-host")}, "toolgraph-host", sc) for sc in SCENARIOS_CAT],
                 reps, lambda k: db)
    else:
        print(__doc__)
