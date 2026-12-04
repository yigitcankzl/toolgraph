"""The in-browser page (site/find.js on Relate WASM) returns the same tools, roles, steps, flags and other matches as serve.find_tools
without a key, on the demo tasks below. Needs Node 18+.

  .venv/bin/python test_site.py
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

import relate

import serve

os.environ.pop("OPENAI_API_KEY", None)  # after the import (toolgraph reads .env): full-text search, as in the browser

SITE = Path(__file__).resolve().parent / "site"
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


CHOSEN = [["undo the staging of my files", "git.git_reset"], ["forget everything about Bob", "memory.delete_entities"]]


def main():
    db = relate.connect(str(SITE.parent / "demo.rl"), read_only=True)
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


if __name__ == "__main__":
    main()
