"""Web page for a Toolgraph store: the dependency graph, and what find_tools and plan_code return for a task.

  .venv/bin/python app.py demo.rl      # http://127.0.0.1:8000
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import relate

import contracts
import serve

PAGE = Path(__file__).resolve().parent / "web/index.html"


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


def main(store, port=8000):
    db = serve.served(relate.connect(store, read_only=True))  # one thread: HTTPServer handles requests one at a time
    graph = {"nodes": list(db.execute("MATCH (t:Tool) RETURN t.name AS id, t.server AS server, t.description AS description, t.labelled AS labelled "
                                 "ORDER BY id", {})),
             "edges": list(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS source, b.name AS target, "
                                 "d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS provenance, d.stale AS stale", {}))}
    # skill stores (skills.py): SKILL.md nodes and their USES / REQUIRES / GUIDED_BY edges, drawn next to the tools
    graph["nodes"] += [dict(r, skill=True) for r in db.execute("MATCH (s:Skill) RETURN s.name AS id, s.description AS description, "
                                                               "s.path AS path ORDER BY id", {})]
    graph["edges"] += list(db.execute("MATCH (a)-[r:USES|REQUIRES|GUIDED_BY]->(b) RETURN a.name AS source, b.name AS target, "
                                      "type(r) AS kind, r.required AS required, r.reason AS reason", {}))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                body, kind = PAGE.read_bytes(), "text/html"
            elif url.path == "/cytoscape.min.js":
                body, kind = (PAGE.parent / "cytoscape.min.js").read_bytes(), "text/javascript"
            elif url.path == "/scoreboard.json" and (PAGE.parent.parent / "site/scoreboard.json").exists():
                body, kind = (PAGE.parent.parent / "site/scoreboard.json").read_bytes(), "application/json"
            elif url.path == "/api/graph":
                body, kind = json.dumps(graph).encode(), "application/json"
            elif url.path == "/api/find":  # the result, and every Cypher statement find_tools ran on Relate for it
                q = parse_qs(url.query)
                task, rec = q.get("task", [""])[0][:500], Recorder(db)
                tools = serve.find_tools(rec, task, q.get("main", [None])[0]) if task.strip() else []
                near = list(serve.tg.search(db, task))[:5] if task.strip() and not tools else []  # the no-match check can be wrong
                flat = list(serve.tg.search(db, task, 10)) if tools else []  # what search alone gives an agent (the "10 nearest tools" arm)
                body, kind = json.dumps({"tools": tools, "near": near, "flat": flat, "cypher": rec.ran}).encode(), "application/json"
            elif url.path == "/api/why":  # contracts.py why: the shortest chain of reasons from a tool to a prerequisite
                q = parse_qs(url.query)
                rows = list(db.execute(contracts.WHY, {"a": q.get("a", [""])[0], "b": q.get("b", [""])[0]}))
                body, kind = json.dumps({"query": contracts.WHY, "path": rows[0] if rows else None}).encode(), "application/json"
            elif url.path == "/api/code":
                q = parse_qs(url.query)
                task = q.get("task", [""])[0][:500]
                body, kind = serve.plan_code(db, task, q.get("main", [None])[0]).encode() if task.strip() else b"", "text/plain; charset=utf-8"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body)

    skills = sum(1 for n in graph["nodes"] if n.get("skill"))
    print(f"Toolgraph: http://127.0.0.1:{port}  ({len(graph['nodes']) - skills} tools, {skills} skills, {len(graph['edges'])} edges)", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo.rl", int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
