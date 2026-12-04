"""Skills over MCP (SEP-2640), end to end over stdio with serve.py as the server: the extension declared, skills/list,
skills/get, resources/read with real digests.  .venv/bin/python test_skills_mcp.py"""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import relate

from mcp_tools import SKILLS_EXT, Session

ROOT = Path(__file__).resolve().parent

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
print("skills-mcp: ok")
