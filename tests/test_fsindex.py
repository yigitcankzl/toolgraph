"""PREREG "File contents in the graph", end to end over stdio with serve.py as the server, keyless, on the real
filesystem MCP server (npx, the version the MCPMark runs pin) in a temp folder.
TOOLGRAPH_FSINDEX=on: tools/list has grep_files; find_tools' answer gets one line about it (once); grep_files finds every
matching file and line with counts, also through call_tool; a read of a matched file gets the coverage line; a write is
re-indexed. Off (the default): no grep_files, answers as before.
.venv/bin/python tests/test_fsindex.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FS = "@modelcontextprotocol/server-filesystem@2025.12.18"


def session(d, on):
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_FSINDEX": "on" if on else "off",
           "TOOLGRAPH_ENV": "off", "TOOLGRAPH_GUARDS": "0", "TOOLGRAPH_CONTEXT_NOTE": "off"}  # ENV off: no session handoff line from the session before; context note off: not this feature's block; guards off: the blocks pinned are this feature's
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / "fs.json"), str(d / "demo.rl")], cwd=ROOT, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    n = [0]

    def ask(method, params=None):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        while True:
            msg = json.loads(p.stdout.readline())
            if msg.get("id") == n[0]:
                return msg

    def call(name, arguments):
        return ask("tools/call", {"name": "call_tool", "arguments": {"name": name, "arguments": arguments}})["result"]
    ask("initialize", {"protocolVersion": "2025-06-18"})
    return p, ask, call


texts = lambda r: [c["text"] for c in r["content"]]
with tempfile.TemporaryDirectory(dir="/tmp") as d:
    d = Path(d)
    shutil.copy(ROOT / "stores/demo.rl", d / "demo.rl")  # serve.py appends its call log next to the store
    box = d / "box"
    (box / "src").mkdir(parents=True)
    (box / "src/a.py").write_text("import numpy as np\nimport cv2\n")
    (box / "src/b.py").write_text("from networkx import Graph\n")
    (box / "notes.md").write_text("Requirements: numpy\nchair, chair\n")
    (box / "logo.png").write_bytes(b"\x89PNG\x00\x01")
    json.dump({"mcpServers": {"filesystem": {"command": "npx", "args": ["-y", FS, str(box)]}}}, open(d / "fs.json", "w"))
    task = {"name": "find_tools", "arguments": {"task": "list every python package this repository imports"}}

    p, ask, call = session(d, True)
    assert "grep_files" in [t["name"] for t in ask("tools/list")["result"]["tools"]]
    got = texts(ask("tools/call", task)["result"])
    assert len(got) == 2 and got[1].startswith("Toolgraph: to find every file that mentions or imports something, or to count, call grep_files(pattern)") and f"all 3 text files under {box} and" in got[1], got
    assert len(texts(ask("tools/call", task)["result"])) == 1  # the line comes once per server
    g = texts(ask("tools/call", {"name": "grep_files", "arguments": {"pattern": "import"}})["result"])[0]
    assert g.startswith("grep_files 'import': 3 matching lines (3 occurrences) in 2 of 3 indexed text files. Not indexed: 1 binary files."), g
    assert f"{box}/src/a.py 2/2" in g and f"  2: import cv2" in g and "You have read 0 of these 2 files" in g, g
    g = texts(call("grep_files", {"words": ["numpy"]}))[0]  # through call_tool too
    assert "2 matching lines (2 occurrences) in 2 of 3" in g, g
    out = texts(call("filesystem.read_text_file", {"path": str(box / "notes.md")}))
    assert out[-1] == f"Toolgraph index: grep_files words 'numpy' matched 2 files; you have read 1 of them; not read yet: {box}/src/a.py.", out
    call("filesystem.write_file", {"path": str(box / "src/c.py"), "content": "import torch\n"})
    g = texts(ask("tools/call", {"name": "grep_files", "arguments": {"pattern": "import", "path": str(box / "src")}})["result"])[0]
    assert "4 matching lines (4 occurrences) in 3 of 4" in g and f"{box}/src/c.py 1/1" in g, g
    g = texts(ask("tools/call", {"name": "grep_files", "arguments": {"pattern": "chair"}})["result"])[0]
    assert "1 matching lines (2 occurrences) in 1 of 4" in g, g  # counted, not eyeballed
    p.stdin.close(), p.wait(10)

    p, ask, call = session(d, False)
    assert "grep_files" not in [t["name"] for t in ask("tools/list")["result"]["tools"]]
    assert len(ask("tools/call", task)["result"]["content"]) == 1
    p.stdin.close(), p.wait(10)
print("fsindex-mcp: ok")
