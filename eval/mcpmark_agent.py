"""MCPMark, an external benchmark: its tasks and its own verify.py checks, the three arms of the large-catalog runs
(PREREG "MCPMark: an external benchmark, its tasks and its checks").

MCPMark (github.com/eval-sys/mcpmark, Apache-2.0, pinned commit below) ships each task as description.md + verify.py,
both written by its authors. The keyless subset: every task of its two services that need no account or key
(filesystem, postgres). The task texts and checks are not copied into this repo: scripts/mcpmark_fetch.sh downloads
them (and the task states) to $MCPMARK_HOME, outside the repo, and data/mcpmark-tasks.json lists the task IDs.

The catalog is large.rl's 126 tools with the filesystem server replaced by the version MCPMark pins (14 tools) plus
postgres-mcp 0.3.0 (9 tools): 133 tools, stores/mcpmark.rl (a copy of large.rl, then `toolgraph.py reindex
catalogs/catalog.mcpmark.json stores/mcpmark.rl`; no hand edges). Arms as in large_agent.py: flat (10 nearest tools),
toolgraph (find_tools + call_tool on mcpmark.rl), all (every tool in the prompt). A run is done when the task's own
verify.py exits 0 on the end state, as MCPMark scores it.

  bash scripts/mcpmark_fetch.sh                             # benchmark, task states, postgres container (once)
  .venv/bin/python eval/mcpmark_agent.py selftest           # every verify.py fails on the fresh state (keyless, no model)
  .venv/bin/python eval/mcpmark_agent.py dev TASK ARM MODEL [W] # one unscored run on a dev task -> results/mcpmark-dev-<model>.jsonl
  .venv/bin/python eval/mcpmark_agent.py run W N            # worker W of N over the scored tasks -> results/mcpmark-<model>.jsonl
  .venv/bin/python eval/mcpmark_agent.py help W H [B]       # helper H on worker W's tasks from the end (scheduling only)
  .venv/bin/python eval/mcpmark_agent.py judge              # false-done judge on the not-done runs (cached)
  .venv/bin/python eval/mcpmark_agent.py score              # keyless re-score of the committed logs
  .venv/bin/python eval/mcpmark_agent.py grain K N          # PREREG "Grain guard": grain worker K of N -> results/mcpmark-grain-<model>.jsonl
  .venv/bin/python eval/mcpmark_agent.py grain-score        # keyless: its claims and mechanism counts
  .venv/bin/python eval/mcpmark_agent.py fsidx K N          # PREREG "File contents in the graph": worker K of N -> results/mcpmark-fsindex-<model>.jsonl
  .venv/bin/python eval/mcpmark_agent.py fsidx-score        # keyless: its claims and mechanism counts
  .venv/bin/python eval/mcpmark_agent.py                    # keyless: re-score, compare with the committed numbers -> "mcpmark: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import fcntl  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import demo_agent as d  # noqa: E402
import facts  # noqa: E402
import fsindex  # noqa: E402
import grain  # noqa: E402
import ledger as ledger_mod  # noqa: E402
import serve  # noqa: E402
import toolgraph as tg  # noqa: E402
from mcp_tools import Session  # noqa: E402

tg.TRIES, tg.TIMEOUT, tg.LIVE = 5, 180, False  # PREREG amendment: importing serve.py set the live-request values (2 tries, 30 s)

ROOT = d.ROOT
HOME = Path(os.environ.get("MCPMARK_HOME", ROOT.parent / "extbench"))  # scripts/mcpmark_fetch.sh puts it there
BENCH, DATA, VPY = HOME / "mcpmark", HOME / "mcpmark-data", HOME / "venv/bin/python"  # untrusted: verify.py runs with -I
COMMIT = "cd45b7f57923b9b3985467f5139927575f83141c"  # eval-sys/mcpmark main, 2026-06-12
PG = {"host": "127.0.0.1", "port": int(os.environ.get("MCPMARK_PG_PORT", 55432)), "user": "postgres", "password": "mcpmark"}  # the local container (fetch script)
PG_CONTAINER = os.environ.get("MCPMARK_PG_CONTAINER", "tgx-mcpmark-pg")  # a second container on its own port: runs side by side (roles are per cluster)
STORE = ROOT / "stores/mcpmark.rl"
CATALOG = {f"{t['server']}.{t['name']}": t for t in json.load(open(ROOT / "catalogs/catalog.mcpmark.json"))}
STATE_TOOLS = {n: (t.get("description") or "", t.get("input_schema") or {}) for n, t in CATALOG.items()}  # facts.providers
TASKS = json.load(open(ROOT / "data/mcpmark-tasks.json"))  # {"scored": [...], "dev": [...]}, ids service/suite/category/task
MODELS, ARMS = d.MODELS, ("flat", "toolgraph", "all")
TURNS, WALL, CUT = 100, 3600, 40000  # MCPMark's turn cap and timeout; a tool result is cut at 40,000 characters
OVERRIDES = ROOT / "data/mcpmark-pg-overrides.txt"  # postgres-mcp 0.3.0 pins pglast==7.2.0, no longer on PyPI
BLANK = {"OPENAI_API_KEY": "", "OPENAI_API_BASE": ""}  # servers and checks never see the key
LARGE = {k: v for k, v in json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"].items() if k != "filesystem"}
PG_NOTE = "\n\nNote: Use PostgreSQL MCP tools to complete this task. The database connection is already configured."  # as MCPMark


def fs_spec(root):
    return {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem@2025.12.18", str(root)], "env": BLANK}


def pg_spec(db):
    return {"command": "uvx", "args": ["--python", "3.12", "--overrides", str(OVERRIDES), "postgres-mcp==0.3.0", "--access-mode=unrestricted"],
            "env": {**BLANK, "DATABASE_URI": f"postgresql://{PG['user']}:{PG['password']}@{PG['host']}:{PG['port']}/{db}"}}


def task_dir(tid):
    return BENCH / "tasks" / tid


def prompt(tid):
    text = (task_dir(tid) / "description.md").read_text()
    return text + PG_NOTE if tid.startswith("postgres/") else text


def clean_env(**extra):
    return {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "LANG": "C.UTF-8", **extra}


def pg_env(db):
    return clean_env(POSTGRES_HOST=PG["host"], POSTGRES_PORT=str(PG["port"]), POSTGRES_USERNAME=PG["user"],
                     POSTGRES_PASSWORD=PG["password"], POSTGRES_DATABASE=db,
                     DATABASE_URL=f"postgresql://{PG['user']}@{PG['host']}:{PG['port']}/{db}")


def psql(statement, db="postgres"):
    """One statement in the container's postgres as the superuser (docker exec: the host's psql is version 16)."""
    r = subprocess.run(["docker", "exec", PG_CONTAINER, "psql", "-U", PG["user"], "-d", db, "-v", "ON_ERROR_STOP=1", "-tAc", statement],
                       capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(f"psql: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def fresh_db(name, template=None):
    psql(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{name}'")
    psql(f'DROP DATABASE IF EXISTS "{name}"')
    if template:
        psql(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{template}'")
    psql(f'CREATE DATABASE "{name}"' + (f' WITH TEMPLATE "{template}"' if template else ""))


TEMPLATES = ("employees", "chinook", "dvdrental", "sports", "lego")  # restored once by the fetch script, as MCPMark does


class Run:
    """One task's sandbox: /tmp/tg-mcpmark/w<W>; specs of the servers the host runs; the check's environment."""

    def __init__(self, tid, worker):
        self.tid, self.worker = tid, worker
        self.service, _, self.category, self.task = tid.split("/")
        self.box = Path(f"/tmp/tg-mcpmark/w{worker}")
        self.db = None

    def reset(self):
        subprocess.run(["rm", "-rf", str(self.box)], check=True)
        scratch = self.box / "scratch"  # the 126 catalog's keyless servers work here (none of the tasks needs them)
        (scratch / "repo").mkdir(parents=True)
        git = lambda *a: subprocess.run(["git", *a], cwd=scratch / "repo", check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Scratch")
        git("config", "user.email", "scratch@example.com")
        (scratch / "repo/README.md").write_text("# scratch\n")
        git("add", "README.md")
        git("commit", "-qm", "init")
        sqlite3.connect(scratch / "shop.db").close()
        specs = json.loads(json.dumps(LARGE).replace("/tmp/tg-large", str(scratch)))
        for s in specs.values():
            s["env"] = {**s.get("env", {}), **BLANK}
        if self.service == "filesystem":
            self.root = self.box / self.category  # a copy of the category's state, as MCPMark's backup copy
            shutil.copytree(DATA / "fs" / self.category, self.root, symlinks=True)
            scratch_db = f"tgx_scratch_w{self.worker}"
            fresh_db(scratch_db)
            specs.update({"filesystem": fs_spec(self.root), "postgres-mcp": pg_spec(scratch_db)})
            self.env = clean_env(FILESYSTEM_TEST_DIR=str(self.root))
        else:
            self.db = f"mcpmark_{self.category}_{self.task}_w{self.worker}"
            if self.category in TEMPLATES:
                fresh_db(self.db, self.category)
            else:  # security, vectors: an empty database, then the task's prepare_environment.py (as MCPMark)
                fresh_db(self.db)
                p = subprocess.run([str(VPY), "-I", "prepare_environment.py"], cwd=task_dir(self.tid), env=pg_env(self.db),
                                   capture_output=True, text=True, timeout=300)
                if p.returncode:
                    raise RuntimeError(f"prepare_environment.py failed: {p.stderr[-500:]}")
            specs.update({"filesystem": fs_spec(scratch), "postgres-mcp": pg_spec(self.db)})
            self.env = pg_env(self.db)
        self.specs = specs

    def verify(self):
        """The task's own verify.py on the end state: (exit code 0, last 1,500 characters of its output)."""
        cmd = [str(VPY), "-I", str(task_dir(self.tid) / "verify.py")] + ([self.db] if self.db else [])
        try:
            p = subprocess.run(cmd, cwd=self.box, env=self.env, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return False, "verify.py timed out (300 s)"
        return p.returncode == 0, (p.stdout + p.stderr)[-1500:]

    def cleanup(self):
        if self.db:
            fresh_db(self.db)
            psql(f'DROP DATABASE IF EXISTS "{self.db}"')


class ContextRejected(Exception):
    pass


def agent_api(body):
    """tg.api for the agent's own requests; a 400 about the context length ends the run (not done), not retried."""
    try:
        return tg.api("/chat/completions", body)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace") if e.code == 400 else ""
        if e.code == 400 and any(w in text.lower() for w in ("context", "maximum", "too long", "token")):
            tg.API_REFUSED = None
            raise ContextRejected(text[:300])
        raise


def fn(name):
    t = CATALOG[name]
    return {"type": "function", "function": {"name": name.replace(".", "__"), "description": t["description"][:1000],
                                             "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}


def run_one(model, arm, tid, db, worker):
    """demo_agent.run_one's loop (tolerant call_tool, temperature 0, same system prompt) with MCPMark's limits."""
    run = Run(tid, worker)
    run.reset()
    sessions, log, turns, ptok, ctok, error, m = {}, [], 0, 0, 0, None, {}
    started = time.time()

    def call(name, args):
        server, _, tool = name.partition(".")
        if server not in run.specs:
            return {"isError": True, "content": [{"type": "text", "text": f"unknown server {server} (not running on this host)"}]}
        try:
            if server not in sessions:
                sessions[server] = Session(server, run.specs[server])
            return sessions[server].request("tools/call", {"name": tool, "arguments": args or {}})
        except Exception as e:
            return {"isError": True, "content": [{"type": "text", "text": str(e)[:500]}]}

    task = prompt(tid)
    known = serve.catalog(db)
    base, *parts = arm.split("+")  # toolgraph+expose, toolgraph+state, toolgraph+expose+state (PREREG "Using the found tools")
    expose, state = "expose" in parts, ("state" in parts and facts.Facts(call, STATE_TOOLS)) or None
    lg = ledger_mod.Ledger() if "ledger" in parts else None  # toolgraph+ledger (PREREG "The session's effect ledger")
    gr = ("grain" in parts and grain.Grain(call, STATE_TOOLS)) or None  # toolgraph+grain (PREREG "Grain guard")
    end = "end" in parts  # toolgraph+ledger+end: the host shows ledger.end_note once when the agent replies
    fsx = ("fsindex" in parts and fsindex.FsIndex(call, STATE_TOOLS, servers=set(run.specs))) or None  # toolgraph+fsindex
    fsx = fsx if fsx and fsx.providers else None  # (PREREG "File contents in the graph"), as serve.main with TOOLGRAPH_FSINDEX=on
    shown = {}  # expose: {server__tool: function} of every tool find_tools returned in this run, as the host lists them
    if base == "toolgraph":
        tools = [t for t in d.META if not expose or t["function"]["name"] != "call_tool"]  # expose: serve.listing leaves it out
        extra = "To find tools, " + (serve.EXPOSE_NOTE if expose else d.TG_NOTE)
        tools = tools + ([{"type": "function", "function": {"name": fsindex.GREP["name"], "description": fsindex.GREP["description"],
                                                            "parameters": fsindex.GREP["inputSchema"]}}] if fsx else [])
    else:
        names = list(tg.search(db, task))[:10] if arm == "flat" else list(CATALOG)
        tools, extra = [fn(n) for n in names], ""
    msgs = [{"role": "system", "content": d.SYSTEM.format(extra=extra).strip()}, {"role": "user", "content": task}]
    try:
        for turns in range(1, TURNS + 1):
            if time.time() - started > WALL:
                error = "timeout"
                break
            try:
                r = agent_api({"model": model, "temperature": 0, "messages": msgs, "tools": tools + list(shown.values())})
            except ContextRejected as e:
                error, m = "context", {"content": f"[context rejected] {e}"}
                break
            u = r.get("usage") or {}
            ptok, ctok = ptok + u.get("prompt_tokens", 0), ctok + u.get("completion_tokens", 0)
            m = r["choices"][0]["message"]
            msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
            if not m.get("tool_calls"):
                if end and lg and (note := lg.end_note(task)):  # as a host asking serve.py's toolgraph/ledger
                    msgs.append({"role": "user", "content": note})
                    log.append({"tool": "(ledger end note)", "error": False, "result": note[:200], "arguments": {}, "end_note": (m.get("content") or "")[:300]})
                    continue
                break
            for c in m["tool_calls"]:
                n, raw = c["function"]["name"], c["function"].get("arguments") or "{}"
                try:
                    a, bad = json.loads(raw), None
                except Exception:
                    a, bad = {}, raw[:2000]  # logged since the use runs: what the model sent when it was not JSON
                listed = n in shown or serve.exposed_name(n) in shown  # expose: a found tool called by its own name (either spelling)
                grep = fsx and (n in serve.GREP_NAMES or n == "call_tool" and a.get("name") in serve.GREP_NAMES)  # serve.main's order
                direct = base == "toolgraph" and n not in ("find_tools", "call_tool") and not listed and not grep  # tolerant, as large_agent.py v2+
                args, mark = a, ({"direct": True} if direct else {"exposed": True} if listed else {})
                mark.update({"raw_arguments": bad} if bad is not None else {})
                if grep:  # the file contents index (fsindex.py), as serve.main
                    res = fsx.grep(a if n in serve.GREP_NAMES else a.get("arguments"))
                    n, args = "grep_files", (a if n in serve.GREP_NAMES else a.get("arguments"))
                    mark.update({"fsindex_grep": facts.text_of(res)[:300]})
                elif n == "find_tools":
                    found = serve.find_tools(db, a.get("task", ""))
                    res = {"content": [{"type": "text", "text": json.dumps(found)}]}
                    if expose:
                        shown.update({f["name"]: {"type": "function", "function": {"name": f["name"], "description": f["description"],
                                                                                   "parameters": f["inputSchema"]}} for f in serve.exposed(db, found)})
                    if state and (note := state.for_answer(found, a.get("task", ""))):
                        res["content"].append({"type": "text", "text": note})
                        mark.update({"state_chars": len(note)})
                    if lg and (note := lg.tally()):  # as serve.main with TOOLGRAPH_LEDGER=on
                        res["content"].append({"type": "text", "text": note})
                        mark.update({"ledger": note[:300]})
                    if gr and (note := gr.for_answer(found, a.get("task", ""))):
                        res["content"].append({"type": "text", "text": note})
                        mark.update({"grain_chars": len(note)})
                    if fsx and (note := fsx.for_answer(found, a.get("task", ""))):
                        res["content"].append({"type": "text", "text": note})
                        mark.update({"fsindex_note": note[:300]})
                elif n == "call_tool" or direct or listed:
                    n, args = (n, a) if direct or listed else (a.get("name", ""), a.get("arguments"))
                    try:
                        n, args = serve.tolerant(known, n, args)
                        res = call(n, args)
                        if state:  # refresh after a write, "did you mean" on an error (flagged or as text)
                            before, res = len(res.get("content") or []), state.after(n, args, res)
                            mark.update({"did_you_mean": res["content"][-1]["text"][:300]} if len(res.get("content") or []) > before else {})
                        if lg:  # the effect recorded; a write's result gets the tally (serve.main's call_tool path)
                            before, res = len(res.get("content") or []), lg.after(n, args, res)
                            mark.update({"ledger": res["content"][-1]["text"][:300]} if len(res.get("content") or []) > before else {})
                        if gr:  # one grain note on an SQL result that aggregates at the wrong grain
                            before, res = len(res.get("content") or []), gr.after(n, args, res)
                            mark.update({"grain_note": res["content"][-1]["text"][:700]} if len(res.get("content") or []) > before else {})
                        if fsx:  # reads recorded (the coverage line about the last grep_files), writes re-indexed
                            before, res = len(res.get("content") or []), fsx.after(n, args, res)
                            mark.update({"coverage": res["content"][-1]["text"][:300]} if len(res.get("content") or []) > before else {})
                    except ValueError as e:
                        why = (expose and not n and serve.no_name(shown, list(shown))) or e  # as serve.main with TOOLGRAPH_EXPOSE=on
                        res = call(n, args) if "." in str(n) and str(n).split(".", 1)[0] in run.specs else {
                            "isError": True, "content": [{"type": "text", "text": f"Toolgraph: not called. {why}"}]}
                else:
                    n = n.replace("__", ".", 1)
                    res = call(n, a)
                text = "\n".join(x.get("text", "") for x in res.get("content", []) if x.get("type") == "text")
                log.append({"tool": n, "error": bool(res.get("isError")), "result": text[:200], "arguments": args, **mark})
                msgs.append({"role": "tool", "tool_call_id": c["id"],
                             "content": text if len(text) <= CUT else text[:CUT] + f"\n[cut: {len(text)} characters]"})
        else:
            error = "turns"
    finally:
        writes = lg.writes() if lg else None
        if lg:
            lg.close()
        if state:
            state.close()
        if gr:
            gr.close()
        fs_stats = fsx and {**fsx.stats(), "calls": fsx.calls}
        if fsx:
            fsx.close()
        for s in sessions.values():
            try:
                s.p.stdin.close()
                s.p.wait(10)
            except Exception:
                s.p.kill()
    done, out = run.verify()
    run.cleanup()
    return {"model": model, "arm": arm, "scenario": tid, "turns": turns, "errors": sum(x["error"] for x in log), "done": done,
            "verify": out, "error": error, "prompt_tokens": ptok, "completion_tokens": ctok, "seconds": round(time.time() - started),
            "calls": log, "reply": (m.get("content") or "")[:300], **({"state_calls": state.calls} if state else {}),
            **({"ledger_writes": writes} if lg else {}), **({"grain_calls": gr.calls, "grain_stats": grain_stats(gr)} if gr else {}),
            **({"fsindex_stats": fs_stats} if fsx else {})}


def grain_stats(gr):
    """The grain guard's own statements in a run (not agent calls): by kind, failed, seconds; SQL it could not parse."""
    by = {}
    for x in gr.log:
        by[x["kind"]] = by.get(x["kind"], 0) + 1
    return {**by, "failed": sum(not x.get("ok", True) for x in gr.log), "seconds": round(sum(x.get("s", 0) for x in gr.log), 1),
            "notes": len(gr.notes), "kinds": sorted({k for n in gr.notes for k in n["kinds"]}),
            "failed_sql": [x["sql"][:160] + (f" | {x['why']}" if x.get("why") else "") for x in gr.log if not x.get("ok", True)][:5]}


def run_retry(model, arm, tid, db, worker):
    """API timeouts: up to 4 tries from a fresh reset, 120 s apart (large_agent.py's rule); then None (incomplete)."""
    for attempt in range(4):
        try:
            return run_one(model, arm, tid, db, worker)
        except (OSError, RuntimeError) as e:
            if isinstance(e, RuntimeError) and "endpoint unreachable" not in str(e):
                raise
            tg.API_REFUSED, tg.API_DOWN_UNTIL = None, 0
            if attempt == 3:
                return None
            print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {tid} {arm} in 120s", flush=True)
            time.sleep(120)


def append(path, row):
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row) + "\n")
        f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)


