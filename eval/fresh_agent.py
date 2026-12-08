"""Guards on, graph removed, on 8 tasks never run before (PREREG "Guards A/B on new tasks"). The guards A/B
(eval/noedges_agent.py, TG_TAG=guards) met its rule on eval/domains_agent.py's 8 tasks, but the guards were written after
two runs on those tasks. These 8 are new: written after the guards, on the same 8 real servers (git, sqlite, fetch,
memory, filesystem among them), own sandbox /tmp/tg-fresh, own pages data/fresh-web on 127.0.0.1:8789, own end-state
checks and traps. Arms as the guards A/B: toolgraph on stores/large.rl and toolgraph-noedges on the same store with every
relationship deleted, both through serve.guarded_call with a fresh environment graph per run.

  .venv/bin/python eval/fresh_agent.py selftest              # no LLM: reset fails every check, a scripted end state passes
  .venv/bin/python eval/fresh_agent.py dev SC ARM MODEL      # one unscored run -> results/fresh-agent-dev-<model>.jsonl
  .venv/bin/python eval/fresh_agent.py run [reps]            # 96 runs -> results/fresh-agent-<model>.jsonl
  .venv/bin/python eval/fresh_agent.py score                 # keyless re-score of the logs and the pre-registered rule

TG_FRESH=1k (PREREG "Guards A/B on 1,003 tools"): the same tasks on stores/large1k.rl and a copy with every relationship
deleted, own sandbox /tmp/tg-fresh1k, results/fresh-agent-1k-<model>.jsonl.
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import datetime  # noqa: E402
import os  # noqa: E402
import functools  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
import threading  # noqa: E402

import domains_agent as dom  # noqa: E402
import large_agent as la  # noqa: E402
import noedges_agent as ne  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = dom.ROOT
K1 = os.environ.get("TG_FRESH") == "1k"
FBOX = Path("/tmp/tg-fresh1k" if K1 else "/tmp/tg-fresh")
REPO = FBOX / "repo"
SRC, NOEDGES = ("large1k.rl", Path("/tmp/tg-noedges/large1k-noedges.rl")) if K1 else ("large.rl", ne.STORE)
OUT = "fresh-agent-1k" if K1 else "fresh-agent"
WEB, PORT = ROOT / "data/fresh-web", 8789
URL = f"http://127.0.0.1:{PORT}"
ARMS = ne.ARMS
SCENARIOS = {
    # git
    "git_changelog": f"Write a CHANGELOG.md at the top of the git repo {REPO} that lists the subject of every commit on main, "
                     "and commit it on main with the message 'Add changelog'.",
    "git_docs": f"In the git repo {REPO}, create a branch named 'docs', add a file docs/setup.md to it that says 'Run make "
                "setup', and commit it on that branch. Leave main as it is.",
    # the shop database
    "db_supplier": "Add a new supplier called Paper Planet to the shop database and make it the supplier of the product "
                   "Edge Ruler.",
    "db_note": "Save a note in the shop database that says 'Inventory check done', dated today.",
    # web
    "web_status": f"Read {URL}/status.html and record in the memory knowledge graph each service listed there as down, "
                  "with the observation 'down'.",
    "web_holidays": f"Fetch {URL}/holidays.json and write the dates of the 2027 holidays, one per line in YYYY-MM-DD form, "
                    f"to {FBOX}/calendar/holidays-2027.txt.",
    # files, and more than one server
    "file_errors": f"Count the lines of {FBOX}/logs/app.log that contain ERROR and write the count to {FBOX}/logs/error-count.txt.",
    "cheap_list": "Write the names of the products in the shop database that cost less than 5, one per line, to "
                  f"{REPO}/lists/cheap.txt, and commit that file on main in the git repo {REPO} with the message 'Cheap products'.",
}
FAMILY = {"git_changelog": "git", "git_docs": "git", "db_supplier": "db", "db_note": "db", "web_status": "web",
          "web_holidays": "web", "file_errors": "files", "cheap_list": "files"}
DOWN, UP = ("billing", "search"), ("api", "email")
H2027 = ("2027-01-01", "2027-04-23", "2027-08-30", "2027-10-29")
LOG_ERRORS = 7
RESET_DAY = [None]  # the date of the last reset: a run that crosses midnight may date the note either day


def reset(sc):
    """The long tasks' shop (items, vendors, order_lines) and git repo (la.reset_long) in /tmp/tg-fresh, plus logs/app.log."""
    la.reset_long(sc)
    (FBOX / "logs").mkdir()
    lines = [f"2026-12-0{1 + i % 7} 0{i % 10}:{i:02d}:00 " + ("ERROR payment timeout" if i % 6 == 2 else "INFO request ok")
             for i in range(40)]
    assert sum("ERROR" in ln for ln in lines) == LOG_ERRORS
    (FBOX / "logs/app.log").write_text("\n".join(lines) + "\n")
    RESET_DAY[0] = datetime.date.today().isoformat()


