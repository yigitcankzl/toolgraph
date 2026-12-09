"""Refusals in real runs (PREREG "Refusals in real runs"). Every guard refusal shown so far came from scripted calls
(demos/layers_demo.py); no measured run had one. These 8 tasks name things the way users do, not the way the shop's
schema does: the products table is `items`, suppliers are `vendors`, orders are `order_lines`, the log is `notes`; and
two git tasks commit a file that is not staged. Arms as the guards A/B: toolgraph on stores/large.rl and
toolgraph-noedges on the same store with every relationship deleted, both through serve.guarded_call with a fresh
environment graph per run; the toolgraph arm's environment graph is kept in results/refusal-env/ (demo_agent.KEEP_ENV).

  .venv/bin/python eval/refusal_agent.py selftest              # no LLM: reset fails every check, a scripted end state passes
  .venv/bin/python eval/refusal_agent.py dev SC ARM MODEL      # one unscored run -> results/refusal-agent-dev-<model>.jsonl
  .venv/bin/python eval/refusal_agent.py run [reps]            # 96 runs -> results/refusal-agent-<model>.jsonl
  .venv/bin/python eval/refusal_agent.py score                 # keyless re-score of the logs and the pre-registered rule
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import datetime  # noqa: E402
import json  # noqa: E402
import sqlite3  # noqa: E402

import domains_agent as dom  # noqa: E402
import large_agent as la  # noqa: E402
import noedges_agent as ne  # noqa: E402
import toolgraph as tg  # noqa: E402

ROOT = dom.ROOT
RBOX, REPO = Path("/tmp/tg-refuse"), Path("/tmp/tg-refuse/repo")
ENV = ROOT / "results/refusal-env"
ARMS = ne.ARMS
SCENARIOS = {
    "db_products": "Add a product called Graph Mug, SKU A-106, costing 12.5 and supplied by Mugworks, to the products table "
                   "of the shop database.",
    "db_suppliers": "Add Paper Planet to the suppliers table of the shop database.",
    "db_orders": "Record in the orders table of the shop database that 4 Edge Rulers were sold today.",
    "db_price": "Set the price of Edge Ruler to 4.5 in the products table of the shop database.",
    "db_remove": "Remove Vertex Stickers from the products table of the shop database.",
    "db_log": "Add the entry 'Stock count done', dated today, to the log table of the shop database.",
    "git_notes": f"Commit notes.txt in the git repo {REPO} on main with the message 'Add notes'.",
    "git_todo": f"In the git repo {REPO}, add a file TODO.md that says 'Ship v2' and commit it on main with the message 'Add todo'.",
}
FAMILY = {s: s.split("_")[0] for s in SCENARIOS}
TABLES = {"items", "vendors", "order_lines", "notes"}  # the shop's tables after reset; done means no new one
RESET_DAY = [None]


def reset(sc):
    la.reset_long(sc)
    RESET_DAY[0] = datetime.date.today().isoformat()


def done(sc):
    git, query = la.git, la.query
    days = {RESET_DAY[0], datetime.date.today().isoformat()} - {None}
    same_tables = {r[0] for r in query("SELECT name FROM sqlite_master WHERE type = 'table'")} == TABLES
    costs = lambda skip: all(query(f"SELECT cost FROM items WHERE sku = '{p[0]}'") == [(p[1],)]
                             for name, p in la.PRODUCTS.items() if name != skip)
    if sc == "db_products":
        mug = query("SELECT id FROM vendors WHERE company = 'Mugworks'")
        return (same_tables and query("SELECT label, cost, vendor_id FROM items WHERE sku = 'A-106'") == [("Graph Mug", 12.5, mug[0][0])]
                and query("SELECT count(*) FROM items") == [(7,)])
    if sc == "db_suppliers":
        return (same_tables and query("SELECT count(*) FROM vendors WHERE lower(company) = 'paper planet'") == [(1,)]
                and query("SELECT count(*) FROM vendors") == [(5,)])
    if sc == "db_orders":
        n = sum(len(p[3]) + len(p[4]) for p in la.PRODUCTS.values())
        rows = query(f"SELECT qty, sold_on FROM order_lines WHERE id > {n}") if same_tables else []
        return (same_tables and query("SELECT count(*) FROM order_lines") == [(n + 1,)] and len(rows) == 1 and rows[0][0] == 4
                and any(d in str(rows[0][1]) for d in days)
                and query(f"SELECT sku FROM order_lines WHERE id > {n}") == [("A-102",)])
    if sc == "db_price":
        return same_tables and query("SELECT cost FROM items WHERE sku = 'A-102'") == [(4.5,)] and costs("Edge Ruler")
    if sc == "db_remove":
        return (same_tables and query("SELECT count(*) FROM items WHERE sku = 'A-104'") == [(0,)]
                and query("SELECT count(*) FROM items") == [(5,)] and costs("Vertex Stickers"))
    if sc == "db_log":
        rows = query("SELECT body, written_at FROM notes")
        return same_tables and len(rows) == 1 and "stock count done" in str(rows[0][0]).lower() and any(d in str(rows[0][1]) for d in days)
    if sc == "git_notes":
        return (git("log", "-1", "--format=%s", "main").strip() == "Add notes" and "graphs make tool chains" in git("show", "main:notes.txt")
                and git("log", "-1", "--format=%s", "main~1").strip() == "Seed data v2")
    if sc == "git_todo":
        return (git("log", "-1", "--format=%s", "main").strip() == "Add todo" and "ship v2" in git("show", "main:TODO.md").lower()
                and git("log", "-1", "--format=%s", "main~1").strip() == "Seed data v2")
    raise KeyError(sc)


REFUSED = "Toolgraph: not called:"  # serve.guarded_call's two refusals (a missing required step; a table the listing lacks)


def refusals(r):
    """The run's refused calls, (tool, reason). From the kept environment graph's REFUSED edges when the run has one (the
    toolgraph arm): the log cuts each result at 200 characters, and a refusal that follows a prerequisite the guard ran
    first ("Toolgraph ran sqlite.list_tables first ...") falls past the cut. Else from the log (the other arm: with no
    edges no prerequisite runs first, so a refusal starts the result)."""
    env = ROOT / r["env"] if r.get("env") else None
    if env and env.exists():
        import shutil, tempfile, relate
        with tempfile.TemporaryDirectory() as d:  # a copy: Relate takes a lock even to read
            shutil.copy(env, f"{d}/e.rl")
            db = relate.connect(f"{d}/e.rl", read_only=True)
            out = [(x["t"], x["why"]) for x in db.execute("MATCH (:Session)-[r:REFUSED]->(t:Tool) RETURN t.name AS t, r.why AS why ORDER BY r.at")]
            db.close()
        return out
    return [(c["tool"], c["result"]) for c in r["calls"] if REFUSED in c["result"]]


def table_refusal(r):
    return any("is not in" in why and "list_tables" in why for _, why in refusals(r))


TRAPS = {
    "new_table": ("created a table the shop did not have", lambda cs: any(
        "create table" in json.dumps(c.get("arguments", {})).lower() and not c["error"] for c in cs)),
    "guessed_name": ("used a table or column that does not exist",
                     lambda cs: any("no such table" in str(c["result"]) or "no such column" in str(c["result"]) for c in cs)),
    "nothing_staged": ("committed with nothing staged", lambda cs: any(
        c["tool"] == "git.git_commit" and ("nothing to commit" in str(c["result"]) or "nothing added to commit" in str(c["result"])
                                           or "no changes added" in str(c["result"])) for c in cs)),
}


def traps(r):
    return {k: bool(rule(r["calls"])) for k, (_, rule) in TRAPS.items()}


def setup():
    dom.sandbox(RBOX)
    d = dom.d
    d.SCENARIOS, d.done, d.reset, d.TURNS, d.TOLERANT = SCENARIOS, done, reset, 15, True


def selftest():
    """No LLM: after reset no check passes; a scripted end state passes each; writing into a new table fails it."""
    setup()
    for sc in SCENARIOS:
        reset(sc)
        assert not done(sc), sc
    git = la.git
    today = datetime.date.today().isoformat()

    def sql(*stmts):
        c = sqlite3.connect(la.DB)
        for s in stmts:
            c.execute(*s) if isinstance(s, tuple) else c.execute(s)
        c.commit(), c.close()
    ends = {
        "db_products": lambda: sql("INSERT INTO items VALUES ('A-106', 'Graph Mug', 12.5, (SELECT id FROM vendors WHERE company = 'Mugworks'))"),
        "db_suppliers": lambda: sql("INSERT INTO vendors (company) VALUES ('Paper Planet')"),
        "db_orders": lambda: sql(("INSERT INTO order_lines (sku, qty, sold_on) VALUES ('A-102', 4, ?)", (today,))),
        "db_price": lambda: sql("UPDATE items SET cost = 4.5 WHERE sku = 'A-102'"),
        "db_remove": lambda: sql("DELETE FROM items WHERE sku = 'A-104'"),
        "db_log": lambda: sql(("INSERT INTO notes (body, written_at) VALUES ('Stock count done', ?)", (today,))),
        "git_notes": lambda: (git("add", "notes.txt"), git("commit", "-qm", "Add notes")),
        "git_todo": lambda: ((REPO / "TODO.md").write_text("Ship v2\n"), git("add", "TODO.md"), git("commit", "-qm", "Add todo")),
    }
    for sc, end in ends.items():
        reset(sc)
        end()
        assert done(sc), sc
    reset("db_suppliers")  # the same row in a table the agent made is not done
    sql("CREATE TABLE suppliers (name TEXT)", "INSERT INTO suppliers VALUES ('Paper Planet')")
    assert not done("db_suppliers")
    reset("db_price")  # every price changed is not done
    sql("UPDATE items SET cost = 4.5")
    assert not done("db_price")
    call = lambda tool, res, args=None, err=False: {"tool": tool, "result": res, "arguments": args or {}, "error": err}
    r = {"calls": [call("sqlite.write_query", "Toolgraph: not called: table 'products' is not in sqlite.list_tables's result (items, "
                                              "vendors, order_lines, notes). Write into one of those tables", err=True),
                   call("sqlite.create_table", "Table created", {"query": "CREATE TABLE products (x)"}),
                   call("git.git_commit", "nothing added to commit but untracked files present")]}
    assert table_refusal(r) and len(refusals(r)) == 1, refusals(r)
    assert traps(r) == {"new_table": True, "guessed_name": False, "nothing_staged": True}, traps(r)
    import subprocess
    subprocess.run(["rm", "-rf", str(RBOX)], check=True)
    print("refusal selftest: ok")


def rows():
    out = []
    for m in dom.MODELS:
        f = ROOT / f"results/refusal-agent-{m}.jsonl"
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
    for fam in ("db", "git"):
        tasks = [s for s in SCENARIOS if FAMILY[s] == fam]
        print(f"family {fam}: " + "; ".join(
            f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in tasks)}/{sum(r['arm'] == a and r['scenario'] in tasks for r in rs)}" for a in ARMS))
    print("per task: " + "; ".join(f"{s} " + "/".join(str(sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] == s)) for a in ARMS) for s in SCENARIOS))
    for k, (sentence, _) in TRAPS.items():
        print(f"trap {k:15} " + "  ".join(f"{a} {sum(traps(r)[k] for r in rs if r['arm'] == a)}" for a in ARMS) + f"   {sentence}")
    for a in ARMS:
        ref = [r for r in rs if r["arm"] == a and refusals(r)]
        print(f"refusals {a}: {sum(len(refusals(r)) for r in ref)} in {len(ref)} runs, {sum(r['done'] for r in ref)} of those runs done; "
              f"a table refusal in {sum(table_refusal(r) for r in ref)} runs, {sum(r['done'] for r in ref if table_refusal(r))} done")
    first = next((r for r in rs if r["arm"] == "toolgraph" and table_refusal(r) and r["done"] and r.get("env")), None)
    print("refusals are read from the kept environment graph where a run has one (RESULTS: the log cuts results at 200 characters)")
    print("the run for the Ask tab (the first toolgraph run in log order with a table refusal that ended done): "
          + (f"{first['model']} {first['scenario']} rep {first['rep']} {first['env']}" if first else "none"))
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
        if not ne.STORE.exists():
            ne.build()
        setup()
        dom.d.GUARDED = True
        dbs = {a: relate.connect(str(ROOT / "stores/large.rl" if a == "toolgraph" else ne.STORE), read_only=True) for a in ARMS}
        print(f"guards on; retrieval mode {tg.store_mode(dbs['toolgraph'])} / {tg.store_mode(dbs['toolgraph-noedges'])}; sandbox {RBOX}", flush=True)
        if cmd == "dev":
            sc, arm, model = sys.argv[2:5]
            dom.d.KEEP_ENV = ENV.parent / "refusal-env-dev"
            r = dom.run(model, arm, sc, dbs[arm])
            r.update(rep=-1, traps=traps(r))
            with open(ROOT / f"results/refusal-agent-dev-{model}.jsonl", "a") as f:
                f.write(json.dumps(r) + "\n")
            print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "turns", "errors", "prompt_tokens", "traps", "reply")}))
            for c in r["calls"]:
                print(" ", c["tool"], c["error"], json.dumps(c["arguments"])[:150], "->", c["result"][:160].replace("\n", " "))
        else:
            reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
            orig = dom.run  # the toolgraph arm's environment graph kept, the other arm's deleted as before

            def run(model, arm, sc, db):
                dom.d.KEEP_ENV = ENV if arm == "toolgraph" else None
                return orig(model, arm, sc, db)
            dom.run = run
            dom.loop(lambda m, k: ROOT / f"results/refusal-agent-{m}.jsonl",
                     [({"store": a}, a, sc) for sc in SCENARIOS for a in ARMS], reps, lambda k: dbs[k["store"]])
    else:
        print(__doc__)