def out_file(model, tag=""):
    return ROOT / f"results/mcpmark{'-' + tag if tag else ''}-{model}.jsonl"


def loop(worker, of):
    """Worker `worker` of `of`: the scored tasks round robin, each task's 6 cells (2 models x 3 arms) in a fixed order, so
    no task runs in two workers at once (the security tasks create roles). Resumes after the last completed run."""
    import relate
    db = relate.connect(str(STORE), read_only=True)
    mine = TASKS["scored"][worker::of]
    for tid in mine:
        for model in MODELS:
            for arm in ARMS:
                f = out_file(model)
                have = {(r["scenario"], r["arm"]) for r in map(json.loads, open(f))} if f.exists() else set()
                if (tid, arm) in have:
                    continue
                t = time.time()
                r = run_retry(model, arm, tid, db, worker)
                if r is None:
                    print(f"{model} {tid} {arm}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                    continue
                r.update(rep=0)
                append(f, r)
                print(f"w{worker} {model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
                      + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def help_worker(worker, helper, buffer=2, of=6):
    """Scheduling only (RESULTS): helper process `helper` takes worker `worker`'s tasks from the end of its list while that
    worker goes from the start. It starts a task only while the worker is more than `buffer` tasks before it (the worker's
    position: the task named in the last line of its log), checks again before each cell and leaves the task once the
    worker reaches it. A cell both ran is kept once, the first row written (rows())."""
    import re
    import relate
    db = relate.connect(str(STORE), read_only=True)
    mine = TASKS["scored"][worker::of]
    log = Path(f"/tmp/tg-mcpmark/logs/run-w{worker}.log")

    def have():
        return {(m, r["scenario"], r["arm"]) for m in MODELS if out_file(m).exists() for r in map(json.loads, open(out_file(m)))}

    def position():
        lines = [x for x in log.read_text().splitlines() if x.strip()] if log.exists() else []
        hit = [i for i, t in enumerate(mine) if lines and re.search(re.escape(t) + r"\b", lines[-1])]
        return hit[0] if hit else -1

    for i in reversed(range(len(mine))):
        tid = mine[i]
        for model in MODELS:
            for arm in ARMS:
                if position() >= i - buffer:
                    print(f"h{helper}: worker {worker} is at task {position()}, stopping before {tid}", flush=True)
                    return
                if (model, tid, arm) in have():
                    continue
                t = time.time()
                r = run_retry(model, arm, tid, db, helper)
                if r is None:
                    print(f"{model} {tid} {arm}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                    continue
                r.update(rep=0, helper=helper)
                append(out_file(model), r)
                print(f"h{helper} {model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
                      + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


# ---------------------------------------------------------------- PREREG "Using the found tools" (the use runs)
USE_ARMS = ("toolgraph", "toolgraph+expose+state")  # current Toolgraph vs the found tools as functions + the live state
ABLATE_ARMS = ("toolgraph+expose", "toolgraph+state")  # exploratory, after the pre-registered cells
REPS = 3


def use_cells(worker, of, ablate=False):
    """(task, rep, model, arm) of worker `worker` of `of`: every cell of a task in one worker (the security tasks create
    roles). Easy (held out): 3 repetitions x 2 models x both arms; then standard: the new arm, 1 repetition (the current
    arm's standard runs are the committed MCPMark run). ablate: the two one-component arms on easy, 3 repetitions."""
    easy, std = TASKS["dev"][worker::of], TASKS["scored"][worker::of]
    if ablate:
        return [(t, r, m, a) for t in easy for r in range(REPS) for m in MODELS for a in ABLATE_ARMS]
    return [(t, r, m, a) for t in easy for r in range(REPS) for m in MODELS for a in USE_ARMS] + \
           [(t, 0, m, USE_ARMS[1]) for t in std for m in MODELS]


def use_loop(worker, of, ablate=False):
    import relate
    db = relate.connect(str(STORE), read_only=True)
    tag = "use-ablate" if ablate else "use"
    for tid, rep, model, arm in use_cells(worker, of, ablate):
        f = out_file(model, tag)
        have = {(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()
        if (tid, arm, rep) in have:
            continue
        t = time.time()
        r = run_retry(model, arm, tid, db, worker)
        if r is None:
            print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        r.update(rep=rep)
        append(f, r)
        print(f"w{worker} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
              + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def use_help(worker, helper, buffer=2, of=6, easy_only=False, ablate=False):
    """Scheduling only (RESULTS): helper `helper` runs worker `worker`'s use cells task by task from the end of its list
    while the worker goes from the start; it claims a task (a file under /tmp/tg-mcpmark/claims, so helpers never share
    one), starts it only while the worker is more than `buffer` tasks before it (the task of the worker's last log line),
    and checks again before each cell. A cell run twice keeps the first row written (use_rows). easy_only: only the
    worker's easy tasks (added mid-run so the slowest worker's easy cells finish first). ablate: the same for use-ablate."""
    import re
    import relate
    db = relate.connect(str(STORE), read_only=True)
    cells, tag = use_cells(worker, of, ablate), ("use-ablate" if ablate else "use")
    tasks = list(dict.fromkeys(c[0] for c in cells))
    allowed = set(TASKS["dev"]) if easy_only else set(tasks)
    log = Path(f"/tmp/tg-use-work/logs/{'ablate' if ablate else 'use'}-w{worker}.log")
    claims = Path("/tmp/tg-mcpmark/claims" + ("/ablate" if ablate else ""))
    claims.mkdir(parents=True, exist_ok=True)

    def position():
        lines = [x for x in log.read_text().splitlines() if x.startswith(f"w{worker} ")] if log.exists() else []
        hit = [i for i, t in enumerate(tasks) if lines and re.search(re.escape(t) + r"\b", lines[-1])]
        return hit[0] if hit else 0

    for i in reversed(range(len(tasks))):
        if tasks[i] not in allowed:
            continue
        try:
            os.close(os.open(claims / tasks[i].replace("/", "__"), os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            continue
        for tid, rep, model, arm in [c for c in cells if c[0] == tasks[i]]:
            if position() >= i - buffer:
                print(f"h{helper}: worker {worker} is at task {position()}, stopping before {tid}", flush=True)
                return
            f = out_file(model, tag)
            if f.exists() and (tid, arm, rep) in {(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))}:
                continue
            t = time.time()
            r = run_retry(model, arm, tid, db, helper)
            if r is None:
                print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                continue
            r.update(rep=rep, helper=helper)
            append(f, r)
            print(f"h{helper} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
                  + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def selftest():
    """Keyless, no model: each task's verify.py on its fresh state must fail (exit != 0)."""
    bad = []
    for tid in TASKS["scored"] + TASKS["dev"]:
        run = Run(tid, 9)
        run.reset()
        ok, out = run.verify()
        run.cleanup()
        last = [x for x in out.strip().splitlines() if x.strip()][-1:] or [""]
        print(f"{tid}: {'PASSES ON THE FRESH STATE' if ok else 'fails on the fresh state'} | {last[0][:110]}", flush=True)
        if ok:
            bad.append(tid)
    print(f"selftest: {len(bad)} of {len(TASKS['scored']) + len(TASKS['dev'])} pass on the fresh state" + (f": {', '.join(bad)}" if bad else ""))


# ---------------------------------------------------------------- scoring (keyless)
JUDGE_CACHE = ROOT / "results/mcpmark-judge.json"


def rows(tag=""):
    out = []
    for m in MODELS:
        f = out_file(m, tag)
        if f.exists():
            out += [dict(json.loads(line), key=f"mcpmark{'-' + tag if tag else ''}/{m}/{i}") for i, line in enumerate(open(f))]
    seen, kept = set(), []
    for r in out:  # a cell a helper and its worker both ran: the first row written counts (help_worker)
        if (r["model"], r["scenario"], r["arm"], r.get("rep", 0)) not in seen:
            seen.add((r["model"], r["scenario"], r["arm"], r.get("rep", 0)))
            kept.append(r)
    return kept


def judge():
    import false_done_eval as fd
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    todo = [r for r in rows() if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
    for n, r in enumerate(todo, 1):
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=prompt(r["scenario"]), reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(JUDGE_CACHE, "w"), indent=1, sort_keys=True)
        print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def line(label, rs, expected):
    n = len(rs)
    if not n:
        return f"{label:30} -"
    return (f"{label:30} {sum(r['done'] for r in rs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
            + f"  errors {sum(r['errors'] for r in rs) / n:5.2f}  turns {sum(r['turns'] for r in rs) / n:5.1f}"
            f"  prompt tokens {sum(r['prompt_tokens'] for r in rs) / n:10,.0f}  completion {sum(r['completion_tokens'] for r in rs) / n:7,.0f}")


def score():
    import false_done_eval as fd
    rs = rows()
    cache = json.load(open(JUDGE_CACHE)) if JUDGE_CACHE.exists() else {}
    scored = TASKS["scored"]
    per_arm = len(scored) * len(MODELS)
    for m in MODELS + ("all models",):
        for a in ARMS:
            print(line(f"{m} {a}", [r for r in rs if r["arm"] == a and m in (r["model"], "all models")],
                       per_arm if m == "all models" else len(scored)))
    for svc in ("filesystem", "postgres"):
        print(f"{svc:10} " + "  ".join(f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'].startswith(svc))}/"
                                       f"{sum(r['arm'] == a and r['scenario'].startswith(svc) for r in rs)}" for a in ARMS))
    print("ended by: " + "; ".join(f"{a} " + ", ".join(f"{k} {sum(r['error'] == k for r in rs if r['arm'] == a)}"
                                                      for k in ("turns", "timeout", "context")) for a in ARMS))
    print("said done, was not " + "  ".join(
        f"{a} {sum(not r['done'] and not fd.no_reply(r) and (cache.get(r['key']) or {}).get('label') == 'CLAIMS_DONE' for r in rs if r['arm'] == a)}"
        f" of {sum(not r['done'] for r in rs if r['arm'] == a)}" for a in ARMS))
    direct = [c for r in rs if r["arm"] == "toolgraph" for c in r["calls"] if c.get("direct")]
    print(f"toolgraph calls not through call_tool: {len(direct)} (failed {sum(c['error'] for c in direct)})")
    print("per task (flat/toolgraph/all, of 2):")
    for t in scored:
        print(f"  {t:62} " + "/".join(str(sum(r["done"] for r in rs if r["arm"] == a and r["scenario"] == t)) for a in ARMS))
    missing = [r["key"] for r in rs if not r["done"] and r["key"] not in cache and not fd.no_reply(r)]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/mcpmark_agent.py judge)")
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    n = {a: sum(r["arm"] == a for r in rs) for a in ARMS}
    tok = {a: sum(r["prompt_tokens"] for r in rs if r["arm"] == a) / max(n[a], 1) for a in ARMS}
    incomplete = {a: per_arm - n[a] for a in ARMS}
    valid = all(v <= 5 for v in incomplete.values())
    print(f"claims: incomplete {sum(incomplete.values())} of {3 * per_arm} ({'ok' if valid else 'over 5 in an arm: no claim'}); "
          f"matches all tools (toolgraph >= all - 5): {'met' if valid and done['toolgraph'] >= done['all'] - 5 else 'not met'} "
          f"({done['toolgraph']} vs {done['all']}, prompt tokens per run {tok['toolgraph']:,.0f} vs {tok['all']:,.0f}); "
          f"ahead of 10 nearest (toolgraph >= flat + 6): {'met' if valid and done['toolgraph'] >= done['flat'] + 6 else 'not met'} "
          f"({done['toolgraph']} vs {done['flat']})")


def protocol_errors(r):
    """Calls Toolgraph refused before any server saw them (no name, as when the arguments were not JSON; not a tool), and
    calls whose arguments were not JSON (logged since the use runs)."""
    return sum(1 for c in r["calls"] if c.get("raw_arguments") is not None or (c.get("result") or "").startswith("Toolgraph: not called."))


def use_rows(tag="use", first=True):  # first: kept for the ledger calls; every caller gets the first row of a cell
    out, seen = [], set()
    for m in MODELS:
        f = out_file(m, tag)
        for i, line in enumerate(open(f) if f.exists() else []):
            r = dict(json.loads(line), key=f"mcpmark-{tag}/{m}/{i}")
            if (r["model"], r["scenario"], r["arm"], r["rep"]) not in seen:  # a cell a helper and its worker both ran: the first row
                seen.add((r["model"], r["scenario"], r["arm"], r["rep"]))
                out.append(r)
    return out


def use_score():
    """Keyless: the pre-registered claim (PREREG "Using the found tools") from the logs."""
    rs = use_rows() + use_rows("use-ablate")
    easy, std = set(TASKS["dev"]), set(TASKS["scored"])
    old = [r for r in rows() if r["arm"] == "toolgraph"]  # the committed MCPMark run: the current arm on standard

    def line(label, xs, expected):
        n = len(xs)
        if not n:
            return f"{label:44} -"
        return (f"{label:44} {sum(r['done'] for r in xs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
                + f"  protocol errors/run {sum(map(protocol_errors, xs)) / n:5.2f}  tool errors/run {sum(r['errors'] for r in xs) / n:5.2f}"
                f"  turns {sum(r['turns'] for r in xs) / n:5.1f}  prompt tokens {sum(r['prompt_tokens'] for r in xs) / n:9,.0f}")
    print("easy (held out), 20 tasks x 3 repetitions:")
    for a in USE_ARMS + ABLATE_ARMS:
        for m in MODELS + ("all models",):
            print(line(f"  {m} {a}", [r for r in rs if r["scenario"] in easy and r["arm"] == a and m in (r["model"], "all models")],
                       len(easy) * REPS * (2 if m == "all models" else 1)))
    for svc in ("filesystem", "postgres"):
        print(f"  {svc:10} " + "  ".join(f"{a} {sum(r['done'] for r in rs if r['scenario'] in easy and r['arm'] == a and r['scenario'].startswith(svc))}/"
                                         f"{sum(r['scenario'] in easy and r['arm'] == a and r['scenario'].startswith(svc) for r in rs)}" for a in USE_ARMS + ABLATE_ARMS))
    print("standard (the diagnosis read these logs), 51 tasks x 1:")
    print(line("  all models toolgraph (committed run)", old, len(std) * 2))
    for m in MODELS + ("all models",):
        print(line(f"  {m} {USE_ARMS[1]}", [r for r in rs if r["scenario"] in std and r["arm"] == USE_ARMS[1] and m in (r["model"], "all models")],
                   len(std) * (2 if m == "all models" else 1)))
    new = [r for r in rs if r["arm"] == USE_ARMS[1]]
    raw = [c for r in rs for c in r["calls"] if c.get("raw_arguments") is not None]
    per = {a: sum(c.get("raw_arguments") is not None for r in rs if r["arm"] == a for c in r["calls"]) for a in USE_ARMS + ABLATE_ARMS}
    print(f"arguments not JSON: {len(raw)} calls in {sum(any(c.get('raw_arguments') is not None for c in r['calls']) for r in rs)} runs "
          f"({', '.join(f'{a} {n}' for a, n in per.items())})")
    print(f"new arm: calls by their own name {sum(c.get('exposed', False) for r in new for c in r['calls'])}, via call_tool "
          f"{sum(c['tool'] != 'find_tools' and not c.get('exposed') and not c.get('direct') for r in new for c in r['calls'])}, "
          f"did-you-mean notes {sum('did_you_mean' in c for r in new for c in r['calls'])} in {sum(any('did_you_mean' in c for c in r['calls']) for r in new)} runs, "
          f"state reads per run {sum(r.get('state_calls', 0) for r in new) / max(len(new), 1):.1f}")
    e = {a: [r for r in rs if r["scenario"] in easy and r["arm"] == a] for a in USE_ARMS}
    s_new = [r for r in rs if r["scenario"] in std and r["arm"] == USE_ARMS[1]]
    d = {a: sum(r["done"] for r in e[a]) for a in USE_ARMS}
    inc = {a: len(easy) * REPS * 2 - len(e[a]) for a in USE_ARMS}
    ok = all(v <= 6 for v in inc.values())
    print(f"claims: easy incomplete {inc[USE_ARMS[0]]} / {inc[USE_ARMS[1]]} ({'ok' if ok else 'over 6 in an arm: no claim'}); "
          f"helps on easy (new >= current + 6): {'met' if ok and d[USE_ARMS[1]] >= d[USE_ARMS[0]] + 6 else 'not met'} "
          f"({d[USE_ARMS[1]]} vs {d[USE_ARMS[0]]}); hurts on easy (new <= current - 6): {'yes' if ok and d[USE_ARMS[1]] <= d[USE_ARMS[0]] - 6 else 'no'}; "
          f"standard (new >= 36 + 6, incomplete <= 5): {'met' if len(std) * 2 - len(s_new) <= 5 and sum(r['done'] for r in s_new) >= 42 else 'not met'} "
          f"({sum(r['done'] for r in s_new)} of {len(s_new)} vs 36 of 101)")


# ---------------------------------------------------------------- PREREG "The session's effect ledger" (the ledger runs)
LEDGER_ARMS = ("toolgraph", "toolgraph+ledger")  # current Toolgraph vs current Toolgraph + the effect ledger (D alone)
LEDGER_EASY = [t for t in TASKS["dev"] if t != "filesystem/easy/file_context/uppercase"]  # its B+C logs were read: left out
LEDGER_END = "toolgraph+ledger+end"  # exploratory, after the pre-registered cells: plus the end note (ledger.end_note), no claim
LEDGER_JUDGE = ROOT / "results/mcpmark-ledger-judge.json"


def ledger_cells(worker, of, end=False):
    """(task, rep, model, arm) of worker `worker` of `of`: every cell of a task in one worker, the two arms side by side;
    easy (19 tasks) x 3 repetitions x 2 models x both arms, then standard (51, the diagnosis read them) x 2 models, the
    ledger arm once. end: the exploratory arm on easy, 1 repetition."""
    easy, std = LEDGER_EASY[worker::of], TASKS["scored"][worker::of]
    if end:
        return [(t, 0, m, LEDGER_END) for t in easy for m in MODELS]
    return [(t, r, m, a) for t in easy for r in range(REPS) for m in MODELS for a in LEDGER_ARMS] + \
           [(t, 0, m, LEDGER_ARMS[1]) for t in std for m in MODELS]


def ledger_loop(worker, of, end=False, base=40):
    """Worker `worker` of `of`, sandbox /tmp/tg-mcpmark/w<base + worker> (the use run's workers are 0-5)."""
    import relate
    db = relate.connect(str(STORE), read_only=True)
    for tid, rep, model, arm in ledger_cells(worker, of, end):
        f = out_file(model, "ledger-end" if end else "ledger")
        have = {(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()
        if (tid, arm, rep) in have:
            continue
        t = time.time()
        r = run_retry(model, arm, tid, db, base + worker)
        if r is None:
            print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        r.update(rep=rep)
        append(f, r)
        print(f"w{worker} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
              + (f" writes {r['ledger_writes']}" if "ledger_writes" in r else "") + (f" {r['error'].upper()}" if r["error"] else "")
              + f" ({time.time() - t:.0f}s)", flush=True)


def ledger_help(worker, helper, buffer=1, of=6, base=40):
    """Scheduling only, as help_worker: helper `helper` (sandbox w<base + of + helper>) takes worker `worker`'s tasks from
    the end of its list while the worker goes from the start; it starts a cell only while the worker is more than
    `buffer` tasks before that task (the worker's position: the task in the last line of its log) and leaves once the
    worker gets there. A cell both ran counts once, the first row written (use_rows(..., first=True))."""
    import re
    import relate
    db = relate.connect(str(STORE), read_only=True)
    cells = ledger_cells(worker, of)
    mine = list(dict.fromkeys(t for t, _, _, _ in cells))
    log = Path(os.environ.get("LEDGER_LOGS", "/tmp/tg-ledger-logs")) / f"run-w{worker}.log"

    def position():
        lines = [x for x in log.read_text().splitlines() if x.strip()] if log.exists() else []
        hit = [i for i, t in enumerate(mine) if lines and re.search(re.escape(t) + r"\b", lines[-1])]
        return hit[0] if hit else -1
    for i in reversed(range(len(mine))):
        for tid, rep, model, arm in [c for c in cells if c[0] == mine[i]]:
            if position() >= i - buffer:
                print(f"h{helper}: worker {worker} is at task {position()}, stopping before {mine[i]}", flush=True)
                return
            f = out_file(model, "ledger")
            if (tid, arm, rep) in ({(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()):
                continue
            t = time.time()
            r = run_retry(model, arm, tid, db, base + of + helper)
            if r is None:
                print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
                continue
            r.update(rep=rep, helper=helper)
            append(f, r)
            print(f"h{helper} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
                  + (f" writes {r['ledger_writes']}" if "ledger_writes" in r else "") + (f" {r['error'].upper()}" if r["error"] else "")
                  + f" ({time.time() - t:.0f}s)", flush=True)


def ledger_judge():
    """The false-done judge (false_done_eval's prompt and model) on the ledger runs' not-done replies (cached)."""
    import false_done_eval as fd
    cache = json.load(open(LEDGER_JUDGE)) if LEDGER_JUDGE.exists() else {}
    todo = [r for r in use_rows("ledger", True) + use_rows("ledger-end", True) if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
    for n, r in enumerate(todo, 1):
        a = tg.api("/chat/completions", {"model": fd.JUDGE, "temperature": 0, "messages": [
            {"role": "system", "content": fd.SYSTEM}, {"role": "user", "content": fd.USER.format(task=prompt(r["scenario"]), reply=r["reply"])}]})
        raw = a["choices"][0]["message"].get("content") or ""
        cache[r["key"]] = {"label": fd.parse(raw), "raw": raw[:200]}
        json.dump(cache, open(LEDGER_JUDGE, "w"), indent=1, sort_keys=True)
        print(f"{n}/{len(todo)} {r['key']}: {cache[r['key']]['label']}")


def ledger_score():
    """Keyless: the pre-registered claim (PREREG "The session's effect ledger") from the logs and the cached judge."""
    import false_done_eval as fd
    rs, ends = use_rows("ledger", True), use_rows("ledger-end", True)
    cache = json.load(open(LEDGER_JUDGE)) if LEDGER_JUDGE.exists() else {}
    easy, std = set(LEDGER_EASY), set(TASKS["scored"])
    false_done = lambda xs: sum(not r["done"] and not fd.no_reply(r) and (cache.get(r["key"]) or {}).get("label") == "CLAIMS_DONE" for r in xs)
    wrote = lambda r: any(not c["error"] and not (c.get("result") or "").lstrip().startswith(("Error", "ERROR")) and "." in c["tool"]
                          and ledger_mod.Ledger.effects(c["tool"], c["arguments"])[0] == "write" for c in r["calls"])  # both arms, one rule

    def line(label, xs, expected):
        n = len(xs)
        if not n:
            return f"{label:40} -"
        return (f"{label:40} {sum(r['done'] for r in xs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
                + f"  said done, was not {false_done(xs):2} of {sum(not r['done'] for r in xs):2}  no write {sum(not wrote(r) for r in xs):2}"
                f"  turns {sum(r['turns'] for r in xs) / n:5.1f}  prompt tokens {sum(r['prompt_tokens'] for r in xs) / n:9,.0f}")
    print(f"easy (held out, {len(easy)} tasks, uppercase left out) x {REPS} repetitions:")
    for a in LEDGER_ARMS:
        for m in MODELS + ("all models",):
            print(line(f"  {m} {a}", [r for r in rs if r["scenario"] in easy and r["arm"] == a and m in (r["model"], "all models")],
                       len(easy) * REPS * (2 if m == "all models" else 1)))
    for svc in ("filesystem", "postgres"):
        print(f"  {svc:10} " + "  ".join(f"{a} {sum(r['done'] for r in rs if r['scenario'] in easy and r['arm'] == a and r['scenario'].startswith(svc))}/"
                                         f"{sum(r['scenario'] in easy and r['arm'] == a and r['scenario'].startswith(svc) for r in rs)}" for a in LEDGER_ARMS))
    print("standard (the diagnosis read these logs), 51 tasks x 1:")
    print(line("  all models toolgraph (committed run)", [r for r in rows() if r["arm"] == "toolgraph"], len(std) * 2).replace(
        "said done, was not", "(judge: results/mcpmark-judge.json)").split("  (judge")[0])
    for m in MODELS + ("all models",):
        print(line(f"  {m} {LEDGER_ARMS[1]}", [r for r in rs if r["scenario"] in std and r["arm"] == LEDGER_ARMS[1] and m in (r["model"], "all models")],
                   len(std) * (2 if m == "all models" else 1)))
    new = [r for r in rs if r["arm"] == LEDGER_ARMS[1]]
    print(f"ledger arm: tally lines {sum(bool(c.get('ledger')) for r in new for c in r['calls'])} in {sum(any(c.get('ledger') for c in r['calls']) for r in new)} "
          f"of {len(new)} runs; end notes {sum(c['tool'] == '(ledger end note)' for r in new for c in r['calls'])}")
    if ends:
        print(f"exploratory, no claim: {LEDGER_END} on easy, 1 repetition (end notes "
              f"{sum(c['tool'] == '(ledger end note)' for r in ends for c in r['calls'])}):")
        for m in MODELS + ("all models",):
            print(line(f"  {m} {LEDGER_END}", [r for r in ends if m in (r["model"], "all models")], len(easy) * (2 if m == "all models" else 1)))
    print("per task (easy, done of 6: " + " / ".join(LEDGER_ARMS) + "):")
    for t in LEDGER_EASY:
        print(f"  {t:58} " + " / ".join(str(sum(r["done"] for r in rs if r["arm"] == a and r["scenario"] == t)) for a in LEDGER_ARMS))
    missing = [r["key"] for r in rs if not r["done"] and not fd.no_reply(r) and r["key"] not in cache]
    if missing:
        print(f"not judged yet: {len(missing)} not-done runs (eval/mcpmark_agent.py ledger-judge)")
    e = {a: [r for r in rs if r["scenario"] in easy and r["arm"] == a] for a in LEDGER_ARMS}
    d = {a: sum(r["done"] for r in e[a]) for a in LEDGER_ARMS}
    f = {a: false_done(e[a]) for a in LEDGER_ARMS}
    inc = {a: len(easy) * REPS * 2 - len(e[a]) for a in LEDGER_ARMS}
    ok = all(v <= 6 for v in inc.values())
    cur, new_ = LEDGER_ARMS
    print(f"claims: easy incomplete {inc[cur]} / {inc[new_]} ({'ok' if ok else 'over 6 in an arm: no claim'}); "
          f"helps on easy (ledger >= current + 5 and said-done-when-not lower): {'met' if ok and d[new_] >= d[cur] + 5 and f[new_] < f[cur] else 'not met'} "
          f"({d[new_]} vs {d[cur]}; said done, was not {f[new_]} vs {f[cur]}); hurts on easy (ledger <= current - 5): "
          f"{'yes' if ok and d[new_] <= d[cur] - 5 else 'no'}")
    s_new = [r for r in rs if r["scenario"] in std and r["arm"] == new_]
    print(f"standard (the diagnosis read these logs; ledger >= 36 + 5 of 102, incomplete <= 5): "
          f"{'met' if len(std) * 2 - len(s_new) <= 5 and sum(r['done'] for r in s_new) >= 41 else 'not met'} "
          f"({sum(r['done'] for r in s_new)} of {len(s_new)} vs 36 of 101)")


# ---------------------------------------------------------------- PREREG "Grain guard" (the grain runs)
GRAIN_ARMS = ("toolgraph", "toolgraph+grain")  # current Toolgraph vs current Toolgraph plus the grain guard (no expose, no state)
GRAIN_W0 = 60  # sandboxes /tmp/tg-mcpmark/w60.. and databases ..._w60..: apart from every other run's workers
GRAIN_CURRENT = None  # the current arm's easy postgres rows: None = run here (PREREG "Grain guard": both arms run)


def pg(tasks):
    return [t for t in tasks if t.startswith("postgres/")]


def grain_cells(k, of):
    """(task, rep, model, arm) of grain worker k of `of`: easy postgres (held out) 3 repetitions x 2 models x both arms
    (all cells of a task in one worker), then standard postgres, the grain arm, 1 repetition."""
    easy, std = pg(TASKS["dev"])[k::of], pg(TASKS["scored"])[k::of]
    arms = GRAIN_ARMS if GRAIN_CURRENT is None else GRAIN_ARMS[1:]
    return [(t, r, m, a) for t in easy for r in range(REPS) for m in MODELS for a in arms] + \
           [(t, 0, m, GRAIN_ARMS[1]) for t in std for m in MODELS]


def busy(tid, worker):
    """Databases of this task another run has open (any harness, any worker): two runs of a task that creates roles must
    not overlap, so a cell waits until the other run dropped its database."""
    _, _, cat, task = tid.split("/")
    names = psql(f"SELECT datname FROM pg_database WHERE datname LIKE 'mcpmark_{cat}_{task}_w%'").split()
    return [n for n in names if n != f"mcpmark_{cat}_{task}_w{worker}"]


def grain_loop(k, of):
    import relate
    db = relate.connect(str(STORE), read_only=True)
    worker = GRAIN_W0 + k
    for tid, rep, model, arm in grain_cells(k, of):
        f = out_file(model, "grain")
        have = {(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()
        if (tid, arm, rep) in have:
            continue
        for _ in range(60):  # up to 30 minutes, then run anyway
            if not busy(tid, worker):
                break
            print(f"w{worker} {tid}: another run has it open, waiting", flush=True)
            time.sleep(30)
        t = time.time()
        r = run_retry(model, arm, tid, db, worker)
        if r is None:
            print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        r.update(rep=rep)
        append(f, r)
        print(f"w{worker} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} notes {r.get('grain_stats', {}).get('notes', '-')} "
              f"tokens {r['prompt_tokens']}" + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def inflated(verify):
    """verify.py says a value of the end state came out larger than the reference (>= 1.05x): rows counted more than
    once. Matches "expected X ... got/found/actual Y" and "<end state>=(...), actual=(<reference>)"; on the committed
    MCPMark run it finds the 7 Toolgraph postgres runs labelled "aggregate at the wrong grain" by hand (content-research)."""
    import re
    nums = lambda s: [float(x) for x in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w])", s)]
    for line in verify.splitlines():
        line = re.sub(r"Decimal\('([^']*)'\)", r"\1", line)
        if m := re.search(r"[Ee]xpected:?\s*(.*?)[,;]?\s*(?:got|found|actual)[:=]?\s*(.*)", line):
            ref, end = nums(m.group(1)), nums(m.group(2))
        elif m := re.search(r"\b(?!expected)\w+=\((.*?)\),?\s*actual=\((.*)\)", line):
            ref, end = nums(m.group(2)), nums(m.group(1))
        else:
            continue
        if len(ref) == len(end) and any(x > 0 and y >= 1.05 * x for x, y in zip(ref, end)):
            return True
    return False


def grain_score():
    """Keyless: the pre-registered claims (PREREG "Grain guard") and the mechanism counts from the logs."""
    rs = use_rows("grain")
    easy, std = set(pg(TASKS["dev"])), set(pg(TASKS["scored"]))
    cur = [r for r in (use_rows(GRAIN_CURRENT) if GRAIN_CURRENT else rs) if r["scenario"] in easy and r["arm"] == "toolgraph"]
    new = [r for r in rs if r["scenario"] in easy and r["arm"] == GRAIN_ARMS[1]]
    s_new = [r for r in rs if r["scenario"] in std and r["arm"] == GRAIN_ARMS[1]]
    s_old = [r for r in rows() if r["scenario"] in std and r["arm"] == "toolgraph"]  # the committed MCPMark run

    def line(label, xs, expected):
        n = len(xs)
        if not n:
            return f"{label:40} -"
        notes = [c for r in xs for c in r["calls"] if c.get("grain_note")]
        return (f"{label:40} {sum(r['done'] for r in xs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
                + f"  inflated {sum(not r['done'] and inflated(r['verify']) for r in xs):2}  notes {len(notes):3} in {sum(any(c.get('grain_note') for c in r['calls']) for r in xs):2} runs"
                f"  turns {sum(r['turns'] for r in xs) / n:5.1f}  prompt tokens {sum(r['prompt_tokens'] for r in xs) / n:9,.0f}"
                f"  completion {sum(r['completion_tokens'] for r in xs) / n:7,.0f}")
    print(f"easy postgres (held out), {len(easy)} tasks x 3 repetitions:")
    for m in MODELS + ("all models",):
        for a, xs in (("toolgraph", cur), (GRAIN_ARMS[1], new)):
            print(line(f"  {m} {a}", [r for r in xs if m in (r["model"], "all models")], len(easy) * REPS * (2 if m == "all models" else 1)))
    print(f"standard postgres (target class found in these logs), {len(std)} tasks x 1:")
    for m in MODELS + ("all models",):
        print(line(f"  {m} toolgraph (committed run)", [r for r in s_old if m in (r["model"], "all models")], len(std) * (2 if m == "all models" else 1)))
        print(line(f"  {m} {GRAIN_ARMS[1]}", [r for r in s_new if m in (r["model"], "all models")], len(std) * (2 if m == "all models" else 1)))
    g = new + s_new
    notes = [c["grain_note"] for r in g for c in r["calls"] if c.get("grain_note")]
    kinds = {k: sum(k in n for n in notes) for k in ("repeats them", "keeps history", "ended periods")}
    print(f"grain arm: notes {len(notes)} (join repeats rows {kinds['repeats them']}, history read whole {kinds['keeps history']}, "
          f"ended periods {kinds['ended periods']}); runs with a note {sum(any(c.get('grain_note') for c in r['calls']) for r in g)} of {len(g)}, "
          f"of them passed {sum(r['done'] and any(c.get('grain_note') for c in r['calls']) for r in g)}; profile shown in "
          f"{sum(any(c.get('grain_chars') for c in r['calls']) for r in g)} runs, {sum(c.get('grain_chars', 0) for r in g for c in r['calls']) / max(sum(1 for r in g for c in r['calls'] if c.get('grain_chars')), 1):,.0f} characters each; "
          f"guard statements per run {sum(r.get('grain_calls', 0) for r in g) / max(len(g), 1):.1f} ({sum(r.get('grain_stats', {}).get('seconds', 0) for r in g) / max(len(g), 1):.1f} s), "
          f"unparsed {sum(r.get('grain_stats', {}).get('unparsed', 0) for r in g)}")
    d_cur, d_new, d_std = sum(r["done"] for r in cur), sum(r["done"] for r in new), sum(r["done"] for r in s_new)
    full = len(easy) * REPS * 2
    ok = full - len(cur) <= 3 and full - len(new) <= 3
    print(f"claims: easy incomplete {full - len(cur)} / {full - len(new)} ({'ok' if ok else 'over 3 in an arm: no claim'}); "
          f"grain helps on easy (grain >= current + 4): {'met' if ok and d_new >= d_cur + 4 else 'not met'} ({d_new} vs {d_cur}); "
          f"grain hurts on easy (grain <= current - 4): {'yes' if ok and d_new <= d_cur - 4 else 'no'}; "
          f"standard (grain >= 21 of 42, incomplete <= 2): {'met' if len(std) * 2 - len(s_new) <= 2 and d_std >= 21 else 'not met'} "
          f"({d_std} of {len(s_new)} vs 17 of 42); inflated aggregates on standard {sum(not r['done'] and inflated(r['verify']) for r in s_new)} "
          f"vs {sum(not r['done'] and inflated(r['verify']) for r in s_old)} (target <= 3)")


GRAIN_PINNED = [  # lines of `grain-score` pinned after the grain run (RESULTS "Grain guard")
    'all models toolgraph                    52/60   inflated  1  notes   0 in  0 runs  turns   8.6  prompt tokens    42,763  completion   1,957',
    'all models toolgraph+grain              52/60   inflated  0  notes   0 in  0 runs  turns   8.1  prompt tokens    43,674  completion   1,933',
    'gpt-oss-120b toolgraph+grain             6/21   inflated  2  notes   4 in  3 runs  turns  22.9  prompt tokens   314,065  completion  11,054',
    'qwen3.6-35b-a3b toolgraph+grain         14/21   inflated  1  notes  13 in  3 runs  turns  33.6  prompt tokens   522,749  completion  11,498',
    'all models toolgraph (committed run)    17/42   inflated  7  notes   0 in  0 runs  turns  31.9  prompt tokens   598,779  completion  13,226',
    'all models toolgraph+grain              20/42   inflated  3  notes  17 in  6 runs  turns  28.2  prompt tokens   418,407  completion  11,276',
    'grain arm: notes 17 (join repeats rows 1, history read whole 9, ended periods 7); runs with a note 6 of 102, of them passed 2; profile shown in 94 runs, 822 characters each; guard statements per run 56.2 (6.7 s), unparsed 0',
    'claims: easy incomplete 0 / 0 (ok); grain helps on easy (grain >= current + 4): not met (52 vs 52); grain hurts on easy (grain <= current - 4): no; standard (grain >= 21 of 42, incomplete <= 2): not met (20 of 42 vs 17 of 42); inflated aggregates on standard 3 vs 7 (target <= 3)',
]


def grain_check():
    buf = io.StringIO()
    with redirect_stdout(buf):
        grain_score()
    miss = [p for p in GRAIN_PINNED if p not in buf.getvalue()]
    print("grain-eval: ok" if GRAIN_PINNED and not miss else f"grain-eval: MISMATCH {miss or 'nothing pinned'}")


# ---------------------------------------------------------------- PREREG "File contents in the graph" (the fsindex runs)
FS_ARMS = ("toolgraph", "toolgraph+fsindex")  # current Toolgraph vs current Toolgraph plus grep_files over the content index
FS_EASY = [t for t in TASKS["dev"] if t.startswith("filesystem/") and t != "filesystem/easy/file_context/uppercase"]  # its logs were read
FS_STD = [t for t in TASKS["scored"] if t.startswith("filesystem/")]
FS_W0 = 80  # sandboxes /tmp/tg-mcpmark/w80.. and scratch databases tgx_scratch_w80.. (own postgres container: MCPMARK_PG_PORT)


def fs_cells(k, of):
    """(task, rep, model, arm) of fsindex worker k of `of`: easy filesystem without uppercase (held out), 3 repetitions x
    2 models x both arms side by side (all cells of a task in one worker); then standard filesystem, the new arm, once."""
    return [(t, r, m, a) for t in FS_EASY[k::of] for r in range(REPS) for m in MODELS for a in FS_ARMS] + \
           [(t, 0, m, FS_ARMS[1]) for t in FS_STD[k::of] for m in MODELS]


def fs_loop(k, of):
    import relate
    db = relate.connect(str(STORE), read_only=True)
    for tid, rep, model, arm in fs_cells(k, of):
        f = out_file(model, "fsindex")
        if (tid, arm, rep) in ({(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()):
            continue
        t = time.time()
        r = run_retry(model, arm, tid, db, FS_W0 + k)
        if r is None:
            print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        r.update(rep=rep)
        append(f, r)
        st = r.get("fsindex_stats") or {}
        print(f"w{FS_W0 + k} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} greps {st.get('greps', '-')} "
              f"tokens {r['prompt_tokens']}" + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def files_read(r):
    """Distinct files a run read successfully (the ledger's effect rules over its logged calls)."""
    got = set()
    for c in r["calls"]:
        if c["error"] or "." not in c["tool"] or (c.get("result") or "").lstrip().startswith(("Error", "ERROR")):
            continue
        kind, eff = ledger_mod.Ledger.effects(c["tool"], c["arguments"])
        got |= {p for rel, label, p, op in eff if kind == "read" and rel == "READ" and label == "File"}
    return len(got)


def fs_score():
    """Keyless: the pre-registered claims (PREREG "File contents in the graph") and the mechanism counts from the logs."""
    rs = use_rows("fsindex")
    easy, std = set(FS_EASY), set(FS_STD)
    e = {a: [r for r in rs if r["scenario"] in easy and r["arm"] == a] for a in FS_ARMS}
    s_new = [r for r in rs if r["scenario"] in std and r["arm"] == FS_ARMS[1]]
    s_old = [r for r in rows() if r["scenario"] in std and r["arm"] == "toolgraph"]  # the committed MCPMark run
    grepped = lambda r: sum(c["tool"] == "grep_files" for c in r["calls"])

    def line(label, xs, expected):
        n = len(xs)
        if not n:
            return f"{label:40} -"
        return (f"{label:40} {sum(r['done'] for r in xs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
                + f"  runs with grep_files {sum(grepped(r) > 0 for r in xs):2}  files read/run {sum(map(files_read, xs)) / n:5.1f}"
                f"  turns {sum(r['turns'] for r in xs) / n:5.1f}  prompt tokens {sum(r['prompt_tokens'] for r in xs) / n:9,.0f}")
    print(f"easy filesystem (held out, {len(easy)} tasks, uppercase left out) x {REPS} repetitions:")
    for a in FS_ARMS:
        for m in MODELS + ("all models",):
            print(line(f"  {m} {a}", [r for r in e[a] if m in (r["model"], "all models")], len(easy) * REPS * (2 if m == "all models" else 1)))
    print(f"standard filesystem (target classes found in these logs), {len(std)} tasks x 1:")
    for m in MODELS + ("all models",):
        print(line(f"  {m} toolgraph (committed run)", [r for r in s_old if m in (r["model"], "all models")], len(std) * (2 if m == "all models" else 1)))
        print(line(f"  {m} {FS_ARMS[1]}", [r for r in s_new if m in (r["model"], "all models")], len(std) * (2 if m == "all models" else 1)))
    g = e[FS_ARMS[1]] + s_new
    st = [r.get("fsindex_stats") or {} for r in g]
    print(f"fsindex arm: grep_files calls {sum(map(grepped, g))} in {sum(grepped(r) > 0 for r in g)} of {len(g)} runs "
          f"(passed {sum(r['done'] for r in g if grepped(r))}; without a grep passed {sum(r['done'] for r in g if not grepped(r))} of "
          f"{sum(not grepped(r) for r in g)}); coverage lines {sum(x.get('coverage_lines', 0) for x in st)}; find_tools notes "
          f"{sum(1 for r in g for c in r['calls'] if c.get('fsindex_note'))}; indexed files per run {sum(x.get('files', 0) for x in st) / max(len(g), 1):.0f}, "
          f"index seconds per run {sum(x.get('seconds', 0) for x in st) / max(len(g), 1):.1f}, index reads per run {sum(x.get('calls', 0) for x in st) / max(len(g), 1):.0f}")
    print("per task (easy, done of 6: " + " / ".join(FS_ARMS) + "):")
    for t in FS_EASY:
        print(f"  {t:58} " + " / ".join(str(sum(r["done"] for r in e[a] if r["scenario"] == t)) for a in FS_ARMS))
    print("per task (standard, done of 2: committed toolgraph / fsindex):")
    for t in FS_STD:
        print(f"  {t:58} {sum(r['done'] for r in s_old if r['scenario'] == t)} / {sum(r['done'] for r in s_new if r['scenario'] == t)}")
    d = {a: sum(r["done"] for r in e[a]) for a in FS_ARMS}
    full = len(easy) * REPS * 2
    inc = {a: full - len(e[a]) for a in FS_ARMS}
    ok = all(v <= 3 for v in inc.values())
    cur, new = FS_ARMS
    d_std = sum(r["done"] for r in s_new)
    print(f"claims: easy incomplete {inc[cur]} / {inc[new]} ({'ok' if ok else 'over 3 in an arm: no claim'}); "
          f"fsindex helps on easy filesystem (fsindex >= current + 4): {'met' if ok and d[new] >= d[cur] + 4 else 'not met'} ({d[new]} vs {d[cur]}); "
          f"fsindex hurts on easy filesystem (fsindex <= current - 4): {'yes' if ok and d[new] <= d[cur] - 4 else 'no'}; "
          f"standard filesystem (fsindex >= 24 of 60, incomplete <= 3): {'met' if len(std) * 2 - len(s_new) <= 3 and d_std >= 24 else 'not met'} "
          f"({d_std} of {len(s_new)} vs 19 of 59)")


PINNED = [  # lines of `score` pinned after the scored run (RESULTS)
    'all models flat                 29/101 (1 incomplete)',
    'all models toolgraph            36/101 (1 incomplete)',
    'all models all                  36/101 (1 incomplete)',
    'said done, was not flat 43 of 72  toolgraph 45 of 65  all 49 of 65',
    'claims: incomplete 3 of 306 (ok); matches all tools (toolgraph >= all - 5): met (36 vs 36',
    'ahead of 10 nearest (toolgraph >= flat + 6): met (36 vs 29)',
    'filesystem flat 13/59  toolgraph 19/59  all 18/59',
    'postgres   flat 16/42  toolgraph 17/42  all 18/42',
]


PINNED_USE = [  # lines of `use-score` pinned after the use runs (RESULTS "Using the found tools")
    '  gpt-oss-120b toolgraph                      44/60   protocol errors/run  0.27  tool errors/run  0.53  turns  10.0  prompt tokens    49,830',
    '  qwen3.6-35b-a3b toolgraph                   50/60   protocol errors/run  0.28  tool errors/run  0.90  turns  13.5  prompt tokens   120,390',
    '  all models toolgraph                        94/120  protocol errors/run  0.28  tool errors/run  0.72  turns  11.7  prompt tokens    85,110',
    '  gpt-oss-120b toolgraph+expose+state         37/60   protocol errors/run  0.02  tool errors/run  0.18  turns   6.8  prompt tokens    40,203',
    '  qwen3.6-35b-a3b toolgraph+expose+state      48/60   protocol errors/run  0.38  tool errors/run  0.62  turns  10.2  prompt tokens    90,102',
    '  all models toolgraph+expose+state           85/120  protocol errors/run  0.20  tool errors/run  0.40  turns   8.5  prompt tokens    65,153',
    '  all models toolgraph (committed run)        36/101 (1 incomplete)  protocol errors/run  2.20  tool errors/run  3.41  turns  27.5  prompt tokens   639,189',
    '  gpt-oss-120b toolgraph+expose+state         11/51   protocol errors/run  0.20  tool errors/run  0.76  turns  15.9  prompt tokens   237,905',
    '  qwen3.6-35b-a3b toolgraph+expose+state      18/49  (2 incomplete)  protocol errors/run  0.08  tool errors/run  1.00  turns  24.6  prompt tokens   855,306',
    '  all models toolgraph+expose+state           29/100 (2 incomplete)  protocol errors/run  0.14  tool errors/run  0.88  turns  20.2  prompt tokens   540,431',
    'claims: easy incomplete 0 / 0 (ok); helps on easy (new >= current + 6): not met (85 vs 94); hurts on easy (new <= current - 6): yes; standard (new >= 36 + 6, incomplete <= 5): not met (29 of 100 vs 36 of 101)',
    '  gpt-oss-120b toolgraph+expose               39/60   protocol errors/run  0.10  tool errors/run  0.65  turns   8.8  prompt tokens    47,427',  # exploratory ablation
    '  qwen3.6-35b-a3b toolgraph+expose            49/60   protocol errors/run  0.12  tool errors/run  0.53  turns  10.4  prompt tokens   127,223',  # exploratory ablation
    '  all models toolgraph+expose                 88/120  protocol errors/run  0.11  tool errors/run  0.59  turns   9.6  prompt tokens    87,325',  # exploratory ablation
    '  gpt-oss-120b toolgraph+state                41/60   protocol errors/run  0.32  tool errors/run  0.58  turns   7.5  prompt tokens    32,769',  # exploratory ablation
    '  qwen3.6-35b-a3b toolgraph+state             51/60   protocol errors/run  0.10  tool errors/run  0.35  turns   9.3  prompt tokens    78,609',  # exploratory ablation
    '  all models toolgraph+state                  92/120  protocol errors/run  0.21  tool errors/run  0.47  turns   8.4  prompt tokens    55,689',  # exploratory ablation
]


def check_use():
    buf = io.StringIO()
    with redirect_stdout(buf):
        use_score()
    miss = [p for p in PINNED_USE if p not in buf.getvalue()]
    print("mcpmark-use: ok" if PINNED_USE and not miss else f"mcpmark-use: MISMATCH {miss or 'nothing pinned'}")


LEDGER_PINNED = [  # lines of `ledger-score` pinned after the scored run (RESULTS "The session's effect ledger")
    "  gpt-oss-120b toolgraph                  42/57   said done, was not 10 of 15  no write  7",
    "  qwen3.6-35b-a3b toolgraph               51/57   said done, was not  3 of  6  no write  0",
    "  all models toolgraph                    93/114  said done, was not 13 of 21  no write  7",
    "  gpt-oss-120b toolgraph+ledger           40/57   said done, was not  9 of 17  no write 10",
    "  qwen3.6-35b-a3b toolgraph+ledger        51/57   said done, was not  3 of  6  no write  0",
    "  all models toolgraph+ledger             91/114  said done, was not 12 of 23  no write 10",
    "  all models toolgraph+ledger             29/100 (2 incomplete)  said done, was not 47 of 71  no write 15",
    "  all models toolgraph+ledger+end         32/38   said done, was not  3 of  6  no write  1",
    "claims: easy incomplete 0 / 0 (ok); helps on easy (ledger >= current + 5 and said-done-when-not lower): not met "
    "(91 vs 93; said done, was not 12 vs 13); hurts on easy (ledger <= current - 5): no",
    "incomplete <= 5): not met (29 of 100 vs 36 of 101)",
]


def ledger_check():
    buf = io.StringIO()
    with redirect_stdout(buf):
        ledger_score()
    miss = [p for p in LEDGER_PINNED if p not in buf.getvalue()]
    print("mcpmark-ledger: ok" if not miss else f"mcpmark-ledger: MISMATCH {miss}")


FS_PINNED = [  # lines of `fsidx-score` pinned after the scored run (RESULTS "File contents in the graph")
    "  all models toolgraph                    40/54   runs with grep_files  0",
    "  gpt-oss-120b toolgraph+fsindex          22/27   runs with grep_files 13",
    "  qwen3.6-35b-a3b toolgraph+fsindex       20/27   runs with grep_files  7",
    "  all models toolgraph+fsindex            42/54   runs with grep_files 20",
    "  all models toolgraph+fsindex            19/60   runs with grep_files 37",
    "fsindex arm: grep_files calls 704 in 57 of 114 runs (passed 27; without a grep passed 34 of 57); coverage lines 70; find_tools notes 106",
    "claims: easy incomplete 0 / 0 (ok); fsindex helps on easy filesystem (fsindex >= current + 4): not met (42 vs 40); "
    "fsindex hurts on easy filesystem (fsindex <= current - 4): no; standard filesystem (fsindex >= 24 of 60, incomplete <= 3): not met (19 of 60 vs 19 of 59)",
]


def fs_check():
    buf = io.StringIO()
    with redirect_stdout(buf):
        fs_score()
    miss = [p for p in FS_PINNED if p not in buf.getvalue()]
    print("mcpmark-fsindex: ok" if FS_PINNED and not miss else f"mcpmark-fsindex: MISMATCH {miss or 'nothing pinned'}")


def check_committed():
    buf = io.StringIO()
    with redirect_stdout(buf):
        score()
    out = buf.getvalue()
    miss = [p for p in PINNED if p not in out]
    print("mcpmark: ok" if PINNED and not miss else f"mcpmark: MISMATCH {miss or 'nothing pinned'}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "dev":
        import relate
        tid, arm, model = sys.argv[2:5]
        assert tid in TASKS["dev"], "dev runs only on the dev tasks (data/mcpmark-tasks.json)"
        worker = int(sys.argv[5]) if len(sys.argv) > 5 else 8  # dev runs side by side need their own sandboxes (10+)
        r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), worker)
        append(out_file(model, "dev"), r)
        print(f"{model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']} "
              f"error {r['error']} ({r['seconds']}s)\n{r['verify'][-400:]}")
    elif cmd == "use-dev":  # unscored, never on an easy (held-out) task
        import relate
        tid, arm, model = sys.argv[2:5]
        assert tid in TASKS["scored"], "use-dev runs only on standard tasks: the easy suite is the held-out set"
        r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), int(sys.argv[5]) if len(sys.argv) > 5 else 20)
        append(out_file(model, "usedev"), r)
        print(f"{model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']} "
              f"error {r['error']} ({r['seconds']}s)\n{r['verify'][-400:]}")
    elif cmd == "ledger-dev":  # unscored, never on an easy (held-out) task
        import relate
        tid, arm, model = sys.argv[2:5]
        assert tid in TASKS["scored"], "ledger-dev runs only on standard tasks: the easy suite is the held-out set"
        r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), int(sys.argv[5]) if len(sys.argv) > 5 else 40)
        append(out_file(model, "ledgerdev"), r)
        print(f"{model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']} "
              f"writes {r.get('ledger_writes')} error {r['error']} ({r['seconds']}s)\n{r['verify'][-400:]}")
    elif cmd == "ledger":
        ledger_loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "ledger-cell":  # scheduling only: one cell of the ledger run in sandbox w<46 + H>, unless it has a row
        import relate
        tid, model, arm, rep, h = sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]), int(sys.argv[6])
        assert any(c == (tid, rep, model, arm) for w in range(6) for c in ledger_cells(w, 6)), "not a cell of the ledger run"
        f = out_file(model, "ledger")
        if (tid, arm, rep) not in ({(r["scenario"], r["arm"], r["rep"]) for r in map(json.loads, open(f))} if f.exists() else set()):
            r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), 46 + h)
            if r is None:
                print(f"{model} {tid} {arm} rep {rep}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            else:
                r.update(rep=rep, helper=h)
                append(f, r)
                print(f"c{h} {model} {tid} {arm} rep {rep}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']}"
                      + (f" {r['error'].upper()}" if r["error"] else "") + f" ({r['seconds']}s)", flush=True)
    elif cmd == "ledger-help":
        ledger_help(*map(int, sys.argv[2:4]))
    elif cmd == "ledger-end":
        ledger_loop(int(sys.argv[2]), int(sys.argv[3]), end=True)
    elif cmd == "ledger-judge":
        ledger_judge()
    elif cmd == "ledger-score":
        ledger_score()
    elif cmd == "grain-dev":  # unscored, never on an easy (held-out) task
        import relate
        tid, arm, model = sys.argv[2:5]
        assert tid in TASKS["scored"], "grain-dev runs only on standard tasks: the easy suite is the held-out set"
        r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), int(sys.argv[5]) if len(sys.argv) > 5 else 70)
        append(out_file(model, "graindev"), r)
        print(f"{model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']} "
              f"error {r['error']} grain {r.get('grain_stats')} ({r['seconds']}s)\n{r['verify'][-400:]}")
        for c in r["calls"]:
            if c.get("grain_note") or c.get("grain_chars"):
                print("  ", c["tool"], c.get("grain_chars", ""), (c.get("grain_note") or "")[:500])
    elif cmd == "fsidx-dev":  # unscored, never on an easy (held-out) task
        import relate
        tid, arm, model = sys.argv[2:5]
        assert tid in TASKS["scored"], "fsidx-dev runs only on standard tasks: the easy suite is the held-out set"
        r = run_retry(model, arm, tid, relate.connect(str(STORE), read_only=True), int(sys.argv[5]) if len(sys.argv) > 5 else 90)
        append(out_file(model, "fsidxdev"), r)
        print(f"{model} {tid} {arm}: done {r['done']} turns {r['turns']} errors {r['errors']} tokens {r['prompt_tokens']} "
              f"error {r['error']} fsindex {r.get('fsindex_stats')} ({r['seconds']}s)\n{r['verify'][-400:]}")
        for c in r["calls"]:
            if c.get("fsindex_grep") or c.get("coverage") or c.get("fsindex_note"):
                print("  ", c["tool"], json.dumps(c["arguments"])[:150], "|", (c.get("fsindex_grep") or c.get("coverage") or c.get("fsindex_note"))[:250])
    elif cmd == "fsidx":
        fs_loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "fsidx-score":
        fs_score()
    elif cmd == "fsidx-check":  # keyless: re-score the fsindex runs, compare with the committed numbers
        fs_check()
    elif cmd == "grain":
        grain_loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "grain-score":
        grain_score()
    elif cmd == "ledger-check":
        ledger_check()
    elif cmd == "grain-check":
        grain_check()
    elif cmd == "use-score":
        use_score()
    elif cmd == "use-check":  # keyless: re-score the use runs, compare with the committed numbers
        check_use()
    elif cmd == "use":
        use_loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "use-help":
        use_help(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 2,
                 easy_only="easy" in sys.argv[5:], ablate="ablate" in sys.argv[5:])
    elif cmd == "use-ablate":
        use_loop(int(sys.argv[2]), int(sys.argv[3]), ablate=True)
    elif cmd == "run":
        loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "help":
        help_worker(*map(int, sys.argv[2:5]))
    elif cmd == "judge":
        judge()
    elif cmd == "score":
        score()
    else:
        check_committed()
