"""The in-browser page (site/find.js on Relate WASM) returns the same tools, roles, steps, flags and other matches as serve.find_tools
without a key, on the demo tasks below. Needs Node 18+.

The static site (scripts/export_static.py): on each store it exports, site/find.js's apiFind / apiWhy / apiTool on Relate WASM give
the same answer as app.py's /api/find (find_tools' entries without input_schema, feeds included; plain search's 10, the 5 nearest),
/api/why and /api/tool, keyless, for the tasks in STATIC (the hero's examples, typed tasks, no-match tasks, a chosen main).

The hero's "Your tools" (site/build.js): a pasted MCP tools/list built into a keyless graph on Relate WASM, then
find_tools on it; the steps and feeds of three lists are pinned, and the answer is the same as serve.find_tools with
TOOLGRAPH_FEEDS=on on the same graph as a native store.

The store's measured facts (toolgraph.instead) and the generator they narrow, on neo4j3.rl's export (not on the static site).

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
         "show the directory tree", "how long ago was this date", "what did I commit yesterday"]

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
                                  "Save the rows of the orders table to a CSV file",
                                  # judge panel 12's: the same operation on three servers ("one of"), no tool fits
                                  "Create a new branch called feature-x", "Book a flight to Berlin",
                                  # judge panel 13's: a read order kept off a write tool; the page's Slack post
                                  "Show me the schema of my database", "Post a message to the #general Slack channel",
                                  # two actions in one request (toolgraph.keyless_actions)
                                  "Create a branch and switch to it", "stage my files and commit them",
                                  # a date relative to today: today's date first (serve.NEEDS)
                                  "Report total sales for last month from the shop database", "list the files I changed yesterday"]]
             + [["Reply to the latest message in a Slack thread", "slack.slack_post_message"], ["send an email to my boss", "fetch.fetch"],
                ["Save the rows of the orders table to a CSV file", "sqlite.describe_table"]],  # optional state changes: only_if_needed
    "main": [[t, None] for t in TASKS[:12] + ["send an email to my boss", "forget everything about Bob",
                                              "git commit"]] + [list(c) for c in [  # git commit: keyless_main over the top hit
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
    return {"tools": [{k: v for k, v in t.items() if k != "input_schema"} for t in tools],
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


# the hero's "Your tools": a pasted tools/list built keyless in the tab (site/build.js), then find_tools on it (site/find.js
# with the store's FEEDS edges: serve.py's TOOLGRAPH_FEEDS=on answer). The two real lists the page offers, and a list that
# declares results (MCP outputSchema; the shape of README's `access_token: from spotify.login -> access_token`)
DECLARED = {"tools": [
    {"name": "login", "description": "Sign in with a username and password", "inputSchema": {"type": "object", "properties": {
        "username": {"type": "string"}, "password": {"type": "string"}}, "required": ["username", "password"]},
     "outputSchema": {"type": "object", "properties": {"access_token": {"type": "string"}}}},
    {"name": "search_songs", "description": "Search the song library by words", "inputSchema": {"type": "object", "properties": {
        "query": {"type": "string"}}, "required": ["query"]},
     "outputSchema": {"type": "object", "properties": {"songs": {"type": "array", "items": {"type": "object", "properties": {
         "song_id": {"type": "integer"}, "title": {"type": "string"}}}}}}},
    {"name": "play_song", "description": "Play a song on the user's device", "inputSchema": {"type": "object", "properties": {
        "access_token": {"type": "string"}, "song_id": {"type": "integer"}}, "required": ["access_token", "song_id"]}}]}
PASTED = [  # [tools/list, server, task, the steps in run order, feeds of the main tool, FEEDS edges built]
    [json.loads((_root / "data/tools-list.slack.json").read_text()), "slack", "Reply to the latest message in a Slack thread",
     [["slack.slack_list_channels", 1], ["slack.slack_reply_to_thread", 2]], ["channel_id: from slack.slack_list_channels -> id"], 6],
    [json.loads((_root / "data/tools-list.github.json").read_text()), "github", "Show the files changed in a pull request",
     [["github.list_pull_requests", 1], ["github.get_pull_request_files", 2]], ["pull_number: from github.list_pull_requests -> number"], 14],
    [DECLARED, "music", "play a song", [["music.login", 1], ["music.search_songs", 1], ["music.play_song", 2]],
     ["access_token: from music.login -> access_token", "song_id: from music.search_songs -> songs[].song_id"], 2],
]
PASTE_JS = """
import fs from "node:fs";
import init, { RelateDb } from "%s/vendor/relate-wasm/relate.js";
import { loadStore, apiFind } from "%s/find.js";
import { STOP, buildStore, loadBuilt, parseTools } from "%s/build.js";
await init({module_or_path: fs.readFileSync("%s/vendor/relate-wasm/relate_bg.wasm")});
const out = [];
for (const [list, server, task] of JSON.parse(fs.readFileSync(0))) {
  const db = new RelateDb();
  const ex = (c, p) => { const r = JSON.parse(db.execute(c, p ? JSON.stringify(p) : null)); if (r.error) throw new Error(JSON.stringify(r.error)); return r.rows; };
  const built = buildStore(parseTools(JSON.stringify(list)), server), graph = loadBuilt(ex, built, loadStore);
  out.push({data: built.data, feeds: built.feeds, graph, answer: apiFind(ex, task, null, new Set(STOP)).tools});
}
const bad = [];
for (const t of ["{", "[]", JSON.stringify({tools: Array.from({length: 401}, (_, i) => ({name: "t" + i}))})])
  try { parseTools(t); bad.push(null); } catch (e) { bad.push(e.message); }
