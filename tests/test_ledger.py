"""PREREG "The session's effect ledger", end to end over stdio with serve.py as the server, keyless, on the real
filesystem MCP server (npx, the version the MCPMark runs pin) in a temp folder.
TOOLGRAPH_LEDGER=on: reads add nothing to a result; a successful write's result gets one line with the session's tally
(files read and written, grouped by folder); a failed write records no effect; a later find_tools answer carries the
tally as a second block; toolgraph/ledger gives one line once when the session changed nothing and the request asks for a
change. Off (the default): answers and calls as before, toolgraph/ledger gives no note.
.venv/bin/python tests/test_ledger.py"""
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
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_LEDGER": "on" if on else "off",
           "TOOLGRAPH_ENV": "off", "TOOLGRAPH_GUARDS": "0", "TOOLGRAPH_CONTEXT_NOTE": "off"}  # ENV off: no session handoff line from the session before; context note off: not this feature's block; guards off: the block count is the ledger's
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
    box.mkdir()
    for f in "abc":
        (box / f"{f}.txt").write_text(f"note {f}\n")
    json.dump({"mcpServers": {"filesystem": {"command": "npx", "args": ["-y", FS, str(box)]}}}, open(d / "fs.json", "w"))
    task = {"name": "find_tools", "arguments": {"task": "save an uppercase copy of each note file"}}

    p, ask, call = session(d, True)
    assert len(ask("tools/call", task)["result"]["content"]) == 1  # nothing recorded yet: the answer as before
    for f in "abc":
        assert len(texts(call("filesystem.read_text_file", {"path": str(box / f"{f}.txt")}))) == 1  # a read adds nothing
    assert ask("toolgraph/ledger", {"task": "save an uppercase copy of each note file"})["result"]["note"].startswith(
        "Toolgraph ledger: this session changed nothing yet")  # no write, the request asks for one
    assert ask("toolgraph/ledger", {"task": "save an uppercase copy of each note file"})["result"]["note"] is None  # once
    call("filesystem.create_directory", {"path": str(box / "upper")})
    out = texts(call("filesystem.write_file", {"path": str(box / "upper/a.txt"), "content": "NOTE A\n"}))
    assert out[-1].startswith("Toolgraph ledger, this session so far: ") and f"read 3 files in {box} (a.txt, b.txt, c.txt)" in out[-1] \
        and f"wrote 1 file in {box}/upper (a.txt)" in out[-1] and f"created folder {box}/upper" in out[-1], out
    bad = call("filesystem.write_file", {"path": "/etc/tg-ledger-test.txt", "content": "x"})  # outside the allowed folder: fails
    assert bad.get("isError") and "Toolgraph ledger" not in json.dumps(bad), bad
    call("filesystem.write_file", {"path": str(box / "upper/b.txt"), "content": "NOTE B\n"})
    got = texts(ask("tools/call", task)["result"])
    assert len(got) == 2 and f"wrote 2 files in {box}/upper (a.txt, b.txt)" in got[1] and "/etc" not in got[1], got
    p.stdin.close(), p.wait(10)

    p, ask, call = session(d, False)
    assert len(ask("tools/call", task)["result"]["content"]) == 1
    assert len(texts(call("filesystem.write_file", {"path": str(box / "upper/c.txt"), "content": "NOTE C\n"}))) == 1
    assert ask("toolgraph/ledger", {"task": "save a copy"})["result"] == {"tally": None, "note": None}
    p.stdin.close(), p.wait(10)
print("ledger-mcp: ok")