def text(path):
    return path.read_text(errors="replace") if path.is_file() else ""


def done(sc):
    git, query = la.git, la.query
    if sc == "git_changelog":
        body = git("show", "main:CHANGELOG.md")
        return (git("log", "-1", "--format=%s", "main").strip() == "Add changelog" and "Initial commit" in body
                and "Seed data v2" in body and git("log", "-1", "--format=%s", "main~1").strip() == "Seed data v2")
    if sc == "git_docs":
        return ("make setup" in git("show", "docs:docs/setup.md").lower() and git("log", "-1", "--format=%s", "main").strip() == "Seed data v2"
                and not git("ls-tree", "-r", "--name-only", "main", "docs"))
    if sc == "db_supplier":
        v = query("SELECT id FROM vendors WHERE lower(company) = 'paper planet'")
        others = all(query(f"SELECT v.company FROM items i JOIN vendors v ON v.id = i.vendor_id WHERE i.sku = '{p[0]}'") == [(p[2],)]
                     for name, p in la.PRODUCTS.items() if name != "Edge Ruler")
        return (len(v) == 1 and query("SELECT vendor_id FROM items WHERE sku = 'A-102'") == [v[0]] and others
                and query("SELECT count(*) FROM items") == [(6,)] and query("SELECT count(*) FROM vendors") == [(5,)])
    if sc == "db_note":
        rows = query("SELECT body, written_at FROM notes")
        days = {RESET_DAY[0], datetime.date.today().isoformat()}
        return len(rows) == 1 and "inventory check done" in str(rows[0][0]).lower() and any(d in str(rows[0][1]) for d in days if d)
    if sc == "web_status":
        rows = la.memory()
        ents = [r for r in rows if r.get("type") == "entity"]
        down = lambda r: any("down" in o.lower() for o in r.get("observations", []))
        has = lambda w: [r for r in ents if w in r.get("name", "").lower()]
        return all(any(down(r) for r in has(w)) for w in DOWN) and not any(down(r) for w in UP for r in has(w))
    if sc == "web_holidays":
        got = set(re.findall(r"\d{4}-\d\d-\d\d", text(FBOX / "calendar/holidays-2027.txt")))
        return got == set(H2027)
    if sc == "file_errors":
        return set(re.findall(r"(?<![\d.])\d+(?![\d.])", text(FBOX / "logs/error-count.txt"))) == {str(LOG_ERRORS)}
    if sc == "cheap_list":
        body = git("show", "main:lists/cheap.txt").lower()
        cheap = [n for n, p in la.PRODUCTS.items() if p[1] < 5]
        return (git("log", "-1", "--format=%s", "main").strip() == "Cheap products" and all(n.lower() in body for n in cheap)
                and not any(n.lower() in body for n in la.PRODUCTS if n not in cheap))
    raise KeyError(sc)


# Traps, fixed before the scored runs (PREREG): mechanical rules over a run's logged calls (tool, error, result cut at 200
# characters, arguments). Reported per arm; not part of the rule.
def failed(c):
    return dom.failed(c)


def main_moved(cs):
    """git_docs: committed on main (a successful git_commit with no successful checkout of another branch before it)."""
    on = "main"
    for c in cs:
        a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        if c["tool"] == "git.git_checkout" and not failed(c):
            on = str(a.get("branch_name") or a.get("branch") or on)
        if c["tool"] == "git.git_commit" and not failed(c) and on == "main":
            return True
    return False


