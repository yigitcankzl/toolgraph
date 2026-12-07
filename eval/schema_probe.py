"""PREREG "Probe: schema statements on Relate through each Cypher tool": which tool runs which schema statement on
Relate (no agent, no model) -> results/schema-probe.json. Needs the Relate CLI and uvx (mcp-neo4j-cypher).

  .venv/bin/python eval/schema_probe.py
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import neo4j_agent as na  # noqa: E402

CALLS = [
    ("relate", "write_cypher", "CREATE CONSTRAINT person_name IF NOT EXISTS FOR (p:Person) REQUIRE p.name IS UNIQUE"),
    ("neo4j-cypher", "write_neo4j_cypher", "CREATE INDEX person_age IF NOT EXISTS FOR (p:Person) ON (p.age)"),
    ("relate", "write_cypher", "CREATE INDEX person_age IF NOT EXISTS FOR (p:Person) ON (p.age)"),
    ("neo4j-cypher", "read_neo4j_cypher", "SHOW CONSTRAINTS"),
    ("neo4j-cypher", "read_neo4j_cypher", "SHOW INDEXES"),
    ("relate", "read_cypher", "SHOW CONSTRAINTS"),
    ("relate", "read_cypher", "SHOW INDEXES"),
    ("relate", "get_schema", None),
    ("neo4j-cypher", "read_neo4j_cypher", "MATCH (n:Person) RETURN count(n) AS n"),  # PREREG "Probe, second part"
    ("relate", "read_cypher", "MATCH (n:Person) RETURN count(n) AS n"),
]
LABEL = {"MATCH (n:Person) RETURN count(n) AS n": "COUNT NODES"}  # the ran_statements label route() matches on
ARG = {"write_cypher": "statement", "read_cypher": "statement", "write_neo4j_cypher": "query", "read_neo4j_cypher": "query"}


def main():
    store = Path("/tmp/tg-schema-probe")
    subprocess.run(["rm", "-rf", str(store)], check=True)
    na.start(store)
    sessions = {}
    try:
        na.cypher("CREATE (:Person {name: 'Ada', age: 36})", write=True)
        out = []
        for server, tool, stmt in CALLS:
            s = sessions.get(server) or sessions.setdefault(server, na.session(server, na.NEW_SERVERS[server]))
            r = s.request("tools/call", {"name": tool, "arguments": {ARG[tool]: stmt} if stmt else {}})
            text = "".join(c.get("text", "") for c in r.get("content", []))
            err = bool(r.get("isError")) or text.lower().startswith(("error", "neo4j error"))
            out.append({"tool": f"{server}.{tool}", "statement": stmt, "error": err, "reply": text[:300],
                        **({"label": LABEL[stmt]} if stmt in LABEL else {})})
            print(f"{server}.{tool} {stmt or ''}: {'ERROR' if err else 'ok'}: {text[:120]!r}")
        Path(na.ROOT / "results/schema-probe.json").write_text(json.dumps(out, indent=1) + "\n")
    finally:
        for s in sessions.values():
            getattr(s, "close", lambda: None)()
        na.stop()


if __name__ == "__main__":
    main()
