"""Watch the graph learn an edge: a scripted demo on the real git MCP server, keyless, about a minute.

A copy of demo.rl loses one true edge (git_checkout needs git_create_branch). Two serve.py sessions then make the
calls an agent makes without it: git_checkout of a branch that doesn't exist fails, git_create_branch runs, the
checkout is retried and works. Each session is one run in the experience-memory store; after the second, the
LEARNED edge is promoted and find_tools returns git_create_branch before git_checkout, with the runs as its source.
The calls are scripted (no LLM), the server and the memory are real. Nothing outside the run's own directory is
written: a new /tmp/tg-learn-* per run, or the empty directory given (app.py passes one per click), so two runs at
once never share files. Needs uvx (from uv) for the git server; on failure it prints one "Live run failed" line.

  .venv/bin/python demos/learn_demo.py [dir]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]  # the repo root: serve.py, memory.py, stores/
sys.path.insert(0, str(ROOT))
BOX = GRAPH = None  # set by main(): the run's own directory and its copy of demo.rl
EDGE = ("git.git_checkout", "git.git_create_branch")


def setup():
    (BOX / "repo").mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(BOX / "repo"), *a], check=True, capture_output=True)
    git("init", "-q", "-b", "main"), git("config", "user.email", "demo@example.com"), git("config", "user.name", "Demo")
    (BOX / "repo/README.md").write_text("# demo\n")
    git("add", "README.md"), git("commit", "-qm", "Initial commit")
    shutil.copytree(ROOT / "stores/demo.rl", GRAPH) if (ROOT / "stores/demo.rl").is_dir() else shutil.copy(ROOT / "stores/demo.rl", GRAPH)
    db = relate.connect(str(GRAPH))
    n = list(db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON]->(:Tool {name: $b}) DELETE d RETURN count(*) AS n",
                        {"a": EDGE[0], "b": EDGE[1]}))[0]["n"]
    db.close()
    json.dump({"mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git", "--repository", str(BOX / "repo")]}}},
              open(BOX / "servers.json", "w"))
    print(f"copy of demo.rl without {EDGE[0]} -> {EDGE[1]} ({n} edge deleted)\n")


def session(steps):
    """One serve.py session (one run in the memory store): each step is (tool, arguments) for call_tool, or a task for find_tools."""
    env = {**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "on"}
    log = BOX / "serve.log"  # serve.py's stderr: its last lines are the reason when it stops
    with open(log, "a") as err:
        p = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), str(BOX / "servers.json"), str(GRAPH)], env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True)
    out = []

    def rpc(i, method, params):
        try:
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
            p.stdin.flush()
        except BrokenPipeError:
            pass
        line = p.stdout.readline()  # no time limit: the first call may wait for uvx to fetch mcp-server-git
        if not line:
            p.wait(10)
            tail = [s for s in log.read_text().splitlines() if s.strip()][-1:] or [f"exit code {p.returncode}"]
            raise RuntimeError(f"serve.py stopped ({tail[0].strip()[:200]})")
        return json.loads(line)

    rpc(0, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "learn_demo", "version": "1"}})
    for i, step in enumerate(steps, 1):
        if isinstance(step, str):
            r = rpc(i, "tools/call", {"name": "find_tools", "arguments": {"task": step}})
        else:
            r = rpc(i, "tools/call", {"name": "call_tool", "arguments": {"name": step[0], "arguments": step[1]}})
        if "error" in r:  # e.g. the git server didn't start
            raise RuntimeError(r["error"].get("message", "serve.py error")[:200])
        out.append(r["result"])
    p.stdin.close()
    p.wait(30)
    return out


def text(result):
    return " ".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")


def main(box=None):
    global BOX, GRAPH
    if not shutil.which("uvx"):
        raise RuntimeError("uvx not found")
    BOX = Path(box) if box else Path(tempfile.mkdtemp(prefix="tg-learn-"))
    GRAPH = BOX / "graph.rl"
    setup()
    repo = str(BOX / "repo")
    for run, branch in enumerate(["feature-a", "feature-b"], 1):
        steps = [("git.git_checkout", {"repo_path": repo, "branch_name": branch}),
                 ("git.git_create_branch", {"repo_path": repo, "branch_name": branch}),
                 ("git.git_checkout", {"repo_path": repo, "branch_name": branch})]
        print(f"run {run}:")
        for (tool, _), r in zip(steps, session(steps)):
            print(f"  {tool:24} {'FAILED' if r.get('isError') else 'ok    '} {text(r)[:90]!r}")
    mem = relate.connect(str(GRAPH) + ".memory.rl", read_only=True)
    rows = list(mem.execute("MATCH (a:Tool)-[l:LEARNED]->(b:Tool) RETURN a.name AS a, b.name AS b, l.support AS support, "
                            "l.contra AS contra, l.runs AS runs", {}))
    mem.close()
    print("\nmemory store, MATCH (a:Tool)-[l:LEARNED]->(b:Tool):")
    for r in rows:
        print(f"  {r['a']} -[:LEARNED support {r['support']}, contra {r['contra']}, runs {r['runs']}]-> {r['b']}")
    import memory
    mem = relate.connect(str(GRAPH) + ".memory.rl", read_only=True)
    print("memory.py asof, what it had promoted after each run: " + "; ".join(f"run {n}: {memory.asof(mem, n)}" for n in (1, 2)))
    mem.close()
    found = json.loads(next(c["text"] for c in session(["switch branches"])[0]["content"] if c["text"].lstrip().startswith("[")))  # the answer; notes (the session handoff) are other blocks
    checkout = next((t for t in found if t["name"] == EDGE[0]), None)
    print("\nfind_tools('switch branches'), git_checkout needs:")
    for n in (checkout or {}).get("needs", []):
        print(f"  {n['tool']}: {n.get('reason', '')} [{n.get('source', '')}]")
    learned = any(n["tool"] == EDGE[1] and str(n.get("source", "")).startswith("learned") for n in (checkout or {}).get("needs", []))
    print(f"\nlearned edge in find_tools: {learned}")
    acc = subprocess.run([sys.executable, str(ROOT / "memory.py"), "accept", str(GRAPH), *EDGE], capture_output=True, text=True)
    if acc.returncode:
        raise RuntimeError(f"memory.py accept failed ({(acc.stderr.strip().splitlines() or ['no output'])[-1][:200]})")
    db = relate.connect(str(GRAPH), read_only=True)
    back = list(db.execute("MATCH (:Tool {name: $a})-[d:DEPENDS_ON]->(:Tool {name: $b}) RETURN d.kind AS kind, d.source AS source, "
                           "d.reason AS reason", {"a": EDGE[0], "b": EDGE[1]}))
    db.close()
    print(f"memory.py accept {GRAPH} {EDGE[0]} {EDGE[1]} -> the graph copy has it again: {back}")
    print(f"In Neo4j Browser: relate serve -d {GRAPH}.memory.rl --read-only --bolt 7687, then MATCH p = ()-[:LEARNED]->() RETURN p")
    print(f"On the page: .venv/bin/python app.py {GRAPH}, then search 'switch branches' (the edge is tagged learned)")
    assert learned and back, "the edge was not learned"


if __name__ == "__main__":
    try:
        main(*sys.argv[1:2])
    except Exception as e:  # one plain line for the page and check.sh, not a traceback
        sys.exit(f"Live run failed: {str(e) or type(e).__name__}. Needs uvx (from uv) and, the first time, network; see README.")