console.log(JSON.stringify({out, bad, stop: STOP}));
"""


def python_store(built, tmp):
    """The tab's build as a native Relate store, for serve.find_tools with TOOLGRAPH_FEEDS=on."""
    req = {t["name"]: t.get("required", []) for t in built["data"]["tools"]}
    db = relate.connect(str(tmp))
    db.execute("UNWIND $t AS t CREATE (:Tool {name: t.name, server: t.server, description: t.description, words: t.words, schema: t.schema})",
               {"t": [{**t, "schema": json.dumps({"required": req[t["name"]]} if req[t["name"]] else {})} for t in built["data"]["tools"]]})
    db.execute("UNWIND $d AS d MATCH (a:Tool {name: d.a}), (b:Tool {name: d.b}) CREATE (a)-[:DEPENDS_ON {kind: d.p.kind, required: d.p.required, "
               "reason: d.p.reason, source: d.p.source}]->(b)", {"d": built["data"]["deps"]})
    db.execute("UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[:FEEDS {from_field: e.f, to_param: e.p, why: e.w, "
               "rank: e.i, source: 'name'}]->(b)", {"e": built["feeds"]})
    db.execute(tg.TEXT_INDEX)
    return db


def paste_build():
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as f:
        f.write(PASTE_JS % ((SITE,) * 4))
    got = json.loads(subprocess.run(["node", f.name], input=json.dumps([p[:3] for p in PASTED]), capture_output=True, text=True, check=True).stdout)
    os.unlink(f.name)
    assert got["stop"] == sorted(tg.STOP), "site/build.js's STOP differs from toolgraph.py"
    assert got["bad"][0].startswith("Not JSON") and got["bad"][1] == "No tool with a name in it." and "up to 400" in got["bad"][2], got["bad"]
    feeds_on, tg.FEEDS = tg.FEEDS, True  # serve.py with TOOLGRAPH_FEEDS=on, as site/find.js answers on a store with FEEDS edges
    try:
        for (lst, server, task, steps, fed, n), g in zip(PASTED, got["out"]):
            chain = sorted(([t["name"], t["step"]] for t in g["answer"] if t["step"] is not None), key=lambda x: (x[1], x[0]))
            main = next(t for t in g["answer"] if t["role"] == "main")
            assert chain == steps and main["feeds"] == fed and len(g["feeds"]) == n, (task, chain, main.get("feeds"), len(g["feeds"]))
            assert len(g["graph"]["nodes"]) == len(lst["tools"]) and len(g["graph"]["edges"]) == len(g["data"]["deps"]), task
            with tempfile.TemporaryDirectory() as tmp:
                db = python_store(g, Path(tmp) / "pasted.rl")
                want = [{k: v for k, v in t.items() if k != "input_schema"} for t in serve.find_tools(db, task)]
                db.close()
            assert json.loads(json.dumps(want)) == g["answer"], f"{task}\n  python {json.dumps(want)[:600]}\n  wasm   {json.dumps(g['answer'])[:600]}"
    finally:
        tg.FEEDS = feeds_on
    print(f"paste: {len(PASTED)} pasted tools/list builds, steps and feeds as expected, find_tools as serve.py with TOOLGRAPH_FEEDS=on")


