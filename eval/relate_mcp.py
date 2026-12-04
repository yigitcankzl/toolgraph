"""Relate's own MCP server on the same graph: `relate serve -d demo.rl --mcp stdio --read-only` gives an agent
read_cypher and get_schema. This asks it two of Toolgraph's questions and checks the answers against the embedded
Python store (the chain find_tools walks for git_commit, and why git_commit needs git_add), then checks that a write
is refused. Needs the Relate CLI (https://relatedb.ai, its own binary); no key.

  .venv/bin/python eval/relate_mcp.py
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relate  # noqa: E402

import toolgraph as tg  # noqa: E402
from mcp_tools import Session  # noqa: E402

if not shutil.which("relate"):
    sys.exit("needs the Relate CLI on PATH (relate serve)")
store = Path(tempfile.mkdtemp()) / "demo.rl"
shutil.copy(tg.ROOT / "stores/demo.rl", store)
db = relate.connect(str(store), read_only=True)
cfg = tg.config(db)
embedded = tg.prereqs(db, "git.git_commit", cfg["closure"], cfg["hops"])
db.close()

s = Session("relate", {"command": "relate", "args": ["serve", "-d", str(store), "--mcp", "stdio", "--read-only"]})
try:
    def cypher(q):
        r = s.request("tools/call", {"name": "read_cypher", "arguments": {"statement": q}})
        text = r["content"][0]["text"]
        return text if r.get("isError") else json.loads(text)["rows"]

    assert {t["name"] for t in s.tools()} >= {"read_cypher", "get_schema"}
    chain = cypher("MATCH p = (t:Tool {name: 'git.git_commit'})-[:DEPENDS_ON]->(:Tool)"
                   "(()-[r:DEPENDS_ON WHERE r.required]->()){0," + str(cfg["hops"] - 1) + "}(d:Tool) WHERE d <> t "
                   "RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d")
    print(f"chain for git_commit ({cfg['closure']}, {cfg['hops']} hops), relate serve: {[r['d'] for r in chain]}")
    assert cfg["closure"] == "required_tail" and [r["d"] for r in chain] == embedded, (chain, embedded)
    why = cypher("MATCH p = SHORTEST 1 (:Tool {name: 'git.git_commit'})-[:DEPENDS_ON]->+(:Tool {name: 'git.git_add'}) "
                 "RETURN [r IN relationships(p) | r.reason] AS why")
    print(f"why git_commit needs git_add: {why[0]['why']}")
    assert why[0]["why"] == ["changes must be staged before a commit"]
    refused = cypher("CREATE (:Tool {name: 'x'})")
    print(f"a write: {refused}")
    assert isinstance(refused, str)
finally:
    s.close()
print("relate serve: ok, same chain as the embedded store")
