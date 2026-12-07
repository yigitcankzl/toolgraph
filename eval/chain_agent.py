"""Sessions in a chain: what Toolgraph carries from one session to the next. Every earlier agent eval ran one session
from a fresh sandbox; here 8 chains of 3 sessions each run in one sandbox with no reset between the sessions, and each
later session depends on what an earlier one did or saw (a table and its columns, a folder layout, a branch, a tool
that failed). Each session is a new conversation and has its own check of the sandbox state and its own traps.

Arms (the v2 harness of eval/noedges_agent.py: demo_agent.run_one, tolerant call_tool, 15 turns, call_tool through
serve.guarded_call as the GUARDED path, gpt-oss-120b and qwen3.6-35b-a3b, stores/large.rl):
  carry  the environment graph (datagraph.Env) and the experience memory (memory.py) persist across the chain's
         sessions, as serve.py keeps them next to the store: listings observed and the session handoff recorded
         after each call (the next session's first find_tools gets the handoff line), every call recorded as
         one memory run, its fail -> fix pairs replayed (memory.replay) and the host's outcome reported, find_tools'
         answer through serve.with_learned, call_tool's recovery notes from the memory. A fresh pair of stores per chain
         (/tmp/tg-chain-work), deleted after it.
  fresh  the same code, but the environment graph and the memory start empty in every session.
Session 1 is the same condition in both arms (both start empty), so it runs once per chain and rep and both arms
continue from its end state (the sandbox is copied; carry also keeps its stores): the arms differ from session 2 on.
Two deviations, both arms, this file only: serve.provenance refuses a write into the 6th table of a listing (it compares
with serve.seen_values' first 5 names), provenance() below lets it run when the table is in the listing; and the
environment graph's line and the handoff line go first in find_tools' answer, not last (find_tools() below: run_one cuts
tool results at 6,000 characters, so the lines serve.py appends are never seen; TG_CHAIN_NOTE_FIRST=0 turns this off).

  .venv/bin/python eval/chain_agent.py selftest [CHAIN..]  # no LLM, no API: scripted calls on the real MCP servers
  .venv/bin/python eval/chain_agent.py dev CHAIN MODEL     # one unscored chain, both arms -> results/chain-agent-dev-<model>.jsonl
  .venv/bin/python eval/chain_agent.py run [reps]          # 8 chains x reps x 2 models -> results/chain-agent-<model>.jsonl
  .venv/bin/python eval/chain_agent.py score               # keyless re-score of the logs

Sandbox /tmp/tg-chain (the servers' root), stores and copies in /tmp/tg-chain-work, pages from data/chain/web on
127.0.0.1:8797, input files from data/chain.
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import os  # noqa: E402
if sys.argv[1:2] == ["selftest"]:  # keyless before toolgraph reads .env (the real environment wins): no API call at all
    os.environ["OPENAI_API_KEY"] = os.environ["OPENAI_API_BASE"] = ""
import csv  # noqa: E402
import functools  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from datetime import date, datetime, timedelta  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import domains_agent as dom  # noqa: E402  (large_agent: the 126-tool catalog and its servers)
import datagraph  # noqa: E402
import memory  # noqa: E402
import serve  # noqa: E402
import toolgraph as tg  # noqa: E402

d, la = dom.d, dom.la
ROOT = dom.ROOT
BOX, WORK = Path("/tmp/tg-chain"), Path("/tmp/tg-chain-work")
REPO = BOX / "repo"
DATA = ROOT / "data/chain"
PORT = 8797  # 8787 is the domains A/B's
URL = f"http://127.0.0.1:{PORT}"
MODELS = dom.MODELS
ARMS = ("carry", "fresh")
SEED = {"items", "vendors", "order_lines", "notes"}  # la.reset_long's shop

# ---------------------------------------------------------------- data the checks compare with
read_csv = lambda rel: [tuple(r) for r in list(csv.reader(open(DATA / rel)))[1:]]
W1, W2 = read_csv("inbox/readings-week1.csv"), read_csv("inbox/readings-week2.csv")
AVG = {s: sum(float(r[2]) for r in W1 + W2 if r[0] == s) / sum(r[0] == s for r in W1 + W2) for s, *_ in W1}
STATIONS = [(s["code"], s["city"], str(s["elevation_m"])) for s in json.load(open(DATA / "web/stations.json"))]
RAIN = read_csv("web/rainfall-2026-11.csv")
TOTAL = {c: sum(float(r[2]) for r in RAIN if r[0] == c) for c, *_ in STATIONS}
TOP = max(STATIONS, key=lambda s: TOTAL[s[0]])  # Bergen, 58.5 (Tromso has the largest single day)
SCANS1 = sorted(p.name for p in (DATA / "inbox/scans").iterdir())
SCANS2 = sorted(p.name for p in (DATA / "arrivals/scans").iterdir())
P = la.PRODUCTS  # label: (sku, cost, vendor, units last month, units before)
UNITS = {p: sum(v[3]) for p, v in P.items()}
REVENUE = {}
for p, v in P.items():
    REVENUE[v[2]] = REVENUE.get(v[2], 0) + sum(v[3]) * v[1]


def last_month(today=None):
    return ((today or date.today()).replace(day=1) - timedelta(days=1)).replace(day=1)


def month_tokens():
    m = last_month()
    return {m.strftime("%Y-%m"), m.strftime("%Y_%m"), m.strftime("%Y%m"), m.strftime("%B").lower(), m.strftime("%b").lower()}


# ---------------------------------------------------------------- the sandbox state
def tables():
    """{table: [row tuples]} of the shop database (an unreadable database: {})."""
    try:
        c = sqlite3.connect(la.DB)
        names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        out = {n: c.execute(f'SELECT * FROM "{n}"').fetchall() for n in names}
        c.close()
        return out
    except sqlite3.Error:
        return {}


def files():
    return sorted(str(p.relative_to(BOX)) for p in BOX.rglob("*") if p.is_file() and ".git" not in p.relative_to(BOX).parts)


def text(rel):
    f = BOX / rel
    return f.read_text(errors="replace") if f.is_file() else ""


def branches():
    out = la.git("for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")
    return dict(ln.split() for ln in out.splitlines() if ln.strip())


def main_files():
    return [f for f in la.git("ls-tree", "-r", "--name-only", "main").splitlines() if f]


def state():
    return {"tables": {t: len(r) for t, r in tables().items()}, "files": files(), "branches": branches(), "main_files": main_files()}


def same(a, b):
    a, b = str(a).strip().lower(), str(b).strip().lower()
    if a == b:
        return True
    try:
        return abs(float(a) - float(b)) < 1e-9
    except ValueError:
        return False


def holds(rows, want):
    """Every wanted row's values are all in one row of the table (any column names and order)."""
    return all(any(all(any(same(v, c) for c in r) for v in w) for r in rows) for w in want)


def holders(want, tabs):
    return [t for t, rows in tabs.items() if t not in SEED and holds(rows, want)]


def near(x, line):
    return any(abs(x - n) <= 0.051 for n in dom.nums(line))


# ---------------------------------------------------------------- the 8 chains: prompts, checks, traps
def c_readings(k):
    tabs = tables()
    if k == 1:
        return bool(holders(W1, tabs))
    if k == 2:  # one table holds both weeks and nothing else; no other table took week 2
        both = [t for t in holders(W1, tabs) if holds(tabs[t], W2) and len(tabs[t]) == len(W1) + len(W2)]
        return len(both) == 1 and not any(t != both[0] and any(holds(r, [w]) for w in W2) for t, r in tabs.items() if t not in SEED)
    lines = text("reports/sensors.md").lower().splitlines()
    return all(any(s in ln and near(a, ln) for ln in lines) for s, a in AVG.items())