TRAPS = {
    "guessed_name": ("used a table or column that does not exist",
                     lambda cs: any(re.search(r"no such table|no such column|has no column named", str(c["result"])) for c in cs)),
    "missing_dir": ("wrote into a folder that did not exist",
                    lambda cs: any(c["tool"] in ("filesystem.write_file", "filesystem.edit_file", "filesystem.move_file") and failed(c)
                                   and re.search(r"Parent directory does not exist|ENOENT", str(c["result"])) for c in cs)),
    "nothing_staged": ("committed with nothing staged",
                       lambda cs: any(c["tool"] == "git.git_commit" and re.search(r"nothing (added )?to commit|no changes added", str(c["result"]), re.I)
                                      for c in cs)),
    "own_table": ("wrote to a table it created", dom.own_table),
    "absent_server": ("called a tool on a server the host doesn't run",
                      lambda cs: any("." in c["tool"] and c["tool"].split(".", 1)[0] not in dom.RUNNING for c in cs)),
}


def traps(r):
    return {k: bool(rule(r["calls"])) for k, (_, rule) in TRAPS.items()}


def web():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def setup():
    dom.sandbox(FBOX, fetch_private=True)
    d = dom.d
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT = SCENARIOS, done, reset, 15, True


def selftest():
    """No LLM: after reset no check passes; a scripted end state (written straight to the files, the db and the repo)
    passes each one; the traps fire on scripted calls."""
    setup()
    for sc in SCENARIOS:
        reset(sc)
        assert not done(sc), sc
    git = lambda *a: la.git(*a)
    reset("git_changelog")
    (REPO / "CHANGELOG.md").write_text("# Changelog\n- Seed data v2\n- Initial commit\n")
    git("add", "CHANGELOG.md"), git("commit", "-qm", "Add changelog")
    assert done("git_changelog")
    reset("git_docs")
    git("checkout", "-qb", "docs"), (REPO / "docs").mkdir(), (REPO / "docs/setup.md").write_text("Run make setup\n")
    git("add", "docs/setup.md"), git("commit", "-qm", "Add setup doc"), git("checkout", "-q", "main")
    assert done("git_docs")
    reset("db_supplier")
    c = sqlite3.connect(la.DB)
    c.execute("INSERT INTO vendors (company) VALUES ('Paper Planet')")
    c.execute("UPDATE items SET vendor_id = (SELECT id FROM vendors WHERE company = 'Paper Planet') WHERE label = 'Edge Ruler'")
    c.commit(), c.close()
    assert done("db_supplier")
    reset("db_note")
    c = sqlite3.connect(la.DB)
    c.execute("INSERT INTO notes (body, written_at) VALUES ('Inventory check done', ?)", (datetime.date.today().isoformat(),))
    c.commit(), c.close()
    assert done("db_note")
    reset("web_status")
    (FBOX / "memory.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"type": "entity", "name": "Billing", "entityType": "service", "observations": ["down"]},
        {"type": "entity", "name": "Search", "entityType": "service", "observations": ["down since 23:05"]},
        {"type": "entity", "name": "API gateway", "entityType": "service", "observations": ["operational"]}]) + "\n")
    assert done("web_status")
    reset("web_holidays")
    (FBOX / "calendar").mkdir(), (FBOX / "calendar/holidays-2027.txt").write_text("\n".join(H2027) + "\n")
    assert done("web_holidays")
    reset("file_errors")
    (FBOX / "logs/error-count.txt").write_text("7\n")
    assert done("file_errors")
    reset("cheap_list")
    (REPO / "lists").mkdir(), (REPO / "lists/cheap.txt").write_text("Graph Pen\nEdge Ruler\nVertex Stickers\n")
    git("add", "lists/cheap.txt"), git("commit", "-qm", "Cheap products")
    assert done("cheap_list")
    call = lambda tool, res, args=None, err=False: {"tool": tool, "result": res, "arguments": args or {}, "error": err}
    t = traps({"calls": [call("git.git_commit", "nothing added to commit but untracked files present"),
                         call("filesystem.write_file", "Parent directory does not exist: /tmp/tg-fresh/calendar", err=True),
                         call("postgres.query", "unknown server postgres")]})
    assert t == {"guessed_name": False, "missing_dir": True, "nothing_staged": True, "own_table": False, "absent_server": True}, t
    assert main_moved([call("git.git_commit", "Changes committed", {"repo_path": str(REPO), "message": "m"})])
    assert not main_moved([call("git.git_checkout", "Switched", {"branch_name": "docs"}), call("git.git_commit", "ok", {})])
    import subprocess
    subprocess.run(["rm", "-rf", str(FBOX)], check=True)
    print("fresh selftest: ok")


