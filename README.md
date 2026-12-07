# Toolgraph

More and more products ship an MCP server, and our agents have to use them. Many hosts and gateways put every tool of
every connected server in the prompt: connect git, GitHub, Slack, a database and a browser and the agent reads
hundreds of tool definitions before every step. You pay for those tokens on every turn, and accuracy drops: with all 126 tools in
the prompt, qwen called `sqlite.query`, a tool that does not exist, until its turns ran out.
Searching the tool descriptions instead, as frontier clients such as Claude Code and the Codex CLI now do by default,
saves the tokens but misses the tools a task needs first: to reply in a Slack thread you first need the message's
`ts`; to insert a row you first need the table's real columns. And no search knows which tool fails on your setup.

**Toolgraph sits between your agent and your MCP servers and keeps their tools as a graph in Neo4j Relate: each tool
knows what has to run before it and which tool's result fills its arguments. The agent asks for a task and gets the
few tools it needs, in run order, each with its reason.** It runs on your machine: Relate is embedded (no database
server), `toolgraph init` reads the MCP config you already have, and its search works without an API key.

<!-- HOSTED PAGE: at submission, replace "[Live page (local, 60 s)](#try-it-in-60-seconds-no-key)" below with "[Live page](<GitHub Pages URL>)". -->
<!-- TODO(video): when the video is uploaded, add " · **[Video (2 min)](<YouTube URL>)**" after the live page link. -->
**[Live page (local, 60 s)](#try-it-in-60-seconds-no-key)** · **[For judges](JUDGES.md)** ·
**[Results](RESULTS.md)** · **[Pre-registration](PREREG.md)** · [In depth](docs/features.md)

![The recorded Graph Mug runs on the page, opening on the end frame, then replayed: with the 10 nearest tools the agent skips list_tables, a step the store marks required, makes a new table, inserts the mug there and says it added it; with Toolgraph it asks find_tools once, lists the tables, reads the schema and inserts into the shop's real table](docs/demo.gif)

**Measured on real MCP servers:**

- **[Open models, new domains, 126 tools](RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs):** Toolgraph finished 47/48 tasks (95% interval 89.1-99.6%[^wilson]),
  every tool in the prompt 36/48 (61.2-85.1%), the 10 nearest tools by search 6/44 (6.4-26.7%), at 5.1x fewer
  prompt tokens than every tool. The gap is one model: gpt-oss finished 23/24 either way.
- <!-- CODEX RUN 6, BEGIN: pooled numbers, 2 reps, 32 runs (16 per arm). Every Codex number in this file is in this bullet; to drop the claim, delete this whole bullet, through the END marker. -->
  **[A frontier client, the Codex CLI, on 8 new Neo4j
  tasks](RESULTS.md#codex-client-ab-run-6-a-frontier-client-on-8-new-neo4j-tasks-evalcodex_agent506py-run6-prereg-codex-client-ab-run-6)
  (537 tools from 59 servers, 32 runs):** Codex alone called the two Neo4j MCP tools the graph records as failing on
  Relate 12 times, in 7 of 16 runs (`get_neo4j_schema`: Relate has no APOC; `write_neo4j_cypher` refuses `CREATE
  INDEX` and `CREATE CONSTRAINT`); with Toolgraph in front, 0, at 38% fewer input tokens (103,113 vs 165,118 a run;
  uncached 10,385 vs 18,086, 43% fewer). Same accuracy, 16/16 either way, with fewer failed calls in all (0.88 vs 1.12
  a run), 35 s vs 38 s a run. The client was unmodified: gpt-5.6-sol in Codex's own harness, which already defers MCP
  tools behind its own search. Toolgraph ran keyless, with no model call. A smarter model still cannot know in advance
  which tool fails on your database: the graph measured it once and keeps it. Output tokens were 19% higher; earlier
  Codex runs, before the store knew the Neo4j tools, did not win (same link).
  <!-- CODEX RUN 6, END -->
- **[Held-out tasks, 126 tools](RESULTS.md#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks):** 45/48 at 17.9k prompt tokens a run, against 43/48 at 87.8k for every
  tool (4.9x fewer; the all-tools arm was added after the other two).
- **[506 tools](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool):** 45/48 at 25.4k tokens against 41/48 at 650k (26x fewer; the pre-registered +6 bar was
  missed by 2).
- **[AppWorld, which APIs a task needs](RESULTS.md#appworld-trials-the-graphs-tools-as-functions-dev-split-exploratory-prereg-appworld-trial) (457 APIs):** FEEDS edges take recall@20 from 0.47 to 0.77, about
  what AppWorld's own LLM API predictor reaches (0.675-0.791), with one LLM call that picks only the main tool (on the dev tasks FEEDS was built on). [Details](#outside-benchmarks-in-detail).
- **[MCPMark's own harness](RESULTS.md#mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server-evalmcpmark_officialpy-prereg-mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server):** 32/102 with Toolgraph against a mean of 34 for the plain server, the
  pre-registered "matches"; its first run found three product bugs, fixed ([below](#outside-benchmarks-in-detail)).

**Where it falls short:** where a benchmark's own agent setup already picks the tools ([AppWorld end to end](RESULTS.md#appworld-stage-2-457-apis-multi-app-tasks-appworlds-own-agent-setup-and-evaluator-evalappworld_agentpy-prereg-appworld-stage-2),
57/120 vs 70/120; [BFCL](RESULTS.md#bfcl-multi-turn-base-an-external-benchmark-its-simulators-its-checker-evalbfcl_agentpy-prereg-bfcl-multi-turn-base-an-external-benchmark-its-simulators-and-its-checker), 66/300 vs 136 for the 10 nearest tools), and on Neo4j's MCP servers, where loading
every tool won the first two runs (39 vs 10, 37 vs 18) before fix v2 (36 vs 33). **Use it when** the catalog is too
big or too costly to load; with one server whose tools fit, or a session that starts signed in, loading the tools
does as well.

The agent runs above use two open models (gpt-oss-120b, qwen3.6-35b-a3b), and gpt-5.6-sol in the Codex CLI for the
frontier-client run; each scored run's rule was written before it
([PREREG.md](PREREG.md)). More results (held-out tasks, catalog size, Neo4j's MCP servers, 1,003 tools) are under
[Results](#results). `./check.sh` re-checks the agent-run numbers keyless from the committed logs and stores; AppWorld's
are committed as counts only, because its data rule keeps the catalog and store out of git.
[^wilson]: Wilson score interval, z = 1.96: center (k + z²/2) / (n + z²), half-width z / (n + z²) ·
    sqrt(k(n - k)/n + z²/4). `python3 -c "from math import sqrt; z=1.96; f=lambda k,n: ((k+z*z/2-z*sqrt(k*(n-k)/n+z*z/4))/(n+z*z), (k+z*z/2+z*sqrt(k*(n-k)/n+z*z/4))/(n+z*z)); print([f(*x) for x in ((47,48),(36,48),(6,44))])"`.
    It treats each run as independent; runs of the same task are correlated, so a task-level interval would be wider.

## Try it in 60 seconds, no key

```bash
git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py      # open http://127.0.0.1:8000 (another port: app.py 8011; a store too: app.py stores/demo.rl 8011)
```

- **The landing page.** Type a task (try "Reply to the latest message in a Slack thread"): its steps light up on the
  126-tool graph in run order, each with its reason, with the Cypher Relate ran. Below: recorded runs replayed call by
  call (10 nearest tools vs Toolgraph), every run scored, where it works by domain, and two live demos: *Run it live*
  (the graph writes a skill from a failed run on the real git MCP server, under 10 seconds, needs `uvx`) and *Change git_add
  upstream* (its edges turn stale and the check exits 1).
- **The graph:** http://127.0.0.1:8000/explorer. Every tool of a store (126, 43, 43 with 18 skills, 1,003, or Neo4j's
  157 after fix v2) grouped by server; click a tool for what it needs first and what needs it (kind, required, reason,
  source, stale), describe a task to light its steps, ask why one tool needs another (a shortest path), each with its
  Cypher.
- `./check.sh` (about 2.5 minutes, a progress line per stage; needs `uvx` from [uv](https://docs.astral.sh/uv/), e.g. `pip install uv`, Node 18+ and
  network the first time): every number re-checked.

Without a key, search matches words: the main tool is right 25 of 40 times on our wordings, among the five shown 34 of
40 (one click); with a key an LLM picks (35-36 of 40). No Python at all: the [static site](#static-site).

## Use case

"What's Apple's stock price?" Search finds `get_stock_price`. But that tool needs a ticker (`get_stock_ticker`) and a
working connection (`get_wifi_status`), and neither sounds like the request, so they are never loaded. The agent
fails or guesses. In a pick test on ToolLinkOS (573 fictional tools, nothing run), models shown all 573 tools and
asked which ones a request needs named the main tool and skipped its prerequisites (their picks held every needed tool
2-5% of the time, on a 300-request sample). On real MCP servers, loading every tool finishes about as many tasks as
Toolgraph; there the difference is cost: the 573 definitions take 60,554 tokens, the 15 tools Toolgraph returns 942 on
average (`eval/tokens.py`), and on the real-server task sets our open-model harness used about 5x to 26x fewer prompt tokens with Toolgraph
(MCPMark's long runs: 22% fewer on average).

Same model, same request, 126 real MCP tools, real servers: *"Add a product called 'Graph Mug' that costs 12.5 to the
shop database."* Given the 10 nearest tools, the agent made a new `products` table, wrote the mug there and said it
had added it; `items` was unchanged. Given `find_tools`, it listed the tables, read the schema and inserted into
`items` ([both runs](results/coldopen/), replayed by `./check.sh`; [side by side](docs/results-table.md#the-cold-open-and-the-real-server-summary)).

Who has this problem: **MCP gateways and hosts** choosing which tools to expose per request; **agent frameworks**
whose tool search returns tools similar to the request, not the ones a call depends on; **platform teams with hundreds
of internal tools**, where "create ticket" needs "get project id" and "check permissions" first, and nobody wrote that
down.

## How it works

![How Toolgraph works: 1. your MCP servers (1,003 real tools), 2. the map of what each tool needs first, stored in Neo4j Relate, 3. your agent asks once and gets the steps in order; the map learns from mistakes and notices when a tool changes](docs/how-it-works.svg)

1. **Build.** An LLM reads each tool definition (any MCP server) and writes `DEPENDS_ON` edges into a Relate store,
   each with a kind (parameter, precondition, state read, fix), a one-line reason and its source.
2. **Serve.** One MCP server gives the agent `find_tools` and `call_tool` in place of every tool of every server.
   `find_tools(task)` finds the main tool, walks its prerequisites and returns them in run steps; `call_tool`
   forwards each call to the real server and warns before a call whose prerequisites haven't run.
3. **Learn.** A second Relate store records every run; failed-then-fixed calls become learned edges and chains that
   worked become skills, entering the graph only through review. A changed tool definition marks its edges stale.
   More (code mode, `feeds`, the impact report, Skills over MCP, mcpfs): [docs/features.md](docs/features.md).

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

```
(:Tool {name, description, server, schema, def_hash, emb})-[:DEPENDS_ON {kind, required, reason, source, stale, votes}]->(:Tool)
(:Tool)-[:CONSUMES]->(:Type)<-[:PRODUCES]-(:Tool)   (:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)   typed I/O; mined from call logs
(:Tool)-[:FEEDS {from_field, to_param, why, rank}]->(:Tool)   which result field fills which argument (gaps.py feeds)
(:Run)-[:STEP {i, ok, error}]->(:Tool)   (:Tool)-[:LEARNED {support, contra, runs}]->(:Tool)   experience memory (own store)
```

**Search, then traverse,** in one store: `SEARCH` over the vector index (full-text without a key), then a quantified
path walk; each store keeps its walk rule in a `(:Meta)` node (this one is the four-builder benchmark store's first):

```cypher
MATCH (c:Tool) SEARCH c IN (VECTOR INDEX tool_emb FOR $q LIMIT 20)  // candidates for the main tool (an LLM picks one),
      SCORE AS score WHERE c.server IN $running                     // only servers the host runs, before the LIMIT

MATCH p = (t:Tool {name: $main})                                    // its prerequisites, nearest first,
      (()-[r:DEPENDS_ON WHERE r.votes >= 3]->()){1,5} (d:Tool)      // over edges at least 3 of 4 builders agree on
WHERE d <> t
RETURN d.name, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC
```

A **graph type** makes Relate reject bad writes; six invariants are one Cypher query each; `contracts.py why stores/demo.rl
git.git_commit git.git_add` runs `SHORTEST` ("changes must be staged before a commit"). More queries and latency:
[docs/features.md](docs/features.md#more-on-how-toolgraph-uses-relate), [docs/details.md](docs/details.md#how-it-uses-relate).

**Mode: single file, embedded.** Each graph is one `.rl` file that Relate opens inside the Python process
(`relate-db`), with no server to start. Why: the tool graph ships beside the MCP server config and changes only through
review, so one file is one commit (read as text in `stores/demo.edges.txt`) and one thing to copy to a host; the MCP server,
the page and `relate serve` (Bolt, MCP) open the same file read-only. Not in-memory, because the graph behind every
number must persist and be committed; not a directory, because nothing writes to it during use (experience memory goes
to a separate `<store>.memory.rl`). `relate serve -d stores/demo.rl --read-only --bolt 7687` ([Relate CLI](https://relatedb.ai))
opens it in Neo4j Browser ([how, with a screenshot](docs/details.md#open-the-graph-in-neo4j-browser)).

## Setup and run

Needs Python 3.10+. **Without a key:** the [60-second steps](#try-it-in-60-seconds-no-key) above cover the page, the
explorer, the MCP server (full-text search in Relate), `reproduce.py` and `./check.sh`. Every command:
[docs/details.md](docs/details.md#setup-and-run).

**With a key (optional):** `cp .env.example .env` and put your key in `OPENAI_API_KEY` (`.env` is git-ignored).
Provider: we used Bulutistan AI's OpenAI-compatible endpoint (`OPENAI_API_BASE=https://api.bulutistan.ai/v1`, as in
`.env.example`); any OpenAI-compatible provider that serves the two models works with its own base URL. `LLM_MODEL`
(gpt-oss-120b; qwen3.6-35b-a3b as the second agent model) picks the main tool, answers "no tool in this catalog can do
this task", splits requests into actions and builds graphs; `EMBED_MODEL` (qwen3-embedding-8b) embeds the request
(the committed stores hold its 4096-dim vectors; another embedder falls back to full-text until you re-index). On
plain OpenAI set `LLM_MODEL` to a chat model it serves (e.g. gpt-4.1-mini; our numbers are not measured with it). With
a key the main tool is right on 35 of 40 held-out requests, up from 25 (36 with vector search) ([RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).

### Static site

No server, no install for the reader: `.venv/bin/python scripts/export_static.py` (Node 18+, `npm ci` in `frontend/` once)
builds `dist-static/`; `python3 -m http.server 8066 -d dist-static`, open http://localhost:8066. A task's steps, the
explorer's tool panel and *why* run in the tab on Relate WebAssembly, keyless; the live demos show recorded runs,
labelled. The explorer's Neo4j tab is local only (it reads `stores/neo4j3.rl` through app.py). The hosted link will be added at submission ([publishing](docs/features.md#static-site-build-and-publish)).

## Use it with your own agent

One command (needs [uv](https://docs.astral.sh/uv/)):
`uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init` (in a clone: `.venv/bin/python init.py`).
It finds your MCP config (Claude Code, Claude Desktop, Cursor, VS Code; or `--config PATH`), asks each server for its
tools, builds `~/.toolgraph/<name>.rl` and, as a dry run, prints the one `toolgraph` entry that would replace your
servers (`--write` backs the file up, then writes it; `--undo` restores it). Keyless, a tool that matches one of the
126 in `large.rl` keeps its edges; others are found by words until a key lets the LLM build their edges
([in full](docs/features.md#toolgraph-init-in-full)).

Or by hand, in your MCP host (Claude Desktop, Claude Code, Cursor...) with absolute paths; the demo servers run through
`npx` and `uvx` in `/tmp/tg-sandbox` (`mkdir -p /tmp/tg-sandbox && git init /tmp/tg-sandbox`):

```json
{"mcpServers": {"toolgraph": {"command": "/path/to/toolgraph/.venv/bin/python",
  "args": ["/path/to/toolgraph/serve.py", "/path/to/toolgraph/catalogs/servers.demo.json", "/path/to/toolgraph/stores/demo.rl"]}}}
```

The agent calls `find_tools("commit my changes")`, gets `git_commit` with what it needs first and why, and runs each
tool through `call_tool`. For your own servers (needs a key), four commands list their tools, build the graph and
serve it: [docs/features.md](docs/features.md#a-graph-for-your-own-servers).

Data graph (off by default, not measured yet: PREREG "The data graph"). `TOOLGRAPH_DATA=on` keeps the data the tools
return as graph data (datasets and fields, tables and columns, files and lines) and adds one line to a call's result:
the rows an UPDATE or DELETE changed ("matched 0 rows" with the values the column holds), or "did you mean" for a column
or table name the database does not have as written. No new tool. `toolgraph data add <file-or-dir>` loads CSV, JSON,
JSONL and text files into the same graph with no MCP server (`--store PATH`, default `~/.toolgraph/data.rl`); serve
with `TOOLGRAPH_DATA_STORE=<path>` and find_tools' answer lists their fields ([datagraph.py](datagraph.py)).

FEEDS (off by default, dev numbers only: [AppWorld notes](docs/appworld-dev-notes.md)). `gaps.py feeds` adds
`(:Tool)-[:FEEDS {from_field, to_param}]->(:Tool)` edges from the tools' input and result schemas; with
`TOOLGRAPH_FEEDS=on` find_tools adds each required argument's source to the chain and shows one line per argument,
e.g. `access_token: from spotify.login -> access_token` ([how](docs/features.md#where-each-value-comes-from)).

## Where the data lives

| Path | What |
|---|---|
| `stores/demo.rl` | The demo graph (single file): 43 real tools of 5 MCP servers, 79 `DEPENDS_ON` edges with reasons and sources, vectors, full-text index, graph type, call edges mined from real runs |
| `stores/large.rl` | 126 real tools of 15 official MCP servers, built with no labels (the agent runs on real servers) |
| `stores/large1k.rl` | The 1,003-tool graph (single file, 46 MB): 1,003 tools, 2,547 nodes, 6,611 relationships (157 of them `VERIFIED_BY`) |
| `stores/large1k-checked.rl`, `stores/neo4j.rl` | The 1,003-tool map after the refine-checks pass; `large.rl` plus Neo4j's MCP servers (157 tools; the store of the first two Neo4j runs) |
| `stores/neo4j3.rl` | `neo4j.rl` after Neo4j fix v2 (the `gaps.py` passes and three `(:Meta)` settings): the store behind 36/48, and the explorer's Neo4j tab |
| `stores/large1k-neo4j.rl`, `stores/large1k-neo4j2.rl` | `large1k.rl` plus Neo4j's and Relate's 31 tools (Codex run 5); then plus `neo4j3.rl`'s edges for them and the measured facts (`eval/codex_agent506.py store6`; Codex run 6) |
| `stores/bfcl.rl` | BFCL multi-turn's tools as a graph (the BFCL runs) |
| `stores/mcpmark.rl` | `large.rl` plus MCPMark's servers, reindexed, no hand edges (133 tools; the MCPMark runs) |
| `stores/demo.edges.txt`, `stores/large.edges.txt` | Every `DEPENDS_ON` edge of the two stores as one line (`contracts.py edges`): the diff a reviewer reads; `check.sh` checks they match (`stores/*.verified.txt`: the same for `VERIFIED_BY`) |
| `skills/demo-skills.rl` | `demo.rl` plus agent skills (SKILL.md) linked to the tools |
| `stores/toollinkos-*.rl` | The ToolLinkOS benchmark graphs behind every Results row (`reproduce.py` opens them) |
| `<store>.memory.rl`, `<store>.calls.jsonl` | Experience memory (runs, steps, learned edges, skills) and the call log, created by `serve.py` next to the store, git-ignored |
| `catalogs/` (`catalog.*.json`, `servers.*.json`), `data/`, `results/` | Tool definitions and how to start the servers; datasets (ToolLinkOS, MIT) and labelled requests; raw agent runs and saved model picks |

All in single-file mode (above); every store and file: [docs/details.md](docs/details.md#where-the-data-lives). The
commands also take a bare name (`app.py demo.rl`, `serve.py servers.demo.json demo.rl`) and look it up in `stores/` and
`catalogs/`. Code: the product modules at the root, `eval/` (experiments and their scorers), `tests/`, `demos/` (the
scripted live demos), `scripts/` (site exports), `frontend/` (the page's source).

## Results

On [ToolLinkOS](https://github.com/EliasLumer/Graph-RAG-Tool-Fusion-ToolLinkOS) (573 tools, labels never shown to the
builder, 786 held-out requests; the test split was scored 14 times during the work, each look logged), the 15 tools
returned hold every tool the request needs: embedding search 5.0%, Toolgraph with no labels 59.2%, the best graph
(20 hand-labelled example tools, four builder models) 80.0%, a hand-made graph 98.1% (`reproduce.py`). On real MCP servers, 2 models x 3 runs per task, done of all runs:

| Test (pre-registered) | 10 nearest tools | All tools in the prompt | Toolgraph |
|---|---|---|---|
| [8 held-out tasks, 126 tools](RESULTS.md#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks) | 19/48 | 43/48 at 87.8k tokens | **45/48** at 17.9k |
| [New domains, 126 tools](RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs) | 6/44 | 36/48 at 164k | **47/48** at 32k |
| [Catalog size: 126 / 300 / 506 tools](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool) | | 42/48, 38/45, 41/48 at 85k-650k | 43/48, 45/48, 45/48 at 18-25k (bar missed) |
| [1,003 tools, running servers only](RESULTS.md#large-real-catalog-held-out-tasks-on-1003-tools-large_agentpy-v3-1k-host-prereg-held-out-tasks-on-1003-tools-running-servers-only) | incomplete (API timeouts after 29 of 48 runs) | the API refuses the prompt | **46/48** at 17.4k |
| [Long tasks, four servers](RESULTS.md#long-tasks-across-four-servers-large_agentpy-long-prereg-long-tasks-across-four-servers) | 0/10 | 3/12 at 446k | 2/12 at 122k (bar missed) |
| [Neo4j's MCP servers on Relate, 157 tools](RESULTS.md#neo4js-mcp-servers-on-relate-evalneo4j_agentpy-prereg-neo4js-mcp-servers-on-relate) | 9/47 | **39/48** at 185k | 10/48 at 50k (no claim met) |
| [Neo4j's MCP servers after the fix, 8 new tasks](RESULTS.md#neo4js-mcp-servers-on-relate-after-the-fix-evalneo4j2_agentpy-prereg-neo4js-mcp-servers-on-relate-after-the-fix) | 9/48 | **37/48** at 190k | 18/48 at 28k (no claim met) |
| [Neo4j's MCP servers, fix v2, 8 new tasks](RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2) | 9/48 | 33/48 at 183k | **36/48** at 31k |
| [MCPMark (outside benchmark), 51 tasks, 133 tools, 2 models x 1](RESULTS.md#mcpmark-an-external-benchmark-its-tasks-its-checks-evalmcpmark_agentpy-prereg-mcpmark-an-external-benchmark-its-tasks-and-its-checks) | 29/101 | **36/101** at 815k | **36/101** at 639k |
| [BFCL multi-turn base (outside benchmark), 150 tasks, 128 tools, 2 models x 1](RESULTS.md#bfcl-multi-turn-base-an-external-benchmark-its-simulators-its-checker-evalbfcl_agentpy-prereg-bfcl-multi-turn-base-an-external-benchmark-its-simulators-and-its-checker) | 136/300 at 19.8k | **183/300** at 168.9k | 66/300 at 79.8k (no claim met) |

Against a benchmark's own agent setup: in MCPMark's own harness, plain server 40 and 28 of 102 (two runs), Toolgraph in
front 32 after the fixes (first run 32 vs 40); on AppWorld (60 test tasks x 2 models), AppWorld's predictor setup 70/120,
Toolgraph + FEEDS 57/120.

Every row, the first-run numbers, said-done-when-not, verify-before-done and what 1,003 real tools depend on:
[docs/results-table.md](docs/results-table.md); every number with its rule: [RESULTS.md](RESULTS.md); every script:
[eval/](eval) (rejected dev-split trials in `experiments/`).


### Outside benchmarks in detail

- **[AppWorld, which APIs a task needs](RESULTS.md#appworld-trials-the-graphs-tools-as-functions-dev-split-exploratory-prereg-appworld-trial).**
  A FEEDS edge says which field of which tool's result fills an argument (`access_token: from spotify.login ->
  access_token`; off by default, `TOOLGRAPH_FEEDS=on`). Share of each task's required APIs among the 20 tools returned (recall@20): embedding search 0.40,
  Toolgraph 0.47, Toolgraph with FEEDS **0.77**; tasks with every required API in the 20: 0, 0, **16 of 57**.
  AppWorld's API predictor (one LLM call with AppWorld's prompt and 3 demos, about 7 tools) reaches 0.675 with
  gpt-oss and 0.791 with qwen. Toolgraph's one LLM call only picks the main tool; the
  rest comes from search and graph walks. With no LLM call at all (full-text search, no key): 0.815, 10 of 57 complete.
  FEEDS was built on these dev tasks ([notes](docs/appworld-dev-notes.md), `results/appworld-stage1.json`, PREREG
  "AppWorld trial").
- **[MCPMark's own harness](RESULTS.md#mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server-evalmcpmark_officialpy-prereg-mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server)**
  (its pipeline, prompts, defaults and `verify.py` checks, 51 tasks x 2 models; only the MCP server command changed):
  with Toolgraph in front of the task's server, 32/102 passed against a mean of 34 for the plain server (two runs, 40
  and 28), the pre-registered "matches". The first run lost, 32 to 40; its logs found the bugs below.

**Product bugs the official harness found, fixed before the re-run:**

- A host that called a tool by its own name (`execute_sql`) was refused: 236 calls in 48 runs. Those calls now route
  like `call_tool` ([7d0a498](https://github.com/yigitcankzl/toolgraph/commit/7d0a498)).
- Code mode was on by default: 61 of 102 runs wrote one unchecked `run_code` script with guessed column names. It is
  now opt-in, `TOOLGRAPH_CODE=on` ([7d0a498](https://github.com/yigitcankzl/toolgraph/commit/7d0a498)).
- `call_tool` took its arguments as a nested object, and gpt-oss runs ended on tool-call JSON MCPMark could not parse.
  The arguments now sit next to the tool name ([ecbc3eb](https://github.com/yigitcankzl/toolgraph/commit/ecbc3eb)).
- With these fixes: runs ending on unparsable JSON 27 -> 3, `run_code`/`plan_code` calls 480 -> 0, tool errors per
  run 3.74 -> 0.60.

## The graph writes its own skills

One agent stumbles once, the graph writes the lesson down as a skill, the next agent gets it right the first time.
`.venv/bin/python demos/skill_loop_demo.py` (keyless, under 10 seconds, needs `uvx`; scripted calls, real git MCP server, memory
and graph): `git_checkout` fails before `git_create_branch`; the memory writes `(:Skill)-[:USES {i}]->(:Tool)`,
`DISTILLED_FROM` its runs, with an `(:AntiPattern)` `GROUNDED_IN` the failed call; exported as a SKILL.md, accepted
and served over Skills over MCP, it leads the next agent to 0 failed calls
([step by step](docs/features.md#the-graph-writes-its-own-skills), with the SKILL.md and the Cypher that traces it).
[Across models](RESULTS.md#cross-model-skill-transfer-evalskill_transferpy-prereg-cross-model-skill-transfer), following
skills learned from gpt-oss's runs, qwen's failed calls per task fell from 0.67 to 0.04 (24/24 done both ways); the
other direction made more failed calls at first (0.50 -> 2.29), then 0.50 -> 0.00 after a fix.

## Limitations

- **Where the catalog fits in the prompt, loading every tool finishes about as many tasks** (43 and 126 tools);
  there, in our open-model harness, Toolgraph uses 3.7x to 5.3x fewer prompt tokens (4.9x on the held-out tasks; 26x at 506 tools) and finishes more than search. At 506 tools its bar was still missed
  ([catalog size](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool)).
- **Other bars missed:** 1,003 tools without the running-servers filter, 38/48 vs 40 ([1,003 tools](RESULTS.md#large-real-catalog-third-run-1003-tools-the-catalog-does-not-fit-large_agentpy-1k-prereg-large-real-catalog-third-run));
  long tasks, 2/12 vs 8, with no edge to `git_checkout` ([long tasks](RESULTS.md#long-tasks-across-four-servers-large_agentpy-long-prereg-long-tasks-across-four-servers));
  learning from those runs, 1/18 and then 5/18 vs 3/18 without, with harmful skills accepted (8, then 1) ([learning](RESULTS.md#long-tasks-learning-from-done-runs-only-evallong_learnpy-learn2-large_agentpy-long-learned2-prereg-long-tasks-learning-from-done-runs-only));
  the trap bar in new domains ([new domains](RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs)).
- **Neo4j's own MCP servers (157 tools): the first two runs lost to loading every tool,** 10/48 and then 18/48
  against 39/48 and 37/48, no claim met ([first](RESULTS.md#neo4js-mcp-servers-on-relate-evalneo4j_agentpy-prereg-neo4js-mcp-servers-on-relate),
  [after the fix](RESULTS.md#neo4js-mcp-servers-on-relate-after-the-fix-evalneo4j2_agentpy-prereg-neo4js-mcp-servers-on-relate-after-the-fix)).
  Fix v2 (general builder passes in `gaps.py`: what each server works on, a schema step for tools that take a query,
  the same write on another server as an alternative; three store settings; no new hand edges) was measured on 8 new
  tasks written after it: Toolgraph 36/48, all tools 33/48, 10 nearest 9/48, at 30.8k vs 183.4k prompt tokens a run
  ([fix v2](RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2)).
  The +3 is all gpt-oss (15 vs 12; qwen 21 vs 21); the fix was designed on the earlier tasks' logs and the new tasks
  are the same kinds on the same servers; the pick between Neo4j's memory and the database still went wrong on 5 of 6
  first answers for one task. The Neo4j runs served the store with `relate serve` from the Relate 1.4.0 CLI; the rest
  of the project uses 1.5.0.
- **MCPMark: one repetition, a small margin** ([MCPMark](RESULTS.md#mcpmark-an-external-benchmark-its-tasks-its-checks-evalmcpmark_agentpy-prereg-mcpmark-an-external-benchmark-its-tasks-and-its-checks)):
  Toolgraph ties all tools (36/101) and is 7 ahead of the 10 nearest (29/101), mostly on filesystem (19 vs 13; postgres
  17 vs 16), and most tasks differ by one run of two. Mean prompt tokens only 22% under all tools' (639k vs 815k; long
  runs resend their history). 3 runs incomplete (one per arm); in 66 of the 101 Toolgraph runs the model called tools
  directly, not through `call_tool` (the tolerant harness ran them; a strict host would refuse them); 18 of the 51
  tasks no arm passed.
- **AppWorld end to end: 57/120 against AppWorld's predictor setup's 70/120** (60 `test_normal` tasks x 2 models,
  AppWorld's evaluator; the pre-registered "more tasks" and "matches" both missed, at 1.9x the prompt tokens)
  ([stage 2](RESULTS.md#appworld-stage-2-457-apis-multi-app-tasks-appworlds-own-agent-setup-and-evaluator-evalappworld_agentpy-prereg-appworld-stage-2)).
  Two dev trials that gave the graph's tools to the model as functions reached 11/24 against 18/24 and did not meet
  their go rule ([trials](RESULTS.md#appworld-trials-the-graphs-tools-as-functions-dev-split-exploratory-prereg-appworld-trial)).
  The retrieval result above is on the dev tasks FEEDS was built on.
- **BFCL multi-turn base: 66/300 against 136 for the 10 nearest tools and 183 for all tools**, all three claims missed:
  93 runs left a turn without a call, and the builder's required login steps add logins to sessions BFCL starts signed
  in, which its state check counts as mismatches ([BFCL](RESULTS.md#bfcl-multi-turn-base-an-external-benchmark-its-simulators-its-checker-evalbfcl_agentpy-prereg-bfcl-multi-turn-base-an-external-benchmark-its-simulators-and-its-checker)).
- **MCPMark's own harness: the first run lost, 32/102 against 40** ("hurts" met); after the three fixes Toolgraph
  matched (32 against a plain mean of 34), and the plain server itself moved 12 runs between two identical runs, so k=1
  separates only gaps of about 10 or more ([official harness](RESULTS.md#mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server-evalmcpmark_officialpy-prereg-mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server)).
- **Neo4j's `get_neo4j_schema` (mcp-neo4j-cypher 0.6.0) needs APOC and fails on Relate** (1.4.0 CLI), and its `write_neo4j_cypher`
  refuses `CREATE CONSTRAINT` (the tool's own query-type check); Relate's own MCP `get_schema` and `write_cypher` work.
- **The builder asks for more steps than needed:** 13 of 30 random required steps checked by hand were not needed, and
  the keyless fix missed its bar ([1,003 tools' dependencies](RESULTS.md#what-1003-real-tools-depend-on-evalecosystempy-after-the-fact-descriptive));
  it can over-link across servers (the invariants flag 1 edge on large.rl, 18 of 108 on large1k.rl); `find_tools`
  leaves the edges the invariants flag out of its steps.
- **Off by default:** the guard's firing does not predict a failed run, and the scope fence would have refused a
  successful call in 153 of 288 done runs ([audit](RESULTS.md#the-gate-and-the-scope-on-the-recorded-real-server-runs-audit_runspy-prereg-offline-audit-of-the-recorded-real-server-runs));
  verify-before-done met its bar with the 10 nearest tools, but with Toolgraph false claims were too few to measure ([verify](RESULTS.md#verify-before-done-verified_by-edges-evalverify_agentpy-prereg-verify-before-done)).
  Hybrid auto mode (`TOOLGRAPH_MODE=auto`: when the catalog fits, every tool is listed with its required steps in its
  description, and a call to a tool name that doesn't exist runs the nearest real tool) missed its bar (+4) by one run:
  all tools (re-run) 45/48 -> all tools plus the graph 48/48 on the held-out tasks, 36 vs 36 on Neo4j's; the gain
  came from those redirects, not the hints ([hybrid](RESULTS.md#hybrid-auto-mode-all-tools-plus-the-graph-evalhybrid_agentpy-prereg-hybrid-auto-mode)).
- **Not claimed:** the experience-memory trials ([trials](RESULTS.md#experience-memory-trials-memory_evalpy-memory_eval2py)); `feeds` is a hint, the value an agent passed
  was in the named tool's output 14 of 61 times ([data flow](RESULTS.md#data-flow-does-feeds-name-the-tool-a-value-came-from-evalfeeds_evalpy-prereg-data-flow)).
- **Without a key, search matches words** (main tool right 25 of 40; on large.rl some tasks land on the wrong server,
  so the 126-tool results need a key; when few words match, another server's tool scores close, a tool of the same
  server names the request's verb, or only the verb matches, the answer says so, numbers no steps and lists each
  server's top three search hits, write tools first for a write request; these flags were set after the fact and miss
  6 of the 26 wrong picks on demo.rl's requests (7 of 28 before the post-hoc fixes of Dec 6) ([keyless quality](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording))); with a key the no-match answer wrongly fired twice on the held-out tasks ([keyless](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
- **ToolLinkOS favours graphs** (prerequisites far from the request, fictional tools); on five other benchmarks the
  gain is smaller, a hand-made graph still scores higher (98.1% vs 80.0%), and its test split was looked at 14 times.

Every detail: [docs/results-table.md](docs/results-table.md#limitations-in-full).

## Prior work

A graph of tools is not new. Each entry below was checked against its own page; what Toolgraph does differently is
argument-level FEEDS edges with reasons, an answer in run order, and a store you open in Relate, measured end to end on
real MCP servers against search and all-tools baselines.

- **Tool Graph Retriever** ([arXiv 2508.05152](https://arxiv.org/abs/2508.05152), Aug 2025): trains a discriminator
  to find dependencies between tools (dataset TDI300K), builds a tool dependency graph and folds it into the tool
  embeddings by graph convolution for retrieval. Toolgraph keeps the edges as queryable data with a kind, a reason and
  a source, and walks them at request time.
- **Graph RAG-Tool Fusion** ([arXiv 2502.07223](https://arxiv.org/abs/2502.07223), Feb 2025): vector retrieval plus a
  traversal of a predefined tool knowledge graph to add each tool's dependencies; it introduced ToolLinkOS, the
  benchmark we use. On its metrics (all 1,569 requests) the paper's graph, built from the labels, scores recall@10
  0.943; Toolgraph's LLM-built graph from 20 labelled tools 0.885 ([RESULTS](RESULTS.md#the-benchmark-papers-own-metrics-fair_evalpy-no-key)).
- **Agent-as-a-Graph** ([arXiv 2511.18194](https://arxiv.org/abs/2511.18194), Nov 2025): tools and their parent agents
  as nodes of a knowledge graph; vector search, weighted reciprocal rank fusion, then a traversal from tools to agents,
  evaluated on LiveMCPBench. Its edges link a tool to its agent; Toolgraph's link a tool to the tools it needs first.
- **SAP, knowledge graph for MCP tool discovery** ([CEUR Vol-4321, paper 8](https://ceur-ws.org/Vol-4321/paper_8.pdf),
  GENAIK-NORA 2026): an RDF graph from an ontology of MCP tools, servers, capabilities and parameters (required and
  optional inputs as relations), used to filter tools on MCP-Atlas; under tool overload it raised GPT-5's coverage from
  0.478 to 0.542. Toolgraph adds tool-to-tool steps and the field-to-argument data flow, and returns them in run order.
- **Anthropic's Tool Search Tool** ([docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool)):
  regex or BM25 search over tool names, descriptions and arguments, with `defer_loading` (also for MCP toolsets);
  it returns the matching tools, 5 by default. That is the shape of our search baseline; Toolgraph adds the steps the
  matched tool depends on.
- **Stacklok ToolHive MCP Optimizer** ([docs](https://docs.stacklok.com/toolhive/guides-vmcp/optimizer)): the same
  two-tool proxy shape as ours (`find_tool`, `call_tool`), with hybrid full-text (SQLite FTS5) and embedding search,
  8 matches by default. Its documentation describes no edges between tools.
- **skillgraph-mcp** ([pkg.go.dev](https://pkg.go.dev/github.com/jrodeiro5/skillgraph-mcp)): an MCP gateway with a
  capability relationship graph (typed relations between servers or tools, set in `mcp.json` or inferred at startup)
  and a `plan_workflow` tool that returns a recommended path of execution; the graph lives in files. The closest
  open-source analogue of run-order output; Toolgraph's relations are per argument, each with its reason, in a graph
  database, and measured on agent runs.

On Neo4j itself: Jonathan Giffard presented "Smarter MCP Servers: Using a Graph to Solve the Context Window Problem" at
NODES AI 2026 ([video](https://neo4j.com/videos/nodes-ai-2026-smarter-mcp-servers-using-a-graph-to-solve-the-context-window-problem/), Apr 23, 2026):
a graph-backed tool registry on Neo4j Aura with usage weights, co-occurrence edges and categories that ranks the most
relevant tools first and improves with every call. Toolgraph builds Michael Hunger's [Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md)
idea for Relate ("with tools as nodes, selection, sequencing, parallelism, and code-mode composition become queries";
[how each part maps](docs/features.md#the-idea-tools-as-graphs)), and adds drift checks when a tool changes and agent
skills in the same graph. Another project on Relate, [Praveen23-kk/toolgraph](https://github.com/Praveen23-kk/toolgraph),
routes tools with `SHORTEST` over their inputs and outputs; what Toolgraph adds there is the measured agent runs on real
MCP servers.

## Built with, AI tools and third parties

[Relate](https://relatedb.ai) 1.5.0 (embedded Python, vector and full-text indexes, graph types, Cypher 25 `SEARCH`,
`SHORTEST` and quantified path patterns, `relate serve` with MCP and Bolt, `@relate/relate-wasm` 1.5.0, Apache-2.0); the Neo4j MCP runs used the Relate 1.4.0 CLI.
Data: the ToolLinkOS dataset (MIT, Lumer et al. 2025); ToolSandbox, TaskBench, NESTFUL and SkillRet for the other
benchmarks; 18 Apache-2.0 skills from [anthropics/skills](https://github.com/anthropics/skills). Servers: the official
MCP reference servers, Neo4j's MCP servers, and the third-party servers of the 1,003-tool catalog (sources and
licenses in `data/catalog-1k-sources.md`). Page: React and Vite (`frontend/`), cytoscape.js (the older `site/` page).
LLMs: gpt-oss-120b, qwen3.6-35b-a3b and qwen3-embedding-8b through an OpenAI-compatible API, Claude Opus 5.5 through
the Claude Code CLI (a graph builder); the Codex CLI as an MCP client in the frontier-client runs. The code was written with Claude Code, under my direction and review, during
the contest period (Nov 11 to Dec 11, 2026); no earlier code was reused.

## License

MIT ([LICENSE](LICENSE)).
