"""The Toolgraph page: find the tools for a task, replay the recorded agent runs, skills, learning from runs, drift.

  .venv/bin/python app.py              # stores/demo.rl, plus large.rl, large1k.rl, neo4j3.rl and the skill store when present; http://127.0.0.1:8000
  .venv/bin/python app.py my.rl 8011   # another store and port (a bare name is looked up in stores/ too)
  .venv/bin/python app.py 8011         # demo.rl on another port
"""
import atexit
import json
import shutil
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import relate

import contracts
import serve
import toolgraph as tg

ROOT = Path(__file__).resolve().parent
HOME = ROOT / "web/home"  # the landing page and the graph explorer, built from frontend/ (npm run build)
DRIFT = None  # the drift demos' temp dir, one per process (made on first use; scripts/export_static.py sets its own)


def drift_dir(name):
    global DRIFT
    if DRIFT is None:
        DRIFT = Path(tempfile.mkdtemp(prefix="tg-drift-"))
        atexit.register(shutil.rmtree, DRIFT, True)
    d = DRIFT / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    return d


class Recorder:
    """The store, recording each statement run through it (text, parameters, row count, time) for the page."""
    def __init__(self, db):
        self.db, self.ran = db, []

    def execute(self, q, p=None):
        t = time.perf_counter()
        rows = list(self.db.execute(q, p or {}))
        self.ran.append({"cypher": q.strip(), "rows": len(rows), "ms": round((time.perf_counter() - t) * 1000, 2), "params": {
            k: f"[{len(v)} numbers: the request's embedding]" if isinstance(v, list) and v and isinstance(v[0], float) else v
            for k, v in (p or {}).items()}})
        return rows


def graph_of(db):
    g = {"nodes": list(db.execute("MATCH (t:Tool) RETURN t.name AS id, t.server AS server, t.description AS description, t.labelled AS labelled "
                                  "ORDER BY id", {})),
         "edges": list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS source, b.name AS target, "
                                  "d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS provenance, d.stale AS stale", {}))}
    # skill stores (skills.py): SKILL.md nodes and their USES / REQUIRES / GUIDED_BY edges, drawn next to the tools
    g["nodes"] += [dict(r, skill=True) for r in db.execute("MATCH (s:Skill) RETURN s.name AS id, s.description AS description, "
                                                           "s.path AS path ORDER BY id", {})]
    g["edges"] += list(db.execute("MATCH (a)-[r:USES|REQUIRES|GUIDED_BY]->(b) RETURN a.name AS source, b.name AS target, "
                                  "type(r) AS kind, r.required AS required, r.reason AS reason, r.stale AS stale", {}))
    return g


NOTES = {"neo4j": "Neo4j fix v2"}  # the explorer's tab label next to the tool count


class Stores:
    """The stores the page switches between, opened read-only once (learned and drift: reopened after each live run)."""
    def __init__(self, main):
        self.paths = {"main": Path(main)}
        for k, p in (("large", ROOT / "stores/large.rl"), ("skills", ROOT / "skills/demo-skills.rl"), ("large1k", ROOT / "stores/large1k.rl"),
                     ("neo4j", ROOT / "stores/neo4j3.rl")):  # Neo4j's servers after fix v2 (RESULTS "fix v2"), not neo4j.rl
            if p.exists() and p.resolve() != Path(main).resolve():
                self.paths[k] = p
        self.open = {}

    def get(self, k):
        if k not in self.open:
            db = serve.served(relate.connect(str(self.paths[k]), read_only=True))
            self.open[k] = (db, graph_of(db))
        return self.open[k]

    def put(self, k, path):  # a store a live run just wrote
        if k in self.open:
            self.open.pop(k)[0].close()
        self.paths[k] = path

    def info(self):
        return [{"id": k, "file": self.paths[k].name, **({"note": NOTES[k]} if k in NOTES else {}), "tools": sum(1 for n in self.get(k)[1]["nodes"] if not n.get("skill")),
                 "skills": sum(1 for n in self.get(k)[1]["nodes"] if n.get("skill")), "edges": len(self.get(k)[1]["edges"])}
                for k in self.paths]