CHOSEN = [["undo the staging of my files", "git.git_reset"], ["forget everything about Bob", "memory.delete_entities"]]


# the store's measured facts (toolgraph.instead, eval/neo4j3_agent.py facts) and the generator they narrow, on neo4j3.rl's export:
# the only store with them is not on the static site (export_static.NOT_STATIC), so the two functions are compared alone
FACTS_JS = """
import fs from "node:fs";
import init, { RelateDb } from "%s/vendor/relate-wasm/relate.js";
import { loadStore, instead, generator } from "%s/find.js";
await init({module_or_path: fs.readFileSync("%s/vendor/relate-wasm/relate_bg.wasm")});
const job = JSON.parse(fs.readFileSync(0)), db = new RelateDb();
const ex = (c, p) => { const r = JSON.parse(db.execute(c, p ? JSON.stringify(p) : null)); if (r.error) throw new Error(JSON.stringify(r.error)); return r.rows; };
const data = JSON.parse(fs.readFileSync(job.file)), stop = new Set(data.stop);
loadStore(ex, data);
console.log(JSON.stringify({instead: job.instead.map(([t, m]) => instead(ex, t, m, stop)), generator: job.generator.map(([t, m, h]) => generator(ex, t, m, h, stop))}));
"""
FACTS = [["Create an index on Person.name", "neo4j-cypher.write_neo4j_cypher"], ["Drop the old constraints", "neo4j-cypher.write_neo4j_cypher"],
         ["Set the price of every album to 10", "neo4j-cypher.write_neo4j_cypher"], ["anything", "neo4j-cypher.get_neo4j_schema"],
         ["Create a uniqueness constraint on Person.name", "relate.write_cypher"]]
GENERATED = ["Create a uniqueness constraint on Person.name", "Create a uniqueness constraint on Customer email in the Neo4j database"]


def facts_parity():
    db = relate.connect(str(_root / "stores/neo4j3.rl"), read_only=True)
    gen = [[t, "neo4j-data-modeling.get_constraints_cypher_queries", list(tg.search(db, t))] for t in GENERATED]
    want = {"instead": [list(x) if x else None for x in (tg.instead(db, t, m) for t, m in FACTS)],
            "generator": [tg.generator(db, t, m, h) for t, m, h in gen]}
    db.close()
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "neo4j.json"
        f.write_text(json.dumps(export_static.store_export(_root / "stores/neo4j3.rl")))
        js = Path(tmp) / "facts.mjs"
        js.write_text(FACTS_JS % ((SITE,) * 3))
        got = json.loads(subprocess.run(["node", str(js)], input=json.dumps({"file": str(f), "instead": FACTS, "generator": gen}),
                                        capture_output=True, text=True, check=True).stdout)
    assert got == want, (got, want)
    assert [x and x[0] for x in want["instead"]] == ["relate.write_cypher", "relate.write_cypher", None, "relate.get_schema", None], want
    print(f"facts: {len(FACTS)} store facts and {len(gen)} generator answers on neo4j3.rl match serve.py")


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
    facts_parity()
    paste_build()


if __name__ == "__main__":
    main()