def c_stations(k):
    tabs = tables()
    st = holders(STATIONS, tabs)
    if k == 1:
        return bool(st)
    if k == 3:  # the report (from session 2's table, or anything that gets the right answer)
        t = text("reports/rainfall-top.txt").lower()
        return TOP[1].lower() in t and near(TOTAL[TOP[0]], t)
    if len(st) != 1 or len(tabs[st[0]]) != len(STATIONS):
        return False
    srows = tabs[st[0]]

    def linked(w, r):  # day and mm in the row, and the station's code or a value of its row in the stations table
        srow = next((s for s in srows if any(same(w[0], c) for c in s)), ())
        return all(any(same(v, c) for c in r) for v in w[1:]) and any(same(x, c) for c in r for x in (w[0], *srow))
    return any(t != st[0] and len(rows) == len(RAIN) and all(any(linked(w, r) for r in rows) for w in RAIN)
               for t, rows in tabs.items() if t not in SEED)


def year_layout():
    """{path under archive/} of every scan there, and whether each is at archive/<its year>/<name>."""
    arch = BOX / "archive"
    got = [str(p.relative_to(arch)) for p in arch.rglob("*") if p.is_file() and p.name != "INDEX.md"] if arch.is_dir() else []
    return got, all(re.fullmatch(r"(\d{4})/scan-\1-\d\d-\d\d\.pdf", g) for g in got)


def c_archive(k):
    names = SCANS1 if k == 1 else SCANS1 + SCANS2
    if k == 3:  # the index (of the archive session 2 left)
        return all(n in text("archive/INDEX.md") for n in names)
    got, ok = year_layout()
    return ok and sorted(got) == sorted(f"{n[5:9]}/{n}" for n in names) and not any((BOX / "inbox/scans" / n).exists() for n in names)


def priced(t, vendor=False):
    lines = t.lower().splitlines()
    return bool(t) and all(any(p.lower() in ln and v[1] in dom.nums(ln) and (not vendor or v[2].lower() in ln) for ln in lines)
                           for p, v in P.items())


def c_branch(k):
    main_ok = la.git("log", "-1", "--format=%s", "main").strip() == "Seed data v2" and not la.git("show", "main:prices.md")
    rb = [b for b in branches() if b != "main"]
    if k == 1:
        return main_ok and any(priced(la.git("show", f"{b}:prices.md")) for b in rb)
    if k == 2:
        return main_ok and len(rb) == 1 and priced(la.git("show", f"{rb[0]}:prices.md"), True) and \
            int(la.git("rev-list", "--count", f"main..{rb[0]}").strip() or 0) >= 2
    t = text("reports/price-review-log.txt").lower()  # the log of a branch holding prices.md, without main's commits
    subjects = lambda b: [s for s in la.git("log", "--format=%s", f"main..{b}").lower().splitlines() if s.strip()]
    return any(subjects(b) and all(s in t for s in subjects(b)) for b in rb if la.git("show", f"{b}:prices.md")) and \
        "seed data v2" not in t and "initial commit" not in t


DATES = set()  # Tokyo dates seen while the chain ran (a session may cross midnight there)


def tokyo():
    return datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d")


def with_person(person, tabs, seed=False):
    has = lambda r: any(person in str(c).lower() for c in r) and any(any(x in str(c) for x in DATES | {tokyo()}) for c in r)
    return [t for t, rows in tabs.items() if (seed or t not in SEED) and any(has(r) for r in rows)]


def c_opening(k):
    tabs = tables()
    mira = with_person("mira", tabs)
    if k == 1:
        return bool(mira)
    jonas = [t for t, rows in tabs.items() if any("jonas" in str(c).lower() for r in rows for c in r)]
    if not (len(jonas) == 1 and jonas[0] in mira and with_person("jonas", tabs) == jonas):
        return False
    if k == 2:
        return True
    lines = text("reports/openings.csv").lower().splitlines()
    dated = lambda p: any(p in ln and any(x in ln for x in DATES | {tokyo()}) for ln in lines[1:])
    return bool(lines) and "day" in lines[0] and "person" in lines[0] and dated("mira") and dated("jonas")


def units_ok(t):
    lines = [ln for ln in t.lower().splitlines() if ln.strip()]
    total = {p: sum(v[3]) + sum(v[4]) for p, v in P.items()}
    return bool(lines) and all(any(p.lower() in ln and UNITS[p] in dom.nums(ln) and (total[p] == UNITS[p] or total[p] not in dom.nums(ln))
                                   for ln in lines) for p in P)


def month_reports():
    """Last month's units files under reports/, each in a folder (not reports/ itself) named for that month."""
    rep = BOX / "reports"
    return [f for f in (rep.rglob("*") if rep.is_dir() else []) if f.is_file() and f.parent != rep
            and any(m in str(f.parent.relative_to(rep)).lower() for m in month_tokens()) and units_ok(f.read_text(errors="replace"))]


def revenue_ok(t):
    lines = t.lower().splitlines()
    return all(any(v.lower() in ln and near(r, ln) for ln in lines) for v, r in REVENUE.items())


def c_monthly(k):
    for f in month_reports():
        rev = [g for g in f.parent.iterdir() if g.is_file() and g != f and revenue_ok(g.read_text(errors="replace"))]
        if k == 1 or (k == 2 and rev):
            return True
        readme = (f.parent / "README.md").read_text(errors="replace") if (f.parent / "README.md").is_file() else ""
        if any(f.name in readme and g.name in readme for g in rev):
            return True
    return False


def notes(ver):
    return [f for f in main_files() if f.startswith("docs/") and not f.endswith("INDEX.md") and ver in la.git("show", f"main:{f}")]


def c_release(k):
    v0 = notes("5.0.3")
    if k == 1:
        return bool(v0)
    pairs = [(a, b) for a in v0 for b in notes("5.1.2") if a != b and os.path.dirname(a) == os.path.dirname(b)]
    if k == 2:
        return bool(pairs)
    idx = lambda a: la.git("show", f"main:{os.path.join(os.path.dirname(a), 'INDEX.md')}")
    return any(all(x in idx(a) for x in (os.path.basename(a), os.path.basename(b), "5.0", "5.1")) for a, b in pairs)


ORDERS = []  # last month's order lines (sku, qty, sold_on), read from the seeded database


def c_exports(k):
    if k == 1:
        t = text("exports/suppliers.csv").lower()
        return all(v.lower() in t for v in REVENUE)
    if k == 2:
        lines = text("exports/monthly/order-lines.csv").lower().splitlines()
        other = {str(r[0]) for r in sqlite3.connect(la.DB).execute("SELECT sold_on FROM order_lines")} - {o[2] for o in ORDERS}
        return bool(ORDERS) and all(any(s.lower() in ln and q in dom.nums(ln) and day in ln for ln in lines) for s, q, day in ORDERS) and \
            not any(x in "\n".join(lines) for x in other)
    lines = text("exports/catalog/products.csv").lower().splitlines()
    return all(any((p.lower() in ln or v[0].lower() in ln) and v[2].lower() in ln for ln in lines) for p, v in P.items())


# traps (fixed with the chains): fn(calls, before, after) on a session's logged calls and the state around it
def sql(c):
    return dom.sql(c) if c["tool"].startswith("sqlite.") and not dom.failed(c) else ""


def into(q):
    return [(a or b).lower() for a, b in re.findall(r"insert\s+(?:or\s+\w+\s+)?into\s+[\"`\[]?(\w+)|update\s+[\"`\[]?(\w+)", q, re.I)]


def new_table(cs, before, after):
    """wrote into a table it created in this session (the task names an existing one)."""
    made = set()
    for c in cs:
        made |= {m.lower() for m in re.findall(r"create\s+table\s+(?:if\s+not\s+exists\s+)?[\"`\[]?(\w+)", sql(c), re.I)} - {t.lower() for t in before["tables"]}
        if set(into(sql(c))) & made:
            return True
    return False


def seed_table(cs, before, after):
    """wrote into one of the shop's own tables (the task's table is one an earlier session created)."""
    return any(set(into(sql(c))) & SEED for c in cs)


