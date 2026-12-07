"""run_workflow (workflow.py): a skill learned from two runs, run again as a workflow, keyless.

1. In process, a fake call: a ticket id that an earlier step's result held is filled from the new result; a title that
   differed between the runs is the one required parameter.
2. Over stdio with serve.py on the real filesystem MCP server (npx, the version the MCPMark runs pin) in a temp folder:
   two sessions create a folder and write notes.txt in it (the first calls write_file too early and fails), each
   reported done; memory.distil + accept_skill make the skill create-directory-then-write-file. A third session lists
   run_workflow, its find_tools answer names the call and its param, run_workflow with no params runs nothing and lists
   path with the runs' examples, with a new path it makes the folder and the file (the file path templated from path,
   the content fixed) and the run is recorded in the memory, and a path outside the allowed folder stops at step 1 with
   the skill's anti-pattern. With TOOLGRAPH_GUARDS=1 the same call goes through the guards (write_file's VERIFIED_BY
   read runs after it).
.venv/bin/python tests/test_workflow.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]
import json
import os
import shutil
import subprocess
import tempfile

import relate

import memory
import workflow

ROOT = _root
FS = "@modelcontextprotocol/server-filesystem@2025.12.18"
SKILL = "create-directory-then-write-file"
os.environ["OPENAI_API_KEY"] = ""  # keyless: the skill's description is the template

with tempfile.TemporaryDirectory(dir="/tmp") as d:  # 1. in process
    m = memory.open_store(None, f"{d}/m.rl")
    for r, title, tid in (("r1", "Printer jam", 41), ("r2", "VPN down", 42)):
        memory.record(m, r, f"File a ticket '{title}' and close it", [
            {"tool": "db.create_ticket", "ok": True, "args": {"title": title, "queue": "it"}, "out": json.dumps({"ticket": {"id": tid}})},
            {"tool": "db.update_ticket", "ok": True, "args": {"id": tid, "status": "closed"}, "out": "closed"}], done=True)
    assert memory.distil(m) == ["create-ticket-then-update-ticket"]
    try:
        workflow.derive(m, "create-ticket-then-update-ticket")
        raise AssertionError("a candidate skill is not run")
    except ValueError as e:
        assert "not accepted" in str(e), e
    m.execute("MATCH (s:Skill) SET s.status = 'accepted'")
    wf = workflow.derive(m, "skill.create-ticket-then-update-ticket")
    assert wf["steps"][1]["args"] == {"id": ("from", 0, "ticket_id", "id"), "status": ("fixed", "closed")}, wf
    assert [n for n, p in wf["params"].items() if p["required"]] == ["title"] and wf["params"]["title"]["examples"] == ["Printer jam", "VPN down"]
    calls = []
    fake = lambda n, a: calls.append((n, a)) or {"content": [{"type": "text", "text": '{"ticket": {"id": 77}}' if "create" in n else "closed"}]}
    report, failed = workflow.run(m, "create-ticket-then-update-ticket", {"title": "Disk full"}, fake)
    assert not failed and calls == [("db.create_ticket", {"queue": "it", "title": "Disk full"}), ("db.update_ticket", {"id": 77, "status": "closed"})], calls
    calls.clear()
    report, failed = workflow.run(m, "create-ticket-then-update-ticket", {"title": "x"}, lambda n, a: calls.append(n) or {"content": [{"type": "text", "text": "[]"}]})
    assert failed and calls == ["db.create_ticket"] and "pass it as the parameter id" in report["stopped"], report  # no id in the result
    m.close()


def session(d, guards=False):
    env = {**{k: v for k, v in os.environ.items() if k != "TOOLGRAPH_GUARDS"}, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "on",
           "TOOLGRAPH_REPLAY_SERVERS": "", "TOOLGRAPH_SKILLS": str(d / "skills"), **({"TOOLGRAPH_GUARDS": "1"} if guards else {})}
    p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(d / "fs.json"), str(d / "demo.rl")], cwd=ROOT, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    n = [0]

    def ask(method, params=None):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        while True:
            msg = json.loads(p.stdout.readline())
            if msg.get("id") == n[0]:
                return msg["result"]
    ask("initialize", {"protocolVersion": "2025-06-18"})
    tool = lambda name, a: ask("tools/call", {"name": name, "arguments": a})
    return p, ask, tool


def close(p):
    p.stdin.close()
    p.wait(30)


text = lambda r: "\n".join(c.get("text", "") for c in r.get("content", []))
calls_logged = lambda d: sum(1 for _ in open(d / "demo.rl.calls.jsonl"))

with tempfile.TemporaryDirectory(dir="/tmp") as d:  # 2. over stdio, the real filesystem server
    d = Path(d)
    shutil.copy(ROOT / "stores/demo.rl", d / "demo.rl")
    box = d / "box"
    box.mkdir()
    json.dump({"mcpServers": {"filesystem": {"command": "npx", "args": ["-y", FS, str(box)]}}}, open(d / "fs.json", "w"))
    for run, sub in ((1, "a"), (2, "b")):
        p, ask, tool = session(d)
        assert "run_workflow" not in [t["name"] for t in ask("tools/list")["tools"]]  # no accepted skill yet
        tool("find_tools", {"task": f"Create the folder {box / sub} and write notes.txt in it"})
        if run == 1:  # too early: the folder isn't there yet
            assert tool("call_tool", {"name": "filesystem.write_file", "path": str(box / sub / "notes.txt"), "content": "hello"}).get("isError")
        assert not tool("call_tool", {"name": "filesystem.create_directory", "path": str(box / sub)}).get("isError")
        assert not tool("call_tool", {"name": "filesystem.write_file", "path": str(box / sub / "notes.txt"), "content": "hello"}).get("isError")
        ask("toolgraph/outcome", {"done": (box / sub / "notes.txt").exists()})
        close(p)
    mem = memory.open_store(d / "demo.rl")
    g = relate.connect(str(d / "demo.rl"), read_only=True)
    assert SKILL in memory.distil(mem, g), memory.skills_of(mem)
    g.close()
    memory.accept_skill(d / "demo.rl", mem, SKILL, d / "skills/learned")
    g = relate.connect(str(d / "demo.rl"), read_only=True)
    wf = workflow.derive(mem, SKILL, g)
    g.close()
    mem.close()
    assert wf["steps"][1]["args"] == {"content": ("fixed", "hello"), "path": ("fmt", "path", "\0/notes.txt")}, wf
    assert list(wf["params"]) == ["path"] and wf["params"]["path"]["examples"] == [str(box / "a"), str(box / "b")], wf

    p, ask, tool = session(d)
    assert "run_workflow" in [t["name"] for t in ask("tools/list")["tools"]]
    found = text(tool("find_tools", {"task": f"Create the folder {box / 'c'} and write notes.txt in it"}))
    assert f'run_workflow("skill.{SKILL}", {{"path": "{box / "a"}"}})' in found and "path (required;" in found, found
    before = calls_logged(d)
    r = tool("run_workflow", {"skill": f"skill.{SKILL}", "params": {}})
    got = json.loads(text(r))
    assert r.get("isError") and got["missing"] == ["path"] and got["ran"] == [] and str(box / "b") in got["params"][0], got
    assert calls_logged(d) == before and not (box / "c").exists()  # nothing was called
    r = tool("run_workflow", {"skill": f"skill.{SKILL}", "params": {"path": str(box / "c")}})
    got = json.loads(text(r))
    assert not r.get("isError") and [s["tool"] for s in got["steps"]] == ["filesystem.create_directory", "filesystem.write_file"], got
    assert got["steps"][1]["arguments"] == {"content": "hello", "path": str(box / "c/notes.txt")}, got
    assert (box / "c/notes.txt").read_text() == "hello"
    r = tool("run_workflow", {"skill": SKILL, "params": {"path": "/etc/tg-workflow-test"}})  # outside the allowed folder
    got = json.loads(text(r))
    assert r.get("isError") and len(got["steps"]) == 1 and not got["steps"][0]["ok"] and got["stopped"].startswith("step 1"), got
    assert got["avoid"] and got["avoid"][0].startswith("filesystem.write_file failed with") and "filesystem.create_directory" in got["avoid"][0], got
    assert not Path("/etc/tg-workflow-test").exists()
    close(p)
    mem = memory.open_store(d / "demo.rl")
    steps = [(r["t"], r["ok"]) for r in mem.execute("MATCH (r:Run {seq: 3})-[s:STEP]->(t:Tool) RETURN t.name AS t, s.ok AS ok ORDER BY s.i")]
    mem.close()
    assert steps == [("filesystem.create_directory", True), ("filesystem.write_file", True), ("filesystem.create_directory", False)], steps

    p, ask, tool = session(d, guards=True)  # the guards path: write_file's VERIFIED_BY read runs after it
    r = tool("run_workflow", {"skill": SKILL, "params": {"path": str(box / "d")}})
    got = json.loads(text(r))
    close(p)
    assert not r.get("isError") and (box / "d/notes.txt").read_text() == "hello", got
    assert "Toolgraph checked with filesystem.read_text_file" in got["steps"][1]["result"] and got["steps"][1]["result"].endswith("hello"), got
print("workflow: ok")
