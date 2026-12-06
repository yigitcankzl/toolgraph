"""JUDGES.md's "Relate feature" table: each file:line points at a line of code named here by the text it holds, so the
table can't drift silently as the code moves.

  .venv/bin/python scripts/judges_refs.py        # check: every file:line in the table is the line its anchor is on
  .venv/bin/python scripts/judges_refs.py fix    # rewrite the line numbers from the anchors
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUDGES = ROOT / "JUDGES.md"
# (file, text on the line), in the order the table cites them; the first line holding the text wins
ANCHORS = [
    ("requirements.txt", "relate"),
    ("serve.py", "db = served(relate.connect(store, read_only=True))"),
    ("contracts.py", 'GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {'),
    ("contracts.py", "db.execute(GRAPH_TYPE)"),
    ("memory.py", 'GRAPH_TYPE = """ALTER CURRENT GRAPH TYPE SET {'),
    ("site/find.js", '"ALTER CURRENT GRAPH TYPE SET {'),
    ("memory.py", "the graph type's KEY constraint"),
    ("toolgraph.py", "CREATE VECTOR INDEX tool_emb"),
    ("toolgraph.py", "SEARCH node IN (VECTOR INDEX tool_emb FOR $q"),
    ("skills.py", "CREATE VECTOR INDEX skill_emb"),
    ("toolgraph.py", 'TEXT_INDEX = "CREATE FULLTEXT INDEX tool_text'),
    ("toolgraph.py", "SEARCH node IN (FULLTEXT INDEX tool_text"),
    ("memory.py", "CREATE FULLTEXT INDEX skill_text"),
    ("fsindex.py", "CREATE FULLTEXT INDEX line_text"),
    ("toolgraph.py", "def path_pattern("),
    ("toolgraph.py", "def walk("),
    ("serve.py", 'ENTRIES = """'),
    ("contracts.py", 'CYCLES = """'),
    ("toolgraph.py", "def walk_many("),
    ("memory.py", 'RELEARN = """'),
    ("contracts.py", 'WHY = """MATCH p = SHORTEST'),
    ("site/find.js", "export const WHY = `MATCH p = SHORTEST"),
    ("facts.py", "ANY SHORTEST"),
    ("contracts.py", "WHERE EXISTS { (b) (()-[q:DEPENDS_ON"),
    ("memory.py", "later + COUNT {"),
    ("toolgraph.py", 'DRIFT = """'),
    ("contracts.py", "INVARIANTS = ["),
    ("gaps.py", "CREATE (a)-[:FEEDS {from_field"),
    ("toolgraph.py", 'FED_BY = """'),
    ("toolgraph.py", "MATCH (m:Meta) RETURN m.mode"),
    ("serve.py", 'SETTINGS = ("MATCH (m:Meta)"'),
    ("toolgraph.py", "db.autocommit = False  # a failure halfway"),
    ("memory.py", "def atomic("),
    ("memory.py", 'return Path(f"{store}.memory.rl")'),
    ("ledger.py", 'relate.connect(os.path.join(self.dir, "ledger.rl"))'),
    ("fsindex.py", 'relate.connect(keep or os.path.join(self.dir, "fsindex.rl"))'),
    ("grain.py", 'relate.connect(path or os.path.join(self.dir, "grain.rl"))'),
    ("facts.py", 'relate.connect(os.path.join(self.dir, "state.rl"))'),
    ("eval/relate_mcp.py", '"name": "read_cypher"'),
    ("eval/neo4j_agent.py", 'SERVE = subprocess.Popen(["relate", "serve"'),
    ("eval/neo4j_agent.py", 'SERVE = subprocess.Popen(["relate", "serve"'),
    ("site/index.html", "relate-wasm/relate.js"),
    ("site/find.js", None),  # line 1: the module itself
]
REF = re.compile(r"`([A-Za-z0-9_/.]+\.(?:py|js|html|txt)):(\d+)`")


def table(text):
    a = text.index("## Relate feature")
    return a, text.index("\n## ", a + 5)


def line_of(f, anchor):
    if anchor is None:
        return 1
    for i, s in enumerate((ROOT / f).read_text().splitlines(), 1):
        if anchor in s:
            return i
    raise SystemExit(f"judges-refs: {f} has no line with {anchor!r}")


def main(fix=False):
    text = JUDGES.read_text()
    a, b = table(text)
    refs = list(REF.finditer(text, a, b))
    assert len(refs) == len(ANCHORS), f"judges-refs: the table cites {len(refs)} file:line, ANCHORS has {len(ANCHORS)}"
    bad, out, last = [], [], a
    for m, (f, anchor) in zip(refs, ANCHORS):
        assert m.group(1) == f, f"judges-refs: table cites {m.group(1)} where ANCHORS has {f}"
        n = line_of(f, anchor)
        if int(m.group(2)) != n:
            bad.append(f"{f}:{m.group(2)} -> {n}")
        out += [text[last:m.start()], f"`{f}:{n}`"]
        last = m.end()
    if fix:
        JUDGES.write_text(text[:a] + "".join(out) + text[last:])
        print(f"judges-refs: fixed {len(bad)}" + "".join(f"\n  {x}" for x in bad))
    elif bad:
        raise SystemExit("judges-refs: drifted\n  " + "\n  ".join(bad) + "\nrun: .venv/bin/python scripts/judges_refs.py fix")
    else:
        print(f"judges-refs: ok ({len(refs)} references)")


if __name__ == "__main__":
    main(fix=sys.argv[1:] == ["fix"])