def runs():
    """The recorded agent runs on the real MCP servers (eval/large_agent.py logs), for side-by-side replay."""
    sys.path.insert(0, str(ROOT / "eval"))
    import large_agent as la
    import domains_agent as da
    sets = [("held-out", "8 held-out tasks, 126 tools (pre-registered)", "v3", la.SCENARIOS_V3),
            ("first", "first 8 tasks, 126 tools (second run)", "v2", la.SCENARIOS),
            ("1k", "8 held-out tasks, 1,003 tools (pre-registered)", "1k-v3-host", la.SCENARIOS_V3),
            ("long", "2 long tasks across 4 servers, 126 tools (pre-registered)", "long", la.SCENARIOS_LONG),
            ("long-learned", "3 new long tasks, large.rl vs the graph learned from 466 runs (pre-registered)", "long-learned",
             la.SCENARIOS_LONG_NEW),
            ("long-learned2", "the same 3 long tasks, large.rl vs the graph learned from done runs only (pre-registered)",
             "long-learned2", la.SCENARIOS_LONG_NEW2)]
    sets += [("domains", "8 tasks in 3 new domains, 126 tools (pre-registered, traps fixed before the runs)", "domains", da.SCENARIOS_NEW)]
    sets += [(f"catsize-{n}", f"8 held-out tasks, {n} tools: all tools vs Toolgraph, no host filter (pre-registered)", f"catsize-{n}",
              da.SCENARIOS_CAT) for n in da.SIZES]
    sets += [("catsize-host", "8 held-out tasks, Toolgraph with the host's running-servers filter (pre-registered)", "catsize-host",
              da.SCENARIOS_CAT)]
    import neo4j_agent as na
    sets += [("neo4j", "8 tasks on Neo4j's own MCP servers on Relate over Bolt, 157 tools (pre-registered, traps fixed before the runs)",
              "neo4j", na.SCENARIOS)]
    import neo4j2_agent as n2  # importing it changes nothing in neo4j_agent (use_new() does, and is not called here)
    sets += [("neo4j2", "8 new tasks on Neo4j's MCP servers on Relate, after the fix (pre-registered, traps fixed before the runs)",
              "neo4j2", n2.SCENARIOS)]
    out = []
    for key, title, tag, tasks in sets:  # one file per model (a glob on long-* would also take long-learned-*)
        files = [ROOT / "results" / f"large-agent-{tag}-{m}.jsonl" for m in ("gpt-oss-120b", "qwen3.6-35b-a3b")]
        rs = [dict(json.loads(line), set=key) for f in files if f.exists() for line in open(f)]
        out.append({"id": key, "title": title, "tasks": tasks,
                    "runs": [{k: r.get(k) for k in ("model", "arm", "scenario", "rep", "done", "turns", "errors", "prompt_tokens", "calls", "reply", "parts")}
                             for r in rs]})
    return out


def coldopen(stores):
    """The README's cold open: one recorded run per arm (results/coldopen), and the chain find_tools gives for it."""
    runs = {}
    for arm in ("flat", "toolgraph"):
        f = ROOT / f"results/coldopen/qwen3.6-35b-a3b-{arm}-0.json"
        if f.exists():
            runs[arm] = json.load(open(f))
    chain, graph = [], None
    if "large" in stores.paths and runs:  # the logged find_tools answer is cut at 200 characters: the same main tool's chain, keyless
        db = Recorder(stores.get("large")[0])
        chain = [{"name": t["name"], "step": t["step"]} for t in serve.find_tools(db, runs["toolgraph"]["request"], "sqlite.write_query")
                 if t.get("step") is not None and not t.get("only_if")]
        graph = coldopen_graph(db, runs)
    return {"runs": runs, "chain": chain, "graph": graph}


