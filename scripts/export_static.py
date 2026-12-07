"""The static site: the landing page and the explorer with no Python server, for any static host (dist-static/).

  .venv/bin/python scripts/export_static.py            # npm run build:static, then the data below; serve with
                                                       # python3 -m http.server 8066 -d dist-static -> http://localhost:8066
  .venv/bin/python scripts/export_static.py --data     # the data only (after npm run build:static)
  .venv/bin/python scripts/export_static.py check      # every /api path the pages call is exported (check.sh)
  .venv/bin/python scripts/export_static.py record-skillloop   # re-record results/skill-loop-run.txt (needs uvx; ~10 s)

What runs where:
  live in the browser: /api/find, /api/why, /api/tool (frontend/src/static.js runs site/find.js, the keyless find_tools
    statements, on Relate WebAssembly over stores/<id>.json; tests/test_site.py checks the answers against serve.find_tools),
    and the hero's "Your tools": a pasted tools/list built into a graph in the tab (frontend/src/paste.js, site/build.js)
  saved from app.py when the site is built: every URL in RECORDED, fetched from app.py started keyless in this process
    (drift into a temp dir), written to api/<name>.<param>-<value>.json (frontend/src/api.js recordedFile)
  recorded once: the skill loop's stream (/api/skillloop), results/skill-loop-run.txt; the page labels it a recorded run

A new /api endpoint the pages read: add it to RECORDED (or to LIVE if it must answer typed input; then port it to
site/find.js and static.js). `check` fails while a page calls an /api path that is in neither list.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # the product modules (toolgraph, app, serve, ...) at the repo root
OUT = ROOT / "dist-static"
SKILLLOOP = ROOT / "results/skill-loop-run.txt"

# what the pages GET from app.py, saved as it answers keyless (one place: add a new endpoint here)
RECORDED = ["stores", "coldopen", "runs", "falsedone", "scoreboard", "domains", "provenance?store=large", "drift"]
GRAPHS = True  # /api/graph?store=<id> for each store /api/stores lists
LAYERS = True  # /api/layers?store=<id> for each store: its environment and experience memory (app.layers)
LIVE = {"find", "why", "tool"}  # answered in the browser (frontend/src/static.js)
# stores app.py serves that the static site leaves out: neo4j3.rl's (:Meta) settings (optional "same-server", pick
# "servers", alternatives "per-server"; toolgraph.config) are not ported to site/find.js, so its find answers would differ
# from app.py's (on neo4j.rl, before fix v2, tests/test_site.py: 4 of 5 tasks)
NOT_STATIC = {"neo4j"}
STREAMED = {"skillloop": SKILLLOOP}  # streamed by app.py; the static site plays the recording

# a store's export for Relate WebAssembly: what find_tools, why and tool read (no vectors, schemas or run memory)
TOOL = ["name", "server", "description", "words", "asks", "destructive", "mutates"]
SKILL = ["name", "description", "path", "server", "body", "steps", "status", "words"]


def recorded_file(path, ext="json"):
    """frontend/src/api.js recordedFile: /api/graph?store=large -> api/graph.store-large.json"""
    name, _, query = path.partition("?")
    params = sorted(tuple(kv.split("=", 1)) for kv in query.split("&") if kv)
    return f"api/{name}" + "".join(f".{k}-{v}" for k, v in params) + f".{ext}"


def store_export(path):
    import relate
    import serve
    import toolgraph as tg
    db = relate.connect(str(path), read_only=True)
    try:
        q = lambda c: list(db.execute(c, {}))
        fields = lambda var, keys: ", ".join(f"{var}.{k} AS {k}" for k in keys)
        clean = lambda rows: [{k: v for k, v in r.items() if v is not None} for r in rows]
        tools = clean(q(f"MATCH (t:Tool) RETURN {fields('t', TOOL)}, t.schema AS schema ORDER BY id(t)"))  # the store's order: full-text ties
        for t in tools:  # contracts.feeds reads only each tool's required arguments
            req = json.loads(t.pop("schema", None) or "{}").get("required") or []
            if req:
                t["required"] = req
        has = lambda label: label in {r["label"] for r in q("CALL db.labels() YIELD label RETURN label")}
        return {"tools": tools,
                "skills": clean(q(f"MATCH (s:Skill) RETURN {fields('s', SKILL)} ORDER BY id(s)")),
                "meta": [r["p"] for r in q("MATCH (m:Meta) RETURN properties(m) AS p")],
                "deps": q("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS a, b.name AS b, properties(d) AS p ORDER BY id(d)"),
                "links": q("MATCH (a)-[r:USES|REQUIRES|GUIDED_BY]->(b) RETURN a.name AS a, b.name AS b, type(r) AS t, properties(r) AS p ORDER BY id(r)"),
                "fulltext": [{"name": r["name"], "label": r["labelsOrTypes"][0], "props": r["properties"]}
                             for r in q("SHOW INDEXES") if r["type"] == "FULLTEXT"],
                "flagged": [[r["tool"], r["needs"]] for r in q(serve.FLAGGED)],  # serve.FLAGGED: the invariants read types left out here
                "stop": sorted(tg.STOP),  # toolgraph.words, for the keyless weak-match flag
                # contracts.FEEDS: which tool's output type fills which input (contracts.py enrich), for find_tools' feeds
                **({"types": [r["n"] for r in q("MATCH (v:Type) RETURN v.name AS n ORDER BY id(v)")],
                    "consumes": [[r["t"], r["v"], r["r"]] for r in q("MATCH (t:Tool)-[c:CONSUMES]->(v:Type) RETURN t.name AS t, v.name AS v, c.required AS r ORDER BY id(c)")],
                    "produces": [[r["t"], r["v"]] for r in q("MATCH (t:Tool)-[:PRODUCES]->(v:Type) RETURN DISTINCT t.name AS t, v.name AS v ORDER BY t, v")],
                    "fits": [[r["a"], r["b"]] for r in q("MATCH (a:Type)-[:FITS]->(b:Type) RETURN a.name AS a, b.name AS b ORDER BY a, b")]}
                   if has("Type") else {})}
    finally:
        db.close()


class Server:
    """app.py on a free port in this process, keyless, its drift demo in this temp dir."""
    def __enter__(self):
        import socket
        import app
        os.environ.pop("OPENAI_API_KEY", None)  # after the import (toolgraph reads .env): the keyless answers
        self.tmp = Path(tempfile.mkdtemp(prefix="tg-static-"))
        app.DRIFT = self.tmp / "tg-drift"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        threading.Thread(target=app.main, args=(str(ROOT / "stores/demo.rl"), self.port), daemon=True).start()
        for _ in range(100):
            try:
                self.get("stores")
                return self
            except OSError:
                time.sleep(0.1)
        raise SystemExit("app.py did not start")

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/{path}", timeout=600) as r:
            return r.read()

    def __exit__(self, *a):
        shutil.rmtree(self.tmp, ignore_errors=True)


def page_paths():
    """Every /api/<name> the built pages' sources mention."""
    names = set()
    for f in (ROOT / "frontend/src").rglob("*.js*"):
        names |= set(re.findall(r"""["'`(]/api/([a-z0-9_]+)""", f.read_text()))
    names |= {m for f in (ROOT / "frontend/src").rglob("*.jsx") for m in re.findall(r"""api\(\s*["']([a-z0-9_]+)["']""", f.read_text())}
    return names


