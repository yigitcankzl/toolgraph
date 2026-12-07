"""The graph writes its own skills: a scripted demo on the real git MCP server, keyless, about half a minute.

One agent stumbles once; the graph writes the lesson down as a skill; the next agent gets it right the first time.
A copy of demo.rl loses one true edge (git_checkout needs git_create_branch). Two serve.py sessions (two runs in the
experience-memory store) do "switch to a new branch": the first calls git_checkout first, fails with git's real
error, runs git_create_branch and retries; the second goes create, then checkout. Each session ends with the host's
report (toolgraph/outcome, done when the repository is on the new branch). memory.distil turns the shared
chain into a Skill node (USES its tools in order, DISTILLED_FROM both runs, an AntiPattern GROUNDED_IN the failed
call), memory.export_skill writes its SKILL.md, memory.accept_skill puts it into the graph copy, serve.py lists it
over Skills-over-MCP (skills/list), and a third session's find_tools for a new branch returns the skill first; that
session follows its steps without a failed call. The calls are scripted (no LLM); the server, the memory and the
graph are real. Everything is written to a new /tmp/tg-skillloop-* per run (or the empty directory given).
Needs uvx (from uv) for the git server. The last line is __result__ and JSON (app.py /api/skillloop).

  .venv/bin/python demos/skill_loop_demo.py [dir]
"""
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]  # the repo root: serve.py, memory.py, stores/
sys.path.insert(0, str(ROOT))
import memory  # noqa: E402
EDGE = ("git.git_checkout", "git.git_create_branch")
# One query from a skill to the runs it was distilled from and the failed call that taught its warning
PROVENANCE = """MATCH (s:Skill {name: $name})-[:DISTILLED_FROM]->(r:Run)
OPTIONAL MATCH (s)-[:AVOIDS]->(a:AntiPattern)-[g:GROUNDED_IN]->(r)
RETURN s.name AS skill, r.id AS run, r.task AS task, a.tool AS failed_call, g.i AS at_step, a.error AS error
ORDER BY r.seq"""


class Server:
    """One serve.py session over MCP stdio (one run in the memory store); its stderr goes to <box>/serve.log."""

    def __init__(self, box, graph, env=None):
        self.log, self.i, self.warm = box / "serve.log", 0, False
        with open(self.log, "a") as err:
            self.p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(box / "servers.json"), str(graph)],
                                      env={**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "on",
                                           "TOOLGRAPH_REPLAY_SERVERS": "", **(env or {})},  # no sandbox replays: deterministic
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True)
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "skill_loop_demo", "version": "1"}})

    def rpc(self, method, params):
        self.i += 1
        try:
            self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.i, "method": method, "params": params}) + "\n")
            self.p.stdin.flush()
        except BrokenPipeError:
            pass
        # the first call may wait for uvx to fetch mcp-server-git; later calls answer in seconds
        ready = select.select([self.p.stdout], [], [], 60 if self.warm else 300)[0]
        line = self.p.stdout.readline() if ready else ""
        if not line:
            self.p.kill()
            tail = [s for s in self.log.read_text().splitlines() if s.strip()][-1:] or [f"no answer, exit code {self.p.poll()}"]
            raise RuntimeError(f"serve.py stopped ({tail[0].strip()[:200]})")
        r = json.loads(line)
        self.warm = self.warm or method == "tools/call"
        if "error" in r:
            raise RuntimeError(r["error"].get("message", "serve.py error")[:200])
        return r["result"]

    def call(self, tool, args):
        return self.rpc("tools/call", {"name": "call_tool", "arguments": {"name": tool, "arguments": args}})

    def find(self, task):
        return json.loads(next(c["text"] for c in self.rpc("tools/call", {"name": "find_tools", "arguments": {"task": task}})["content"] if c["text"].lstrip().startswith("[")))  # later blocks: notes

    def close(self):
        self.p.stdin.close()
        self.p.wait(30)


def text(result):
    return " ".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")


def setup(box):
    (box / "repo").mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(box / "repo"), *a], check=True, capture_output=True)
    git("init", "-q", "-b", "main"), git("config", "user.email", "demo@example.com"), git("config", "user.name", "Demo")
    (box / "repo/README.md").write_text("# demo\n")
    git("add", "README.md"), git("commit", "-qm", "Initial commit")
    graph = box / "graph.rl"
    shutil.copytree(ROOT / "stores/demo.rl", graph) if (ROOT / "stores/demo.rl").is_dir() else shutil.copy(ROOT / "stores/demo.rl", graph)
    db = relate.connect(str(graph))
    db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON]->(:Tool {name: $b}) DELETE d", {"a": EDGE[0], "b": EDGE[1]})
    db.close()
    json.dump({"mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git", "--repository", str(box / "repo")]}}},
              open(box / "servers.json", "w"))
    return graph


