"""A failed call names the same operation on another server (the store's 'alternatives' fix edges), keyless: on
neo4j3.rl, write_neo4j_cypher refusing CREATE CONSTRAINT ("Only write queries are allowed") points to
relate.write_cypher, as in the Neo4j runs where no model switched on its own.
.venv/bin/python tests/test_refuse.py"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import relate  # noqa: E402
import serve  # noqa: E402

with tempfile.TemporaryDirectory(dir="/tmp") as d:
    shutil.copy(ROOT / "stores/neo4j3.rl", Path(d) / "s.rl")
    db = relate.connect(str(Path(d) / "s.rl"))
    out = {"isError": True, "content": [{"type": "text", "text": "Only write queries are allowed for write-query"}]}
    notes = " ".join(serve.failure_notes(db, None, "neo4j-cypher.write_neo4j_cypher", out))
    assert "same operation on another server: relate.write_cypher" in notes, notes
    serve.tg.HOST_SERVERS = ["neo4j-cypher"]  # relate not run by this host: not offered
    assert "relate.write_cypher" not in " ".join(serve.failure_notes(db, None, "neo4j-cypher.write_neo4j_cypher", out))
    db.close()
print("refuse: ok")