def uncovered():
    known = {p.partition("?")[0] for p in RECORDED} | LIVE | set(STREAMED) | ({"graph"} if GRAPHS else set()) | ({"layers"} if LAYERS else set())
    return sorted(page_paths() - known)


def answers(srv):
    """{recorded file: bytes} for every saved URL."""
    stores = [s for s in json.loads(srv.get("stores")) if s["id"] not in NOT_STATIC]
    paths = RECORDED + ([f"graph?store={s['id']}" for s in stores] if GRAPHS else []) + ([f"layers?store={s['id']}" for s in stores] if LAYERS else [])
    files = {recorded_file(p): srv.get(p) for p in paths}
    files[recorded_file("stores")] = json.dumps(stores).encode()
    return stores, files


def export(out=OUT):
    missing = uncovered()
    if missing:
        sys.exit(f"the pages call /api/{', /api/'.join(missing)}: add each to RECORDED or LIVE in scripts/export_static.py")
    if not (out / "index.html").exists():
        sys.exit(f"no {out.name}/index.html: run npm run build:static in frontend/ first (or this script without --data)")
    with Server() as srv, contextlib.redirect_stdout(io.StringIO()):  # drift prints its stale edges
        stores, files = answers(srv)
    paths = {"main": ROOT / "stores/demo.rl", "large": ROOT / "stores/large.rl", "skills": ROOT / "skills/demo-skills.rl", "large1k": ROOT / "stores/large1k.rl"}
    for s in stores:  # app.Stores' files
        files[f"stores/{s['id']}.json"] = json.dumps(store_export(paths[s["id"]]), ensure_ascii=False, separators=(",", ":")).encode()
    for name, src in STREAMED.items():
        files[recorded_file(name, "txt")] = src.read_bytes()
    for rel, body in files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(body)
    (out / ".nojekyll").write_text("")  # GitHub Pages: serve the files as they are
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out.relative_to(ROOT)}: {len(files)} data files, stores {', '.join(s['id'] for s in stores)}; {size / 1e6:.1f} MB in all")