def run(box, graph, n, branch, calls):
    """One scripted agent session: find_tools for the task, then the calls; prints one line per call."""
    s = Server(box, graph)
    task = f"Switch the git repository to a new branch named {branch}."
    s.find(task)
    print(f"run {n}: {task}")
    failed = 0
    for tool in calls:
        r = s.call(tool, {"repo_path": str(box / "repo"), "branch_name": branch})
        failed += bool(r.get("isError"))
        print(f"  {tool:22} {'FAILED' if r.get('isError') else 'ok    '} {text(r).split(chr(10))[0][:100]!r}")
    head = subprocess.run(["git", "-C", str(box / "repo"), "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    s.rpc("toolgraph/outcome", {"done": head == branch})  # the host's report: only done sessions become skills
    print(f"  outcome reported: done {str(head == branch).lower()} (on {head!r})")
    s.close()
    return failed


def main(box=None):
    if not shutil.which("uvx"):
        raise RuntimeError("uvx not found")
    os.environ["OPENAI_API_KEY"] = ""  # keyless: toolgraph keeps a set value over .env; the description is the template
    box = Path(box) if box else Path(tempfile.mkdtemp(prefix="tg-skillloop-"))
    graph = setup(box)
    print(f"1. A copy of demo.rl without {EDGE[0]} -> {EDGE[1]}, the real git MCP server, in {box}")
    print("2. Two agents switch to a new branch (scripted calls through serve.py, memory on):")
    run(box, graph, 1, "feature-a", ["git.git_checkout", "git.git_create_branch", "git.git_checkout"])
    run(box, graph, 2, "feature-b", ["git.git_create_branch", "git.git_checkout"])

    mem = memory.open_store(graph)
    g = relate.connect(str(graph), read_only=True)
    names = memory.distil(mem, g)  # keyless: the description is a template, every other line comes from the runs
    g.close()
    name = next(n for n in names if n.endswith("git-checkout"))
    s = next(k for k in memory.skills_of(mem) if k["name"] == name)
    print(f"3. memory.distil: Skill {name} USES {' -> '.join(s['steps'])}, DISTILLED_FROM runs {', '.join(s['runs'])}, "
          f"{s['anti_patterns']} anti-pattern GROUNDED_IN the failed call")
    md = memory.export_skill(mem, name, box / "export")
    print(f"4. memory.py export-skill -> {md}:")
    for line in md.read_text().splitlines():
        print(f"   | {line}")
    rows = list(mem.execute(PROVENANCE, {"name": name}))
    print("5. Provenance in the memory graph, one Cypher query:")
    print("   " + PROVENANCE.replace("\n", "\n   "))
    for r in rows:
        print(f"   -> run {r['run']}: " + (f"{r['failed_call']} failed at step {r['at_step']}: {r['error']!r}" if r["failed_call"] else "no failed call"))
    accepted, f = memory.accept_skill(graph, mem, name)  # into the graph copy, SKILL.md under <box>/skills/learned
    mem.close()
    print(f"6. memory.py accept-skill -> (:Skill {{name: '{accepted}'}}) in the graph copy, its USES edges in order")

    s = Server(box, graph, {"TOOLGRAPH_SKILLS": str(box / "skills"), "TOOLGRAPH_MEMORY": "off"})
    listed = s.rpc("skills/list", {})["skills"]
    print("7. serve.py over MCP stdio, skills/list (Skills over MCP, SEP-2640):")
    for k in listed:
        print(f"   {k['uri']}: {k['frontmatter'].get('description', '')[:110]}")
    task = "Switch the git repository to a new branch named release."
    found = s.find(task)
    print(f"8. A new agent asks find_tools({task!r}):")
    for t in found:
        if t.get("kind") == "skill":
            print(f"   skill {t['name']}: steps {' -> '.join(t['steps'])}")
            for a in t.get("avoid", []):
                print(f"     avoid: {a}")
        else:
            print(f"   step {t.get('step')} {t['name']} ({t.get('role')})")
    first = found[0] if found and found[0].get("kind") == "skill" else None
    failed = 0
    if first:  # the new agent follows the skill's steps
        print("9. It follows the skill's steps:")
        for tool in first["steps"]:
            r = s.call(tool, {"repo_path": str(box / "repo"), "branch_name": "release"})
            failed += bool(r.get("isError"))
            print(f"  {tool:22} {'FAILED' if r.get('isError') else 'ok    '} {text(r).split(chr(10))[0][:100]!r}")
    s.close()
    head = subprocess.run(["git", "-C", str(box / "repo"), "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    print(f"   failed calls: {failed}; the repository is on {head!r}")
    print(f"In Neo4j Browser: relate serve -d {graph}.memory.rl --read-only --bolt 7687, then "
          "MATCH p = (:Skill)-[:USES|DISTILLED_FROM|AVOIDS|GROUNDED_IN]->() RETURN p")
    assert first and first["name"] == accepted and failed == 0 and head == "release", "the skill was not returned first and followed"
    print("__result__ " + json.dumps({
        "skill": accepted, "uri": next(k["uri"] for k in listed if k["uri"].endswith(f"/{name}/SKILL.md")),
        "skill_md": md.read_text(), "cypher": PROVENANCE, "params": {"name": name},
        "rows": rows, "skills_list": listed, "task": task,
        "find_tools": [{k: t.get(k) for k in ("name", "kind", "role", "step", "steps", "avoid") if t.get(k) is not None} for t in found],
        "failed_calls_after": failed, "branch_after": head}))


if __name__ == "__main__":
    try:
        main(*sys.argv[1:2])
    except Exception as e:  # one plain line for the page and check.sh, not a traceback
        sys.exit(f"Live run failed: {str(e) or type(e).__name__}. Needs uvx (from uv) and, the first time, network; see README.")
