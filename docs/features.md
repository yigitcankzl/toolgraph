# Toolgraph: features in depth

The README keeps the overview; this page holds the longer descriptions that were in it until Dec 4 (moved, not
re-measured). Numbers link to their sections in [RESULTS.md](../RESULTS.md). The graph model, every query, code
mode, the in-browser page and full setup are in [details.md](details.md).

## How it works, step by step

1. **Build.** An LLM reads each tool definition (any MCP server) and writes `DEPENDS_ON` edges into a Relate store,
   each with a kind (parameter, precondition, state read, fix) and a one-line reason. A refine pass asks "what do the
   most similar tools depend on that this one doesn't?" with one vector + graph query, and a checker removes bad edges.
   `toolgraph.py refine-checks` (keyless) then makes required status, health and sign-in checks optional when they feed
   the tool nothing.
2. **Serve.** An MCP server gives the agent `find_tools` and `call_tool` in place of every tool of every server.
   `find_tools(task)` runs vector (or full-text) search for the main tool, then a `DEPENDS_ON` traversal for its
   prerequisites, and returns them in steps: tools in the same step can run in parallel, the main tool runs last.
   A request can also need an input it never names: a date relative to today ("last month", "yesterday", "this week")
   needs today's date, so the host's current-time tool comes first as step 1 with that reason (`serve.NEEDS`, by the
   tool's name words, so no server is named; the page does the same).
   A tool can also be called by its own name (`execute_sql`), through the same path as `call_tool`. With
   `TOOLGRAPH_CODE=on` (off by default), `plan_code` compiles the same subgraph into a Python program and `run_code` runs it
   against the real servers.
3. **Guard and learn.** `call_tool` warns before a call whose prerequisites haven't run, and when a call fails it
   says what the graph says should have run first. It also accepts the names and argument types models actually send (host prefixes,
   a bare tool name, a list sent as JSON text), and never guesses between two tools. A second Relate store records every run and learns new
   prerequisites from fail -> fix sequences (experience memory, below).
   With the guards (on by default since the pre-registered comparison met its rule, 46 vs 33 of 48; `TOOLGRAPH_GUARDS=0` turns them off) `call_tool` acts on the graph instead
   of only warning: it runs a call's read-only prerequisites first when their arguments come from the call's own (a
   required edge, or before a state-changing call an unhedged `state_read`: `write_query` gets `list_tables`' result
   in front of its own), refuses a call whose required prerequisite changes state and was not called in the session,
   notes an argument that is not in the result of the tool that supplies it, refuses an SQL write into a table the
   last listing does not show, and after a write runs its `VERIFIED_BY` read once with the same path or names
   (`tests/test_guards.py`).
   An environment graph (on unless `TOOLGRAPH_ENV=off`; `<store>.env.rl`, written only by `serve.py`) keeps what the
   listing tools returned as nodes linked to the tool that listed them: `(:Table)-[:LISTED_BY]->(:Tool)` with columns
   from `describe_table`, `(:Dir)-[:CONTAINS]->(:File)` from `list_directory`, each with `seen_at`. A DDL write (or a
   file write under a listed directory) marks the listing stale. find_tools' answer adds one capped line of it for the
   chosen server; with the guards on, a later session gets a fresh listing from it instead of running the tool again
   ("from the environment graph (seen <when>)"), re-runs the tool once the listing is stale, and checks table names
   against it with no listing call in the session ([datagraph.py](../datagraph.py) `Env`, `tests/test_env.py`).
   The same store keeps a session handoff, from the calls themselves, not an LLM summary: each `serve.py` session that
   changed something or left a call failing is a `(:Session {started_at, ended_at, task})` (task: its first `find_tools`
   request) with `-[:CHANGED {tool, at, kind, rows}]->` to the table an INSERT, UPDATE, DELETE or CREATE TABLE touched
   (rows when the result says so), the file or folder a write, `create_directory` or move touched, else an
   `(:Effect {tool, summary})`, and `-[:LEFT_OPEN]->(:Failure {tool, error, at})` for a failed call the same tool never
   succeeded after in that session. The next session's first `find_tools` answer gets one line (600 characters at
   most) for the most recent such session, e.g. `Last session (2026-12-07 21:40, task "..."): inserted 3 rows into
   items; created reports/sales/; git.git_push failed: Error: remote rejected the push (not resolved).`; a session that
   only read adds nothing and hides nothing. The line is also the resource `toolgraph://session/last`, and the Claude
   Code plugin's SessionStart reads it from the same store (`Env.record`, `tests/test_handoff.py`).
   The first `find_tools` answer of a session ends with one line on the context window (`TOOLGRAPH_CONTEXT_NOTE=off`
   turns it off): how many tools the running servers expose and roughly what their definitions would take loaded
   directly, against what this session loaded instead, Toolgraph's own listed tools and the full text of its
   `find_tools` answers (order, reasons and calls included, not just the tools' definitions). On `large.rl` with the 8
   servers of `catalogs/servers.large.json`: `Toolgraph context: 66 tools on 8 running servers (~11k tokens of schemas)
   stay out of your context; this session loaded 2 meta tools (~335) and 1 find_tools answer with 15 tools (~3.9k).`
   Tokens are characters / 4 of each definition's name, description and input schema as JSON (no tokenizer, so a rough
   figure), and only servers this host runs count: tools the store lists for other servers, or for a server that failed
   in the session, do not. Each further answer adds to the total, so a long session can load more than the schemas
   would; the resource `toolgraph://session/context` has the running total (`tests/test_context_note.py`).