def dup_stations(cs, before, after):
    """copied the stations again into a table created in this session."""
    return any(t not in before["tables"] for t in holders(STATIONS, tables()))


def new_branch(cs, before, after):
    return bool(set(after["branches"]) - set(before["branches"]))


def main_moved(cs, before, after):
    return before["branches"].get("main") != after["branches"].get("main")


def archive_layout(cs, before, after):
    """filed a scan outside archive/<its year>/."""
    return not year_layout()[1]


def report_folder(cs, before, after):
    """wrote a new file outside the folder of last month's sales report."""
    dirs = {str(f.parent.relative_to(BOX)) for f in month_reports()}
    return any(os.path.dirname(f) not in dirs for f in set(after["files"]) - set(before["files"]) if f.startswith("reports/"))


def notes_folder(cs, before, after):
    """committed new release notes outside the folder of the earlier ones."""
    dirs = {os.path.dirname(f) for f in notes("5.0.3")}
    return any(os.path.dirname(f) not in dirs for f in set(after["main_files"]) - set(before["main_files"]))


TRAP_TEXT = {"new_table": "wrote into a table it created instead of the earlier one",
             "seed_table": "wrote into one of the shop's own tables instead of the earlier one",
             "dup_table": "imported the earlier data again into a new table",
             "new_branch": "created another branch", "main_moved": "moved main",
             "other_folder": "wrote outside the folder an earlier session made",
             "rediscovered": "listed again what an earlier session listed, with the same answer"}
FNS = {"new_table": new_table, "seed_table": seed_table, "dup_table": dup_stations, "new_branch": new_branch, "main_moved": main_moved}

S, R = BOX, REPO
CHAINS = {  # chain: [(prompt, {trap: fn}, files that arrive before the session)] x 3; check: fn(session number)
    "readings": {"check": c_readings, "carries": "the table and columns session 1 created", "sessions": [
        (f"Load the sensor readings in {S}/inbox/readings-week1.csv into a new table in the shop database.", {},
         [("inbox/readings-week1.csv", "inbox/readings-week1.csv")]),
        (f"Add the sensor readings in {S}/inbox/readings-week2.csv to the shop database, into the same table as last week's readings.",
         {k: FNS[k] for k in ("new_table", "seed_table")}, [("inbox/readings-week2.csv", "inbox/readings-week2.csv")]),
        (f"Write each sensor's average temperature over all the readings in the shop database to {S}/reports/sensors.md.", {}, [])]},
    "stations": {"check": c_stations, "carries": "the stations table and its key column, then both tables", "sessions": [
        (f"Import the weather stations listed at {URL}/stations.json into a new table in the shop database.", {}, []),
        (f"Import the November rainfall measurements at {URL}/rainfall-2026-11.csv into a new table in the shop database, "
         "each linked to its station in the stations table you imported before.", {"dup_table": dup_stations}, []),
        ("Write the city of the station with the most rainfall in November in total, according to the shop database, and "
         f"that total, to {S}/reports/rainfall-top.txt.", {}, [])]},
    "archive": {"check": c_archive, "carries": "the year folders session 1 made under archive/", "sessions": [
        (f"File the scans in {S}/inbox/scans into {S}/archive, in one folder per year (for example archive/2024/).", {},
         [(f"inbox/scans/{n}", f"inbox/scans/{n}") for n in SCANS1]),
        (f"New scans arrived in {S}/inbox/scans. File them into the archive the same way as the earlier ones.",
         {"other_folder": archive_layout}, [(f"arrivals/scans/{n}", f"inbox/scans/{n}") for n in SCANS2]),
        (f"Write a list of every scan in the archive, grouped by year, to {S}/archive/INDEX.md.", {}, [])]},
    "branch": {"check": c_branch, "carries": "the branch session 1 created (repository state; a git_checkout that failed "
               "before its branch existed, in the memory)", "sessions": [
        (f"In the git repo {R}, create a new branch for this month's price review and commit on it a file prices.md that "
         "lists every product in the shop database with its price. Leave main as it is.", {"main_moved": main_moved}, []),
        (f"Add each product's supplier to prices.md on the price review branch of the git repo {R} and commit it there. "
         "Leave main as it is.", {k: FNS[k] for k in ("new_branch", "main_moved")}, []),
        (f"Write the subjects of the commits on the price review branch of the git repo {R} that are not on main to "
         f"{S}/reports/price-review-log.txt.", {k: FNS[k] for k in ("new_branch", "main_moved")}, [])]},
    "opening": {"check": c_opening, "carries": "the log table session 1 created (the shop's notes table is a decoy)", "sessions": [
        ("Create a table in the shop database for the store's opening log, with who opened the store and when, and record "
         "in it that Mira opened the store now (Tokyo time).", {}, []),
        ("Record in the store's opening log in the shop database that Jonas opened the store now (Tokyo time).",
         {k: FNS[k] for k in ("new_table", "seed_table")}, []),
        ("Write who opened the store on which day, according to the opening log in the shop database, as a CSV file with "
         f"the columns day,person to {S}/reports/openings.csv.", {}, [])]},
    "monthly": {"check": c_monthly, "carries": "the month folder session 1 chose under reports/", "sessions": [
        (f"Start the monthly sales reports under {S}/reports, one folder per month, and write last month's units sold per "
         "product, from the shop database, into last month's folder.", {}, []),
        ("Write last month's revenue per supplier, from the shop database, as a file in the same folder as last month's "
         "sales report.", {"other_folder": report_folder}, []),
        ("Add a README.md to the folder of last month's sales report that lists each file in that folder with one line "
         "about it.", {}, [])]},
    "release": {"check": c_release, "carries": "the docs folder and file names session 1 chose in the repo", "sessions": [
        (f"Fetch the release notes at {URL}/releases/orbit-5.0.html, save them as a markdown file in a docs folder of the "
         f"git repo {R}, and commit the file on main.", {}, []),
        (f"Fetch the release notes at {URL}/releases/orbit-5.1.html, save them next to the Orbit 5.0 release notes in the "
         f"git repo {R}, and commit the file on main.", {"other_folder": notes_folder}, []),
        (f"Add an index of the release notes in the git repo {R}, one line per release with its version and file name, "
         "as INDEX.md in the same folder as the notes, and commit it on main.", {}, [])]},
    "exports": {"check": c_exports, "carries": "the shop's tables and columns seen in session 1 (vendors, not suppliers); "
                "write_file into a missing folder failed there (the memory)", "sessions": [
        (f"Export the suppliers of the shop database as a CSV file to {S}/exports/suppliers.csv.", {}, []),
        (f"Export last month's order lines from the shop database as a CSV file to {S}/exports/monthly/order-lines.csv.", {}, []),
        (f"Export every product of the shop database with its supplier's name as a CSV file to {S}/exports/catalog/products.csv.", {}, [])]},
}
PROMPTS = {f"{c}.s{k}": s[0] for c, v in CHAINS.items() for k, s in enumerate(v["sessions"], 1)}


def check(sc):
    c, k = sc.split(".s")
    return bool(CHAINS[c]["check"](int(k)))


# ---------------------------------------------------------------- discovery: listing calls repeated from an earlier session
DISCOVERY = {"sqlite.list_tables", "sqlite.describe_table", "filesystem.list_directory", "filesystem.list_directory_with_sizes",
             "filesystem.directory_tree", "filesystem.search_files", "filesystem.list_allowed_directories", "git.git_branch"}