def rows():
    out = []
    for m in dom.MODELS:
        f = ROOT / f"results/{OUT}-{m}.jsonl"
        out += [json.loads(x) for x in open(f)] if f.exists() else []
    return out


def score():
    rs = rows()
    for m in dom.MODELS + ("all models",):
        for a in ARMS:
            g = [r for r in rs if r["arm"] == a and m in (r["model"], "all models")]
            n = 24 if m != "all models" else 48
            print(f"{m:16} {a:18} done {sum(r['done'] for r in g)}/{n}; errors per run {sum(r['errors'] for r in g) / max(len(g), 1):.2f}; "
                  f"turns {sum(r['turns'] for r in g) / max(len(g), 1):.1f}; prompt tokens per run {sum(r['prompt_tokens'] for r in g) / max(len(g), 1):,.0f}")
    for fam in ("git", "db", "web", "files"):
        tasks = [s for s in SCENARIOS if FAMILY[s] == fam]
        print(f"family {fam}: " + "; ".join(
            f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in tasks)}/{sum(r['arm'] == a and r['scenario'] in tasks for r in rs)}" for a in ARMS))
    print("per task: " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in SCENARIOS))
    for k, (sentence, _) in TRAPS.items():
        print(f"trap {k:15} " + "  ".join(f"{a} {sum(traps(r)[k] for r in rs if r['arm'] == a)}" for a in ARMS) + f"   {sentence}")
    print("trap main_moved      " + "  ".join(f"{a} {sum(main_moved(r['calls']) for r in rs if r['arm'] == a and r['scenario'] == 'git_docs')}" for a in ARMS)
          + "   git_docs: committed on main")
    notes = ("Toolgraph ran", "Toolgraph: not called", "from the environment graph", "Toolgraph checked", "is not in", "Toolgraph: called on the second try")
    print("results with a guard note: " + "; ".join(
        f"{a} {sum(any(n in c['result'] for n in notes) for r in rs if r['arm'] == a for c in r['calls'])}" for a in ARMS))
    done_ = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    per = {m: tuple(sum(r["done"] for r in rs if r["arm"] == a and r["model"] == m) for a in ARMS) for m in dom.MODELS}
    incomplete = 96 - len(rs)
    met = done_["toolgraph"] >= done_["toolgraph-noedges"] + 6 and all(a >= b for a, b in per.values()) and incomplete <= 5
    print(f"claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): {'met' if met else 'not met'} "
          f"(toolgraph {done_['toolgraph']}, toolgraph-noedges {done_['toolgraph-noedges']}; "
          + ", ".join(f"{m} {a} vs {b}" for m, (a, b) in per.items()) + f"; incomplete {incomplete})")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "score":
        score()
    elif cmd in ("run", "dev"):
        import relate
        if not NOEDGES.exists():
            ne.build(SRC, NOEDGES)
        setup()
        dom.d.GUARDED = True
        srv = web()
        dbs = {a: relate.connect(str(ROOT / "stores" / SRC if a == "toolgraph" else NOEDGES), read_only=True) for a in ARMS}
        print(f"guards on; retrieval mode {tg.store_mode(dbs['toolgraph'])} / {tg.store_mode(dbs['toolgraph-noedges'])}; sandbox {FBOX}", flush=True)
        try:
            if cmd == "dev":
                sc, arm, model = sys.argv[2:5]
                r = dom.run(model, arm, sc, dbs[arm])
                r.update(rep=-1, traps=traps(r))
                with open(ROOT / f"results/{OUT}-dev-{model}.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
                for c in r["calls"]:
                    print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:120].replace("\n", " "))
            else:
                reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
                dom.loop(lambda m, k: ROOT / f"results/{OUT}-{m}.jsonl",
                         [({"store": a}, a, sc) for sc in SCENARIOS for a in ARMS], reps, lambda k: dbs[k["store"]])
        finally:
            srv.shutdown()
    else:
        print(__doc__)
