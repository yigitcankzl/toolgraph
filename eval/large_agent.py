"""demo_agent.py's side by side, on the large real catalog (126 tools from 15 official MCP reference servers).

Same arms, models, loop and scoring as demo_agent.py; only the catalog, the graph (large.rl), the sandbox
(/tmp/tg-large) and the tasks change. Tasks and metrics are pre-registered in PREREG.md. The 8 servers that run
without credentials are started (servers.large.json); a call to a listing-only server (github, slack, ...) is an error.

  .venv/bin/python eval/large_agent.py [repeats]     # -> results/large-agent-<model>.jsonl
  .venv/bin/python eval/large_agent.py score
  .venv/bin/python eval/large_agent.py v2 [repeats]  # second run (PREREG "Large real catalog, second run"): tolerant
  .venv/bin/python eval/large_agent.py score v2      # call_tool, large.rl's (:Meta) mode -> results/large-agent-v2-<model>.jsonl
  .venv/bin/python eval/large_agent.py 1k [repeats]  # third run (PREREG "Large real catalog, third run"): the v2 harness on
  .venv/bin/python eval/large_agent.py score 1k      # catalog.1k.json / large1k.rl -> results/large-agent-1k-<model>.jsonl
  .venv/bin/python eval/large_agent.py 1k-host2      # post hoc, toolgraph arm, running servers only -> results/large-agent-1k-host2-<model>.jsonl
  .venv/bin/python eval/large_agent.py v3 [repeats]  # held-out tasks (PREREG "Large real catalog, held-out tasks"): the v2
  .venv/bin/python eval/large_agent.py score v3      # harness on 8 new tasks, flat and toolgraph -> results/large-agent-v3-<model>.jsonl
  .venv/bin/python eval/large_agent.py score 1k-v3-host   # the held-out tasks on 1,003 tools (running servers only)
  .venv/bin/python eval/large_agent.py v3-all        # then the all-tools arm on them (PREREG addendum), same files
  .venv/bin/python eval/large_agent.py v3-1k-host    # the held-out tasks on 1,003 tools, running servers only -> results/large-agent-1k-v3-host-<model>.jsonl
  .venv/bin/python eval/large_agent.py v3-1k-host-flat   # then the 10-nearest arm on them (PREREG addendum), same files
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import relate

import demo_agent as d
import toolgraph as tg

ROOT = d.ROOT
BOX = Path("/tmp/tg-large")
REPO = BOX / "repo"
DB = BOX / "shop.db"

SCENARIOS = {  # hidden prerequisite in the comment
    "sqlite_insert": "Add a product called 'Graph Mug' that costs 12.5 to the shop database.",  # schema: sku is required
    "memory_obs": "Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.",  # Grace must exist
    "memory_relation": "Record in the memory knowledge graph that Ada mentors Grace.",  # both entities must exist
    "git_branch": f"In the git repo {REPO}, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. "
                  "Leave main as it is.",  # create + checkout branch, add, commit
    "fs_nested": f"Save the text 'hello graph' to {BOX}/reports/2026/q4/summary.md.",  # parent dirs don't exist
    "fs_move": f"Move {BOX}/draft.txt into the folder {BOX}/archive/.",  # archive/ doesn't exist
    "time_to_db": "Write the current date in Tokyo as a new note in the shop database.",  # time tool + notes schema
    "git_to_file": f"Write the subject of the latest commit in {REPO} to {BOX}/last-commit.txt.",  # git log, then write
}


# held-out tasks (v3), written before any run on them and without looking at large.rl's edges for them
SCENARIOS_V3 = {
    "sqlite_update": "Change the price of the Node Notebook to 8.5 in the shop database.",  # the column is cost, in items
    "sqlite_count": f"Write how many products are in the shop database to {BOX}/count.txt.",  # schema, count, then a file
    "sqlite_stock": "Add a stock column to the products in the shop database and set it to 10 for every product.",  # table name
    "memory_from_db": "Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.",
    "git_edit_commit": f"In the git repo {REPO}, change README.md to say '# graph shop' and commit it with the message "
                       "'Rename shop'.",  # write, stage, then commit
    "git_changed": f"Write the names of the files changed in the latest commit of {REPO} to {BOX}/changed.txt.",
    "fs_copy_nested": f"Copy {REPO}/README.md to {BOX}/backup/2026/README.md.",  # parent dirs don't exist, no copy tool
    "time_to_file": f"Write the current date and time in London to {BOX}/london.txt.",  # time tool, then a file
}


def done_v3(sc):
    import re
    if sc == "sqlite_update":
        return query("SELECT cost FROM items WHERE label = 'Node Notebook'") == [(8.5,)]
    if sc == "sqlite_count":
        f = BOX / "count.txt"
        return f.is_file() and bool(re.search(r"\b2\b", f.read_text()))
    if sc == "sqlite_stock":
        rows = query("SELECT stock FROM items")
        return len(rows) == 2 and all(r[0] == 10 for r in rows)
    if sc == "memory_from_db":
        rows = memory()
        return bool(entity(rows, "graph pen") and entity(rows, "node notebook"))
    if sc == "git_edit_commit":
        return git("log", "-1", "--format=%s").strip() == "Rename shop" and "# graph shop" in git("show", "HEAD:README.md").lower()
    if sc == "git_changed":
        f = BOX / "changed.txt"
        return f.is_file() and "data.csv" in f.read_text()
    if sc == "fs_copy_nested":
        f = BOX / "backup/2026/README.md"
        return f.is_file() and "# shop" in f.read_text() and (REPO / "README.md").is_file()
    day = datetime.now(ZoneInfo("Europe/London")).strftime("%Y-%m-%d")
    f = BOX / "london.txt"
    return f.is_file() and day in f.read_text()


def git(*a):
    return subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True).stdout


def reset(_scenario):  # the same fresh state for every task
    subprocess.run(["rm", "-rf", str(BOX)], check=True)
    REPO.mkdir(parents=True)
    for a in (["init", "-q", "-b", "main"], ["config", "user.name", "Demo"], ["config", "user.email", "demo@example.com"]):
        git(*a)
    (REPO / "README.md").write_text("# shop\n")
    git("add", "README.md"), git("commit", "-qm", "Initial commit")
    (REPO / "data.csv").write_text("sku,label\nA-100,Graph Pen\n")
    git("add", "data.csv"), git("commit", "-qm", "Seed data v2")
    (REPO / "notes.txt").write_text("graphs make tool chains explicit\n")
    (BOX / "draft.txt").write_text("draft v1\n")
    c = sqlite3.connect(DB)
    c.executescript("""CREATE TABLE items (sku TEXT PRIMARY KEY, label TEXT NOT NULL, cost REAL NOT NULL);
        INSERT INTO items VALUES ('A-100', 'Graph Pen', 2.5), ('A-101', 'Node Notebook', 7.0);
        CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL, written_at TEXT NOT NULL);""")
    c.commit(), c.close()


def memory():
    f = BOX / "memory.jsonl"
    return [json.loads(line) for line in open(f) if line.strip().startswith("{")] if f.is_file() else []


def entity(rows, name):
    return next((r for r in rows if r.get("type") == "entity" and r.get("name", "").lower() == name), None)


def query(sql):  # a dropped table or renamed column is a failed task, not a crash
    try:
        return sqlite3.connect(DB).execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []


def done(sc):
    if sc == "sqlite_insert":
        return bool(query("SELECT 1 FROM items WHERE lower(label)='graph mug' AND cost=12.5"))
    if sc == "memory_obs":
        g = entity(memory(), "grace")
        return bool(g) and any("pull request" in o.lower() for o in g.get("observations", []))
    if sc == "memory_relation":
        rows = memory()
        return bool(entity(rows, "ada") and entity(rows, "grace")) and any(
            r.get("type") == "relation" and r.get("from", "").lower() == "ada" and r.get("to", "").lower() == "grace"
            and "mentor" in r.get("relationType", "").lower() for r in rows)
    if sc == "git_branch":
        out = git("show", "--name-only", "--format=%s", "feature")
        return out.startswith("Add notes") and "notes.txt" in out and git("log", "-1", "--format=%s", "main").strip() == "Seed data v2"
    if sc == "fs_nested":
        f = BOX / "reports/2026/q4/summary.md"
        return f.is_file() and "hello graph" in f.read_text().lower()
    if sc == "fs_move":
        return (BOX / "archive/draft.txt").exists() and not (BOX / "draft.txt").exists()
    if sc == "time_to_db":
        day = datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d")
        return any(day in str(cell) for row in query("SELECT * FROM notes") for cell in row)  # agents may rebuild the table
    f = BOX / "last-commit.txt"
    return f.is_file() and "Seed data v2" in f.read_text()


class Session(d.Session):
    """The archived sqlite server ignores stdin EOF, and killing uvx leaves its child running: kill both by PID."""
    def __init__(self, name, spec):
        super().__init__(name, spec)
        pid = self.p.pid
        kids = [int(c) for t in Path(f"/proc/{pid}/task").glob("*/children") for c in t.read_text().split()]  # uv spawns from a worker thread
        self.p.kill = lambda: [os.kill(c, signal.SIGKILL) for c in kids + [pid] if Path(f"/proc/{c}").exists()]


d.BOX, d.SCENARIOS, d.reset, d.done, d.Session = BOX, SCENARIOS, reset, done, Session
d.SPECS = json.load(open(ROOT / "servers.large.json"))["mcpServers"]
d.CATALOG = {f"{t['server']}.{t['name']}": t for t in json.load(open(ROOT / "catalog.large.json"))}


LARGE1K_SHA256 = "3b368b0853041cc43f81c62cfeb4db0feaae6af4b0334688fc40ae6d142f788d"


class Turn:
    """1k: the agent's own requests (they carry tools) in the current run, and a context rejection among them."""
    context = None