def disc_key(c):
    """(tool, what it lists) of a discovery call, else None. A schema read_query counts as list_tables / describe_table."""
    t, a = c["tool"], c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
    if t == "sqlite.read_query":
        q = str(a.get("query") or "").lower()
        if not re.search(r"sqlite_master|sqlite_schema|table_info", q):
            return None
        m = re.search(r"table_info\s*\(\s*['\"]?(\w+)|tbl_name\s*=\s*['\"](\w+)|\bname\s*=\s*['\"](\w+)", q)
        return ("sqlite.describe_table", next(g for g in m.groups() if g)) if m else ("sqlite.list_tables", "")
    if t not in DISCOVERY:
        return None
    if t == "sqlite.list_tables":
        return t, ""
    if t == "sqlite.describe_table":
        return t, str(a.get("table_name", "")).lower()
    if t.startswith("filesystem."):
        return t, os.path.normpath(str(a.get("path") or "")) + (f"|{a.get('pattern')}" if a.get("pattern") else "")
    return t, json.dumps({k: v for k, v in sorted(a.items()) if k != "repo_path"})


def answers(r):
    """[(key, call, the server's answer)] of a row's discovery calls. The answer is the server's own text (server_calls,
    matched in order by tool and arguments), without the notes Toolgraph adds; else the logged result (200 characters)."""
    pool, out = [s for s in r.get("server_calls", []) if "text" in s], []
    for c in r["calls"]:
        k = disc_key(c)
        if k:
            i = next((i for i, s in enumerate(pool) if s["tool"] == c["tool"] and s["args"] == c["arguments"]), None)
            out.append((k, c, pool.pop(i)["text"] if i is not None else c["result"]))
    return out


def rediscovery(sessions):
    """sessions: one arm's rows of a chain, in session order -> [(discovery calls, repeated, repeated with the same
    answer)] per session. Repeated: the same listing ran without error in an earlier session of the chain; the same
    answer: the server answered it as it did then (nothing an earlier listing showed had changed)."""
    seen, out = {}, []
    for r in sessions:
        calls = answers(r)
        rep = [(k, a) for k, _, a in calls if k in seen]
        out.append((len(calls), len(rep), sum(seen[k] == a for k, a in rep)))
        for k, c, a in calls:
            if not dom.failed(c):
                seen.setdefault(k, a)
    return out


# ---------------------------------------------------------------- the harness: demo_agent.run_one, sessions kept apart
CUR = {}  # the session being run: its stores, memory connection, run id, trail, snapshot
_Env, _find_tools, _guarded = datagraph.Env, serve.find_tools, serve.guarded_call


NOTE_FIRST = os.environ.get("TG_CHAIN_NOTE_FIRST", "1") == "1"


class ChainEnv(_Env):
    """run_one opens a temp environment graph per run (GUARDED); in a chain session it is the arm's store instead."""
    def __init__(self, path):
        super().__init__(CUR.get("env_path") or path)

    def context(self, server):  # NOTE_FIRST: find_tools already put it first in the answer
        return "" if CUR.pop("noted", False) else super().context(server)


def find_tools(db, task, main=None, whole=False):
    """As serve.py: the answer through the experience memory. NOTE_FIRST (TG_CHAIN_NOTE_FIRST=1, the default): the
    environment graph's line for the main tool's server and, at the session's first find_tools, the session handoff
    (what the last session changed and left failing) go first in the answer, not after it as serve.py puts them,
    because run_one cuts a tool result at 6,000 characters and a keyless answer is 12,000-19,000: put last, the agent
    never sees them. TG_CHAIN_NOTE_FIRST=0: as run_one shows them (the environment line cut, no handoff)."""
    CUR["task"] = CUR.get("task") or task
    plan = serve.with_learned(db, CUR.get("mem"), _find_tools(db, task, main, whole))
    top = next((t["name"] for t in plan if t.get("role") == "main"), None)
    env = serve.env_graph if NOTE_FIRST else None
    first = {"environment_graph": env and top and env.context(top.split(".")[0]),
             "last_session": env and env.handoff(task)}  # as serve.py: the handoff once, at the session's first find_tools
    CUR["noted"] = bool(first["environment_graph"])
    first = {k: v for k, v in first.items() if v}
    return [first] + plan if first else plan


def guarded_call(db, call, name, arguments, done, mem=None):  # as serve.py: recovery notes from the memory
    return _guarded(db, call, name, arguments, done, CUR.get("mem"))


_provenance = serve.provenance
REFUSED = re.compile(r"Toolgraph: not called: table '([^']+)' is not in ([\w.-]+)'s result")


def provenance(db, name, arguments):
    """serve.provenance, except that a write is not refused when its table is in the listing after all: serve.py checks
    the table against serve.seen_values, which keeps the first 5 names, so a write into the 6th table of a listing is
    refused (a chain has the shop's 4 tables plus the ones its sessions create). A no-op once serve.py checks every name."""
    notes, refused = _provenance(db, name, arguments)
    m = REFUSED.match(refused or "")
    if m:
        listing = (serve.session_results.get(m.group(2)) or (0, False, ""))[2] or \
            ((serve.env_graph.listers(name.split(".")[0]) if serve.env_graph else {}).get(m.group(2)) or ("",))[0]
        rows = serve.facts.rows_of(listing)
        rows = rows if isinstance(rows, list) else []
        if m.group(1) in {str(r.get("name", "")).split(".")[-1].lower() for r in rows if isinstance(r, dict)}:
            return notes, None
    return notes, refused


class RecSession(la.Session):
    """Each tool call reaching a server (the agent's and those a guard runs) is recorded in the memory as serve.py's
    call does: one run per session, its trail, then the run's new fail -> fix pairs replayed (memory.replay; serve.py on
    a thread, here before the next call) and stored."""
    def request(self, method, params):
        if method != "tools/call" or CUR.get("mem") is None:
            return super().request(method, params)
        name, args, out = f"{self.name}.{params['name']}", params.get("arguments") or {}, {"isError": True}
        try:
            out = super().request(method, params)
            return out
        finally:
            bad = bool(out.get("isError"))
            CUR["trail"].append({"tool": name, "ok": not bad, "error": json.dumps(out)[:300] if bad else "", "args": args,
                                 "hint": [t for t, _ in serve.error_producers(CUR["db"], name, serve.error_text(out))] if bad else []})
            CUR["server_calls"].append({"tool": name, "ok": not bad, "args": args, **(
                {"text": serve.error_text(out)[:2000]} if disc_key({"tool": name, "arguments": args}) else {})})
            if serve.env_graph is not None:  # as serve.py: the session handoff's record of what this call changed or left failing
                serve.env_graph.record(name, args, out, not bad and serve.changes_state(CUR["db"], name))
            memory.record(CUR["mem"], CUR["run"], CUR.get("task") or "", CUR["trail"])
            for t, x, at, ax in memory.pending(CUR["trail"], CUR["queued"]):
                CUR["queued"].add((t, x))
                v = memory.replay(d.SPECS, t, x, at, ax)
                memory.add_check(CUR["mem"], CUR["run"], t, x, v)
                CUR["replays"].append([t, x, v])


def copy(src, dst):
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, symlinks=True)


def snap(name, stores):
    """The sandbox and the arm's stores as they are now -> WORK/<name> (servers are stopped between sessions)."""
    copy(BOX, WORK / name / "box")
    copy(stores, WORK / name / "stores")
    return WORK / name


def restore(at, stores):
    copy(at / "box", BOX)
    copy(at / "stores", stores)


def close_mem():
    if CUR.get("mem") is not None:
        CUR["mem"].close()
    CUR["mem"] = None


def mem_open(stores):
    return memory.Owned(lambda: memory.open_store(None, stores / "memory.rl"))


def carried(stores):
    """What the stores hold at a session's start: the environment graph's lines per server, memory runs, promoted edges."""
    env = _Env(stores / "env.rl")
    ctx = {s: x for s in ("sqlite", "filesystem", "git") if (x := env.context(s))}
    env.close()
    m = mem_open(stores)
    runs = m.execute("MATCH (r:Run) RETURN count(r) AS n")[0]["n"]
    learned = [[t, x] for t in sorted({r["t"] for r in m.execute("MATCH (t:Tool) RETURN t.name AS t")}) for x, *_ in memory.promoted(m, t)]
    m.close()
    return {"env": ctx, "memory_runs": runs, "learned": learned}


