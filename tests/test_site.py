"""The in-browser page (site/find.js on Relate WASM) returns the same tools, roles, steps, flags and other matches as serve.find_tools
without a key, on the demo tasks below. Needs Node 18+.

The static site (scripts/export_static.py): on each store it exports, site/find.js's apiFind / apiWhy / apiTool on Relate WASM give
the same answer as app.py's /api/find (find_tools' entries without input_schema and feeds, plain search's 10, the 5 nearest),
/api/why and /api/tool, keyless, for the tasks in STATIC (the hero's examples, typed tasks, no-match tasks, a chosen main).

  .venv/bin/python tests/test_site.py
"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root), str(_root / "scripts")]  # the modules at the repo root; run from there: .venv/bin/python tests/test_site.py
import json
import os
import subprocess
import tempfile

import relate

import contracts
import export_static
import serve
import toolgraph as tg

os.environ.pop("OPENAI_API_KEY", None)  # after the import (toolgraph reads .env): full-text search, as in the browser

SITE = _root / "site"
TASKS = ["commit my changes to git", "rename notes.txt to old-notes.txt", "add an observation about Alice to the knowledge graph",
         "write a file", "merge a branch", "remember that Ada likes graphs", "fetch a web page", "what time is it in Tokyo",
         "convert 3pm New York time to Tokyo", "read a file", "list the files in a folder", "search for files named notes",
         "show the git log", "create a new branch", "switch to another branch", "show staged changes", "delete an entity",
         "create relations between entities", "open nodes by name", "copy a file", "edit a file", "make a directory",
         "show the directory tree", "how long ago was this date"]

JS = """
import fs from "node:fs";
import init, { RelateDb } from "%s/vendor/relate-wasm/relate.js";
import { LOAD, find } from "%s/find.js";
await init({module_or_path: fs.readFileSync("%s/vendor/relate-wasm/relate_bg.wasm")});
const db = new RelateDb();
const ex = (q, p) => { const r = JSON.parse(db.execute(q, p ? JSON.stringify(p) : null)); if (r.error) throw new Error(JSON.stringify(r.error)); return r.rows; };
const data = JSON.parse(fs.readFileSync("%s/graph.json"));
for (const q of LOAD) ex(q, data);
const tasks = JSON.parse(fs.readFileSync(0));  // [task, the main tool the user chose or null]
const stop = new Set(data.stop);
console.log(JSON.stringify(tasks.map(([t, m]) => find(ex, t, stop, m).tools.map(x => [x.name, x.role, x.step, !!x.weak_match, !!x.confirm, x.other_matches || null]))));
"""


# per store: [task, main or None]; the hero's four examples first on large
STATIC = {
    "large": [[t, None] for t in ["Reply to the latest message in a Slack thread", "Show the files changed in a pull request",
                                  "Merge my branch into main", "Fill in a form on a website",
                                  "Open a pull request on GitHub", "Read the README file", "commit my changes to git",
                                  "add a product to the shop database", "post a message to the team channel", "delete the old branch",
                                  "what time is it in Tokyo", "send an email to my boss", "a", "list the issues assigned to me on GitLab",
                                  "take a screenshot of a web page", "write notes.txt", "remember that Ada likes graphs",
                                  # judge panel 10's requests: a same-server rival, a write request's per-server choices, a weak answer
                                  "Commit my staged changes", "Commit my staged changes with the message fix typo",
                                  "Add a product called 'Graph Mug' that costs 12.5 to the shop database.", "Add the Graph Mug to the shop",
                                  "Save the rows of the orders table to a CSV file"]]
             + [["Reply to the latest message in a Slack thread", "slack.slack_post_message"], ["send an email to my boss", "fetch.fetch"],
                ["Save the rows of the orders table to a CSV file", "sqlite.describe_table"]],  # optional state changes: only_if_needed
    "main": [[t, None] for t in TASKS[:12] + ["send an email to my boss", "forget everything about Bob"]] + [list(c) for c in [
        ["undo the staging of my files", "git.git_reset"]]],
    "skills": [[t, None] for t in ["write a docx report of the git history", "commit my changes", "make a pptx presentation of the notes",
                                  "build an MCP server", "read a file", "draw generative art", "send an email to my boss"]],
    "large1k": [[t, None] for t in ["Open a pull request on GitHub", "Reply to the latest message in a Slack thread", "commit my changes",
                                    "create a calendar event for tomorrow", "query the sales database", "send an email to my boss"]],
}
WHYS = {"large": [["github.create_pull_request", "github.search_repositories"], ["slack.slack_reply_to_thread", "slack.slack_list_channels"],
                  ["github.search_repositories", "github.create_pull_request"]],
        "main": [["git.git_commit", "git.git_status"], ["git.git_status", "git.git_commit"]]}
TOOLS = {"large": ["git.git_commit", "slack.slack_reply_to_thread", "no.such_tool"], "main": ["git.git_add"], "skills": ["git.git_commit", "filesystem.write_file"]}

STATIC_JS = """
import fs from "node:fs";
import init, { RelateDb } from "%s/vendor/relate-wasm/relate.js";
import { loadStore, apiFind, apiWhy, apiTool, READ_VERBS, WRITE_VERBS } from "%s/find.js";
await init({module_or_path: fs.readFileSync("%s/vendor/relate-wasm/relate_bg.wasm")});
const job = JSON.parse(fs.readFileSync(0)), out = {};
for (const [store, q] of Object.entries(job)) {
  const db = new RelateDb();
  const ex = (c, p) => { const r = JSON.parse(db.execute(c, p ? JSON.stringify(p) : null)); if (r.error) throw new Error(JSON.stringify(r.error)); return r.rows; };
  const data = JSON.parse(fs.readFileSync(q.file));
  loadStore(ex, data);
  const stop = new Set(data.stop), settings = new Map();
  out[store] = {find: q.find.map(([t, m]) => apiFind(ex, t, m, stop, settings)), why: q.why.map(([a, b]) => apiWhy(ex, a, b).path),
                tool: q.tool.map((n) => apiTool(ex, n))};
}
console.log(JSON.stringify({out, verbs: [[...READ_VERBS].sort(), [...WRITE_VERBS].sort()]}));
"""


def app_find(db, task, main):
    """app.py /api/find without its cypher list; find_tools' entries without what the browser leaves out."""
    tools = serve.find_tools(db, task, main) if task.strip() else []
    return {"tools": [{k: v for k, v in t.items() if k not in ("input_schema", "feeds")} for t in tools],
            "near": list(tg.search(db, task))[:5] if task.strip() and not tools else [], "flat": list(tg.search(db, task, 10)) if tools else []}


