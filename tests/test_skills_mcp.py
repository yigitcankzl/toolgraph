"""Skills over MCP (SEP-2640), end to end over stdio with serve.py as the server: the extension declared, skills/list,
skills/get, resources/read with real digests; skills.py mcp-import into a store under /tmp, keyless.
.venv/bin/python tests/test_skills_mcp.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]  # the modules at the repo root; run from there: .venv/bin/python tests/test_skills_mcp.py
import hashlib
import json
import os
import shutil
import tempfile

import relate

import contracts
import serve
import skills
import toolgraph as tg
from mcp_tools import SKILLS_EXT, Session

os.environ["OPENAI_API_KEY"] = ""  # keyless, as check.sh runs it

ROOT = _root

with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copytree(ROOT / "skills/toolgraph", d / "skills/toolgraph")  # served from a copy, so the test can change it
    json.dump({"mcpServers": {}}, open(d / "none.json", "w"))
    relate.connect(str(d / "served.rl")).close()  # serve.py's own tool store: empty, only its skills matter here
    spec = {"command": sys.executable, "args": [str(ROOT / "serve.py"), str(d / "none.json"), str(d / "served.rl")],
            "env": {"TOOLGRAPH_SKILLS": str(d / "skills"), "TOOLGRAPH_MEMORY": "off"}}
    servers = d / "servers.json"
    json.dump({"mcpServers": {"toolgraph": spec}}, open(servers, "w"))

    s = Session("toolgraph", spec, skills=True)
    caps = s.info["capabilities"]
    assert SKILLS_EXT in caps["extensions"] and "resources" in caps, caps  # SEP-2640: the extension and resources
    assert "skill://toolgraph/SKILL.md" in s.info["instructions"]
    md = (d / "skills/toolgraph/SKILL.md").read_bytes()
    want = {"uri": "skill://toolgraph/SKILL.md", "digest": "sha256:" + hashlib.sha256(md).hexdigest(), "size": len(md)}
    [entry] = s.skills()
    assert entry["uri"] == want["uri"] and entry["resources"] == [want] and entry["frontmatter"]["name"] == "toolgraph", entry
    got, text = s.read_skill(want["uri"])
    assert got == entry and text.encode() == md
    assert [r["uri"] for r in s.request("resources/list", {})["resources"]] == [want["uri"]]
    try:
        s.request("skills/get", {"uri": "skill://missing/SKILL.md"})
        raise AssertionError("an unknown skill must be an error")
    except RuntimeError as e:
        assert "no skill" in str(e)
    s.close()

    # skills.py mcp-import: serve.py's tools as the store (toolgraph.find_tools, ...), then the skills it serves,
    # linked keyless to the tools each SKILL.md names, in the order it names them
    store = d / "graph.rl"
    ts = tg.catalog(servers)
    tg.load(ts, {}, store)
    db = relate.connect(str(store))
    db.execute("UNWIND $t AS t MATCH (x:Tool {name: t.n}) SET x.server = t.s, x.def_hash = t.h",
               {"t": [{"n": t["name"], "s": t["server"], "h": tg.def_hash(t)} for t in ts]})
    db.close()
    skills.mcp_import(servers, store)
    skills.mcp_import(servers, store)  # again: replaces the edges, no duplicates
    db = relate.connect(str(store), read_only=True)
    [k] = db.execute("MATCH (s:Skill) RETURN s.name AS n, s.server AS server, s.path AS path, s.digest AS digest, s.frontmatter AS fm")
    assert k == {"n": "skill.toolgraph.toolgraph", "server": "toolgraph", "path": want["uri"], "digest": want["digest"],
                 "fm": json.dumps(entry["frontmatter"], sort_keys=True)}, k
    uses = list(db.execute("MATCH (:Skill)-[u:USES]->(t:Tool) RETURN t.name AS t, u.i AS i, u.reason AS why ORDER BY i"))
    db.close()
    assert [u["t"] for u in uses] == ["toolgraph.find_tools", "toolgraph.call_tool"], uses  # plan_code, run_code listed only with TOOLGRAPH_CODE=on
    assert all(u["why"].startswith("the skill names it: ") for u in uses) and "Call `find_tools` first" in uses[0]["why"], uses

    # skill drift: unchanged -> nothing; a second skill imported, then one changed and one removed upstream -> their
    # edges stale (tools unchanged), the CI gate fails; importing again clears them
    same = tg.drift(servers, store)
    assert same["stale"] == [] and same["skills"] == {"changed": [], "removed": [], "new": [], "stale": []}, same
    (d / "skills/extra").mkdir()
    (d / "skills/extra/SKILL.md").write_text("---\nname: extra\ndescription: Runs one tool.\n---\nUse `call_tool`.\n")
    skills.mcp_import(servers, store)
    md_path = d / "skills/toolgraph/SKILL.md"
    md_path.write_text(md_path.read_text() + "\nAlways call `find_tools` again after a failed call.\n")
    shutil.rmtree(d / "skills/extra")
    dry = tg.skill_drift(servers, store, dry_run=True)
    assert contracts.query(store, contracts.STALE) == []  # dry run wrote nothing
    got = tg.drift(servers, store)
    assert got["changed"] == got["removed"] == got["stale"] == [], got  # the tools didn't change
    sd = got["skills"]
    assert sd == dry and sd["changed"] == ["skill.toolgraph.toolgraph"] and sd["removed"] == ["skill.toolgraph.extra"], sd
    assert sd["stale"] == [("skill.toolgraph.extra", "toolgraph.call_tool")] + [("skill.toolgraph.toolgraph", t["t"]) for t in sorted(uses, key=lambda u: u["t"])], sd
    assert [(r["a"], r["b"]) for r in contracts.query(store, contracts.STALE)] == sd["stale"]
    for fail, code in ((True, 1), (False, 0)):
        try:
            contracts.check([store], fail)
        except SystemExit as e:
            assert (e.code or 0) == code, (fail, e.code)
    db = relate.connect(str(store), read_only=True)
    [k] = serve.skill_entries(db, ["skill.toolgraph.toolgraph"], ["toolgraph.find_tools"])
    db.close()
    assert k["server"] == "toolgraph" and k["uses"] == ["toolgraph.find_tools: " + uses[0]["why"] + " [stale: the skill changed since it was linked]"], k
    skills.mcp_import(servers, store)  # re-import: the changed skill relinked, the removed one deleted
    assert contracts.query(store, contracts.STALE) == [] and tg.skill_drift(servers, store)["stale"] == []
print("skills-mcp: ok")
