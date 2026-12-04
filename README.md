# Toolgraph

[![check](https://github.com/yigitcankzl/toolgraph/actions/workflows/check.yml/badge.svg)](https://github.com/yigitcankzl/toolgraph/actions/workflows/check.yml)

**Agents find the right tool, then skip the tools it needs first. Toolgraph stores tool dependencies as a graph
in Relate, so asking for a task returns the tool for it plus every lookup, check and login that has to run
before it, in run order, with the reason for each.**

Same model, same request, 126 real MCP tools, real servers: *"Add a product called 'Graph Mug' that costs 12.5 to the
shop database."* ([both runs, verbatim](results/coldopen/); with a key; `eval/replay_coldopen.py` replays their calls
on the real sqlite server without one and checks the database)

| Given the 10 nearest tools (embedding search) | Given Toolgraph's `find_tools` |
|---|---|
| `create_table` (a new table, `products`) | `find_tools` -> step 1 `list_tables`, `read_query`; step 2 `create_table`; main `write_query` |
| `write_query` -> 1 row | `list_tables` -> items, notes |
| replies "I've successfully added the 'Graph Mug' product to the shop database" | `read_query` -> `items (sku TEXT PRIMARY KEY, label, cost)` |
| | `write_query` -> 1 row |
| **shop.db: `items` unchanged; the mug sits in the new `products` table** | **shop.db: `items` has `('GRAPH-MUG-001', 'Graph Mug', 12.5)`** |

Over all 48 pre-registered runs: 25 of 48 vs 48 of 48 (all 126 tools in the prompt also gets 48, at 5.3x the
tokens). On a 573-tool benchmark, held-out requests: the 15 tools embedding search returns hold every tool the request
needs 5% of the time, the 15 Toolgraph returns 59-80% ([Results](#results)). Connected context makes the agent more
reliable.

> **For judges, 2 minutes, no key:** `git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph &&
> python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`, then
> `.venv/bin/python app.py demo.rl` (open http://127.0.0.1:8000, or pass a port: `app.py demo.rl 8077`; try "commit my changes to git", click an arrow in the graph to see why that tool is needed) and
> `.venv/bin/python reproduce.py` (the Results table from the committed graphs, about 10 s). The agent runs need a
> key to re-run; their committed logs are re-scored keyless in CI (`eval/large_agent.py score v2`). The graph and every
> query live in one embedded Relate store; [How it uses Relate](#how-it-uses-relate) shows the Cypher.

![Toolgraph page: the chain found for "commit my changes to git" in run order, each reason tagged with the edge's source, and why git_commit needs git_add (a SHORTEST path query)](docs/page.png)

## Use case

"What's Apple's stock price?" Search finds `get_stock_price`. But that tool needs a ticker (`get_stock_ticker`) and a
working connection (`get_wifi_status`), and neither sounds like the request, so they are never loaded. The agent
fails or guesses. Loading the whole catalog doesn't fix it: shown all 573 tools and asked which ones a request needs,
models name the main tool and skip its prerequisites (their picks hold every needed tool 2-5% of the time, on a 300-request sample). And it costs context: the 573 definitions take 60,554 tokens, the 15
tools Toolgraph returns take 942.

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
2. **Serve.** An MCP server gives the agent `find_tools` and `call_tool` in place of every tool of every server.
   `find_tools(task)` runs vector (or full-text) search for the main tool, then a `DEPENDS_ON` traversal for its
   prerequisites, and returns them in steps: tools in the same step can run in parallel, the main tool runs last.
   `plan_code` compiles the same subgraph into a Python program, `run_code` runs it against the real servers.
3. **Guard and learn.** `call_tool` warns before a call whose prerequisites haven't run, and when a call fails it
   says what the graph says should have run first. It also accepts the names and argument types models actually send (host prefixes,
   a bare tool name, a list sent as JSON text), and never guesses between two tools. A second Relate store records every run and learns new
   prerequisites from fail -> fix sequences (experience memory, below).

## How it uses Relate

**Mode: single file, embedded.** Each graph is one `.rl` file that Relate opens inside the Python process
(`relate-db`), with no server to start. Why a single file: the tool graph ships beside the MCP server config and
changes only through review, so one file is one commit (read as text in `demo.edges.txt`) and one thing to copy to
a host, and the MCP server, the
page, `relate serve` (Bolt, MCP) and the WASM page all open the same file read-only. Not in-memory, because the graph
must persist and be committed (the exact graph behind every number can be inspected); not a directory store, because
nothing writes to it during use (experience memory goes to a separate `<store>.memory.rl`). In-process, the graph part of `find_tools` costs milliseconds (`eval/latency.py`, median
without a key: 1.9 ms on 43 tools, 4.6 ms on 126, 13.9 ms on 1,003; a 4096-dim vector top-20 query 0.6-3.3 ms); with
a key, the embedding and the LLM's pick over the network take far longer.

```
(:Tool {name, description, server, schema, def_hash, emb})-[:DEPENDS_ON {kind, required, reason, source, stale, votes}]->(:Tool)
(:Tool)-[:CONSUMES]->(:Type)<-[:PRODUCES]-(:Tool)        typed inputs and outputs, from each tool's JSON Schema
(:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)                  mined from call logs (demo.rl, large.rl: the real-server agent runs)
(:Run)-[:STEP {i, ok, error}]->(:Tool),  (:Tool)-[:LEARNED {support, contra, runs}]->(:Tool)     experience memory
```

A **graph type** (`ALTER CURRENT GRAPH TYPE`) makes Relate reject bad writes: an edge to a non-tool, an edge
without a kind or a reason, a `required` that isn't a boolean (the walk filters on it), two tools with one name (the
name is a key, which also indexes it). The product stores carry it
(`demo*.rl`, `skills/demo-skills.rl`, `large.rl`); the benchmark stores in `stores/` are research snapshots without one.

<img src="docs/cypher.png" width="420" alt="The page's Cypher Relate ran for this box for commit my changes to git: three statements (SEARCH, the walk, the details), each with rows and ms">

**Search, then traverse,** in one store (vector index `tool_emb`, full-text index `tool_text`, both read with the
Cypher 25 `SEARCH` clause, in `demo.rl` and `large.rl`; the benchmark stores re-score saved embedding rankings instead). The traversal is the one the benchmark
store `stores/toollinkos-o5v4.rl` runs first; its rule then adds the edges fewer builders agreed on. Each store sets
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

**The same graph in two more places:** Relate's WebAssembly build runs `find_tools` as three Cypher queries in the
browser (`site/`, checked to return the same tools and steps as the Python server on 24 tasks), and `relate serve`
hands `demo.rl` to Neo4j Browser over Bolt, read-only.

![Neo4j Browser connected to relate serve over Bolt: move_file and its prerequisites](docs/neo4j-browser.png)

## Setup and run

No key, two minutes:

```bash
git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py demo.rl     # the graph page: http://127.0.0.1:8000
.venv/bin/python reproduce.py       # the Results table above, from the committed stores (about 10 s)
```

Type a task on the page ("commit my changes", "merge a branch") to see the chain drawn in run order, with the reason
for each edge, the same plan as code, and every Cypher statement Relate ran for it with its rows and time (after the
first request has read the store's settings, three: the search, one walk for the chain, the tools' details; a few ms
on demo.rl). Without a key, search uses Relate's full-text index over each tool's name,
description and 8 requests an LLM wrote for it at index time (doc2query): on 80 requests written blind, the right
main tool comes first 25 of 40 times on the held-out half, up from 13 ([RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).

Without Python: `site/` runs Relate itself in the browser as WebAssembly (serve the folder with any static server,
e.g. `cd site && python3 -m http.server 8001`). With the [Relate CLI](https://relatedb.ai) (its own binary, not part of the pip package),
`relate serve -d demo.rl --read-only --bolt 7687` opens the graph in Neo4j Browser
([how](docs/details.md#open-the-graph-in-neo4j-browser)).

### With a key (optional)

`cp .env.example .env` and set `OPENAI_API_BASE` and `OPENAI_API_KEY` there (any OpenAI-compatible provider; `.env`
is git-ignored). The models: `LLM_MODEL`, gpt-oss-120b in our runs (qwen3.6-35b-a3b as the second agent model), picks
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
Each server records its runs in `<store>.memory.rl`, which one process holds at a time: give a second host on the
same store `"env": {"TOOLGRAPH_MEMORY": "off"}`.

**Your own servers** (needs an OpenAI-compatible endpoint, see [.env.example](.env.example)):

```bash
cp .env.example .env
.venv/bin/python mcp_tools.py my-servers.json > my-catalog.json    # list the tools of your MCP servers
.venv/bin/python toolgraph.py index my-catalog.json my.rl           # build the graph
.venv/bin/python app.py my.rl                                       # or point serve.py at it
```

Optionally pass a few hand-labelled tools as a third argument (on ToolLinkOS, 20 labels took 46.3% to 61.8%), and
let 20 real requests choose the retrieval mode (`decompose.py choose`). [Full setup](docs/details.md#setup-and-run).

## Where the data lives

| Path | What |
|---|---|
| `demo.rl` | The demo graph (single file): 43 real tools of 5 MCP servers, 79 `DEPENDS_ON` edges with reasons and sources, vectors, full-text index, graph type, call edges mined from real runs |
| `large.rl` | 126 real tools of 15 official MCP servers, built with no labels (the agent runs on real servers) |
| `demo.edges.txt`, `large.edges.txt` | Every `DEPENDS_ON` edge of the two stores as one line (`contracts.py edges`): the diff a reviewer reads; CI checks they match |
| `skills/demo-skills.rl` | `demo.rl` plus agent skills (SKILL.md) linked to the tools |
| `stores/toollinkos-*.rl` | The ToolLinkOS benchmark graphs behind every Results row (`reproduce.py` opens them) |
| `<store>.memory.rl` | Experience memory: runs, steps, learned edges, skills; created by `serve.py` next to the store, git-ignored |
| `<store>.calls.jsonl` | `serve.py`'s call log (`contracts.py mine` turns it into `CALLED_AFTER`), git-ignored |
| `large1k.rl` | The 1,003-tool graph, 208 MB: on the `large1k` branch as five parts |
| `catalog.*.json`, `servers.*.json` | Tool definitions read from the MCP servers, and how to start the servers |
| `data/`, `results/` | Datasets (ToolLinkOS, MIT), labelled requests; raw agent runs and saved model picks |

Every store and file: [docs/details.md](docs/details.md#where-the-data-lives).

## Results

Measured on [ToolLinkOS](https://github.com/EliasLumer/Graph-RAG-Tool-Fusion-ToolLinkOS): 573 tools, 1569 requests,
labelled with every tool each request needs. The labels are **never shown to the builder**. The method was
pre-registered ([PREREG.md](PREREG.md)), builder changes were chosen on a dev split, and the scores are on 786
held-out requests whose main tool was never seen during that work.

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
hops they were 63.7 / 77.6 and 66.8 / 76.8.

- **Against the paper that made the benchmark.** [Graph RAG-Tool Fusion](https://arxiv.org/abs/2502.07223)
  retrieves the same way (vector search, then a walk over a dependency graph in Neo4j) but over the **hand-made**
  graph. On its metrics (all 1569 requests), its graph gets recall@10 0.943 / mAP@10 0.856; Toolgraph's graph, built
  by an LLM from 20 labelled tools, gets 0.885 / 0.804, without the hand labelling (the paper's own numbers; the
  hand-made graph run through Toolgraph's pipeline scores 0.958 / 0.892).
- **Agent test.** 200 held-out requests, a real tool-calling loop, simulated tool results, same model in every arm:
  with the 10 nearest tools the agent finishes 5.0-5.5% of chains; with Toolgraph's 15 tools and its plan as a code
  template, 67.0% (qwen3.6-35b) and 63.0% (gpt-oss-120b). A chain counts as finished when the main tool and every
  required prerequisite were called; the simulated results never fail, and a prerequisite's output reached the later
  call's arguments in only 22-27% of chains (RESULTS.md). (Graph o5e at its earlier 4-hop setting.)
- **Five more benchmarks** (Apple's ToolSandbox, three TaskBench catalogs, IBM's NESTFUL): Toolgraph removes 30-67%
  of embedding search's misses. The graph alone helps where preconditions are hidden (ToolSandbox: 40% to 60%); on
  the four catalogs whose requests spell out their steps it is flat or worse, and the gain comes from splitting the
  request into actions and finding a tool for each. 20 labelled requests choose the mode per catalog
  (on multimedia and NESTFUL they chose per-action search with no graph).
- **Skills in the same graph.** Agent skills (SKILL.md files) sit next to the tools, linked by `USES` and
  `REQUIRES`, so one walk returns the skill and the tools its job needs. On SkillRet (6,006 skills), splitting the
  request into actions lifts Completeness@10 from 54.5 to 67.5 on a 600-request sample, above the best off-the-shelf retriever the paper
  reports on its full test set.
  The skill-to-skill edges the LLM wrote hurt on both skill benchmarks (SkillRet: 54.5 to 38.8); we report that as
  measured.
- **On 126 real tools** (`large.rl`: definitions from 15 official MCP servers, 8 of them running; 8 tasks, 2 models, 3 repeats,
  success checked on the real state afterwards, pre-registered): with the 10 nearest tools the agent finishes 25 of 48
  runs, often claiming success on a wrong end state (it creates a new table instead of using the existing one). With
  Toolgraph (and a key) it finishes 48 of 48, and so does loading all 126 tools, at 5.3x Toolgraph's prompt tokens
  (71k vs 13.6k per run); Toolgraph takes more turns (6.0 vs 4.5). This is a second run, after two fixes partly chosen
  on these tasks (the first got 45/48), and in 10 of the 48 Toolgraph runs the model also called tools directly, which
  a strict MCP host would refuse
  ([RESULTS.md](RESULTS.md#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run)).
- **On 1,003 real tools, more than any model's context** (the 126 plus 85 third-party servers, 290k tokens of
  definitions; pre-registered before the graph was built): with every tool in the prompt the API refuses all 48 runs;
  with the 10 nearest tools the agent finishes 25 of 48; with Toolgraph, 38 of 48 (qwen 23/24, gpt-oss 15/24). That
  misses the pre-registered bar of 40 by 2, at 2.2x flat's prompt tokens (28.6k vs 12.8k per run, 8.3 vs 4.4 turns).
  Only 8 of the 100 servers run in the test, and each of the 10 lost runs called a look-alike that isn't running
  (`postgres-mcp-server` for the sqlite shop, `git-mcp` for `git`). After that run, `find_tools` searches only the
  servers the host runs (`servers.json`), in the search and in the walk; rerun post hoc, 44 of 48 at 15.4k tokens
  (1.2x flat), 3 of the 4 losses a graph miss (`write_query` with no prerequisites). The 208 MB graph is on the `large1k` branch
  ([RESULTS.md](RESULTS.md#large-real-catalog-third-run-1003-tools-the-catalog-does-not-fit-large_agentpy-1k-prereg-large-real-catalog-third-run)).

Every table, the rejected variants and each test look: [RESULTS.md](RESULTS.md).

## Explainable and governable

Toolgraph is the procedural part of an agent's knowledge layer: which tools, in what order, and why.

- **Explainable.** Every edge carries a kind, a one-line reason and its source (the builder model's first pass,
  Claude Opus, the refine pass, a hand label, a learned edge with its runs, or a vote across builder graphs), and
  `find_tools` returns them with each prerequisite. `contracts.py why` answers "why does A need B?" with a `SHORTEST`
  path, and `contracts.py provenance` counts the graph by source (demo.rl: 75 edges from Opus, 4 from refine).
- **Notices when a tool changes.** Indexing stores a hash of each tool definition. `toolgraph.py drift` marks the
  edges of a changed or removed tool `stale`; `find_tools` flags them, `contracts.py check --fail-stale` fails CI,
  and `toolgraph.py reindex` rebuilds only the changed tools ([what the page shows](docs/drift.png)).
- **Governable.** The graph is a committed file that changes through review, never during use: memory goes to a
  separate store, and a learned edge reaches the graph only through `memory.py accept`. The `.rl` file is binary, so
  `demo.edges.txt` and `large.edges.txt` list every edge as a line with its reason, and CI fails when a store and its
  list differ: a pull request that changes the graph shows a readable diff. A graph type makes
  Relate reject malformed writes, `contracts.py check` is a CI gate for cycles and edges without reasons, tools that
  change state are marked from MCP annotations, `TOOLGRAPH_GATE=block` refuses calls whose prerequisites haven't
  run, and every call is logged.
- **Measured.** The benchmark results below follow a pre-registered protocol on held-out requests.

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

**Successful chains become skills.** A chain of calls that did a task in two or more runs becomes a skill candidate,
`(:Skill)-[:USES {i}]->(:Tool)` with `DISTILLED_FROM` edges to its runs, and the failures on the way become
anti-patterns `GROUNDED_IN` the run they came from. `memory.py export-skill` writes it as a SKILL.md ("Don't call
`git_checkout` before `git_create_branch`: it failed with 'Ref did not resolve'"), `memory.py accept-skill` puts it
into the graph, and `find_tools` returns it next to the tools. On the real servers, 12 agent runs gave 4 candidates
([an example](results/learned-skills/git-branch-then-git-create-branch-then-git-checkout/SKILL.md)).

Two pre-registered trials on the real servers learned true edges (`add_observations -> create_entities` in all six
streams of the second), but neither met its rule for fewer errors on both models, so no effect is claimed.
[How it works](docs/details.md#experience-memory-the-graph-learns-from-failed-calls),
[the trials](RESULTS.md#experience-memory-trials-memory_evalpy-memory_eval2py).

## The idea: tools as graphs

Toolgraph builds Michael Hunger's
[Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md) idea for Relate: "with
tools as nodes, selection, sequencing, parallelism, and code-mode composition become queries".

| The idea asks for | In Toolgraph |
|---|---|
| Selection: hybrid search for recall, dependency traversal for precision | `find_tools`: vector search for the main tool (full-text without a key; fusing the two lowered the main tool's rank on the dev split, [RESULTS](RESULTS.md#hybrid-search-for-the-main-tool-hybrid_evalpy-no-key-dev-split-only-rejected)), then a `DEPENDS_ON` traversal |
| Sequencing: the plan subgraph's topological order is the execution order | each returned tool has a `step`, its longest path of prerequisites inside the chain, computed by the query that returns the tools (server and WASM page alike); the main tool is last |
| Parallelism: independent branches are independent calls | tools with the same step run together (a thread pool in code mode) |
| Composition for code mode: the subgraph compiles to a program | `plan_code` turns the subgraph into Python, `run_code` runs it on the real servers |
| The tool registry ships as a file beside the MCP server | each graph is one `.rl` file, opened embedded by the MCP server |
| Typed input/output contracts, "which tools can consume what I have" | `(:Type)` with `CONSUMES` / `PRODUCES`, `contracts.py next` |
| Call-sequence edges mined from traces; a tool-author view | `CALLED_AFTER` and recurring `(:Chain)`s from call logs (in demo.rl, from 1,056 calls of the real-server runs: `fetch` was called before `write_file` 18 times with no edge between them), `contracts.py learned`, `hot` and `author` |
| An eval against flat description retrieval, honest numbers first | pre-registered dev/test protocol on ToolLinkOS and five more benchmarks |

The idea starts from typed schemas and traces. Toolgraph's main edges come from an LLM reading the definitions,
because most "needs X first" relations (log in, check connectivity, read the current value) are not visible in the
types; the typed contracts and the call log sit next to them.

What Toolgraph adds that the idea doesn't ask for: several builder models vote on each edge and the walk follows the
edges most of them agree on first (the best test row); a failed call followed by a fix becomes a learned edge, kept
apart from the reviewed graph until accepted; a changed tool definition marks its edges stale and fails CI; and a
host that runs only some servers gets chains made only of tools it can call.

## Limitations

- ToolLinkOS was built so that prerequisites are semantically far from the request, which favours graphs, and its
  tools are fictional, so the agent test uses simulated results. On five other benchmarks the gain is smaller.
- With a key, `find_tools` answers "no tool in this catalog can do this task" when the LLM's main-tool pick finds
  none among the search hits: 7 of 8 off-catalog requests on each of demo.rl and large.rl, and wrongly on 1 of 24 and
  2 of 32 in-catalog ones (`eval/nomatch.py`, results/no-match.json). Without a key search matches words, so an off-catalog
  request still gets the closest-sounding chain, and on large.rl even some real tasks land on the wrong server: the
  126-tool results need a key. Keyless, the main tool is flagged `weak_match` when it shares under a fifth of the
  request's words (7 of 8 off-catalog requests on each store; wrongly 1 of 24 and 7 of 54 in-catalog ones, the same
  sets the threshold was set on); the chain is still returned. Keyless misses on demo.rl: "undo my last commit"
  gets the commit chain, "git commit" `git_branch`, "save a note that Alice prefers dark mode"
  `memory.delete_observations` (a weak match on a tool that changes state tells the agent to ask the user first;
  `call_tool` doesn't block it), and a request with two actions gets only the first one's chain. Any key fixes most:
  the LLM's pick is right on 35 of 40 held-out requests. Three dev trials to do better without a key were rejected
  ([RESULTS](RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
- The builder can over-link. On real servers a cross-server edge is kept only if the other tool produces one of the
  inputs; every edge carries its reason and is one Cypher `DELETE` away.
- A hand-made graph still scores higher (76.2% vs 66.4% with 10 tools, 98.1% vs 80.0% with 15), mostly on optional dependencies (the weather before
  booking a table, today's date when a request says "tomorrow").
- On real catalogs that still fit in the prompt (43 and 126 tools), loading every tool finishes as many tasks as
  Toolgraph; Toolgraph's advantage there is 4-5x fewer prompt tokens and fewer failed calls, and over search, more
  finished tasks. On 1,003 tools nothing else can be loaded, but Toolgraph finished 38 of 48, under its
  pre-registered 40: in a big catalog, servers that do almost the same thing compete. `find_tools` now searches
  and walks only the servers the host runs (44 of 48, post hoc, with 66 tools offered: few enough to load them all),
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