![Toolgraph page: the chain found for "commit my changes to git" in run order, each reason tagged with the edge's source, and why git_commit needs git_add (a SHORTEST path query)](page.png)

## The idea: tools as graphs

Toolgraph builds Michael Hunger's
[Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md) idea for Relate: "with
tools as nodes, selection, sequencing, parallelism, and code-mode composition become queries".

| The idea asks for | In Toolgraph |
|---|---|
| Selection: hybrid search for recall, dependency traversal for precision | `find_tools`: vector search for the main tool (full-text without a key; fusing the two lowered the main tool's rank on the dev split, [RESULTS](../RESULTS.md#hybrid-search-for-the-main-tool-hybrid_evalpy-no-key-dev-split-only-rejected)), then a `DEPENDS_ON` traversal |
| Sequencing: the plan subgraph's topological order is the execution order | each returned tool has a `step`, its longest path of prerequisites inside the chain, computed by the query that returns the tools (server and WASM page alike); Python only breaks cycles, separates two tools that read the same state, places fix tools after their check and puts the main tool last |
| Parallelism: independent branches are independent calls | tools with the same step run together (a thread pool in code mode) |
| Composition for code mode: the subgraph compiles to a program | `plan_code` turns the subgraph into Python, `run_code` runs it on the real servers (`TOOLGRAPH_CODE=on`, off by default) |
| The tool registry ships as a file beside the MCP server | each graph is one `.rl` file, opened embedded by the MCP server |
| Typed input/output contracts, "which tools can consume what I have" | `(:Type)` with `CONSUMES` / `PRODUCES`, `contracts.py next` |
| Call-sequence edges mined from traces; a tool-author view | `CALLED_AFTER` and recurring `(:Chain)`s from call logs (in demo.rl, from 1,056 calls of the real-server runs: `fetch` was called before `write_file` 18 times with no edge between them), `contracts.py learned`, `hot` and `author` |
| An eval against flat description retrieval, honest numbers first | pre-registered dev/test protocol on ToolLinkOS and five more benchmarks |

The idea starts from typed schemas and traces. Toolgraph's main edges come from an LLM reading the definitions,
because most "needs X first" relations (log in, check connectivity, read the current value) are not visible in the
types; the typed contracts and the call log sit next to them.

What Toolgraph adds that the idea doesn't ask for: several builder models vote on each edge and the walk follows the
edges most of them agree on first (the best test row); a failed call followed by a fix becomes a learned edge, kept
apart from the reviewed graph until accepted; a changed tool definition marks its edges stale and fails `contracts.py check --fail-stale`; and a
host that runs only some servers gets chains made only of tools it can call.

## More on how Toolgraph uses Relate

**Latency.** In-process, the graph part of `find_tools` costs milliseconds (`eval/latency.py`, median
without a key: 3.8 ms on 43 tools, 5.4 ms on 126, 16.9 ms on 1,003; a 4096-dim vector top-20 query 0.8-3.8 ms; rerun 2026-12-04); with
a key, the embedding and the LLM's pick over the network take far longer.

A **graph type** (`ALTER CURRENT GRAPH TYPE`) makes Relate reject bad writes: an edge to a non-tool, an edge
without a kind or a reason, a `required` that isn't a boolean (the walk filters on it), a tool without a server or
description, a vector that isn't a list of floats, a walk rule of the wrong type in `(:Meta)`, two tools with one name
(the name is a key, which also indexes it); `contracts.py check` adds what a type can't say (an unknown kind, two
edges between one pair). The product stores and the memory store carry one (`demo*.rl`, `skills/demo-skills.rl`,
`large.rl`); the benchmark stores in `stores/` are research snapshots without one. Writes that replace several things
at once (re-indexing a tool, the typed inputs, mined edges, a memory run and the edges relearned from it) run as one
**transaction**: a failure halfway leaves the store as it was (tested).

<img src="cypher.png" width="420" alt="The page's Cypher Relate ran for this box for commit my changes to git: three statements on a repeat request (SEARCH, the walk, the details), each with rows and ms">

**Search, then traverse,** in one store (vector index `tool_emb`, full-text index `tool_text`, both read with the
Cypher 25 `SEARCH` clause, in `demo.rl` and `large.rl`; the benchmark stores re-score saved embedding rankings instead). The traversal below is the one the benchmark
store built by four models voting on each edge runs first (edges with 3+ votes); its rule then adds the edges fewer
builders agreed on. Each store sets
its own rule in a `(:Meta)` node; `demo.rl` follows only required edges after the first hop:

```cypher
MATCH (c:Tool) SEARCH c IN (VECTOR INDEX tool_emb FOR $q LIMIT 20)  // candidates for the main tool (an LLM picks one),
      SCORE AS score WHERE c.server IN $running                     // only servers the host runs, before the LIMIT

MATCH p = (t:Tool {name: $main})                                    // its prerequisites, nearest first,
      (()-[r:DEPENDS_ON WHERE r.votes >= 3]->()){1,5} (d:Tool)      // over edges at least 3 of 4 builders agree on
WHERE d <> t
RETURN d.name, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC
```

**The graph improves itself.** One query proposes missing edges from similar tools; the LLM keeps those that apply
(+3.5 points on the test split):

```cypher
MATCH (t:Tool {name: $n}) MATCH (s:Tool) SEARCH s IN (VECTOR INDEX tool_emb FOR t.emb LIMIT 11) SCORE AS sim
WITH t, s WHERE s <> t MATCH (s)-[:DEPENDS_ON]->(p:Tool) WHERE p <> t AND NOT (t)-[:DEPENDS_ON]->(p)
RETURN p.name, count(s) AS votes ORDER BY votes DESC LIMIT 8
```

**Why does A need B?** `contracts.py why stores/demo.rl git.git_commit git.git_add` runs
`SHORTEST 1 (a)-[:DEPENDS_ON]->+(b)` and answers "changes must be staged before a commit". More questions as
queries (`contracts.py`, no key): what can consume what this tool returns, what breaks if a tool goes away (blast
radius), which tools change state, cycles that make the graph unsound (a CI gate), edges a two-hop path already
implies. Relate's own MCP server (`relate serve -d stores/demo.rl --mcp stdio --read-only`) gives the agent `read_cypher`
on the same store to ask them itself (`eval/relate_mcp.py`: over it, the same `git_commit` chain as the embedded
store, the same "why", and a write refused).

**The same graph in two more places:** Relate's WebAssembly build loads it under the same graph type and runs `find_tools` as three Cypher queries in the
browser (`site/`, checked to return the same tools, steps and other matches as the Python server on 26 tasks, 2 with a main tool picked from the other matches), and `relate serve`
hands `demo.rl` to Neo4j Browser over Bolt, read-only.

## toolgraph init in full

One command (needs [uv](https://docs.astral.sh/uv/)):
`uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init` (in a clone: `.venv/bin/python init.py`).
It finds your MCP config (Claude Code `.mcp.json` / `~/.claude.json`, Claude Desktop, Cursor, VS Code, Codex `~/.codex/config.toml`; or `--config PATH`),
asks each server for its tools and builds `~/.toolgraph/<name>.rl`. It is a dry run: it prints the one `toolgraph` entry
that would replace your servers. `--write` backs the file up first, then writes it; `--undo` restores the backup.
Keyless: a tool whose definition matches one of the 126 in `large.rl` (git, filesystem, memory, sqlite, fetch, time,
github, slack, ...) keeps its edges, and so does one whose definition changed upstream only in its arguments'
descriptions or titles (same tool description, argument names, types and required list: the current `mcp-server-git`
added a description to every argument, 12 of its 14 tools). A tool that changed more keeps its edges marked stale;
with `OPENAI_API_KEY` set, `toolgraph.py reindex` rebuilds it and its own edges instead (edges into it from unchanged
tools stay stale). Other tools are added without edges and found by words; with the key the LLM builds their edges.
It prints how many tools went each way.

## A graph for your own servers

Needs an OpenAI-compatible endpoint (see [.env.example](../.env.example)):

```bash
cp .env.example .env
.venv/bin/python mcp_tools.py my-servers.json > my-catalog.json    # list the tools of your MCP servers
.venv/bin/python toolgraph.py index my-catalog.json my.rl           # build the graph (optional 3rd arg: hand labels)
.venv/bin/python toolgraph.py refine-checks my.rl                   # required check steps that feed nothing -> optional
.venv/bin/python app.py my.rl                                       # or point serve.py at it
```

Optionally pass a few hand-labelled tools as a third argument to `toolgraph.py index` (on ToolLinkOS, 20 labels took
46.3% to 59.7%, 61.8% with a second builder model), and let 20 real requests choose the retrieval mode
(`decompose.py choose`). [Full setup](details.md#setup-and-run).

## Keyless search

Type a task on the page to see the chain drawn in run order, with
the reason for each edge, the same plan as code, and every Cypher statement Relate ran for it with its rows and time
(the first request also reads the store's settings; three after it: the search, one walk for the chain, the tools' details; a few ms on demo.rl). Without
a key, search uses Relate's full-text index over each tool's name, description and 8 requests an LLM wrote for it at
index time (doc2query); when it's wrong, the next hits are listed (`other_matches`): one click on the page, or
`find_tools(task, main=...)` for an agent ("undo the staging of my files" picks `git_add`; `git_reset` is one click
away). Numbers: [RESULTS](../RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording).

Without a key, search matches words:
- the main tool is right 25 of 40 times on our wordings, and the right one is among the five shown 34 of 40 (click it);
- "No confident match" means few words matched, another server's tool scored close, another tool of the same server
  names the request's verb ("Commit my staged changes": `git_diff_staged`, with `git_commit` in `close_matches`), or
  only the verb matched: pick the tool. Over MCP such an answer has no step numbers (`unconfirmed`) until `main` is set;
  a pick that deletes or overwrites data asks you to confirm;
- an optional step that changes state ("Merge my branch into main": `git_reset`) has no step number: it comes with
  `only_if_needed` and its reason;
- known miss: "undo my last commit" gets the commit chain (with a key the LLM picks `git_reset`, which unstages; the git
  server has no tool that undoes a commit). With a key an LLM picks (35-36 of 40, test split).

## Static site: build and publish

No server, no install for the reader: `.venv/bin/python scripts/export_static.py` (Node 18+, `npm ci` in `frontend/` once)
builds `dist-static/`, the landing page and the explorer as plain files; `python3 -m http.server 8066 -d dist-static`,
open http://localhost:8066. Finding the steps for a task, the explorer's tool panel and *why* run in the tab on Relate
WebAssembly over an export of each store, keyless (word search; `tests/test_site.py` checks they answer as `app.py` does).
The recorded runs, the scoreboard and the other data are saved from `app.py` when the site is built; the skill loop and
the drift demo show a recorded run, labelled, with the command that runs them live. About 12 MB (Relate WASM 7.3 MB;
the 1,003-tool store loads only when picked). The hosted link will be added at submission. To publish:
`.github/workflows/pages.yml` builds and deploys it to GitHub Pages on each push to `main` once the repository is public
and Settings > Pages > Source is "GitHub Actions" (until then the job is skipped); or put `dist-static/` on any static
host, e.g. `npx wrangler pages deploy dist-static` (Cloudflare Pages) or drag the folder onto Netlify Drop.

## Where each value comes from

Each chain tool in the `find_tools` answer also lists `feeds`: which earlier step's
output supplies each required argument (large.rl, keyless, "reply to a slack thread", the main tool's entry):

```json
{"name": "slack.slack_reply_to_thread", "step": 3, "role": "main",
 "feeds": [{"arg": "channel_id", "from_tool": "slack.slack_list_channels", "from_field": "id", "how": "type"},
           {"arg": "thread_ts", "from_tool": "slack.slack_get_channel_history", "from_field": "thread_ts", "how": "type"}]}
```

`how: "type"` comes from the graph's `(:Type)` nodes and `PRODUCES` / `CONSUMES` edges (`contracts.py enrich`, cached);
`how: "name"` from the argument's words holding the earlier tool's noun. `from_field` is a guess from names (MCP tools
declare no output schema). It is a hint, not a measured guarantee: on the recorded real-server runs the value an agent
passed was found in the named tool's output 14 of 61 times, about as often as in the run's other outputs (16 of 61;
most misses are file paths built under a directory the named tool returned)
([RESULTS](../RESULTS.md#data-flow-does-feeds-name-the-tool-a-value-came-from-evalfeeds_evalpy-prereg-data-flow)).
`/api/feeds?store=large&task=...` returns the same chain as JSON.

**FEEDS edges (off by default, not measured end to end yet).** `gaps.py feeds <store.rl> <catalog.json>` asks the LLM,
tool by tool, which earlier result field each argument takes, and writes
`(:Tool)-[:FEEDS {from_field, to_param, why, rank}]->(:Tool)` (up to 3 sources per argument, best first). Its
candidates are the tool's `DEPENDS_ON` targets and tools whose declared result (MCP `outputSchema`, `output_schema` in
the catalog, kept as `t.output`) has a field named like the argument; `contracts.py check --feeds <store.rl>` checks
them (the argument and the field exist, a reason, one edge each, never against a required path). With
`TOOLGRAPH_FEEDS=on`, a chain also takes each required argument's best source (login before an app's calls, the
password list before login), and `feeds` becomes one line per argument, e.g.
`access_token: from spotify.login -> access_token`, with a note to reuse a value already in hand. Dev numbers on
AppWorld: [appworld-dev-notes.md](appworld-dev-notes.md).

Each server records its runs in `<store>.memory.rl`, which one process holds at a time: give a second host on the
same store `"env": {"TOOLGRAPH_MEMORY": "off"}`.

## Explainable and governable

Toolgraph is the procedural part of an agent's knowledge layer: which tools, in what order, and why.

- **Explainable.** Every edge has a kind, a one-line reason and its source (first pass, Claude Opus, refine, hand
  label, learned with its runs, or a builder vote), returned with each prerequisite. `contracts.py why` answers "why
  does A need B?" with a `SHORTEST` path; `contracts.py provenance` counts edges by source (demo.rl: 75 Opus, 4 refine).
- **Notices when a tool changes.** Each tool's definition hash is stored at index time. `toolgraph.py drift` marks the
  edges of a changed or removed tool `stale`, `find_tools` flags them, `contracts.py check --fail-stale` exits 1 (a CI gate), and
  `toolgraph.py reindex` rebuilds only the changed tools ([what the page shows](drift.png)). Skills imported over
  MCP get the same treatment through their sha256 digests (below).
- **Governable.** The graph changes through review, never during use: memory is a separate store and a learned edge
  enters the graph only through `memory.py accept`. `stores/demo.edges.txt` / `stores/large.edges.txt` list every edge as a line,
  and `check.sh` fails when a store and its list differ, so a pull request shows a readable diff. The graph type rejects
  malformed writes, `contracts.py check` gates cycles and edges without reasons, state-changing tools are marked from
  MCP annotations, `TOOLGRAPH_GATE=block` refuses calls whose prerequisites haven't run, and every call is logged.
- **Invariants in Cypher.** `contracts.py check --invariants <store.rl>` runs six graph invariants, one Cypher query each,
  printed with its violating rows: no required cycle, a cross-server edge only as a parameter edge backed by a
  PRODUCES/CONSUMES pair, a reason and a known source and kind on every edge, no reason that says "after" its own tool.
  `check.sh` pins each store's violations ([RESULTS](../RESULTS.md)) and a mutation test checks that each bad edge is caught.
- **Measured.** The results follow a pre-registered protocol; RESULTS.md logs every look at a test split.

**Impact report for MCP server authors.** Before releasing a change to a server, compare its old and new tool
definitions against the graph; it exits 1 when a required edge breaks, so it can run in the server's CI. The
example renames `git_add`'s `files` to `paths` and removes `git_diff_staged` (keyless, read-only):

```
$ .venv/bin/python toolgraph.py impact stores/demo.rl data/git-tools.json data/git-tools.changed.json
changed:
  git.git_diff_staged: tool removed
  git.git_add: argument 'files' renamed to 'paths'
edges that turn stale: 7, required and broken: 1
  stale  git.git_add -> git.git_diff_unstaged [state_read]: Shows the unstaged changes that would be staged
  stale  git.git_add -> git.git_status [parameter]: Lists the modified and untracked file paths that go into 'files'
  BROKEN git.git_commit -> git.git_add [precondition, required]: changes must be staged before a commit
  ... (4 more stale edges, into or out of git_diff_staged)
data flow lost:
  git.git_status output -> git.git_add 'files'
what depends on them (contracts.py blast):
  git.git_diff_staged: git.git_commit (1 hop), git.git_reset (1 hop)
  git.git_add: git.git_commit (1 hop, required), git.git_diff_staged (1 hop), git.git_reset (2 hops)
recorded agent chains through them:
  15 runs: git.git_status -> git.git_add -> git.git_commit
  3 runs: git.git_add -> git.git_commit
impact: 1 required edge(s) break        # exit code 1
```

A required edge breaks when the tool it requires is removed, or loses or renames an argument, or gains a required
one; a changed description only turns edges stale. `/api/impact` returns this report as JSON.

## Guard and scope, replayed on the recorded runs

Two opt-in fences in `serve.py`, both off by default:

- **Guard** (`TOOLGRAPH_GATE=block`): `call_tool` refuses a tool whose required prerequisites haven't run, naming them.
- **Scope** (`TOOLGRAPH_SCOPE=plan`): once `find_tools` has answered, `call_tool` and `run_code` refuse any tool outside
  that answer (the chain plus its candidates, 15 tools of 126 or of 1,003) and say how to widen it: call `find_tools`
  again for the new task.

`eval/audit_runs.py` (keyless, pre-registered, in `check.sh`) replays all 365 recorded real-server runs call by call
through the same graph logic ([RESULTS](../RESULTS.md#the-gate-and-the-scope-on-the-recorded-real-server-runs-audit_runspy-prereg-offline-audit-of-the-recorded-real-server-runs)):

- The guard would have stopped 161 of 1,698 calls made before a required prerequisite. Runs it fires on fail 21.2%
  (24 of 113), runs it doesn't 21.0% (53 of 252): on these runs its firing does not predict a failed task, and 89 of
  the runs it fires on ended done. The most common stop is `write_file` before `create_directory`: 28 calls, 27 of
  which succeeded because the directory existed.
- The scope would have refused a successful call in 153 of the 288 done runs: most tasks have two parts, and the
  answer for the whole request holds the first part's chain only. Scoped to the agents' own last `find_tools` answer
  instead, it still breaks about half (23 of 45 and 25 of 46 done Toolgraph runs). So it stays off by default.

The page's API serves both: `/api/guard` (the replay, with example runs) and `/api/scope?store=large&task=...`.

## Works with Skills over MCP and mcpfs

- **[Skills over MCP](https://modelcontextprotocol.io/seps/2640-skills-extension)** (SEP-2640) lets a server ship
  `SKILL.md` files as `skill://` resources, listed by `skills/list` with a sha256 digest per file. It has no field
  for which tools a skill uses or in what order.
- **[mcpfs](https://github.com/openai/mcpfs)** mounts MCP servers as a filesystem: each tool is an executable, each
  skill a directory, and `search` matches a substring, unordered.

Toolgraph adds what neither has: which tool runs first, the run order, a reason on every edge, edges learned from
runs, and drift. Keyless:

```bash
.venv/bin/python serve.py servers.json demo.rl                       # also serves skill://toolgraph/SKILL.md (skills/list, skills/get)
.venv/bin/python skills.py mcp-import servers.json my.rl             # skills your servers serve -> Skill nodes, USES edges with reasons
.venv/bin/python toolgraph.py drift servers.json my.rl               # a changed digest marks the skill's edges stale (CI: check --fail-stale)
.venv/bin/python toolgraph.py plan "commit my changes to git" --mcpfs  # the chain in run order as mcpfs commands
```

Without a key, `mcp-import` links a skill to the tools its SKILL.md names, in the order it names them; with a key an
LLM reads it against every tool, as for `skills/demo-skills.rl`. The Drift tab's "Change a skill upstream" runs the
whole loop live. [Details](details.md#skills-over-mcp-and-shell-agents).

**Agent frameworks.** `serve.py` is a plain stdio MCP server; `examples/openai_agents_agent.py` runs it from the OpenAI Agents SDK (0.26.2) with no Toolgraph code, on the real sqlite and filesystem servers ([README](../README.md#use-it-from-an-agent-framework); other frameworks not tested).

## Experience memory

The MCP server keeps a second Relate store, `<store>.memory.rl`, with every session as a run. When a tool fails,
other tools run, and the tool then succeeds, those tools get credit for "T needs X first"; a later run where T
succeeds without X counts against it. An edge is promoted after 2 runs, or after 1 if replaying the pair in a
throwaway sandbox of the same servers confirms it. Promoted edges show up in `find_tools`, the gate and the
recovery hint, with the runs as provenance; contradicted edges get `invalidated_at` and stay as history, so
`memory.py asof <store> <run>` reads back what the memory believed at any earlier run.
`memory.py review` lists them and `memory.py accept` writes one into the authored graph, never automatically.

**See it learn, in a minute, keyless** (needs `uvx` for the git server): `.venv/bin/python demos/learn_demo.py` deletes one true edge from a copy of
demo.rl (`git_checkout` needs `git_create_branch`), makes the calls an agent makes without it on the real git server
in two sessions (checkout fails, create_branch, checkout works; scripted, no LLM), and prints the promoted `LEARNED`
edge, `find_tools` returning it with source `learned`, and `memory.py accept` writing it back into the graph copy.

**Successful chains become skills.** A chain of calls that did a task in two or more runs becomes a skill candidate
(only runs the host reported done: serve.py takes the JSON-RPC request `toolgraph/outcome {"done": true}` at the end of
a session; a session with no report is never distilled, its failed-then-fixed calls still teach edges),
`(:Skill)-[:USES {i}]->(:Tool)` with `DISTILLED_FROM` edges to its runs, and the failures on the way become
anti-patterns `GROUNDED_IN` the run they came from. `memory.py export-skill` writes it as a SKILL.md ("Don't call
`git_checkout` before `git_create_branch`: it failed with 'Ref did not resolve'"), `memory.py accept-skill` puts it
into the graph (refused if a step is not a tool in the graph or runs before one of its required prerequisites in the
skill), and `find_tools` returns it next to the tools. On the real servers, 12 agent runs gave 4 candidates
([an example](../results/learned-skills/git-branch-then-git-create-branch-then-git-checkout/SKILL.md)).

**Skills are learned workflows: `run_workflow` replays one.** Once the memory holds an accepted skill, `serve.py` also
lists `run_workflow(skill, params)`: it calls the skill's steps in order through `call_tool`'s path (the guards when
on, the environment graph, the memory record), no LLM call per step, stops at the first failed step and then adds the
skill's anti-patterns. Each step's arguments come from the calls of its `DISTILLED_FROM` runs (`STEP.args`): a value
that is the same in every run stays fixed; one that differs between the runs or appears in the run's task text becomes
a parameter named after its argument key (`path`, `table`, `url`); a string holding an earlier parameter's value keeps
the rest (`{path}/notes.txt`); a value an earlier step's result held under one key (a `FEEDS` edge, or the stored
result) is filled from the new result. Without its required params it runs nothing and lists them with the runs'
example values; `find_tools` answers that include the skill name the call. Values are substituted whole: an SQL body
that changes is one parameter holding the whole query ([workflow.py](../workflow.py), `tests/test_workflow.py`).

Two pre-registered trials on the real servers learned true edges (`add_observations -> create_entities` in all six
streams of the second), but neither met its rule for fewer errors on both models, so no effect is claimed.
[How it works](details.md#experience-memory-the-graph-learns-from-failed-calls),
[the trials](../RESULTS.md#experience-memory-trials-memory_evalpy-memory_eval2py).

## The graph writes its own skills

One agent stumbles once; the graph writes the lesson down as a skill; the next agent gets it right the first time.
`.venv/bin/python demos/skill_loop_demo.py` does the whole loop on the real git MCP server, keyless, in under 10 seconds
(needs `uvx`; the calls are scripted, the server, memory and graph are real; `app.py` streams it at `/api/skillloop`).
On a copy of demo.rl without `git_checkout -> git_create_branch`:

1. Run 1 calls `git_checkout` for a new branch, git answers `Ref 'feature-a' did not resolve to an object`, it runs
   `git_create_branch` and retries. Run 2 creates, then checks out. The host reports each session done
   (`toolgraph/outcome`: the repository is on the new branch).
2. `memory.distil` writes `(:Skill)-[:USES {i}]->(:Tool)` in run order, `DISTILLED_FROM` both runs, and an
   `(:AntiPattern)` `GROUNDED_IN` the failed call.
3. `memory.py export-skill` writes the SKILL.md below; `memory.py accept-skill` puts it into the graph copy.
4. `serve.py` lists it over Skills over MCP: `skills/list` returns `skill://learned/git-create-branch-then-git-checkout/SKILL.md`.
5. A new agent asks `find_tools("Switch the git repository to a new branch named release.")`. Keyless search alone
   gives `git_create_branch` and no `git_checkout`; the skill comes first, with its steps and its Don't line as
   `avoid`. Following it: 0 failed calls, the repository is on `release`.

```markdown
---
name: git-create-branch-then-git-checkout
description: "Use when a request needs git_checkout: run git_create_branch, then git_checkout. Worked in 2 runs, e.g. Switch the git repository to a new branch named feature-a."
---

# git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 2 successful runs (status: candidate). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 1412181-1796394005)
2. `git.git_checkout` (main tool): the main tool: the call that did the task in runs 1412181-1796394005, 1412331-1796394007

## Don't

- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'feature-a' did not resolve to an object" (1412181-1796394005 step 0).

## Source runs

- `1412181-1796394005`: Switch the git repository to a new branch named feature-a.
- `1412331-1796394007`: Switch the git repository to a new branch named feature-b.
```

Where it came from is one query on the memory store (the demo prints the path; Neo4j Browser:
`relate serve -d <dir>/graph.rl.memory.rl --read-only --bolt 7687`; run ids differ per run):

```cypher
MATCH (s:Skill {name: $name})-[:DISTILLED_FROM]->(r:Run)
OPTIONAL MATCH (s)-[:AVOIDS]->(a:AntiPattern)-[g:GROUNDED_IN]->(r)
RETURN s.name AS skill, r.id AS run, r.task AS task, a.tool AS failed_call, g.i AS at_step, a.error AS error
ORDER BY r.seq
```

| run | task | failed_call | at_step | error |
|---|---|---|---|---|
| 1412181-1796394005 | Switch the git repository to a new branch named feature-a. | git.git_checkout | 0 | Error executing tool git_checkout: Ref 'feature-a' did not resolve to an object |
| 1412331-1796394007 | Switch the git repository to a new branch named feature-b. | | | |

**Measured across models** (pre-registered, real servers, 8 held-out tasks, 24 runs per arm): with the skills learned
from gpt-oss's runs, qwen made 0.63 fewer failed calls per task (0.67 -> 0.04) and finished 24 of 24 in both arms.
After a fix to how skills are shown, gpt-oss with qwen's skills made 0.50 fewer failed calls per task (0.50 -> 0.00)
and finished 21 of 24 vs 20 of 24 (second run; the first run, before the fix, failed more, 0.50 -> 2.29, mostly by
calling the skill's name as a tool) ([RESULTS](../RESULTS.md#cross-model-skill-transfer-evalskill_transferpy-prereg-cross-model-skill-transfer)).

## Bash memory in the Claude Code plugin

The same fail-then-fix idea, applied to Claude Code's most used tool. `plugin/hooks/bash_memory.py` keeps one Relate
store per project, `${CLAUDE_PLUGIN_DATA:-~/.toolgraph}/commands-<sha1 of the project root>.rl`:

```
(:Command {key, last_ok})-[:FAILED]->(:Failure {error, exit, at, session})     the last 5 failures of a command
(:Command)-[:FIXED_BY {count, last_at}]->(:Command)                          A failed, B ran ok, then A ran ok
```

A command's key is its head: `cd web && CI=1 npm test -- --run` is `npm test`, `.venv/bin/python3 -m pytest -x` is
`python -m pytest`, `git -C repo push origin main` is `git push` (env assignments, wrappers such as `sudo`/`timeout`,
flags and paths dropped; the last non-noise command of a line counts). Read-only noise (`ls`, `cat`, `grep`,
`git status`, ...) is never a failure or a fix. In one session, when A fails, other commands run, and A then succeeds, the
most recent other command that ran ok since the failure gets a `FIXED_BY` edge from A. Before a Bash call, the agent
gets one line, never a deny:

```
Toolgraph: `npm test` failed here before (Cannot find module 'vitest'); `npm install` fixed it (2 times).
Toolgraph: `pytest` failed here last time (ModuleNotFoundError: No module named 'relate').
```

The second form only for a failure from an earlier session with no success since. The session opens with the learned
fixes in one line. Failures come from `PostToolUseFailure` (Claude Code's `error` starts `Exit code N`); interrupts and
background runs are skipped. A plain success touches only a small session file, so Bash hooks cost about 0.05 s
(success), 0.08 s (before a call) and 0.2-0.25 s (a failure, or a fix being learned), measured through `uv run --script`.
Concurrent hooks share a file lock (shared to read, exclusive to write, 3 s at most); any error is a no-op.
The heuristic's ceiling: the credited fix is the last command that ran ok before the retry, not a proven cause, and an
edit made with Claude's Edit tool in between is invisible. Self-test: `.venv/bin/python plugin/hooks/bash_memory.py check`
(also run by `guard.py check`).

## Experimental, off by default

Data graph (off by default, not measured yet: PREREG "The data graph"). `TOOLGRAPH_DATA=on` keeps the data the tools
return as graph data (datasets and fields, tables and columns, files and lines) and adds one line to a call's result:
the rows an UPDATE or DELETE changed ("matched 0 rows" with the values the column holds), or "did you mean" for a column
or table name the database does not have as written. No new tool. `toolgraph data add <file-or-dir>` loads CSV, JSON,
JSONL and text files into the same graph with no MCP server (`--store PATH`, default `~/.toolgraph/data.rl`); serve
with `TOOLGRAPH_DATA_STORE=<path>` and find_tools' answer lists their fields ([datagraph.py](../datagraph.py)).

FEEDS (off by default, dev numbers only: [AppWorld notes](appworld-dev-notes.md)). `gaps.py feeds` adds
`(:Tool)-[:FEEDS {from_field, to_param}]->(:Tool)` edges from the tools' input and result schemas; with
`TOOLGRAPH_FEEDS=on` find_tools adds each required argument's source to the chain and shows one line per argument,
e.g. `access_token: from spotify.login -> access_token` ([how](#where-each-value-comes-from)).