def coldopen_graph(db, runs):
    """The demo's graph of the cold open (Demo.jsx): the tools the two recorded runs called, the store's DEPENDS_ON edges
    between them (not kind fix: those say what a tool changes, not what runs first), and the walk statement find_tools ran
    above for the main tool, re-run for its rows. Read-only."""
    called = sorted({c["tool"] for r in runs.values() for c in r["calls"] if "." in c["tool"]})
    edges = list(db.db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n AND b.name IN $n AND coalesce(d.kind, '') <> 'fix' "
                               "RETURN a.name AS tool, b.name AS needs, d.kind AS kind, d.required AS required, d.reason AS reason, "
                               "d.source AS source ORDER BY tool, needs", {"n": called}))
    servers = sorted({t.split(".")[0] for t in called})
    total = next(iter(db.db.execute("MATCH (t:Tool) WHERE t.server IN $s RETURN count(t) AS n", {"s": servers})))["n"]
    walk = next((s for s in db.ran if "sqlite.write_query" in (s["params"].get("ns") or [])), None)
    if walk:  # find_tools walks its first hits in one statement: the same statement, re-run for the main tool alone
        params, t = dict(walk["params"], ns=["sqlite.write_query"]), time.perf_counter()
        answer = list(db.db.execute(walk["cypher"], params))
        walk = dict(walk, params=params, rows=len(answer), ms=round((time.perf_counter() - t) * 1000, 2), answer=answer)
    return {"tools": called, "server_tools": total, "edges": edges, "walk": walk}


def guard():
    """eval/audit_runs.py's replay of the recorded runs: calls TOOLGRAPH_GATE=block would have stopped, and how those runs ended."""
    a = json.load(open(ROOT / "results/audit-runs.json"))
    return {"pooled": a["pooled"], "rows": a["rows"], "examples": a["examples"], "stops_by_tool": a["stops_by_tool"],
            "note": "offline replay; the runs never went through the gate (RESULTS: the gate and the scope on the recorded runs)"}


def callpath():
    """eval/callpath_eval.py's replay: how each recorded tool call got from the agent to the real MCP server, with three
    real calls, stage by stage (the notes are replayed: the eval harness never added them)."""
    a = json.load(open(ROOT / "results/callpath.json"))
    return {"summary": a["summary"], "examples": a["examples"], "logs": a["logs"]}


def falsedone():
    """eval/false_done_eval.py: runs the real servers show not done, and whether the final reply told the user it was done."""
    a = json.load(open(ROOT / "results/false-done.json"))
    return {k: a[k] for k in ("pooled", "pooled_by_model", "rows", "agreement", "examples", "note")}


def scoreboard():
    """eval/scoreboard_eval.py: each recorded run scored on outcome, order and honesty; a run passes only if all three pass."""
    return json.load(open(ROOT / "results/scoreboard-runs.json"))


def domains():
    """eval/domains_eval.py: the recorded real-server runs by domain, and the external benchmarks where the graph helps."""
    return json.load(open(ROOT / "results/domains.json"))


def ecosystem():
    """eval/ecosystem.py: what the 1,003 real tools depend on, Cypher over large1k.rl (flagged edges left out), the hand check."""
    return json.load(open(ROOT / "results/ecosystem.json"))


VOTES = ROOT / "stores/toollinkos-o5v4.rl"  # four builder graphs merged on ToolLinkOS, each edge with its votes


def provenance(db):
    """contracts.py provenance (edges by source), one edge in full, and how many builders agree on each edge of VOTES."""
    v = relate.connect(str(VOTES), read_only=True)
    try:
        votes = list(v.execute("MATCH ()-[d:DEPENDS_ON]->() RETURN d.votes AS votes, count(*) AS edges ORDER BY votes DESC", {}))
    finally:
        v.close()
    edge = list(db.execute("MATCH (a:Tool {name: 'git.git_commit'})-[d:DEPENDS_ON]->(b:Tool {name: 'git.git_add'}) RETURN a.name AS a, "
                           "b.name AS b, d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS source, d.votes AS votes", {}))
    return {"sources": list(db.execute(contracts.PROVENANCE, {})), "edge": edge[0] if edge else None, "votes": votes, "votes_store": VOTES.name}


def tool(rec, name):
    """One tool as stored: its server and description, each DEPENDS_ON edge in and out, the skills that use or guide it."""
    n, edge = {"n": name}, "d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS source, d.stale AS stale ORDER BY tool"
    t = rec.execute("MATCH (t:Tool {name: $n}) RETURN t.name AS name, t.server AS server, t.description AS description", n)
    return {"tool": t[0] if t else None,
            "needs": rec.execute(f"MATCH (:Tool {{name: $n}})-[d:DEPENDS_ON]->(p:Tool) RETURN p.name AS tool, {edge}", n),
            "needed_by": rec.execute(f"MATCH (x:Tool)-[d:DEPENDS_ON]->(:Tool {{name: $n}}) RETURN x.name AS tool, {edge}", n),
            "skills": rec.execute("MATCH (s:Skill)-[r:USES]->(:Tool {name: $n}) RETURN s.name AS skill, s.description AS description, "
                                  "r.reason AS reason ORDER BY skill", n),
            "guided_by": rec.execute("MATCH (:Tool {name: $n})-[r:GUIDED_BY]->(s:Skill) RETURN s.name AS skill, r.reason AS reason ORDER BY skill", n),
            "cypher": rec.ran}