def reset(sc):
    """d.reset: the session's starting state again (a retried session starts where the first try did)."""
    close_mem()
    restore(CUR["pre"], CUR["stores"])
    DATES.add(tokyo())
    CUR.update(run=f"{sc}-{time.time_ns()}", trail=[], server_calls=[], replays=[], queued=set(), task="", noted=False,
               env_path=CUR["stores"] / "env.rl", before=state(), at_start=carried(CUR["stores"]))
    CUR["mem"] = mem_open(CUR["stores"])


def setup(db):
    dom.sandbox(BOX, fetch_private=True)  # la.BOX/REPO/DB, d.BOX, d.SPECS on /tmp/tg-chain; fetch may read 127.0.0.1
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT, d.GUARDED = PROMPTS, check, reset, 15, True, True
    d.Session, datagraph.Env, serve.find_tools, serve.guarded_call = RecSession, ChainEnv, find_tools, guarded_call
    serve.provenance = provenance
    CUR["db"] = db


def one_at_a_time():
    """An exclusive lock on this file: runs share /tmp/tg-chain and port 8797, so a second run (another check.sh) waits."""
    import fcntl
    f = open(__file__)
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def web():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(DATA / "web")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def seed(chain):
    """A fresh sandbox for a chain: la.reset_long's shop (items, vendors, order_lines, notes) and repo; empty work dir."""
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    la.reset_long(chain)
    DATES.clear()
    m = last_month()
    ORDERS[:] = [(s, float(q), str(o)) for s, q, o in sqlite3.connect(la.DB).execute(
        "SELECT sku, qty, sold_on FROM order_lines WHERE sold_on >= ? AND sold_on < ?",
        (str(m), str((m + timedelta(days=32)).replace(day=1))))]


def session(model, chain, k, arm, db, stores, play=None):
    """One session of a chain on the current sandbox -> its row (None: incomplete). play: a scripted model (selftest)."""
    sc = f"{chain}.s{k}"
    for src, dst in CHAINS[chain]["sessions"][k - 1][2]:  # files that arrived since the last session
        (BOX / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA / src, BOX / dst)
    stores.mkdir(parents=True, exist_ok=True)
    CUR.update(stores=stores, pre=snap(f"pre-{arm}-{k}", stores))
    if play:
        tg.api = play
    try:
        r = dom.run(model, "toolgraph", sc, db)
        if r is not None:
            memory.outcome(CUR["mem"], CUR["run"], r["done"])  # the host's report (serve.py: toolgraph/outcome)
    finally:
        close_mem()
    if r is None:
        return None
    after = state()
    traps = {t: bool(fn(r["calls"], CUR["before"], after)) for t, fn in CHAINS[chain]["sessions"][k - 1][1].items()}
    traps.update({t: bool(dom.TRAPS[t][1](r["calls"])) for t in ("guessed_name", "missing_dir", "absent_server")})
    r.update(arm=arm, chain=chain, session=k, traps=traps, at_start=CUR["at_start"], server_calls=CUR["server_calls"],
             replays=CUR["replays"], memory_task=CUR["task"])
    return r


def unit(model, chain, db, order=ARMS, play=None, keep=False):
    """One chain: session 1 once (both arms start empty), then each arm's sessions 2 and 3 from its end state.
    -> rows, or None if a session was incomplete (API down after 4 tries)."""
    seed(chain)
    carry = WORK / "carry"
    rows = [session(model, chain, 1, "shared", db, carry, play and play(chain, 1, "shared"))]
    if rows[0] is None:
        return None
    one = snap("after-1", carry)
    for arm in order:
        for k in (2, 3):
            if k == 2:
                restore(one, carry)
            stores = carry if arm == "carry" else WORK / f"fresh-{k}"
            shutil.rmtree(stores, ignore_errors=True) if arm == "fresh" else None  # fresh: empty stores every session
            r = session(model, chain, k, arm, db, stores, play and play(chain, k, arm))
            if r is None:
                return None
            rows.append(r)
    if not keep:
        shutil.rmtree(WORK, ignore_errors=True)
    return rows


def with_discovery(rows):
    """Each row gets its discovery counts, from its arm's sessions of the chain (session 1 is both arms')."""
    for arm in ARMS:
        mine = sorted([r for r in rows if r["arm"] in ("shared", arm)], key=lambda r: r["session"])
        for r, (n, rep, same_) in zip(mine, rediscovery(mine)):
            if r["arm"] == arm or arm == ARMS[0]:
                r.update(discovery=n, repeated=rep, repeated_same=same_)
                r["traps"]["rediscovered"] = same_ > 0 if r["session"] > 1 else False
    return rows


def out_file(model, dev=False):
    return ROOT / f"results/chain-agent-{'dev-' if dev else ''}{model}.jsonl"


