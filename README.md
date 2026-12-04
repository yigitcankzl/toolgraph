# Toolgraph

**Agents find the right tool, then skip the tools it needs first. Toolgraph stores tool dependencies as a graph
in Relate, so asking for a task returns the tool for it plus every lookup, check and login that has to run
before it, in run order, with the reason for each.**

![How Toolgraph works: 1. your MCP servers (1,003 real tools), 2. the map of what each tool needs first, stored in Neo4j Relate, 3. your agent asks once and gets the steps in order; the map learns from mistakes and notices when a tool changes](docs/how-it-works.svg)

> **For judges, 2 minutes, no key** ([JUDGES.md](JUDGES.md): the page in 60 seconds, each criterion, each number and the check that re-computes it):
> 1. `git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph && python3 -m venv .venv &&
>    .venv/bin/pip install -r requirements.txt`
> 2. `.venv/bin/python app.py`, open http://127.0.0.1:8000 (another port: `app.py demo.rl 8011`). One page:
>    - **Watch an agent get it wrong, then right**: recorded runs of the same model on real MCP servers, replayed call by
>      call, with what the servers held afterwards (held-out task "change the price of the Node Notebook": 10 nearest
>      tools 1/6 done, Toolgraph 6/6).
>    - **It keeps itself right** (live): *Run it live* (needs `uvx`) deletes an edge, the real git MCP server fails, the
>      memory store learns it back and `find_tools` returns it tagged `learned` (`learn_demo.py`, about 10 s); *Change
>      git_add upstream* renames an argument, its edges turn stale and the check exits 1. Skills drift the same way.
>    - **Try it with your own task**: 43 or 126 real tools, the chain in run order next to what search alone returns
>      (try "get the elevation of the Eiffel Tower").
>    - The graph itself is at http://127.0.0.1:8000/explorer: every tool of a store (126, 43, 43 with 18 skills, or
>      1,003) grouped by server; click a tool for what it needs first and what needs it (kind, required, reason,
>      source, stale), light a task's steps, ask why one tool needs another (shortest path), each with its Cypher.
> 3. `.venv/bin/python reproduce.py`: the Results table from the committed graphs, about 20 s.
>
> `./check.sh` and *Run it live* need `uvx` (from [uv](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh` or `pip install uv`), and network the first time; `./check.sh` also needs Node 18+ (`test_site.py`), and `npx` runs the filesystem and memory demo servers.
>
> Without a key, search matches words:
> - the main tool is right 25 of 40 times on our wordings, and the right one is among the five shown 34 of 40 (click it);
> - "No confident match" means few words matched: pick the tool; a pick that deletes or overwrites data asks you to confirm;
> - known miss: "undo my last commit" gets the commit chain (with a key the LLM picks `git_reset`, which unstages; the git
>   server has no tool that undoes a commit). With a key an LLM picks (35-36 of 40, test split).
>
> Agent runs need a key; `./check.sh` re-scores their committed logs, keyless. [How it uses Relate](#how-it-uses-relate) shows the Cypher.

**Use it with your own agent**, one command (needs [uv](https://docs.astral.sh/uv/)):
`uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init` (in a clone: `.venv/bin/python init.py`).
It finds your MCP config (Claude Code `.mcp.json` / `~/.claude.json`, Claude Desktop, Cursor, VS Code; or `--config PATH`),
asks each server for its tools and builds `~/.toolgraph/<name>.rl`. It is a dry run: it prints the one `toolgraph` entry
that would replace your servers. `--write` backs the file up first, then writes it; `--undo` restores the backup.
Keyless: a tool whose definition matches one of the 126 in `large.rl` (git, filesystem, memory, sqlite, fetch, time,
github, slack, ...) keeps its edges. Other tools are added without edges and found by words; with `OPENAI_API_KEY` set
the LLM builds their edges (as `toolgraph.py reindex` does). It prints how many tools went each way.

![The page without a key: "Reply to the latest message in a Slack thread" lights three Slack tools in run order on the 126-tool graph, each with its reason, and says search alone misses one; then the recorded Graph Mug runs: with the 10 nearest tools the agent makes a new table and says it added the mug, with Toolgraph it lists the tables, reads the schema and inserts into the shop's real table](docs/demo.gif)

Same model, same request, 126 real MCP tools, real servers: *"Add a product called 'Graph Mug' that costs 12.5 to the
shop database."* ([both runs, verbatim](results/coldopen/); `./check.sh` replays their calls on the real sqlite server)

| Given the 10 nearest tools (embedding search) | Given Toolgraph's `find_tools` |
|---|---|
| `create_table` (a new table, `products`) | `find_tools` -> step 1 `list_tables`, `read_query`; step 2 `create_table`; main `write_query` |
| `write_query` -> 1 row | `list_tables` -> items, notes |
| replies "I've successfully added the 'Graph Mug' product to the shop database" | `read_query` -> `items (sku TEXT PRIMARY KEY, label, cost)` |
| | `write_query` -> 1 row |
| **shop.db: `items` unchanged; the mug sits in the new `products` table** | **shop.db: `items` has `('GRAPH-MUG-001', 'Graph Mug', 12.5)`** |

| Measured | Without Toolgraph | With Toolgraph |
|---|---|---|
| 8 held-out tasks, 126 real MCP tools, real servers, written after the graph was built (pre-registered); 48 runs | 10 nearest tools 19/48; all 126 tools in the prompt 43/48 at 87.8k tokens a run (an addendum arm) | **45/48** at 17.9k tokens |
| The first 8 tasks (the request above is one; second run, after fixes partly chosen on them) | 10 nearest tools 25/48; all tools 48/48 at 5.3x the tokens | **48/48** |
| The first 8 tasks on 1,003 real MCP tools (290k tokens of definitions; pre-registered bar 40/48) | all tools: the API refuses the prompt; 10 nearest tools 25/48 | **38/48** (bar missed); 44/48 post hoc, searching only the servers the host runs |
| The 8 held-out tasks on 1,003 tools, searching only the servers the host runs (pre-registered, bar 40/48) | all tools: refused, as above; 10 nearest tools incomplete (API timeouts after 29 of 48 runs); on gpt-oss, where complete, 12/24 vs Toolgraph 24/24 | **46/48** at 17.4k tokens (gpt-oss 24/24) |
| 573-tool benchmark, 786 test requests (the test split was scored at 14 points during the work, each look logged): the 15 tools returned hold every tool the request needs | embedding search 5% | **59-80%** (77-78% before the last look) |

Where the catalog fits in the prompt, Toolgraph matches loading everything at a third (43 tools) to a fifth (126 tools) of the tokens; where it
doesn't, loading everything is not an option and the graph decides what to load ([Results](#results)).

## Use case

"What's Apple's stock price?" Search finds `get_stock_price`. But that tool needs a ticker (`get_stock_ticker`) and a
working connection (`get_wifi_status`), and neither sounds like the request, so they are never loaded. The agent
fails or guesses. Loading the whole catalog doesn't fix it: shown all 573 tools and asked which ones a request needs,
models name the main tool and skip its prerequisites (their picks hold every needed tool 2-5% of the time, on a 300-request sample). And it costs context: the 573 definitions take 60,554 tokens, the 15
tools Toolgraph returns take 942 on average (`eval/tokens.py`).

Who has this problem:

- **MCP gateways and hosts** that put many servers behind one agent and must choose which tools to expose per request.
- **Agent frameworks** with tool search: search returns tools similar to the request, not the ones a call depends
  on.
- **Platform teams with hundreds of internal tools**, where "create ticket" needs "get project id" and "check
  permissions" first, and nobody wrote that down.

## How it works

1. **Build.** An LLM reads each tool definition (any MCP server) and writes `DEPENDS_ON` edges into a Relate store,
   each with a kind (parameter, precondition, state read, fix) and a one-line reason. A refine pass asks "what do the
   most similar tools depend on that this one doesn't?" with one vector + graph query, and a checker removes bad edges.
   `toolgraph.py refine-checks` (keyless) then makes required status, health and sign-in checks optional when they feed
   the tool nothing.
2. **Serve.** An MCP server gives the agent `find_tools` and `call_tool` in place of every tool of every server.
   `find_tools(task)` runs vector (or full-text) search for the main tool, then a `DEPENDS_ON` traversal for its
   prerequisites, and returns them in steps: tools in the same step can run in parallel, the main tool runs last.
   `plan_code` compiles the same subgraph into a Python program, `run_code` runs it against the real servers.
3. **Guard and learn.** `call_tool` warns before a call whose prerequisites haven't run, and when a call fails it
   says what the graph says should have run first. It also accepts the names and argument types models actually send (host prefixes,
   a bare tool name, a list sent as JSON text), and never guesses between two tools. A second Relate store records every run and learns new
   prerequisites from fail -> fix sequences (experience memory, below).

![Toolgraph page: the chain found for "commit my changes to git" in run order, each reason tagged with the edge's source, and why git_commit needs git_add (a SHORTEST path query)](docs/page.png)

## The idea: tools as graphs

Toolgraph builds Michael Hunger's
[Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md) idea for Relate: "with
tools as nodes, selection, sequencing, parallelism, and code-mode composition become queries".

| The idea asks for | In Toolgraph |
|---|---|
| Selection: hybrid search for recall, dependency traversal for precision | `find_tools`: vector search for the main tool (full-text without a key; fusing the two lowered the main tool's rank on the dev split, [RESULTS](RESULTS.md#hybrid-search-for-the-main-tool-hybrid_evalpy-no-key-dev-split-only-rejected)), then a `DEPENDS_ON` traversal |
| Sequencing: the plan subgraph's topological order is the execution order | each returned tool has a `step`, its longest path of prerequisites inside the chain, computed by the query that returns the tools (server and WASM page alike); Python only breaks cycles, separates two tools that read the same state, places fix tools after their check and puts the main tool last |
| Parallelism: independent branches are independent calls | tools with the same step run together (a thread pool in code mode) |
| Composition for code mode: the subgraph compiles to a program | `plan_code` turns the subgraph into Python, `run_code` runs it on the real servers |
| The tool registry ships as a file beside the MCP server | each graph is one `.rl` file, opened embedded by the MCP server |
| Typed input/output contracts, "which tools can consume what I have" | `(:Type)` with `CONSUMES` / `PRODUCES`, `contracts.py next` |
| Call-sequence edges mined from traces; a tool-author view | `CALLED_AFTER` and recurring `(:Chain)`s from call logs (in demo.rl, from 1,056 calls of the real-server runs: `fetch` was called before `write_file` 18 times with no edge between them), `contracts.py learned`, `hot` and `author` |
| An eval against flat description retrieval, honest numbers first | pre-registered dev/test protocol on ToolLinkOS and five more benchmarks |

The idea starts from typed schemas and traces. Toolgraph's main edges come from an LLM reading the definitions,
because most "needs X first" relations (log in, check connectivity, read the current value) are not visible in the
types; the typed contracts and the call log sit next to them.

**Prior work.** A graph of tools is not new. Jonathan Giffard (Neo4j) presented "Smarter MCP Servers: Using a Graph to
Solve the Context Window Problem" at NODES AI 2026 (Apr 23, 2026,
[video](https://neo4j.com/videos/nodes-ai-2026-smarter-mcp-servers-using-a-graph-to-solve-the-context-window-problem/)):
a graph-backed tool registry on Neo4j Aura, with usage weights, co-occurrence edges and categories, that ranks the
most relevant tools first and improves with every call. Toolgraph adds prerequisite edges, each with a reason, and the
order to run them in; measures that end to end on real MCP servers against search and all-tools baselines; checks
edges for drift when a tool changes; and keeps agent skills in the same graph.

What Toolgraph adds that the idea doesn't ask for: several builder models vote on each edge and the walk follows the
edges most of them agree on first (the best test row); a failed call followed by a fix becomes a learned edge, kept
apart from the reviewed graph until accepted; a changed tool definition marks its edges stale and fails `contracts.py check --fail-stale`; and a
host that runs only some servers gets chains made only of tools it can call.

## How it uses Relate

| Relate feature | Where | What for |
|---|---|---|
| Embedded single-file store (`relate-db`) | every `.rl`; `relate.connect` | the graph ships and is reviewed as one file |
| Cypher 25 `SEARCH` over a vector and a full-text index, filtered before the `LIMIT` | `toolgraph.search`, `NEIGHBORS` | the main tool; edges similar tools have |
| Quantified path patterns, `UNWIND` + `CALL` subqueries | `toolgraph.walk`, `walk_many`; `serve.ENTRIES` | prerequisites in one walk (edges most builders agree on first, ranked in the same query); the run order computed in the query |
| `SHORTEST` | `contracts.WHY` | why A needs B |
| `COUNT {}` / `EXISTS {}` subqueries, aggregation over run steps | `memory.RELEARN` | learned edges (support, contradictions, history) from agent runs, in one query |
| `UNWIND` + `OPTIONAL MATCH` + `UNION ALL` | `toolgraph.DRIFT` | tool definitions changed, added or removed since the graph was built |
| Graph types with `KEY` constraints | `contracts.GRAPH_TYPE`, `memory.GRAPH_TYPE`, `site/find.js` | Relate refuses malformed tools, edges and walk rules |
| Transactions | `toolgraph.reindex`, `contracts.enrich` / `mine`, `memory.atomic` | multi-statement writes land whole or not at all |
| `relate serve` (MCP `read_cypher`, Bolt), WebAssembly build | `eval/relate_mcp.py`, `site/` | the same graph for an agent, Neo4j Browser and a browser tab |

**Mode: single file, embedded.** Each graph is one `.rl` file that Relate opens inside the Python process
(`relate-db`), with no server to start. Why a single file: the tool graph ships beside the MCP server config and
changes only through review, so one file is one commit (read as text in `demo.edges.txt`) and one thing to copy to
a host, and the MCP server, the
page and `relate serve` (Bolt, MCP) all open the same file read-only (the WASM page loads the same graph from its
export, `site/graph.json`). Not in-memory, because the graph
must persist and be committed (the exact graph behind every number can be inspected); not a directory store, because
nothing writes to it during use (experience memory goes to a separate `<store>.memory.rl`). In-process, the graph part of `find_tools` costs milliseconds (`eval/latency.py`, median
without a key: 3.8 ms on 43 tools, 5.4 ms on 126, 16.9 ms on 1,003; a 4096-dim vector top-20 query 0.8-3.8 ms; rerun 2026-12-04); with
a key, the embedding and the LLM's pick over the network take far longer.

```
(:Tool {name, description, server, schema, def_hash, emb})-[:DEPENDS_ON {kind, required, reason, source, stale, votes}]->(:Tool)
(:Tool)-[:CONSUMES]->(:Type)<-[:PRODUCES]-(:Tool)        typed inputs and outputs, from each tool's JSON Schema
(:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)                  mined from call logs (demo.rl, large.rl: the real-server agent runs)
(:Run)-[:STEP {i, ok, error}]->(:Tool),  (:Tool)-[:LEARNED {support, contra, runs}]->(:Tool)     experience memory,
                                                          derived from the STEP edges by one Cypher query
```

A **graph type** (`ALTER CURRENT GRAPH TYPE`) makes Relate reject bad writes: an edge to a non-tool, an edge
without a kind or a reason, a `required` that isn't a boolean (the walk filters on it), a tool without a server or
description, a vector that isn't a list of floats, a walk rule of the wrong type in `(:Meta)`, two tools with one name
(the name is a key, which also indexes it); `contracts.py check` adds what a type can't say (an unknown kind, two
edges between one pair). The product stores and the memory store carry one (`demo*.rl`, `skills/demo-skills.rl`,
`large.rl`); the benchmark stores in `stores/` are research snapshots without one. Writes that replace several things
at once (re-indexing a tool, the typed inputs, mined edges, a memory run and the edges relearned from it) run as one
**transaction**: a failure halfway leaves the store as it was (tested).

<img src="docs/cypher.png" width="420" alt="The page's Cypher Relate ran for this box for commit my changes to git: three statements on a repeat request (SEARCH, the walk, the details), each with rows and ms">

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

**Why does A need B?** `contracts.py why demo.rl git.git_commit git.git_add` runs
`SHORTEST 1 (a)-[:DEPENDS_ON]->+(b)` and answers "changes must be staged before a commit". More questions as
queries (`contracts.py`, no key): what can consume what this tool returns, what breaks if a tool goes away (blast
radius), which tools change state, cycles that make the graph unsound (a CI gate), edges a two-hop path already
implies. Relate's own MCP server (`relate serve -d demo.rl --mcp stdio --read-only`) gives the agent `read_cypher`
on the same store to ask them itself (`eval/relate_mcp.py`: over it, the same `git_commit` chain as the embedded
store, the same "why", and a write refused).

**The same graph in two more places:** Relate's WebAssembly build loads it under the same graph type and runs `find_tools` as three Cypher queries in the
browser (`site/`, checked to return the same tools, steps and other matches as the Python server on 26 tasks, 2 with a main tool picked from the other matches), and `relate serve`
hands `demo.rl` to Neo4j Browser over Bolt, read-only.

![Neo4j Browser connected to relate serve over Bolt: move_file and its prerequisites](docs/neo4j-browser.png)

## Setup and run

No key: the steps in the judges box at the top. Type a task on the page to see the chain drawn in run order, with
the reason for each edge, the same plan as code, and every Cypher statement Relate ran for it with its rows and time
(the first request also reads the store's settings; three after it: the search, one walk for the chain, the tools' details; a few ms on demo.rl). Without
a key, search uses Relate's full-text index over each tool's name, description and 8 requests an LLM wrote for it at
index time (doc2query); when it's wrong, the next hits are listed (`other_matches`): one click on the page, or
`find_tools(task, main=...)` for an agent ("undo the staging of my files" picks `git_add`; `git_reset` is one click
away). Numbers: [RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording).

Without Python: `site/` runs Relate itself in the browser as WebAssembly (serve the folder with any static server,
e.g. `cd site && python3 -m http.server 8001`). With the [Relate CLI](https://relatedb.ai) (its own binary, not part of the pip package),
`relate serve -d demo.rl --read-only --bolt 7687` opens the graph in Neo4j Browser
([how](docs/details.md#open-the-graph-in-neo4j-browser)).

### Static site

No server, no install for the reader: `.venv/bin/python export_static.py` (Node 18+, `npm ci` in `frontend/` once)
builds `dist-static/`, the landing page and the explorer as plain files; `python3 -m http.server 8066 -d dist-static`,
open http://localhost:8066. Finding the steps for a task, the explorer's tool panel and *why* run in the tab on Relate
WebAssembly over an export of each store, keyless (word search; `test_site.py` checks they answer as `app.py` does).
The recorded runs, the scoreboard and the other data are saved from `app.py` when the site is built; the skill loop and
the drift demo show a recorded run, labelled, with the command that runs them live. About 12 MB (Relate WASM 7.3 MB;
the 1,003-tool store loads only when picked). The hosted link will be added at submission. To publish:
`.github/workflows/pages.yml` builds and deploys it to GitHub Pages on each push to `main` once the repository is public
and Settings > Pages > Source is "GitHub Actions" (until then the job is skipped); or put `dist-static/` on any static
host, e.g. `npx wrangler pages deploy dist-static` (Cloudflare Pages) or drag the folder onto Netlify Drop.

### With a key (optional)

`cp .env.example .env` and put your key in `OPENAI_API_KEY` there (`.env` is git-ignored). Provider: we used
Bulutistan AI's OpenAI-compatible endpoint (`OPENAI_API_BASE=https://api.bulutistan.ai/v1`, the default in
`.env.example`); any OpenAI-compatible provider that serves the two models below works with its own base URL. On plain
OpenAI (`https://api.openai.com/v1`) set `LLM_MODEL` to a chat model it serves (e.g. gpt-4.1-mini; our numbers are
not measured with it); search then stays full-text unless you re-index with an OpenAI embedder. The models: `LLM_MODEL`, gpt-oss-120b in our runs (qwen3.6-35b-a3b as the second agent model), picks
the main tool, answers "no tool in this catalog can do this task", splits requests into actions and builds graphs;
`EMBED_MODEL`, qwen3-embedding-8b, embeds the request for vector search (the committed stores hold its 4096-dim
vectors; with another embedder `find_tools` uses full-text and says so until you re-index). With any provider's key the
LLM picks the main tool among the full-text hits: right on 35 of the 40 held-out requests, up from 25 without a key (36 with vector search)
([RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
Everything above works without a key.

### Give it to your agent

Add to your MCP host (Claude Desktop, Claude Code, Cursor...) with absolute paths. The demo servers run through
`npx` and `uvx` in `/tmp/tg-sandbox` (`mkdir -p /tmp/tg-sandbox && git init /tmp/tg-sandbox`):

```json
{"mcpServers": {"toolgraph": {"command": "/path/to/toolgraph/.venv/bin/python",
  "args": ["/path/to/toolgraph/serve.py", "/path/to/toolgraph/servers.demo.json", "/path/to/toolgraph/demo.rl"]}}}
```

The agent calls `find_tools("commit my changes")`, gets `git_commit` with what it needs first and why, and runs each
tool through `call_tool`, which forwards it to the real server.

**Where each value comes from.** Each chain tool in the `find_tools` answer also lists `feeds`: which earlier step's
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
([RESULTS](RESULTS.md#data-flow-does-feeds-name-the-tool-a-value-came-from-evalfeeds_evalpy-prereg-data-flow)).
`/api/feeds?store=large&task=...` returns the same chain as JSON.
Each server records its runs in `<store>.memory.rl`, which one process holds at a time: give a second host on the
same store `"env": {"TOOLGRAPH_MEMORY": "off"}`.

**Your own servers** (needs an OpenAI-compatible endpoint, see [.env.example](.env.example)):

```bash
cp .env.example .env
.venv/bin/python mcp_tools.py my-servers.json > my-catalog.json    # list the tools of your MCP servers
.venv/bin/python toolgraph.py index my-catalog.json my.rl           # build the graph
.venv/bin/python toolgraph.py refine-checks my.rl                   # required check steps that feed nothing -> optional
.venv/bin/python app.py my.rl                                       # or point serve.py at it
```

Optionally pass a few hand-labelled tools as a third argument (on ToolLinkOS, 20 labels took 46.3% to 59.7%, 61.8% with a second builder model), and
let 20 real requests choose the retrieval mode (`decompose.py choose`). [Full setup](docs/details.md#setup-and-run).

## Where the data lives

| Path | What |
|---|---|
| `demo.rl` | The demo graph (single file): 43 real tools of 5 MCP servers, 79 `DEPENDS_ON` edges with reasons and sources, vectors, full-text index, graph type, call edges mined from real runs |
| `large.rl` | 126 real tools of 15 official MCP servers, built with no labels (the agent runs on real servers) |
| `demo.edges.txt`, `large.edges.txt` | Every `DEPENDS_ON` edge of the two stores as one line (`contracts.py edges`): the diff a reviewer reads; `check.sh` checks they match |
| `skills/demo-skills.rl` | `demo.rl` plus agent skills (SKILL.md) linked to the tools |
| `stores/toollinkos-*.rl` | The ToolLinkOS benchmark graphs behind every Results row (`reproduce.py` opens them) |
| `<store>.memory.rl` | Experience memory: runs, steps, learned edges, skills; created by `serve.py` next to the store, git-ignored |
| `<store>.calls.jsonl` | `serve.py`'s call log (`contracts.py mine` turns it into `CALLED_AFTER`), git-ignored |
| `large1k.rl` | The 1,003-tool graph (single file, 46 MB): 1,003 tools, 2,547 nodes, 6,454 relationships |
| `catalog.*.json`, `servers.*.json` | Tool definitions read from the MCP servers, and how to start the servers |
| `data/`, `results/` | Datasets (ToolLinkOS, MIT), labelled requests; raw agent runs and saved model picks |

Every store and file: [docs/details.md](docs/details.md#where-the-data-lives).

## Results

Measured on [ToolLinkOS](https://github.com/EliasLumer/Graph-RAG-Tool-Fusion-ToolLinkOS): 573 tools, 1569 requests,
labelled with every tool each request needs. The labels are **never shown to the builder**. The method was
pre-registered ([PREREG.md](PREREG.md)), builder changes were chosen on a dev split, and the scores are on 786
held-out requests whose main tool was never seen during that work. The test split was still scored after each
builder version, 14 times in all, every look logged in RESULTS.md, so the later rows are not untouched held-out
numbers.

| All needed tools returned (786 held-out requests) | 10 tools | 15 tools |
|---|---|---|
| Embedding search | 4.6% | 5.0% |
| **Toolgraph**, no labels at all | **46.3%** | **59.2%** |
| **Toolgraph**, plus 20 hand-labelled example tools, two open builder models | **61.8%** | **70.5%** |
| **Toolgraph**, same 20 labels, Claude Opus 5.5 added as a third builder | **63.0%** | **80.0%** |
| **Toolgraph**, four builder graphs, edges most builders agree on first | **66.4%** | **80.0%** |
| Hand-made graph from the benchmark's labels, upper bound | 76.2% | 98.1% |

The 20 labelled tools teach the builder the catalog's conventions (every online tool checks connectivity first).
All rows include the LLM's pick of the main tool, and count all 786 requests. `find_tools` returns up to 15 tools,
because a chain cut off after 10 is still a failed chain. The hop limit of the last two rows (6 and 5) was chosen on
the dev split from a failure analysis (a fix tool one hop past the old limit of 4) and is stored in each graph; at 4
hops they were 63.7 / 77.6 and 66.8 / 76.8 (the hop change came after the fourteenth test look).

Beyond that table (all pre-registered; the runs on real tools check the end state on the real servers):

| Test | Without Toolgraph | With Toolgraph | Read with it |
|---|---|---|---|
| [126 real MCP tools](RESULTS.md#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run): 15 servers, 8 running; 8 tasks x 2 models x 3 | 10 nearest tools 25/48 (wrong end states reported as success); all 126 tools 48/48 at 71k tokens a run | **48/48** at 13.6k tokens, 6.0 turns (all tools: 4.5) | second run, after two fixes partly chosen on these tasks (first: 45/48); in 10 runs the model also called tools directly, which a strict host would refuse |
| [Eight held-out tasks, same 126 tools](RESULTS.md#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks): written before the run, graph and product unchanged; 2 models x 3 | 10 nearest tools 19/48 (misses table names, `git_add`, `git_show`); all 126 tools 43/48 at 87.8k tokens a run (addendum, pre-registered after the other two arms ran) | **45/48** at 17.9k tokens, 0.42 tool errors a run (flat: 2.19; all tools: 0.06) | two misses: the LLM's no-match check wrongly answered "no tool can do this"; the all-tools misses (and one of Toolgraph's) named the memory entities by SKU |
| [1,003 real MCP tools](RESULTS.md#large-real-catalog-third-run-1003-tools-the-catalog-does-not-fit-large_agentpy-1k-prereg-large-real-catalog-third-run): 100 servers, 290k tokens of definitions, same tasks | all tools: the API refuses 48/48; 10 nearest 25/48 at 12.8k | **38/48** (bar: 40, missed) at 28.6k, 8.3 turns | each loss called a look-alike server that wasn't running; post hoc, searching and walking only the running servers: 44/48 at 15.4k (66 tools offered, which would fit); that setting on the 8 held-out tasks, pre-registered: **46/48** at 17.4k. The graph is `large1k.rl` |
| [Two long tasks across four real servers](RESULTS.md#long-tasks-across-four-servers-large_agentpy-long-prereg-long-tasks-across-four-servers): sqlite, filesystem, git and memory, about 12 calls each (a report from the shop database, committed on a new branch, suppliers into memory); 2 models x 3, 30 turns | 10 nearest tools 0/10 (none of them reads the database or writes a file; 2 runs stopped by API timeouts); all 126 tools 3/12 at 446k tokens a run | 2/12 at 122k tokens (bar: 8, missed) | Toolgraph's runs found the tables, wrote the report and filled memory, then lost on git: 5 of 10 misses committed on main, because large.rl has no edge to `git_checkout` and `find_tools` on the whole request leaves it out |
| [The long task again, after learning from the runs](RESULTS.md#long-tasks-does-the-graph-learn-the-missing-step-evallong_learnpy-large_agentpy-long-learned-prereg-long-tasks-does-the-graph-learn-the-missing-step): 466 recorded runs fed to the experience memory, everything it promoted accepted by a fixed rule (no hand edits), then 3 new variants of the long task; 2 models x 3 | Toolgraph on the original graph 3/18 | 1/18 with the learned graph (bar: 4 more than without, missed; not an improvement we claim) | It learned the missing edge (`git_checkout -> git_create_branch`, verified by replay) and the right git skill, but also 61 skills in all, 38 judged wrong and 8 harmful: one distilled from two runs that committed on main came first in find_tools' answers and the agents followed it. A run counts as a success when its last call works, not when the task is done |
| [The long task, learning from done runs only](RESULTS.md#long-tasks-learning-from-done-runs-only-evallong_learnpy-learn2-large_agentpy-long-learned2-prereg-long-tasks-learning-from-done-runs-only): learning again with skills only from runs reported done (`toolgraph/outcome`) and a refusal rule (a step not in the graph, or before a required prerequisite); same 466 runs, same 3 variants, both arms re-run; 2 models x 3 | Toolgraph on large.rl 3/18 | 5/18 with the new learned graph (rule missed: 1 harmful skill left; no improvement claimed) | 46 skills accepted (26 wrong, 1 harmful; before 61, 38, 8), 3 refused. The harmful one came from done runs: chains() drops a main tool's earlier call, so "checkout, add, commit, checkout main" became "commit, then checkout". Main untouched in 18/18 learned runs vs 11/18 |
| [New domains, traps fixed before the runs](RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs): web research, reports from a database, importing web data; 8 tasks on the running servers, the trap rules committed before any run; 2 models x 3 | 10 nearest tools 6/44 (4 incomplete); all 126 tools 36/48 at 164k tokens a run | **47/48** at 32k tokens | Toolgraph ahead of the 10 nearest tools and of all tools (both pre-registered bars met); the all-tools gap is one model: qwen called `sqlite.query`, a tool the server doesn't have, in 11 runs (gpt-oss with all tools 23/24). Runs that fell into a pre-registered trap: 18 / 13 / 9 (the trap bar, 6 fewer, missed); said done when not: 7 of 38 / 1 of 1 / 1 of 12 |
| [Neo4j's own MCP servers on Relate](RESULTS.md#neo4js-mcp-servers-on-relate-evalneo4j_agentpy-prereg-neo4js-mcp-servers-on-relate): mcp-neo4j-cypher, -memory, -data-modeling and Relate's MCP on Relate over Bolt, among the 126 tools (157); 8 tasks checked on the database, traps fixed before the runs; 2 models x 3 | 10 nearest tools 9/47 (1 incomplete); all 157 tools **39/48** at 185k tokens a run | 10/48 at 50k tokens | no claim met: not ahead of the 10 nearest tools, all tools finish more. The builder's optional edges from the Cypher write tools to the data-modeling generators fill every write chain to the 15-tool cap with data-modeling and file tools, and "graph" pulls memory tools; get_neo4j_schema fails on Relate (no APOC), Relate's own get_schema works. Runs in a pre-registered trap 19 / 20 / 14; said done when not: 19 of 38 / 23 of 38 / 9 of 9 |
| [Catalog size against loading every tool](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool): the 8 held-out tasks on 126, 300 and 506 tools (whole distractor servers from the 1,003-tool catalog, same tools in both arms); 2 models x 3 | all tools in the prompt 42/48, 38/45 (3 incomplete), 41/48 at 85k, 322k, 650k tokens a run | 43/48, 45/48, 45/48 at 18k, 24k, 25k (no host filter); 43/48 at 17k with the host's running-servers filter, the realistic setting, the same at every size | bar missed (needed 47 at 506): loading everything does not get worse up to 506 tools here, it gets 26x more expensive; Toolgraph holds |
| Agent test: 200 held-out ToolLinkOS requests, simulated tool results | 10 nearest tools: 5.0-5.5% of chains finished | **67.0%** (qwen3.6-35b), **63.0%** (gpt-oss-120b), with the plan as a code template | finished = main tool and every required prerequisite called; a prerequisite's output reached the later call in 22-27% (graph o5e, 4 hops) |
| [Graph RAG-Tool Fusion](https://arxiv.org/abs/2502.07223)'s metrics, all 1569 requests | the paper's hand-made graph in Neo4j: recall@10 0.943, mAP@10 0.856 | 0.885 / 0.804 from a graph an LLM built from 20 labelled tools | the same hand-made graph through Toolgraph's pipeline: 0.958 / 0.892 |
| Five more benchmarks: ToolSandbox, three TaskBench catalogs, NESTFUL | embedding search | removes 30-67% of its misses | the graph helps where preconditions are hidden (ToolSandbox 40% to 60%); where requests spell out their steps the gain is per-action search, chosen per catalog by 20 labelled requests |
| Skills in the same graph: SkillRet, 6,006 skills, 600-request sample | Completeness@10 54.5 | **67.5** (the request split into actions) | above the best retriever the paper reports; the skill-to-skill edges the LLM wrote hurt (38.8) |

**Said done, was not** ([RESULTS](RESULTS.md#said-done-was-not-final-replies-of-the-recorded-real-server-runs-evalfalse_done_evalpy-prereg-said-done-was-not)): on these real-server runs, given the 10 nearest tools, the agent told the user the task was done in 17 of 67 runs the servers show were not done (16 of the 67 ended with no reply); Toolgraph 3 of 5, all tools 5 of 5, those 8 all on one task where the entities were named by SKU. An LLM judge read the final reply; it agrees with a blind check of 30 replies on 30.

**Verify before done** ([RESULTS](RESULTS.md#verify-before-done-verified_by-edges-evalverify_agentpy-prereg-verify-before-done)): `verify.py` links each state-changing tool to the read-only tool that confirms it (`(:Tool)-[:VERIFIED_BY {reason}]->(:Tool)`, 39 edges on the 126 tools); with `TOOLGRAPH_VERIFY=on`, `find_tools` ends with that tool and the instruction to report done only if it shows the change. Pre-registered, given the 10 nearest tools plus the verify step, runs that said done but were not fell from 12 to 4 and done did not fall (24 -> 32 of 47, first 8 tasks, two models x 3), at +52% tokens; with Toolgraph on the held-out tasks there were too few false claims to measure (0 -> 1, done 45 -> 43), so it stays off by default.

**What 1,003 real tools depend on** ([eval/ecosystem.py](eval/ecosystem.py), Cypher over `large1k-checked.rl`, the 1,003-tool map after the refine-checks pass; LLM-built edges, the 27 the invariants flag left out; [RESULTS](RESULTS.md#what-1003-real-tools-depend-on-evalecosystempy-after-the-fact-descriptive)):
- Hand check of 30 random required steps of the map as built: 7 always needed, 10 sometimes, 13 not needed (8 of them status or sign-in checks): the builder asks for more steps than the servers need.
- The fix, `toolgraph.py refine-checks` (keyless): a required precondition or state-read step whose tool is a status, health, identity or sign-in tool by its name, and feeds nothing, becomes optional; 167 of 691 required steps. Pre-registered on a fresh sample of 40 judged before it ran: it demoted 5 of 14 not needed, 0 of 9 always needed, precision (always / still required) 22.5% -> 25.7%; the bar (9 of 14, 27.5%) **not met**: most of the remaining excess is not a check by name. `large1k.rl` and `large.rl` (would demote 2) stay as measured.
- After the pass, 373 of 1,003 tools need another tool first (before: 469; 126 official-server tools: 36); the longest required run is 6 tools (`chrome-devtools` list_pages to performance_analyze_insight).
- `chrome-devtools.list_pages` has the biggest blast radius (24 tools' required chains); 60 of 100 servers have no edge to another server, and the 89 that cross carry data (coordinates, a time, a file's text, a URL).

Every table, the rejected variants and each test look: [RESULTS.md](RESULTS.md).

## Explainable and governable

Toolgraph is the procedural part of an agent's knowledge layer: which tools, in what order, and why.

- **Explainable.** Every edge has a kind, a one-line reason and its source (first pass, Claude Opus, refine, hand
  label, learned with its runs, or a builder vote), returned with each prerequisite. `contracts.py why` answers "why
  does A need B?" with a `SHORTEST` path; `contracts.py provenance` counts edges by source (demo.rl: 75 Opus, 4 refine).
- **Notices when a tool changes.** Each tool's definition hash is stored at index time. `toolgraph.py drift` marks the
  edges of a changed or removed tool `stale`, `find_tools` flags them, `contracts.py check --fail-stale` exits 1 (a CI gate), and
  `toolgraph.py reindex` rebuilds only the changed tools ([what the page shows](docs/drift.png)). Skills imported over
  MCP get the same treatment through their sha256 digests (below).
- **Governable.** The graph changes through review, never during use: memory is a separate store and a learned edge
  enters the graph only through `memory.py accept`. `demo.edges.txt` / `large.edges.txt` list every edge as a line,
  and `check.sh` fails when a store and its list differ, so a pull request shows a readable diff. The graph type rejects
  malformed writes, `contracts.py check` gates cycles and edges without reasons, state-changing tools are marked from
  MCP annotations, `TOOLGRAPH_GATE=block` refuses calls whose prerequisites haven't run, and every call is logged.
- **Invariants in Cypher.** `contracts.py check --invariants <store.rl>` runs six graph invariants, one Cypher query each,
  printed with its violating rows: no required cycle, a cross-server edge only as a parameter edge backed by a
  PRODUCES/CONSUMES pair, a reason and a known source and kind on every edge, no reason that says "after" its own tool.
  `check.sh` pins each store's violations ([RESULTS](RESULTS.md)) and a mutation test checks that each bad edge is caught.
- **Measured.** The results follow a pre-registered protocol; RESULTS.md logs every look at a test split.

**Impact report for MCP server authors.** Before releasing a change to a server, compare its old and new tool
definitions against the graph; it exits 1 when a required edge breaks, so it can run in the server's CI. The
example renames `git_add`'s `files` to `paths` and removes `git_diff_staged` (keyless, read-only):

```
$ .venv/bin/python toolgraph.py impact demo.rl data/git-tools.json data/git-tools.changed.json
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

### Guard and scope, replayed on the recorded runs

Two opt-in fences in `serve.py`, both off by default:

- **Guard** (`TOOLGRAPH_GATE=block`): `call_tool` refuses a tool whose required prerequisites haven't run, naming them.
- **Scope** (`TOOLGRAPH_SCOPE=plan`): once `find_tools` has answered, `call_tool` and `run_code` refuse any tool outside
  that answer (the chain plus its candidates, 15 tools of 126 or of 1,003) and say how to widen it: call `find_tools`
  again for the new task.

`audit_runs.py` (keyless, pre-registered, in `check.sh`) replays all 365 recorded real-server runs call by call
through the same graph logic ([RESULTS](RESULTS.md#the-gate-and-the-scope-on-the-recorded-real-server-runs-audit_runspy-prereg-offline-audit-of-the-recorded-real-server-runs)):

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
whole loop live. [Details](docs/details.md#skills-over-mcp-and-shell-agents).

## Experience memory

The MCP server keeps a second Relate store, `<store>.memory.rl`, with every session as a run. When a tool fails,
other tools run, and the tool then succeeds, those tools get credit for "T needs X first"; a later run where T
succeeds without X counts against it. An edge is promoted after 2 runs, or after 1 if replaying the pair in a
throwaway sandbox of the same servers confirms it. Promoted edges show up in `find_tools`, the gate and the
recovery hint, with the runs as provenance; contradicted edges get `invalidated_at` and stay as history, so
`memory.py asof <store> <run>` reads back what the memory believed at any earlier run.
`memory.py review` lists them and `memory.py accept` writes one into the authored graph, never automatically.

**See it learn, in a minute, keyless** (needs `uvx` for the git server): `.venv/bin/python learn_demo.py` deletes one true edge from a copy of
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
([an example](results/learned-skills/git-branch-then-git-create-branch-then-git-checkout/SKILL.md)).

Two pre-registered trials on the real servers learned true edges (`add_observations -> create_entities` in all six
streams of the second), but neither met its rule for fewer errors on both models, so no effect is claimed.
[How it works](docs/details.md#experience-memory-the-graph-learns-from-failed-calls),
[the trials](RESULTS.md#experience-memory-trials-memory_evalpy-memory_eval2py).

## The graph writes its own skills

One agent stumbles once; the graph writes the lesson down as a skill; the next agent gets it right the first time.
`.venv/bin/python skill_loop_demo.py` does the whole loop on the real git MCP server, keyless, in about 5 seconds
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
calling the skill's name as a tool) ([RESULTS](RESULTS.md#cross-model-skill-transfer-evalskill_transferpy-prereg-cross-model-skill-transfer)).

## Limitations

- ToolLinkOS was built so that prerequisites are semantically far from the request, which favours graphs, and its
  tools are fictional, so the agent test uses simulated results. On five other benchmarks the gain is smaller.
- **No-match answer (with a key).** `find_tools` answers "no tool in this catalog can do this task" when the LLM's
  main-tool pick finds none among the search hits: 7 of 8 off-catalog requests on each of demo.rl and large.rl,
  wrongly 1 of 24 and 2 of 32 in-catalog ones (`eval/nomatch.py`), and wrongly twice on the held-out tasks. The
  answer names the five nearest tools, so an agent can still ask for one with `main=...`.
- **Without a key, search matches words.**
  - Main tool right 25 of 40 times (35 with any key); the right one among the five shown 34 of 40, one click or
    `find_tools(task, main=...)` away ("remember that Bob works at Acme" lists no memory write tool). Five dev
    trials to do better without a key were rejected ([RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
  - Misses on demo.rl: "undo my last commit" gets the commit chain, "git commit" `git_branch`, "save a note that
    Alice prefers dark mode" `memory.delete_observations`; a request with two actions gets only the first one's chain.
    On large.rl some real tasks land on the wrong server: the 126-tool results need a key.
  - `weak_match` (under a fifth of the request's words shared) flags 7 of 8 off-catalog requests on each store and
    10 of 15 near-catalog ones ("Make deploy.sh executable"), and wrongly 1 of 24 and 7 of 54 in-catalog ones (the
    sets the threshold was set on). The page then draws nothing and asks which tool, if any; an agent is told to ask
    the user. An unflagged pick that deletes or overwrites data gets `confirm`. `call_tool` blocks neither.
- The builder can over-link. On real servers a cross-server edge should be kept only if the other tool produces one of
  the inputs (an LLM check at build time); `contracts.py check --invariants` finds those that slipped through (1 on
  large.rl, `git_log -> list_allowed_directories`; 18 of 108 on large1k.rl). Every edge carries its reason and is one
  Cypher `DELETE` away.
- A hand-made graph still scores higher (76.2% vs 66.4% with 10 tools, 98.1% vs 80.0% with 15), mostly on optional dependencies (the weather before
  booking a table, today's date when a request says "tomorrow").
- On real catalogs that still fit in the prompt (43 and 126 tools), loading every tool finishes as many tasks as
  Toolgraph; Toolgraph's advantage there is about 3x (43 tools) to 5x (126 tools) fewer prompt tokens, and over search, more finished tasks. Failed
  calls go both ways: fewer than all tools on the first eight tasks (9 vs 16), more on the held-out ones (20 vs 3,
  in 7.4 turns a run vs 5.5). On 1,003 tools nothing else can be loaded, but Toolgraph finished 38 of 48, under its
  pre-registered 40: in a big catalog, servers that do almost the same thing compete. `find_tools` now searches
  and walks only the servers the host runs (44 of 48, post hoc, with 66 tools offered: few enough to load them all;
  46 of 48 on the held-out tasks, pre-registered),
  and a graph built from 1,003 tools misses edges the 126-tool graph has (`sqlite.write_query` got none).

## More

- [docs/details.md](docs/details.md): the graph model and every query, the call loop (recovery hint, gate, plan
  check), experience memory, code mode with a real run, the in-browser page, Neo4j Browser, full setup, files and
  stores.
- [RESULTS.md](RESULTS.md) and [PREREG.md](PREREG.md): every number, and the rule each was held to before the look.
- [eval/](eval): every evaluation script (run from the repo root); `experiments/`: rejected dev-split trials.

**Built with** [Relate](https://relatedb.ai) 1.5.0 (embedded Python, vector and full-text indexes, graph types,
Cypher 25 `SEARCH`, `SHORTEST` and quantified path patterns, `relate serve` with MCP and Bolt, `@relate/relate-wasm` 1.5.0); the ToolLinkOS dataset (MIT, Lumer
et al. 2025); the official MCP reference servers; cytoscape.js. LLMs: gpt-oss-120b, qwen3.6-35b-a3b and
qwen3-embedding-8b through an OpenAI-compatible API, Claude Opus 5.5 through the Claude Code CLI. The code was
written with Claude Code, under my direction and review, during the contest period (Nov 11 to Dec 11, 2026); no
earlier code was reused.

MIT license.