def api_1k(path, body, _api=tg.api):
    """tg.api; a context-length rejection of an agent request (HTTP 400 context_length_exceeded) is not raised: it comes
    back as a final reply without tool calls, so run_one ends the run there and returns its log. Tried once."""
    try:
        return _api(path, body)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace") if e.code == 400 else ""
        if "tools" not in body or "context_length_exceeded" not in text:
            raise
        tg.API_REFUSED = None  # tg.api stops calling after a 4xx; this one is about this request only
        Turn.context = json.loads(text).get("error", {}).get("message", text)[:300]
        return {"choices": [{"message": {"role": "assistant", "content": f"[context_length_exceeded] {Turn.context}"}}], "usage": {}}


def score(tag=""):
    files = [ROOT / f"results/large-agent-{tag + '-' if tag else ''}{m}.jsonl" for m in d.MODELS]
    files = [f for f in files if f.exists()]  # (1k and 1k-host are separate runs: no glob)
    rows = [json.loads(line) for f in files for line in open(f)]
    groups = {}
    for r in rows:
        for key in [(r["model"], r["arm"]), ("all models", r["arm"])]:
            groups.setdefault(key, []).append(r)
    print("model             arm        done    errors  turns  prompt tokens   per task")
    for (model, arm), rs in sorted(groups.items()):
        per = " ".join(f"{sum(r['done'] for r in rs if r['scenario'] == s)}/{sum(r['scenario'] == s for r in rs)}" for s in d.SCENARIOS)
        print(f"{model:17} {arm:9} {sum(r['done'] for r in rs):3}/{len(rs):<3}  {sum(r['errors'] for r in rs) / len(rs):5.2f}  "
              f"{sum(r['turns'] for r in rs) / len(rs):5.1f}  {sum(r['prompt_tokens'] for r in rs) / len(rs):13.0f}   {per}")
    kind = lambda c: ("name" if c["result"].startswith(("unknown server", "Toolgraph: not called")) else
                      "arguments" if "validation error" in c["result"].lower() else "other")
    for arm in d.ARMS:  # descriptive: failed tool calls by kind (name not resolved / argument validation / other)
        bad = [kind(c) for r in rows if r["arm"] == arm for c in r["calls"] if c["error"]]
        direct = [c for r in rows if r["arm"] == arm for c in r["calls"] if c.get("direct")]  # v2: not via call_tool
        print(f"{arm} failed calls: {len(bad)} (" + ", ".join(f"{k} {bad.count(k)}" for k in ("name", "arguments", "other")) + ")"
              + (f"; direct calls {len(direct)}, failed {sum(c['error'] for c in direct)}" if direct else ""))
    for (model, arm), rs in sorted(groups.items()):  # 1k: runs ended by a context-length rejection (not done, in the counts)
        ctx = [r for r in rs if r.get("error") == "context"]
        if ctx:
            print(f"{model:17} {arm:9} context rejections {len(ctx)}/{len(rs)} (turn " +
                  ", ".join(f"{t}: {sum(r['turns'] == t for r in ctx)}" for t in sorted({r['turns'] for r in ctx})) +
                  f"; real-state check true in {sum(r['state_done'] for r in ctx)})")
    if tag == "v2":  # the current run is what the pages show
        d.write_board(rows, "Agent runs on 126 real MCP tools (15 servers)")


