"""The page's Ask Relate loader in Python: site/large.env.json into an in-memory Relate store, as Ask.jsx's openRecording
does in Relate WebAssembly. Used by tests/test_acts.py."""
import json, relate
def tab(path):
    """the page's Ask loader (Ask.jsx openRecording), in Python: the JSON into an in-memory Relate store"""
    d = json.load(open(path)); db = relate.connect(":memory:")
    groups = {}
    for n in d["nodes"]: groups.setdefault(":".join(n["labels"]), []).append({"id": n["id"], "p": n["p"]})
    for l, xs in groups.items(): db.execute(f"UNWIND $l AS x CREATE (n:{l}) SET n = x.p, n._eid = x.id", {"l": xs})
    groups = {}
    for r in d["rels"]: groups.setdefault(r["t"], []).append(r)
    for t, xs in groups.items(): db.execute(f"UNWIND $l AS e MATCH (a {{_eid: e.a}}), (b {{_eid: e.b}}) CREATE (a)-[r:{t}]->(b) SET r = e.p", {"l": xs})
    db.execute("MATCH (n) REMOVE n._eid")
    return db