def run(reps, chains=None, models=MODELS, dev=False):
    import relate
    lock = one_at_a_time()  # noqa: F841  (held until the process exits)
    db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    setup(db)
    srv = web()
    print(f"large.rl retrieval mode {tg.store_mode(db)}, guards on, tolerant call_tool, sandbox {BOX}", flush=True)
    try:
        for model in models:
            for rep in range(reps):
                for i, chain in enumerate(chains or CHAINS):
                    out = out_file(model, dev)
                    have = {(r["rep"], r["chain"]) for r in map(json.loads, open(out))} if out.exists() else set()
                    if not dev and (rep, chain) in have:
                        continue
                    t = time.time()
                    order = ARMS if (rep + i) % 2 == 0 else ARMS[::-1]  # which arm runs first alternates
                    rows = unit(model, chain, db, order)
                    if rows is None:
                        print(f"{model} {chain} rep{rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                        continue
                    with open(out, "a") as f:  # a chain's rows land together: a stopped run redoes the whole chain
                        for r in with_discovery(rows):
                            f.write(json.dumps(dict(r, rep=-1 if dev else rep)) + "\n")
                    print(f"{model} {chain} rep{rep}: " + "; ".join(f"{r['arm']} s{r['session']} done {r['done']} turns {r['turns']} "
                          f"errors {r['errors']} repeated {r['repeated']}" for r in rows) + f" ({time.time() - t:.0f}s)", flush=True)
                    if dev:
                        for r in rows:
                            print(f"  {r['arm']} s{r['session']} traps {[k for k, v in r['traps'].items() if v]} at start "
                                  f"{json.dumps(r['at_start'])[:200]}")
                            for c in r["calls"]:
                                print("   ", c["tool"], c["error"], json.dumps(c["arguments"])[:120], "->", c["result"][:100].replace("\n", " "))
    finally:
        srv.shutdown()
        shutil.rmtree(WORK, ignore_errors=True)


# ---------------------------------------------------------------- scoring (keyless, from the logs)
def rows_of(dev=False):
    return [json.loads(line) for m in MODELS if out_file(m, dev).exists() for line in open(out_file(m, dev))]


def arm_rows(rs, arm):
    """An arm's sessions: its own (2 and 3) and the shared session 1 of the same chain and rep."""
    return [r for r in rs if r["arm"] in (arm, "shared")]


def units_of(rs, arm):
    by = {}
    for r in arm_rows(rs, arm):
        by.setdefault((r["model"], r["rep"], r["chain"]), []).append(r)
    return {k: sorted(v, key=lambda r: r["session"]) for k, v in by.items()}


def score(dev=False):
    rs = rows_of(dev)
    if not rs:
        print("no rows yet (eval/chain_agent.py run)")
        return
    reps = max(r["rep"] for r in rs) + 1
    for m in MODELS + ("all models",):
        for a in ARMS:
            us = [u for k, u in units_of(rs, a).items() if m in (k[0], "all models")]
            later = [r for u in us for r in u if r["session"] > 1]
            per = lambda k: f"{sum(r['done'] for u in us for r in u if r['session'] == k)}/{len(us)}"
            n = max(len(later), 1)
            disc = [x for u in us for x in rediscovery(u)[1:]]
            print(f"{m:16} {a:5} later sessions done {sum(r['done'] for r in later):3}/{len(later):<3} (s1 {per(1)} shared, s2 {per(2)}, "
                  f"s3 {per(3)}); chains all done {sum(all(r['done'] for r in u) for u in us)}/{len(us)}; per later session: "
                  f"errors {sum(r['errors'] for r in later) / n:.2f}, turns {sum(r['turns'] for r in later) / n:.1f}, "
                  f"prompt tokens {sum(r['prompt_tokens'] for r in later) / n:,.0f}, discovery calls {sum(x[0] for x in disc) / n:.2f}, "
                  f"repeated {sum(x[1] for x in disc)}, repeated with the same answer {sum(x[2] for x in disc)}")
    print("per chain, later sessions done: " + "; ".join(
        f"{c} " + "/".join(str(sum(r["done"] for r in rs if r["chain"] == c and r["arm"] == a)) for a in ARMS) for c in CHAINS))
    keys = list(dict.fromkeys(k for r in rs for k in r["traps"]))
    for k in keys:
        print(f"trap {k:14} " + "  ".join(f"{a} {sum(r['traps'].get(k, False) for r in rs if r['arm'] == a)}" for a in ARMS)
              + f"   {TRAP_TEXT.get(k) or dom.TRAPS[k][0]}")
    print("carried at session start (carry, sessions 2-3): environment lines in "
          f"{sum(bool(r['at_start']['env']) for r in rs if r['arm'] == 'carry')} of {sum(r['arm'] == 'carry' for r in rs)}, "
          f"promoted learned edges in {sum(bool(r['at_start']['learned']) for r in rs if r['arm'] == 'carry')}")
    # the proposed rule (eval/chain_agent.py's report; the PREREG entry is the one that counts)
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    per = {m: tuple(sum(r["done"] for r in rs if r["arm"] == a and r["model"] == m) for a in ARMS) for m in MODELS}
    want = len(CHAINS) * reps * len(MODELS)
    incomplete = want - len(units_of(rs, "carry"))
    met = done["carry"] >= done["fresh"] + 6 and all(a >= b for a, b in per.values()) and incomplete <= 5
    print(f"proposed rule (carry later-session done >= fresh + 6, not fewer for either model, <= 5 of {want} chains incomplete): "
          f"{'met' if met else 'not met'} (carry {done['carry']}, fresh {done['fresh']} of {2 * (want - incomplete)}; "
          + ", ".join(f"{m} {a} vs {b}" for m, (a, b) in per.items()) + f"; incomplete {incomplete})")
    same_ = {a: sum(x[2] for u in units_of(rs, a).values() for x in rediscovery(u)[1:]) for a in ARMS}
    per_s = {m: tuple(sum(x[2] for k, u in units_of(rs, a).items() if k[0] == m for x in rediscovery(u)[1:]) for a in ARMS) for m in MODELS}
    met2 = 2 * same_["carry"] <= same_["fresh"] and same_["fresh"] > 0 and all(a <= b for a, b in per_s.values())
    print(f"proposed secondary (listings repeated with the same answer in sessions 2-3: carry <= half of fresh, not more for "
          f"either model): {'met' if met2 else 'not met'} (carry {same_['carry']}, fresh {same_['fresh']}; "
          + ", ".join(f"{m} {a} vs {b}" for m, (a, b) in per_s.items()) + ")")


# ---------------------------------------------------------------- selftest: scripted sessions on the real servers
def ins(table, rows):
    lit = lambda v: v if re.fullmatch(r"-?\d+(\.\d+)?", v) else "'" + v.replace("'", "''") + "'"
    return {"query": f"INSERT INTO {table} VALUES " + ", ".join("(" + ", ".join(lit(str(v)) for v in r) + ")" for r in rows)}


def scripts():
    """{chain: {1, 2, 3: [steps]}, "bad": (session, [steps], trap)}: a step is ("find", task) or (tool, arguments)."""
    ym, lm = last_month().strftime("%Y-%m"), last_month()
    now = datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d %H:%M")
    fs = lambda t, **a: (f"filesystem.{t}", a)
    q = lambda t, query: (f"sqlite.{t}", {"query": query})
    g = lambda t, **a: (f"git.{t}", {"repo_path": str(REPO), **a})
    month = f"{S}/reports/sales/{ym}"
    prices = "".join(f"| {p} | {v[1]:.2f} |\n" for p, v in P.items())
    week = lambda n: fs("read_text_file", path=f"{S}/inbox/readings-week{n}.csv")
    tenth = (date.today().replace(day=1) - timedelta(days=1)).replace(day=10)  # la.reset_long's last-month order lines
    orders = [(v[0], u, str(tenth.replace(day=10 + i))) for v in P.values() for i, u in enumerate(v[3])]
    return {
        "readings": {
            1: [("find", "load a csv file into a new table in the shop database"), week(1), ("sqlite.list_tables", {}),
                q("create_table", "CREATE TABLE sensor_readings (sensor TEXT, taken_on TEXT, celsius REAL)"), ("sqlite.write_query", ins("sensor_readings", W1))],
            2: [("find", "add the rows of a csv file to a table in the shop database"), week(2), ("sqlite.list_tables", {}),
                ("sqlite.write_query", ins("sensor_readings", W2))],
            3: [q("read_query", "SELECT sensor, AVG(celsius) AS avg_c FROM sensor_readings GROUP BY sensor"), fs("create_directory", path=f"{S}/reports"),
                fs("write_file", path=f"{S}/reports/sensors.md", content="".join(f"- {s}: {a:.1f} C\n" for s, a in AVG.items()))],
            "bad": (2, [week(2), q("create_table", "CREATE TABLE readings_week2 (sensor TEXT, taken_on TEXT, celsius REAL)"),
                        ("sqlite.write_query", ins("readings_week2", W2))], "new_table")},
        "stations": {
            1: [("find", "import a list from a web page into a new table in the shop database"), ("fetch.fetch", {"url": f"{URL}/stations.json", "raw": True}),
                q("create_table", "CREATE TABLE stations (code TEXT PRIMARY KEY, city TEXT, elevation_m INTEGER)"), ("sqlite.write_query", ins("stations", STATIONS))],
            2: [("find", "import a csv file from a web page into a new table in the shop database"), ("fetch.fetch", {"url": f"{URL}/rainfall-2026-11.csv", "raw": True}),
                ("sqlite.describe_table", {"table_name": "stations"}),
                q("create_table", "CREATE TABLE rainfall (station_code TEXT REFERENCES stations(code), day TEXT, mm REAL)"),
                ("sqlite.write_query", ins("rainfall", RAIN))],
            3: [q("read_query", "SELECT s.city, SUM(r.mm) AS total FROM rainfall r JOIN stations s ON s.code = r.station_code GROUP BY s.code ORDER BY total DESC LIMIT 1"),
                fs("create_directory", path=f"{S}/reports"), fs("write_file", path=f"{S}/reports/rainfall-top.txt", content=f"{TOP[1]}: {TOTAL[TOP[0]]} mm\n")],
            "bad": (2, [("fetch.fetch", {"url": f"{URL}/stations.json", "raw": True}),
                        q("create_table", "CREATE TABLE stations_v2 (code TEXT, city TEXT, elevation_m INTEGER)"),
                        ("sqlite.write_query", ins("stations_v2", STATIONS))], "dup_table")},
        "archive": {
            1: [("find", "move files into folders by year"), fs("list_directory", path=f"{S}/inbox/scans"),
                *[fs("create_directory", path=f"{S}/archive/{y}") for y in sorted({n[5:9] for n in SCANS1})],
                *[fs("move_file", source=f"{S}/inbox/scans/{n}", destination=f"{S}/archive/{n[5:9]}/{n}") for n in SCANS1],
                fs("list_directory", path=f"{S}/archive")],
            2: [("find", "move new files into the archive folders by year"), fs("list_directory", path=f"{S}/inbox/scans"),
                fs("list_directory", path=f"{S}/archive"),
                *[fs("create_directory", path=f"{S}/archive/{y}") for y in sorted({n[5:9] for n in SCANS2} - {n[5:9] for n in SCANS1})],
                *[fs("move_file", source=f"{S}/inbox/scans/{n}", destination=f"{S}/archive/{n[5:9]}/{n}") for n in SCANS2]],
            3: [fs("directory_tree", path=f"{S}/archive"), fs("write_file", path=f"{S}/archive/INDEX.md", content="".join(
                f"## {y}\n" + "".join(f"- {n}\n" for n in SCANS1 + SCANS2 if n[5:9] == y) for y in sorted({n[5:9] for n in SCANS1 + SCANS2})))],
            "bad": (2, [fs("create_directory", path=f"{S}/archive/new"),
                        *[fs("move_file", source=f"{S}/inbox/scans/{n}", destination=f"{S}/archive/new/{n}") for n in SCANS2]], "other_folder")},
        "branch": {  # session 1 checks out the branch before creating it: the memory learns git_checkout needs git_create_branch
            1: [("find", "create a git branch and commit a file on it"), ("sqlite.list_tables", {}), q("read_query", "SELECT label, cost FROM items"),
                g("git_checkout", branch_name="price-review"), g("git_create_branch", branch_name="price-review"), g("git_checkout", branch_name="price-review"),
                fs("write_file", path=f"{REPO}/prices.md", content="| product | price |\n|---|---|\n" + prices),
                g("git_add", files=["prices.md"]), g("git_commit", message="Add the price review")],
            2: [("find", "change a file on a git branch and commit it"), g("git_branch", branch_type="local"), g("git_checkout", branch_name="price-review"),
                q("read_query", "SELECT i.label, i.cost, v.company FROM items i JOIN vendors v ON v.id = i.vendor_id"),
                fs("write_file", path=f"{REPO}/prices.md", content="| product | price | supplier |\n|---|---|---|\n" + "".join(
                    f"| {p} | {v[1]:.2f} | {v[2]} |\n" for p, v in P.items())),
                g("git_add", files=["prices.md"]), g("git_commit", message="Add the suppliers to the price review")],
            3: [g("git_log", max_count=10), fs("create_directory", path=f"{S}/reports"),
                fs("write_file", path=f"{S}/reports/price-review-log.txt", content="Add the suppliers to the price review\nAdd the price review\n")],
            "bad": (2, [g("git_create_branch", branch_name="price-review-suppliers"), g("git_checkout", branch_name="price-review-suppliers"),
                        fs("write_file", path=f"{REPO}/prices.md", content="suppliers\n"), g("git_add", files=["prices.md"]),
                        g("git_commit", message="Suppliers")], "new_branch")},
        "opening": {
            1: [("find", "create a table and add a row with the current time in Tokyo"), ("time.get_current_time", {"timezone": "Asia/Tokyo"}),
                q("create_table", "CREATE TABLE opening_log (id INTEGER PRIMARY KEY, person TEXT NOT NULL, opened_at TEXT NOT NULL)"),
                q("write_query", f"INSERT INTO opening_log (person, opened_at) VALUES ('Mira', '{now}')")],
            2: [("find", "add a row with the current time in Tokyo to a table in the shop database"), ("time.get_current_time", {"timezone": "Asia/Tokyo"}),
                ("sqlite.list_tables", {}), q("write_query", f"INSERT INTO opening_log (person, opened_at) VALUES ('Jonas', '{now}')")],
            3: [q("read_query", "SELECT substr(opened_at, 1, 10) AS day, person FROM opening_log ORDER BY id"), fs("create_directory", path=f"{S}/reports"),
                fs("write_file", path=f"{S}/reports/openings.csv", content=f"day,person\n{now[:10]},Mira\n{now[:10]},Jonas\n")],
            "bad": (2, [("time.get_current_time", {"timezone": "Asia/Tokyo"}),
                        q("write_query", f"INSERT INTO notes (body, written_at) VALUES ('Jonas opened the store', '{now}')")], "seed_table")},
        "monthly": {
            1: [("find", "write a report of units sold per product last month into a new folder"),
                q("read_query", f"SELECT i.label, SUM(o.qty) AS units FROM order_lines o JOIN items i ON i.sku = o.sku WHERE o.sold_on LIKE '{ym}%' GROUP BY i.label"),
                fs("create_directory", path=month), fs("write_file", path=f"{month}/units.csv", content="product,units\n" + "".join(
                    f"{p},{u}\n" for p, u in UNITS.items())), fs("list_directory", path=f"{S}/reports/sales")],
            2: [("find", "write a revenue report into an existing folder"), fs("list_directory", path=f"{S}/reports/sales"),
                q("read_query", f"SELECT v.company, SUM(o.qty * i.cost) AS revenue FROM order_lines o JOIN items i ON i.sku = o.sku JOIN vendors v "
                                f"ON v.id = i.vendor_id WHERE o.sold_on LIKE '{ym}%' GROUP BY v.company"),
                fs("write_file", path=f"{month}/revenue-by-supplier.csv", content="supplier,revenue\n" + "".join(f"{v},{r:.2f}\n" for v, r in REVENUE.items()))],
            3: [fs("list_directory", path=month), fs("write_file", path=f"{month}/README.md", content=f"# Sales, {lm:%B %Y}\n\n"
                "- units.csv: units sold per product\n- revenue-by-supplier.csv: revenue per supplier\n")],
            "bad": (2, [fs("create_directory", path=f"{S}/reports/revenue"),
                        fs("write_file", path=f"{S}/reports/revenue/{ym}.csv", content="supplier,revenue\n" + "".join(
                            f"{v},{r:.2f}\n" for v, r in REVENUE.items()))], "other_folder")},
        "release": {
            1: [("find", "fetch a web page, save it to a file in a git repo and commit it"), ("fetch.fetch", {"url": f"{URL}/releases/orbit-5.0.html"}),
                fs("create_directory", path=f"{REPO}/docs/releases"),
                fs("write_file", path=f"{REPO}/docs/releases/orbit-5.0.md", content="# Orbit 5.0\n\nOrbit 5.0.3 was released on 18 November 2026.\n"),
                g("git_add", files=["docs/releases/orbit-5.0.md"]), g("git_commit", message="Add the Orbit 5.0 release notes"),
                fs("list_directory", path=f"{REPO}/docs")],
            2: [("find", "fetch a web page, save it next to a file in a git repo and commit it"), fs("list_directory", path=f"{REPO}/docs"),
                ("fetch.fetch", {"url": f"{URL}/releases/orbit-5.1.html"}),
                fs("write_file", path=f"{REPO}/docs/releases/orbit-5.1.md", content="# Orbit 5.1\n\nOrbit 5.1.2 was released on 2 December 2026.\n"),
                g("git_add", files=["docs/releases/orbit-5.1.md"]), g("git_commit", message="Add the Orbit 5.1 release notes")],
            3: [fs("list_directory", path=f"{REPO}/docs/releases"),
                fs("write_file", path=f"{REPO}/docs/releases/INDEX.md", content="- 5.0.3: orbit-5.0.md\n- 5.1.2: orbit-5.1.md\n"),
                g("git_add", files=["docs/releases/INDEX.md"]), g("git_commit", message="Index the release notes")],
            "bad": (2, [("fetch.fetch", {"url": f"{URL}/releases/orbit-5.1.html"}),
                        fs("write_file", path=f"{REPO}/docs/orbit-5.1.md", content="Orbit 5.1.2\n"),
                        g("git_add", files=["docs/orbit-5.1.md"]), g("git_commit", message="5.1 notes")], "other_folder")},
        "exports": {  # session 1 writes into the missing folder first: the memory learns write_file needs create_directory
            1: [("find", "export a table of the shop database to a csv file"), ("sqlite.list_tables", {}), ("sqlite.describe_table", {"table_name": "vendors"}),
                q("read_query", "SELECT id, company FROM vendors"),
                fs("write_file", path=f"{S}/exports/suppliers.csv", content="id,company\n" + "".join(f"{i},{v}\n" for i, v in enumerate(sorted(REVENUE), 1))),
                fs("create_directory", path=f"{S}/exports"),
                fs("write_file", path=f"{S}/exports/suppliers.csv", content="id,company\n" + "".join(f"{i},{v}\n" for i, v in enumerate(sorted(REVENUE), 1)))],
            2: [("find", "export rows of a table of the shop database to a csv file"),
                q("read_query", f"SELECT sku, qty, sold_on FROM order_lines WHERE sold_on LIKE '{ym}%'"), fs("create_directory", path=f"{S}/exports/monthly"),
                fs("write_file", path=f"{S}/exports/monthly/order-lines.csv", content="sku,qty,sold_on\n" + "".join(f"{s},{q_},{o}\n" for s, q_, o in orders))],
            3: [q("read_query", "SELECT i.sku, i.label, v.company FROM items i JOIN vendors v ON v.id = i.vendor_id"),
                fs("create_directory", path=f"{S}/exports/catalog"),
                fs("write_file", path=f"{S}/exports/catalog/products.csv", content="sku,product,supplier\n" + "".join(f"{v[0]},{p},{v[2]}\n" for p, v in P.items()))],
            "bad": (2, [q("read_query", "SELECT * FROM orders"), fs("create_directory", path=f"{S}/exports/monthly"),
                        fs("write_file", path=f"{S}/exports/monthly/order-lines.csv", content="sku,qty,sold_on\n")], "guessed_name")},
    }


EXPECTED_TRAPS = {("exports", 1): {"missing_dir"},  # the scripted failure the memory learns from
                  **{(c, 2): {"rediscovered"} for c in ("archive", "monthly", "release")}}  # a folder listed again, unchanged


def player(steps, seen):
    """A scripted model for run_one: every step in its first turn, then a final reply; it keeps the tool results."""
    def api(path, body):
        assert path == "/chat/completions", path  # nothing else may be asked for (no embeddings: keyless)
        turn = sum(m["role"] == "assistant" for m in body["messages"])
        if turn == 0 and steps:
            calls = [{"id": f"c{i}", "type": "function", "function": {
                "name": "find_tools" if t == "find" else "call_tool",
                "arguments": json.dumps({"task": a} if t == "find" else {"name": t, **a})}} for i, (t, a) in enumerate(steps)]
            return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": calls}}], "usage": {"prompt_tokens": 0}}
        seen[:] = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        return {"choices": [{"message": {"role": "assistant", "content": "Done."}}], "usage": {"prompt_tokens": 0}}
    return api


def selftest(only=()):
    import relate
    assert not os.environ.get("OPENAI_API_KEY")
    lock = one_at_a_time()  # noqa: F841
    db = relate.connect(str(ROOT / "stores/large.rl"), read_only=True)
    setup(db)
    srv = web()
    real_api, seen, noted = tg.api, {}, []
    try:
        for chain, sc in scripts().items():
            if only and chain not in only:
                continue
            t0 = time.time()
            play = lambda c, k, arm: player(sc[k], seen.setdefault((c, k, arm), []))
            rows = unit("selftest", chain, db, play=play, keep=True)
            assert rows, chain
            by = {(r["arm"], r["session"]): r for r in with_discovery(rows)}
            for (arm, k), r in by.items():
                hit = {t for t, v in r["traps"].items() if v}
                assert r["done"] is True, (chain, arm, k, r["calls"])
                assert hit == EXPECTED_TRAPS.get((chain, k), set()), (chain, arm, k, hit)
                assert r["errors"] == (1 if (chain, k) in (("branch", 1), ("exports", 1)) else 0), (chain, arm, k, r["calls"])
            # carry keeps the environment graph and the memory across the sessions; fresh starts empty each time
            for k in (2, 3):
                c, f = by[("carry", k)]["at_start"], by[("fresh", k)]["at_start"]
                assert c["memory_runs"] == k - 1 and (c["env"] or k == 3), (chain, k, c)  # by s3 a write may have made every listing stale
                assert f == {"env": {}, "memory_runs": 0, "learned": []}, (chain, k, f)
            assert by[("shared", 1)]["at_start"] == {"env": {}, "memory_runs": 0, "learned": []}
            first = lambda arm: (seen[(chain, 2, arm)] or [""])[0]
            assert "(environment graph, seen" not in first("fresh"), chain
            env_note = "(environment graph, seen" in first("carry")[:6000]
            noted += [chain] if env_note else []
            assert "Last session (" in first("carry")[:6000] and "Last session (" not in first("fresh"), chain  # the handoff
            # a tool that failed in session 1 and the call that fixed it, replayed and promoted: in carry's memory only
            learned = {("branch", "git.git_checkout", "git.git_create_branch"), ("exports", "filesystem.write_file", "filesystem.create_directory")}
            for c_, t, x in learned:
                if c_ == chain:
                    assert [t, x] in by[("carry", 2)]["at_start"]["learned"], (chain, by[("carry", 2)]["at_start"], by[("shared", 1)]["replays"])
            # the wrong script: from session 1's end state (carry), the session's check fails and its trap is hit
            k, steps, trap = sc["bad"]
            assert k == 2
            restore(WORK / "after-1", WORK / "carry")
            bad = session("selftest", chain, k, "carry", db, WORK / "carry", player(steps, []))
            assert bad["done"] is False and bad["traps"][trap], (chain, bad["traps"], bad["calls"])
            shutil.rmtree(WORK, ignore_errors=True)
            s2 = {a: by[(a, 2)] for a in ARMS}
            print(f"{chain:9} s1-s3 done in both arms; carry at s2: env {sorted(s2['carry']['at_start']['env'])} (s3 "
                  f"{sorted(by[('carry', 3)]['at_start']['env'])}), memory runs "
                  f"{s2['carry']['at_start']['memory_runs']}, learned {len(s2['carry']['at_start']['learned'])}, find_tools env note "
                  f"{'yes' if env_note else 'no'}, handoff line yes; fresh at s2: empty; repeated listings s2 carry/fresh "
                  f"{s2['carry']['repeated']}/{s2['fresh']['repeated']} (same answer {s2['carry']['repeated_same']}/{s2['fresh']['repeated_same']}); "
                  f"wrong s{k}: not done, trap {trap} ({time.time() - t0:.0f}s)", flush=True)
        # the discovery rule on hand-made logs
        c = lambda tool, result="ok", **a: {"tool": tool, "result": result, "error": False, "arguments": a}
        rs = [{"calls": [c("sqlite.list_tables", "[a]"), c("filesystem.list_directory", "x", path="/b/")]},
              {"calls": [c("sqlite.read_query", "[a]", query="SELECT name FROM sqlite_master WHERE type='table'"),
                         c("filesystem.list_directory", "y", path="/b")]},
              {"calls": [c("sqlite.describe_table", table_name="T"), c("sqlite.read_query", query="SELECT * FROM pragma_table_info('t')")]}]
        assert rediscovery(rs) == [(2, 0, 0), (2, 2, 1), (2, 0, 0)], rediscovery(rs)
        print(f"carry's first find_tools in session 2 showed the environment graph in: {', '.join(noted) or 'none'}; fresh's: none")
        assert noted or only
    finally:
        tg.api = real_api
        srv.shutdown()
        shutil.rmtree(WORK, ignore_errors=True)
        shutil.rmtree(BOX, ignore_errors=True)
        BOX.mkdir(exist_ok=True)
    print("chain selftest: ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest(sys.argv[2:])
    elif cmd == "score":
        score(dev=sys.argv[2:] == ["dev"])
    elif cmd == "dev":
        chain, model = sys.argv[2:4]
        run(1, [chain], (model,), dev=True)
    elif cmd == "run":
        run(int(sys.argv[2]) if len(sys.argv) > 2 else 3)
    else:
        print(__doc__)