def app_tool(db, name):
    import app
    return {k: v for k, v in app.tool(app.Recorder(db), name).items() if k != "cypher"}


def static_parity():
    paths = {"main": _root / "stores/demo.rl", "large": _root / "stores/large.rl", "skills": _root / "skills/demo-skills.rl",
             "large1k": _root / "stores/large1k.rl"}
    job, want, tmp = {}, {}, tempfile.mkdtemp()
    for store, tasks in STATIC.items():
        f = Path(tmp) / f"{store}.json"
        f.write_text(json.dumps(export_static.store_export(paths[store])))
        job[store] = {"file": str(f), "find": tasks, "why": WHYS.get(store, []), "tool": TOOLS.get(store, [])}
        db = serve.served(relate.connect(str(paths[store]), read_only=True))
        want[store] = {"find": [app_find(db, t, m) for t, m in tasks],
                       "why": [(lambda r: r[0] if r else None)(list(db.execute(contracts.WHY, {"a": a, "b": b}))) for a, b in job[store]["why"]],
                       "tool": [app_tool(db, n) for n in job[store]["tool"]]}
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as f:
        f.write(STATIC_JS % ((SITE,) * 3))
    got = json.loads(subprocess.run(["node", f.name], input=json.dumps(job), capture_output=True, text=True, check=True).stdout)
    os.unlink(f.name)
    assert got["verbs"] == [sorted(contracts.READ_VERBS), sorted(contracts.WRITE_VERBS)], "site/find.js's verb lists differ from contracts.py"
    got = got["out"]
    n = bad = 0
    for store in job:
        for kind in ("find", "why", "tool"):
            for q, w, g in zip(job[store][kind], want[store][kind], got[store][kind]):
                n += 1
                if json.loads(json.dumps(w)) != g:
                    bad += 1
                    print(f"{store} {kind} {q}\n  python {json.dumps(w)[:600]}\n  wasm   {json.dumps(g)[:600]}")
    sizes = ", ".join(f"{s}: {len(q['find'])} tasks" for s, q in job.items())
    print(f"static site: {n - bad} of {n} answers match app.py ({sizes})")
    assert not bad


CHOSEN = [["undo the staging of my files", "git.git_reset"], ["forget everything about Bob", "memory.delete_entities"]]


def main():
    db = relate.connect(str(_root / "stores/demo.rl"), read_only=True)
    tasks = [[t, None] for t in TASKS] + CHOSEN
    want = [[[x["name"], x["role"], x["step"], bool(x.get("weak_match")), bool(x.get("confirm")), x.get("other_matches")] for x in serve.find_tools(db, t, m)] for t, m in tasks]
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as f:
        f.write(JS % ((SITE,) * 4))
    got = json.loads(subprocess.run(["node", f.name], input=json.dumps(tasks), capture_output=True, text=True, check=True).stdout)
    os.unlink(f.name)
    bad = [(t, w, g) for t, w, g in zip(tasks, want, got) if w != g]
    for t, w, g in bad:
        print(f"{t}\n  python {w}\n  site   {g}")
    print(f"site: {len(tasks) - len(bad)} of {len(tasks)} tasks match ({len(CHOSEN)} with a main tool chosen from other_matches)")
    assert not bad
    static_parity()


if __name__ == "__main__":
    main()