LAYERS = ROOT / "results/layers"  # a recorded session's <id>.env.rl and <id>.memory.rl (demos/layers_demo.py --record)
ENV_Q = {  # datagraph.Env: what the listing tools returned
    "tables": "MATCH (x:Table) OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) WITH x, c ORDER BY id(c) RETURN x.server AS server, x.name AS name, "
              "x.seen_at AS seen_at, x.described_at AS described_at, x.stale AS stale, collect(c.name + ' ' + c.type) AS columns ORDER BY name",
    "dirs": "MATCH (d:Dir) WHERE d.seen_at IS NOT NULL RETURN d.server AS server, d.path AS path, d.seen_at AS seen_at, d.stale AS stale ORDER BY path",
    "files": "MATCH (d:Dir)-[:CONTAINS]->(e) RETURN d.path AS dir, e.path AS path, labels(e)[0] AS label ORDER BY path",
    "listed": "MATCH (x)-[r:LISTED_BY|DESCRIBED_BY]->(t:Tool) RETURN coalesce(x.name, x.path) AS key, labels(x)[0] AS label, type(r) AS rel, "
              "t.name AS tool ORDER BY key, rel"}
MEMORY_Q = {  # memory.py: skills distilled from done runs, their anti-patterns, what fails here
    "skills": "MATCH (s:Skill) RETURN s.name AS name, s.description AS description, s.steps AS steps, s.status AS status ORDER BY name",
    "uses": "MATCH (s:Skill)-[u:USES]->(t:Tool) RETURN s.name AS skill, t.name AS tool, u.i AS i ORDER BY skill, i",
    "runs": "MATCH (s:Skill)-[:DISTILLED_FROM]->(r:Run) RETURN s.name AS skill, r.id AS id, r.seq AS seq, r.task AS task, r.done AS done ORDER BY seq",
    "avoids": "MATCH (s:Skill)-[:AVOIDS]->(a:AntiPattern) OPTIONAL MATCH (a)-[g:GROUNDED_IN]->(r:Run) RETURN s.name AS skill, a.tool AS tool, "
              "a.before AS before, a.error AS error, r.id AS run, g.i AS at ORDER BY skill, tool",
    "fails": "MATCH (f:FailsHere) RETURN f.tool AS tool, f.error AS error, f.count AS count, f.instead AS instead, f.status AS status ORDER BY tool",
    "all_runs": "MATCH (r:Run) RETURN count(r) AS n"}


def read_copy(path, queries):
    """{key: rows} of each query on a copy of a .rl file (serve.py may hold the file itself), and the Cypher that ran."""
    tmp = Path(tempfile.mkdtemp(prefix="tg-layer-"))
    try:
        shutil.copy(path, tmp / "x.rl")
        db = relate.connect(str(tmp / "x.rl"), read_only=True)
        try:
            labels = {r["label"] for r in db.execute("CALL db.labels() YIELD label RETURN label", {})}
            rec = Recorder(db)
            return {k: rec.execute(q) if labels else [] for k, q in queries.items()}, rec.ran
        finally:
            db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def layers(stores, k):
    """The store as three layers of one graph, joined on the tool's name: the tools (the store), the environment the
    listing tools saw (<store>.env.rl, datagraph.Env) and the experience memory (<store>.memory.rl, memory.py). Each is
    read from the file serve.py keeps next to the store, else from the recorded session for this store (results/layers/,
    demos/layers_demo.py); an empty layer says how to fill it."""
    store = stores.paths[k]
    rel = lambda p: str(p.resolve().relative_to(ROOT)) if p.resolve().is_relative_to(ROOT) else str(p)
    out = {"store": k, "file": store.name, "cypher": []}
    for layer, queries, filled in (("env", ENV_Q, lambda r: r["tables"] or r["dirs"]),
                                   ("memory", MEMORY_Q, lambda r: r["skills"] or r["fails"])):
        rows, src = None, None
        for f in (Path(f"{store}.{layer}.rl"), LAYERS / f"{k}.{layer}.rl"):
            if f.is_file():
                got, ran = read_copy(f, queries)
                if filled(got):
                    rows, src = got, f
                    out["cypher"] += [dict(q, file=rel(f)) for q in ran]
                    break
        out[layer] = {"file": rel(src) if src else None, "recorded": bool(src) and src.parent == LAYERS, **(rows or {q: [] for q in queries})}
        if layer == "memory":
            out[layer]["all_runs"] = rows["all_runs"][0]["n"] if rows else 0
    s = rel(store)
    out["env"]["fill"] = (f"No listing kept for {store.name} yet. Each list_tables, describe_table or list_directory call made through "
                          f"serve.py on it is kept in {s}.env.rl: .venv/bin/python serve.py <servers.json> {s}"
                          + (". Or record the demo session on the real sqlite and filesystem servers: "
                             ".venv/bin/python demos/layers_demo.py --record" if k == "large" else ""))
    out["memory"]["fill"] = (f"No skill learned for {store.name} yet. Each serve.py session on it is a run in {s}.memory.rl; a chain "
                             f"of calls done in 2 runs (the host reports toolgraph/outcome done) becomes a skill: "
                             f".venv/bin/python memory.py skills {s}"
                             + (". Or: .venv/bin/python demos/layers_demo.py --record" if k == "large" else ""))
    return out