def check():
    """Cheap, for check.sh: every /api path the pages call is exported, app.py answers each saved URL with JSON, the
    recorded skill loop is a finished run, and a built dist-static/ (if any) still holds those answers."""
    missing = uncovered()
    assert not missing, "the pages call /api/" + ", /api/".join(missing) + ": add each to RECORDED or LIVE in scripts/export_static.py"
    with Server() as srv, contextlib.redirect_stdout(io.StringIO()):
        _, files = answers(srv)
    for body in files.values():
        json.loads(body)
    end = SKILLLOOP.read_text().rstrip().splitlines()[-1]
    assert end.startswith("__done__ ok ") and json.loads(end[len("__done__ ok "):])["failed_calls_after"] == 0, "skill-loop-run.txt"
    stale = [rel for rel, body in files.items() if (OUT / rel).exists() and not rel.startswith("api/drift")  # drift: temp paths
             and json.loads((OUT / rel).read_bytes()) != json.loads(body)]
    print(f"static: {len(files)} answers exported" + (f"; {OUT.name}/ is older than app.py for {', '.join(stale)}: rebuild it" if stale else ""))
    print("static: ok")


def record_skillloop():
    """app.skillloop, exactly as /api/skillloop streams it, into results/skill-loop-run.txt."""
    import app
    os.environ.pop("OPENAI_API_KEY", None)
    lines = []
    ok, result = app.skillloop(lines.append)
    for d in app.SKILLLOOP:
        shutil.rmtree(d, ignore_errors=True)
    if not ok:
        sys.exit("".join(lines[-5:]) + "skill loop failed: not recorded")
    SKILLLOOP.write_text("".join(lines) + f"\n__done__ ok {json.dumps(result)}\n")
    print(f"{SKILLLOOP.relative_to(ROOT)}: {len(lines)} lines")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "check":
        check()
    elif arg == "record-skillloop":
        record_skillloop()
    else:
        if arg != "--data":
            if not (ROOT / "frontend/node_modules/.bin/vite").exists():
                sys.exit("export_static: run `npm ci` in frontend/ once first (needs Node 18+), then this again")
            subprocess.run(["npm", "run", "build:static"], cwd=ROOT / "frontend", check=True)
        export()