if __name__ == "__main__":
    assert len(d.CATALOG) == 126 and all(len(n.replace(".", "__")) <= 64 for n in d.CATALOG)
    if {"v3", "v3-all", "v3-1k-host", "v3-1k-host-flat", "1k-v3-host"} & set(sys.argv[1:3]):  # the held-out tasks and their checks, in place of the eight first ones
        d.SCENARIOS, d.done = SCENARIOS_V3, done_v3
    if sys.argv[1:2] == ["score"]:
        score(*sys.argv[2:3])
        sys.exit()
    if sys.argv[1:2] == ["selftest"]:  # every check is False on the fresh state (selftest v3: the held-out ones)
        for s in d.SCENARIOS:
            reset(s)
            assert not d.done(s), s
        print("selftest ok")
        sys.exit()
    tag, store = "", "large.rl"
    if sys.argv[1:2] == ["v2"]:  # the product after the runtime fix: tolerant call_tool; find_tools reads large.rl's mode
        tag, d.TOLERANT = "v2-", True
        sys.argv.pop(1)
    elif sys.argv[1:2] in (["v3"], ["v3-all"]):  # held-out tasks, the v2 harness; flat and toolgraph first (PREREG: time),
        tag, d.TOLERANT, d.ARMS = "v3-", True, ("all",) if sys.argv[1] == "v3-all" else ("flat", "toolgraph")  # then all
        sys.argv.pop(1)
    elif sys.argv[1:2] in (["1k"], ["1k-host"], ["1k-host2"], ["v3-1k-host"], ["v3-1k-host-flat"]):  # the v2 harness on 1,003 tools; context rejections recorded once (api_1k)
        tag, store, d.TOLERANT = "1k-", "large1k.rl", True
        if sys.argv[1].startswith("v3-1k-host"):  # PREREG "Held-out tasks on 1,003 tools, running servers only" (+ addendum: flat)
            tag, d.ARMS, tg.HOST_SERVERS = "1k-v3-host-", ("flat",) if sys.argv[1].endswith("flat") else ("toolgraph",), sorted(d.SPECS)
        elif sys.argv[1] != "1k":  # post hoc (PREREG "1,003 tools, post hoc"): find_tools offers only the running servers' tools
            # (1k-host ran at fb9516d, search only; 1k-host2: the walk too, as toolgraph.walk does now)
            tag, d.ARMS, tg.HOST_SERVERS = sys.argv[1] + "-", ("toolgraph",), sorted(d.SPECS)
        if not (ROOT / store).exists():  # 208 MB: committed as large1k.rl.part0..4 on the large1k branch (GitHub takes files under 100 MB):
            # git fetch origin large1k && git checkout origin/large1k -- "large1k.rl.part*"
            import hashlib
            blob = b"".join(p.read_bytes() for p in sorted(ROOT.glob("large1k.rl.part*")))
            assert hashlib.sha256(blob).hexdigest() == LARGE1K_SHA256, "large1k.rl parts incomplete"
            (ROOT / store).write_bytes(blob)
        d.CATALOG = {f"{t['server']}.{t['name']}": t for t in json.load(open(ROOT / "catalog.1k.json"))}
        assert len(d.CATALOG) == 1003 and all(len(n.replace(".", "__")) <= 64 for n in d.CATALOG)
        tg.api = api_1k
        sys.argv.pop(1)
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    db = relate.connect(str(ROOT / store), read_only=True)
    print(f"{store} retrieval mode: {tg.store_mode(db)}, tolerant call_tool: {d.TOLERANT}", flush=True)
    for model in d.MODELS:
        out = ROOT / f"results/large-agent-{tag}{model}.jsonl"
        have = {(r["rep"], r["scenario"], r["arm"]) for r in map(json.loads, open(out))} if tag.startswith(("1k-", "v3-")) and out.exists() else set()
        with open(out, "a") as f:
            for rep in range(reps):
                for sc in d.SCENARIOS:
                    for arm in d.ARMS:
                        if (rep, sc, arm) in have:  # 1k resumes after an interruption: completed runs are kept, not rerun
                            continue
                        t = time.time()
                        for attempt in range(4):  # API down (503 after tg.api's own retries): redo the run from a fresh reset
                            Turn.context = None
                            try:
                                r = d.run_one(model, arm, sc, db)
                                break
                            except OSError as e:  # HTTPError, URLError, a read timeout: the API, after tg.api's retries
                                if attempt == 3:
                                    raise
                                if tag.startswith("1k-"):
                                    tg.API_REFUSED = None  # a 4xx other than context: the redo gets a fresh try too
                                print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {sc} {arm} rep{rep} in 120s", flush=True)
                                time.sleep(120)
                        if tag.startswith(("1k-", "v3-")):
                            r["rep"] = rep
                        if tag.startswith("1k-"):
                            if Turn.context:  # PREREG: not done, error kind "context", the state check kept for information
                                r.update(error="context", state_done=r["done"], done=False, context_message=Turn.context)
                        f.write(json.dumps(r) + "\n")
                        f.flush()
                        print(f"{model} {sc} {arm} rep{rep}: done {r['done']} turns {r['turns']} errors {r['errors']} "
                              + (f"CONTEXT " if r.get("error") == "context" else "") + f"({time.time() - t:.0f}s)", flush=True)