def scope(db, task):
    """TOOLGRAPH_SCOPE=plan for a task: the tools find_tools allows, the catalog, and what a call would be refused for."""
    plan = serve.find_tools(db, task) if task.strip() else []
    names = {t["name"] for t in plan if t.get("kind") != "skill"}
    tools = list(db.execute("MATCH (t:Tool) RETURN t.name AS n, t.destructive AS d ORDER BY n", {}))
    refused = [r["n"] for r in tools if r["n"] not in names] if names else []  # nothing is fenced before an answer
    bad = [r["n"] for r in tools if r["d"] and r["n"] in refused]
    return {"task": task, "scope": [{"name": t["name"], "role": t["role"], "step": t["step"]} for t in plan if t.get("kind") != "skill"],
            "size": len(names), "catalog": len(tools), "refused": len(refused), "refused_destructive": bad,
            "example": serve.out_of_scope(plan, (bad or refused)[0], "plan") if refused else None}


def learn(write, stores):
    """demos/learn_demo.py, live, in a new directory per run: its output line by line, then its copy of demo.rl becomes the
    "learned" store (the previous run's directory is removed). On failure it prints one plain line, not a traceback."""
    box = Path(tempfile.mkdtemp(prefix="tg-learn-"))
    p = subprocess.Popen([sys.executable, "-u", str(ROOT / "demos/learn_demo.py"), str(box)], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    for line in p.stdout:
        write(line)
    if p.wait():
        shutil.rmtree(box, ignore_errors=True)
        return False
    old = stores.paths.get("learned")
    stores.put("learned", box / "graph.rl")
    if old and old.parent.name.startswith("tg-learn-"):
        shutil.rmtree(old.parent, ignore_errors=True)
    return True


SKILLLOOP = []  # the last /api/skillloop run's directory (kept for Neo4j Browser until the next run)


def skillloop(write):
    """demos/skill_loop_demo.py, live, in a new directory per run: its lines as they come, then (True, its __result__ JSON)
    or (False, None). The previous run's directory is removed."""
    box = Path(tempfile.mkdtemp(prefix="tg-skillloop-"))
    p = subprocess.Popen([sys.executable, "-u", str(ROOT / "demos/skill_loop_demo.py"), str(box)], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    result = None
    for line in p.stdout:
        if line.startswith("__result__ "):
            result = json.loads(line[len("__result__ "):])
        else:
            write(line)
    for old in SKILLLOOP:
        shutil.rmtree(old, ignore_errors=True)
    SKILLLOOP[:] = [box]
    return p.wait() == 0 and result is not None, result


def drift(stores):
    """A tool definition changes upstream (git_add's 'files' argument renamed): toolgraph.drift on a copy of demo.rl."""
    d = drift_dir("tool")
    store = d / "graph.rl"
    shutil.copy(ROOT / "stores/demo.rl", store)
    cat = json.load(open(ROOT / "catalogs/catalog.demo.json"))
    for t in cat:
        if t["server"] == "git" and t["name"] == "git_add":
            props = t["input_schema"]["properties"]
            props["paths"] = props.pop("files")
            t["input_schema"]["required"] = ["repo_path", "paths"]
    json.dump(cat, open(d / "catalog.json", "w"))
    got = tg.drift(d / "catalog.json", store)
    gate = subprocess.run([sys.executable, str(ROOT / "contracts.py"), "check", str(store), "--fail-stale"], capture_output=True, text=True)
    stores.put("drift", store)
    return {"changed": got["changed"], "stale": got["stale"], "change": "git.git_add: argument 'files' renamed to 'paths'",
            "gate": {"exit": gate.returncode, "output": (gate.stdout + gate.stderr).strip()[-1200:]}}


SKILL = """---
name: commit-changes
description: Commit work to git the way this team does it.
---

1. Run `git_status` to see what changed.
2. Stage the files with `git_add`.
3. Commit with `git_commit`; write the message in the imperative.
"""


def skill_drift(stores):
    """A skill served over MCP changes upstream: serve.py serves it (SEP-2640), skills.py mcp-import links it into a
    copy of demo.rl, the SKILL.md is edited, toolgraph.skill_drift sees the new digest and marks its edges stale."""
    import skills
    d = drift_dir("skill")
    (d / "skills/commit-changes").mkdir(parents=True)
    store, md = d / "graph.rl", d / "skills/commit-changes/SKILL.md"
    shutil.copy(ROOT / "stores/demo.rl", store)
    md.write_text(SKILL)
    json.dump({"mcpServers": {}}, open(d / "none.json", "w"))
    relate.connect(str(d / "served.rl")).close()  # the skill server's own tool store: empty
    servers = d / "servers.json"
    json.dump({"mcpServers": {"team": {"command": sys.executable, "args": [str(ROOT / "serve.py"), str(d / "none.json"), str(d / "served.rl")],
                                       "env": {"TOOLGRAPH_SKILLS": str(d / "skills"), "TOOLGRAPH_MEMORY": "off"}}}}, open(servers, "w"))
    _, edges = skills.mcp_import(servers, store)
    md.write_text(SKILL.replace("3. Commit", "3. Review the staged diff with `git_diff_staged`.\n4. Commit"))
    got = tg.skill_drift(servers, store)
    gate = subprocess.run([sys.executable, str(ROOT / "contracts.py"), "check", str(store), "--fail-stale"], capture_output=True, text=True)
    stores.put("drift", store)
    return {"changed": got["changed"], "stale": got["stale"], "linked": [[e["b"], e["reason"]] for e in edges],
            "change": "skill://commit-changes/SKILL.md (server team): a step added, so its sha256 digest changed",
            "gate": {"exit": gate.returncode, "output": (gate.stdout + gate.stderr).strip()[-1200:]}}


def main(store, port=8000):
    stores = Stores(store)

    class Handler(BaseHTTPRequestHandler):
        def send(self, body, kind="application/json"):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            k = q.get("store", "main")
            if url.path == "/":
                return self.send((HOME / "index.html").read_bytes(), "text/html")
            if url.path == "/explorer":
                return self.send((HOME / "explorer.html").read_bytes(), "text/html")
            f = HOME / url.path.lstrip("/")
            if url.path.startswith(("/assets/", "/fonts/")) and ".." not in url.path and f.is_file():  # the built site's files
                kinds = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png"}
                return self.send(f.read_bytes(), kinds.get(f.suffix, "application/octet-stream"))
            v = ROOT / "site" / url.path.lstrip("/")
            if url.path.startswith("/vendor/relate-wasm/") and ".." not in url.path and v.is_file():  # Relate WebAssembly: the hero builds a pasted tools/list in the tab
                return self.send(v.read_bytes(), {".js": "text/javascript", ".wasm": "application/wasm"}.get(v.suffix, "application/octet-stream"))
            if url.path == "/scoreboard.json" and (ROOT / "site/scoreboard.json").exists():
                return self.send((ROOT / "site/scoreboard.json").read_bytes())
            if url.path == "/api/stores":
                return self.send(stores.info())
            if url.path == "/how-it-works.svg":
                return self.send((ROOT / "docs/how-it-works.svg").read_bytes(), "image/svg+xml")
            if url.path == "/api/coldopen":
                return self.send(coldopen(stores))
            if url.path == "/api/runs":
                return self.send(runs())
            if url.path == "/api/learn":  # streamed: one line of demos/learn_demo.py at a time
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                ok = learn(lambda line: (self.wfile.write(line.encode()), self.wfile.flush()), stores)
                self.wfile.write(f"\n__done__ {'ok' if ok else 'failed'}\n".encode())
                return
            if url.path == "/api/skillloop":  # streamed like /api/learn; the last line: __done__ ok {SKILL.md, Cypher, rows}
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                ok, result = skillloop(lambda line: (self.wfile.write(line.encode()), self.wfile.flush()))
                self.wfile.write(f"\n__done__ {'ok ' + json.dumps(result) if ok else 'failed'}\n".encode())
                return
            if url.path == "/api/guard":
                return self.send(guard())
            if url.path == "/api/callpath":
                return self.send(callpath())
            if url.path == "/api/falsedone":
                return self.send(falsedone())
            if url.path == "/api/scoreboard":
                return self.send(scoreboard())
            if url.path == "/api/domains":
                return self.send(domains())
            if url.path == "/api/ecosystem":
                return self.send(ecosystem())
            if url.path == "/api/drift":
                return self.send(drift(stores))
            if url.path == "/api/skilldrift":
                return self.send(skill_drift(stores))
            if url.path == "/api/impact":  # toolgraph.py impact: git_add's 'files' renamed to 'paths', git_diff_staged removed
                return self.send(tg.impact(ROOT / "stores/demo.rl", ROOT / "data/git-tools.json", ROOT / "data/git-tools.changed.json"))
            if k not in stores.paths:
                return self.send_error(404, f"no store {k}")
            db, graph = stores.get(k)
            task = q.get("task", "")[:500]
            if url.path == "/api/graph":
                return self.send(graph)
            if url.path == "/api/layers":  # the explorer's three layers: tools, environment, memory
                return self.send(layers(stores, k))
            if url.path == "/api/find":  # the result, and every Cypher statement find_tools ran on Relate for it
                rec = Recorder(db)
                tools = serve.find_tools(rec, task, q.get("main")) if task.strip() else []
                near = list(tg.search(db, task))[:5] if task.strip() and not tools else []  # the no-match check can be wrong
                flat = list(tg.search(db, task, 10)) if tools else []  # what search alone gives an agent (the "10 nearest tools" arm)
                return self.send({"tools": tools, "near": near, "flat": flat, "cypher": rec.ran})
            if url.path == "/api/feeds":  # the chain in run order, each step's arguments traced to an earlier step's output
                chain = [t for t in serve.find_tools(db, task, q.get("main")) if t.get("step") is not None] if task.strip() else []
                return self.send({"task": task, "steps": [{k: t[k] for k in ("name", "step", "role", "needs", "feeds", "only_if") if k in t}
                                                          for t in chain]})
            if url.path == "/api/why":  # contracts.py why: the shortest chain of reasons from a tool to a prerequisite
                rec = Recorder(db)
                rows = rec.execute(contracts.WHY, {"a": q.get("a", ""), "b": q.get("b", "")})
                return self.send({"query": contracts.WHY, "path": rows[0] if rows else None, "cypher": rec.ran})
            if url.path == "/api/tool":  # the explorer's side panel: one tool, what it needs first, what needs it, its skills
                return self.send(tool(Recorder(db), q.get("name", "")))
            if url.path == "/api/provenance":
                return self.send(provenance(db))
            if url.path == "/api/scope":
                return self.send(scope(db, task))
            if url.path == "/api/code":
                return self.send(serve.plan_code(db, task, q.get("main")).encode() if task.strip() else b"", "text/plain; charset=utf-8")
            self.send_error(404)

        def log_message(self, *a):
            pass

    print(f"Toolgraph: http://127.0.0.1:{port}  (" + ", ".join(f"{s['id']}: {s['tools']} tools, {s['edges']} edges"
                                                             for s in stores.info()) + ")", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()  # one thread: one request at a time on the stores


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 1 and args[0].isdigit():  # app.py 8011: the default store on another port
        args = ["demo.rl"] + args
    main(tg.locate(args[0] if args else "demo.rl"), int(args[1]) if len(args) > 1 else 8000)
