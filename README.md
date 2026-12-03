# Toolgraph

**Agents find the right tool, then skip the tools it needs first. Toolgraph stores tool dependencies as a graph
in Relate, so asking for a task returns the tool for it plus every lookup, check and login that has to run
before it, in run order, with the reason for each.**

An LLM reads plain tool definitions (any MCP server) and writes the dependency graph into a Relate store.
An MCP server then gives the agent `find_tools` and `call_tool` in place of every tool of every server, plus
`plan_code` and `run_code` for agents that write code instead of making one tool call at a time.

![Toolgraph page: the dependency graph of 5 MCP servers, and the chain found for "commit my changes to git"](docs/page.png)

**Quickstart** (no API key):

```bash
git clone https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py demo.rl          # the graph page: http://127.0.0.1:8000
.venv/bin/python evalsplit.py test       # reproduce the retrieval numbers from the committed stores
```

Nothing installed at all: `site/` runs Relate itself in the browser as WebAssembly
([below](#try-it-in-the-browser-relate-webassembly)), and `demo.rl` opens in Neo4j Browser
([below](#open-the-graph-in-neo4j-browser)). To give an agent Toolgraph, see [setup step 4](#setup-and-run).

## The idea: tools as graphs

Toolgraph builds the project sketched in Michael Hunger's
[Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md) idea for Relate: "with
tools as nodes, selection, sequencing, parallelism, and code-mode composition become queries". Where each part lives:

| The idea asks for | In Toolgraph |
|---|---|
| Selection: hybrid search for recall, dependency traversal for precision | `find_tools`: vector (or full-text) search for the main tool, then a `DEPENDS_ON` traversal for its prerequisites |
| Sequencing: the plan subgraph's topological order is the execution order | each returned tool has a `step`; the main tool is the last |
| Parallelism: independent branches are independent calls | tools with the same step run together (thread pool in code mode) |
| Composition for code mode: the subgraph compiles to a program | `plan_code` turns the subgraph into Python, `run_code` runs it against the real servers |
| The tool registry ships as a file beside the MCP server | each graph is one committed `.rl` file, opened embedded by the MCP server |
| An eval against flat description retrieval, honest numbers first | pre-registered dev/test protocol on ToolLinkOS plus five other benchmarks ([Results](#results)) |

| Typed input/output contracts, "which tools can consume what I have" | `(:Type)` nodes with `CONSUMES` / `PRODUCES`, `contracts.py next` ([below](#how-it-uses-relate)) |
| Call-sequence edges mined from traces; a tool-author view | `CALLED_AFTER` from the MCP server's call log, `contracts.py learned` |

The idea starts from typed schemas and traces. Toolgraph's main edges come from an LLM that reads the tool
definitions, because most real "needs X first" relations (log in, check connectivity, read the current value) are not
visible in the types; the typed contracts and the call log sit next to them.

## Use case

An agent with many tools can't load them all, so it searches for tools by meaning. Search finds the main tool
(`get_stock_price`), but its prerequisites (`get_stock_ticker`, `get_wifi_status`, a login) don't sound like the
request, so they are never loaded and the agent fails or guesses. Seeing the whole catalog doesn't fix it either:
models name the main tool and skip its prerequisites (results below).

Context cost (`tokens.py`, tiktoken o200k_base): the 43 demo tool definitions take 8,179 tokens, while `find_tools`
returns 738 on average over 24 demo tasks, reasons and steps included. On ToolLinkOS, all 573 definitions take 60,554
tokens and the 15 tools Toolgraph returns 942.

Who benefits: anyone running an agent over more tools than fit in its context, such as MCP hosts, agent frameworks
and internal tool platforms. Point Toolgraph at your MCP servers and it builds the graph for you.

## Results

Measured on [ToolLinkOS](https://github.com/EliasLumer/Graph-RAG-Tool-Fusion-ToolLinkOS): 573 tools, 1569
requests, labelled with every tool each request needs. The labels are **never shown to the builder**; the graph is
built from plain tool definitions only. One variant also sees 20 hand-labelled tools as examples, which teaches it the
catalog's conventions (for instance, every online tool checks connectivity first); requests that touch those 20
tools are excluded from its score. The method was pre-registered ([PREREG.md](PREREG.md)), builder changes were
chosen on a dev split, and the scores below are on held-out requests whose main tool was never seen during that work.
Full tables: [RESULTS.md](RESULTS.md).

| Retrieval: all needed tools returned (held-out test, 786 requests unless noted) | 10 tools | **15 tools** |
|---|---|---|
| Embedding search | 4.6% | 5.0% |
| Model sees all 573 tools and picks (300-request sample; qwen3.6 / gpt-oss) | 2.3% / 4.7% | – |
| **Toolgraph**, no labels at all | **46.3%** | **59.2%** |
| **Toolgraph**, plus 20 hand-labelled example tools, two open builder models | **61.8%** | **70.5%** |
| **Toolgraph**, same 20 labels, Claude Opus 5.5 builder added to the two open models | **63.7%** | **77.6%** |
| Fully hand-labelled graph, upper bound | 76.2% | 98.1% |

The pre-registered metric is 10 tools; 15 is the product default (`find_tools`), because a chain that is cut off
after 10 tools is still a failed chain. More labels: 10 labelled tools 52.7%, 40 labelled tools 62.0% (10 tools
returned; [RESULTS.md](RESULTS.md#label-curve-curve_evalpy-no-key-eighth-test-look-descriptive)). Opus 5.5 alone
as the builder: 66.8% / 72.4% (`opus_build.py`, built through the Claude Code CLI; [RESULTS.md](RESULTS.md)).

**Against the paper that made the benchmark.** ToolLinkOS comes from
[Graph RAG-Tool Fusion](https://arxiv.org/abs/2502.07223) (GRTF), which retrieves the same way (vector search, then a
walk over a dependency graph in Neo4j) but over the **hand-made** graph, and reports recall@10 and mAP@10 rather than
"all needed tools" (that is [COLT](https://arxiv.org/abs/2405.16089)'s COMP@10, a stricter metric). Same metrics, all
1569 requests (`fair_eval.py`, no key needed):

| All 1569 requests | recall@10 | mAP@10 |
|---|---|---|
| GRTF paper: plain vector search (ada-002) | 0.257 | 0.210 |
| Toolgraph: plain vector search (qwen3-embedding-8b) | 0.277 | 0.227 |
| GRTF paper: hand-made graph | 0.943 | 0.856 |
| GRTF paper: hand-made graph + GPT-4o rerank | 0.958 | 0.927 |
| Toolgraph pipeline on the hand-made graph | 0.958 | 0.892 |
| **Toolgraph, graph built by an LLM, no labels** | **0.820** | **0.701** |
| **Toolgraph, graph built by an LLM from 20 labelled tools** | **0.885** | **0.804** |

The retrieval idea is GRTF's. What Toolgraph adds is the graph itself: it is built from plain tool definitions
instead of by hand, and gets 92% of the hand-made graph's recall from 20 labelled tools. It also returns run order
and parallel steps, and measures whether an agent then finishes the chain. The 20-label row includes the requests
that touch the labelled tools (on held-out test only: recall 0.873, mAP 0.794).

**Agent test.** 200 held-out requests, a real tool-calling loop, same model in every arm. The metric is the share
of requests where the agent called the main tool and every required prerequisite. ToolLinkOS tools don't run, so in
the latest run another LLM writes each tool's result (realistic JSON, the same for every arm):

| Model | Embedding top 10 | **Toolgraph, final graph + run plan** | **Toolgraph, code mode** |
|---|---|---|---|
| qwen3.6-35b-a3b | 5.5% | **47.0%** (re-run 45.0%) | **48.5%** |
| gpt-oss-120b | 5.0% | **38.5%** (re-run 38.0%) | **49.0%** |

Code mode gives the agent one `run_code` tool and the plan as a Python template (what `plan_code` returns). It
finishes more chains, but the program is written before any result exists, so values from earlier calls reach the
next call less often (20-28% of parameter hand-offs vs 54-71% when the agent calls tools one by one).

When the whole chain is among the 10 tools (59% of requests), the agents finish 80% (qwen) and 65% (gpt-oss) of
them; the rest of the loss is retrieval. Earlier runs are in [RESULTS.md](RESULTS.md).

**On the real demo servers** (`demo_agent.py`, the five MCP servers running, fresh sandbox per run, success checked
on the real state afterwards: the memory file, `git log`, the file on disk). Three tasks, gpt-oss-120b and
qwen3.6-35b-a3b, 3 runs each, same model and prompt in every arm; means per run:

| Tools given to the agent | done | turns | tool errors | errors on the memory task | prompt tokens |
|---|---|---|---|---|---|
| The 10 nearest tools (vector search) | 18/18 | 3.3 | 0.33 | 1.0 | 6,241 |
| All 43 tools | 18/18 | 3.4 | 0.28 | 0.83 | 24,971 |
| Toolgraph (`find_tools` + `call_tool`) | 18/18 | 5.7 | 0.33 | **0** | 8,941 |

With 43 tools, every arm finishes every task: a strong model recovers from a failed call. The difference is in how.
Asked to "add the observation 'likes graphs' to Ada" on an empty memory, the other arms call `add_observations` first
and get `Entity with name Ada not found` (6 of 6 runs with 10 tools, 5 of 6 with all 43); with Toolgraph the agent runs `search_nodes`, sees
no Ada and creates it: no failed call. Toolgraph costs turns (`find_tools` itself, and a second `find_tools` for
"save it to a file"), and its 6 errors are qwen sending `call_tool` arguments as a JSON string on the fetch task
(serve.py now accepts that). Against all 43 tools it uses 64% fewer prompt tokens; against 10 tools, more. The page
shows this table (`demo_agent.py score` writes `site/scoreboard.json`). The large gains are on catalogs too big to
load, as in the ToolLinkOS agent test above.

## Generalization

Where prerequisites are hidden, the graph finds them; where the request spells out its steps, Toolgraph splits it
into actions and picks a tool for each. 20 labelled requests of a catalog choose which mode it uses
(`decompose.py choose`, setup step 5). Same builders and prompts on five more benchmarks, held-out test, all needed
tools among 10 returned (protocol pre-registered in [PREREG.md](PREREG.md)):

| Benchmark (test requests) | Embedding search | **Toolgraph** | Mode chosen |
|---|---|---|---|
| ToolLinkOS (768): hidden prerequisites | 4.7% | **62.5%** | graph |
| ToolSandbox, Apple (30): hidden preconditions | 40.0% | **63.3%** | graph, then per action |
| TaskBench dailylifeapis (226): steps spelled out | 78.8% | **92.9%** | graph, then per action |
| TaskBench huggingface (252) | 72.2% | **84.5%** | graph, then per action |
| TaskBench multimedia (248) | 69.8% | **85.1%** | per action |
| NESTFUL, IBM (308): steps spelled out | 43.8% | **60.4%** | per action |

The gain is largest where embedding search misses the most (ToolLinkOS was built so that prerequisites are far
from the request); elsewhere Toolgraph removes 30-67% of the remaining misses. ToolSandbox is small (55 requests in
total). Graph-only scores, the benchmarks' own graphs, edge precision/recall and the rejected variants are in
[RESULTS.md](RESULTS.md#generalization-other-benchmarks-benchpy-decomp_evalpy-first-test-look-on-them-tenth-on-toollinkos)
and [PREREG.md](PREREG.md).

## How it uses Relate

**Mode: embedded, single-file stores (`.rl`).** Relate runs inside the Python process (`relate-db`). There is no
server to start, and the MCP server and the web page open the store directly. Each graph is one file committed to
this repo, so judges can clone it and inspect the exact graph behind every number. In-memory mode would lose the
graph on exit, and a directory store adds nothing for a file this size.

**Graph model**

```
(:Tool {name, description, server, schema, emb, words})
   -[:DEPENDS_ON {kind, required, reason}]->
(:Tool)
```

`kind` is `parameter` (it produces a value the tool needs), `precondition` (a state that must hold), `state_read`
(the current value of what the tool changes) or `fix` (what to run when a check fails, e.g. `get_wifi_status ->
set_wifi_status`). `reason` is the builder's one-line explanation, shown to the agent.

`contracts.py` adds three more relations to a store (done for `demo.rl` and `demo-gptoss.rl`), and a graph type that
Relate enforces on every write (a `DEPENDS_ON` edge to a non-`Tool`, a reason that isn't a string, a second tool with
the same name: all rejected):

```
(:Tool)-[:CONSUMES {required}]->(:Type {name})     each input in the tool's JSON Schema
(:Tool)-[:PRODUCES {via}]->(:Type)                 the LLM names, per parameter edge, the inputs whose value it returns
(:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)           mined from serve.py's call log (<store>.calls.jsonl)
```

| Question | Query (`contracts.py <cmd> demo.rl ...`) | On `demo.rl` |
|---|---|---|
| What can use what this tool returns? | `next memory.search_nodes`: `(:Tool {name})-[:PRODUCES]->(v:Type)<-[:CONSUMES]-(t)` | `open_nodes` (names), `create_relations`, `delete_relations` (relations), `delete_entities` (entityNames) |
| Why does A need B? | `why git.git_commit git.git_add`: `SHORTEST 1 (a)-[:DEPENDS_ON]->+(b)` | "Stages file changes so that git_commit has something to record" |
| Is the graph sound? (CI gate, exit 1 on failure) | `check`: cycles that don't go through a `fix` edge, edges without a reason | 0 and 0 (also on the ToolLinkOS graphs v5, f5e, o5e) |
| What did real use teach? | `learned`: tools called before a tool but not linked to it (not siblings in one plan), prerequisites never called first | from your own call log |

Mined from the agent-test records instead of real use, `learned` finds no missing edges (0 of 48 candidates seen
twice are in the benchmark's labels): those agents follow Toolgraph's own plan, so their order adds nothing new.
The call log is for real deployments, where agents also call tools no plan suggested. `check` does catch real
problems in other committed graphs: two-tool loops such as `get_user_settings <-> get_user_profile` (o5v4) and many
cycles in the TaskBench and NESTFUL graphs, where tools convert into each other. Retrieval works on them anyway, but
`find_tools` then gives one tool per step, so nothing runs in parallel.

Input types that fit each other are linked too: `(:Type)-[:FITS]-(:Type)` when one input name's words contain the
other's head word and the JSON types agree (`path` ~ `repo_path`, `paths` ~ `path`; not `source` ~ `source_branch`,
and a vague name such as `names` fits nothing longer). `next` follows one `FITS` hop. 7 pairs on the demo graph, 37
among ToolLinkOS's 279 input names.

**More queries** (`contracts.py <cmd> <store>`, no API key):

| Command | What it answers | On `demo.rl` / ToolLinkOS (o5e) |
|---|---|---|
| `audit` | edges another two-hop path already implies; calls saved because branches of a plan share prerequisites (diamonds); tools that change the same state put in one parallel step | demo: 33 implied edges; 12 demo plans would make 75 calls if each branch ran its own prerequisites, sharing saves 32. ToolLinkOS: 9 of 200 dev plans ran `set_airplane_mode_status` and `set_wifi_status` in the same step, now fixed (below) |
| `risk [servers.json]` | which tools change state: MCP annotations (`readOnlyHint`, `destructiveHint`) from the live servers, else a name rule | demo: 18 of 43 change state, 6 destructive; the name rule agrees with the annotations on 29 of 29. ToolLinkOS: 152 of 573 |
| `blast <tool>` | what depends on a tool, i.e. what breaks if it fails or is removed | `list_allowed_directories`: 15 tools; ToolLinkOS `get_wifi_status`: 516 |
| `hot [min]` | chains that recur in the call log (stored as `(:Chain)` by `mine`): candidates to fuse into one tool | from your call log |
| `author [log]` | hubs, tools nothing needs (with a log, also never called), tools with only optional prerequisites, cross-server edges | demo hubs: `list_allowed_directories` (15), `list_directory` (10), `search_files` (10) |

**The graph in the call loop** (serve.py):

- **Recovery hint.** When a tool fails, `call_tool` adds what the graph says it needs first, and which of those have
  not run in this session. On the real memory server, with an empty memory:
  ```
  Entity with name Ada not found
  Toolgraph: memory.add_observations failed. It needs first: memory.create_entities (Entities must exist before
  observations can be added; ...) [not called yet]; memory.read_graph (...) [optional] [not called yet]
  ```
- **Precondition gate.** A call whose required prerequisites have not run gets a warning; with `TOOLGRAPH_GATE=block`
  it is refused (`Toolgraph: not called. memory.add_observations needs first: memory.create_entities.`).
- **Plan check before `run_code`.** The program's `call(...)` order is read with `ast` and checked against the graph
  before it runs; the reply carries `plan_warnings`, e.g. `line 2: memory.add_observations is called before its
  prerequisite memory.create_entities (line 3)`. Toolgraph's own `plan_code` programs give none on the demo tasks.
- **Changes state.** After `contracts.py risk`, `find_tools` marks such tools `changes_state` and `plan_code` adds a
  comment above them.
- **Safe parallel steps.** Two tools that read the same state before changing it no longer share a step (the later
  one waits). This changed 9 of 200 ToolLinkOS dev plans and no demo plan; retrieval scores don't use steps.

`find_tools` takes about 3 ms per task on the demo graph without a key, so plans are not precomputed.

**Raw Cypher for the agent, through Relate's own MCP server.** `relate serve -d demo.rl --mcp stdio --read-only`
gives an MCP host `read_cypher` and `get_schema` on the same store, next to Toolgraph's `find_tools`, so an agent can
ask any of the questions above itself.

**What Relate does here**

- **Hybrid retrieval in one store.** A vector index (`tool_emb`) finds the main tool, then a variable-length
  traversal returns its prerequisites:
  ```cypher
  MATCH p = (t:Tool {name: $n})-[:DEPENDS_ON*1..2]->(d:Tool) WHERE d <> t
  RETURN d.name, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC
  ```
- **The graph improves itself (builder v4).** One query combines vector search and the graph to propose missing
  edges: "what do the tools most similar to this one depend on that it doesn't?" The LLM keeps the candidates that
  apply. This pass alone added +3.5 points on the test split.
  ```cypher
  MATCH (t:Tool {name: $n}) CALL db.index.vector.queryNodes('tool_emb', 11, t.emb) YIELD node AS s
  WITH t, s WHERE s <> t MATCH (s)-[:DEPENDS_ON]->(p:Tool) WHERE p <> t AND NOT (t)-[:DEPENDS_ON]->(p)
  RETURN p.name, count(s) AS votes ORDER BY votes DESC LIMIT 8
  ```
- **Full-text index** (`tool_text`) for search without an API key.
- **Run order** for `find_tools` comes from a topological sort of the `DEPENDS_ON` edges among the returned tools.
- **The same graph in two more places:** Relate's WebAssembly build runs it in the browser (`site/`), and
  `relate serve` hands the committed `demo.rl` to Neo4j Browser over Bolt, read-only. Both are described below.

## Experience memory: the graph learns from failed calls

The MCP server keeps a second Relate store next to the graph, `<store>.memory.rl` (git-ignored, so the committed graph
never changes in use). Every session is a run:

```
(:Run {id, seq, task, ok})-[:STEP {i, ok, error}]->(:Tool)
(dep:Tool)-[:LEARNED {support, contra, runs, valid_from, invalidated_at}]->(pre:Tool)
```

**Evidence.** Within a run, tool T fails, other tools run, and T then succeeds: the tools that ran without error in
between share one unit of credit for "T needs X first". **Contradiction:** a later run where T succeeds although X had
not run. A learned edge is **promoted** once it has credit from 2 runs and more support than contradictions. Promoted
edges join the authored ones: `find_tools` adds the prerequisite (marked `"source": "learned"`, with the run ids as
provenance) and recomputes the steps; the precondition gate warns before the call; the recovery hint cites them
(`memory.create_entities (learned: memory.add_observations failed until memory.create_entities ran (runs ...))`).
Edges are never deleted: when contradictions catch up, the edge gets `invalidated_at` (a run number) and stays as
history; later evidence starts a new edge. `memory.py show <store.rl>` lists them.

On the real memory server, starting from a graph without `add_observations -> create_entities`: two sessions in which
`add_observations` failed ("Entity with name Ada not found") until `create_entities` ran, and the third session's
`find_tools("add an observation to Zed")` returns `create_entities` (learned) at step 1, `add_observations` at step 2.

**Learning curve** (`memory_eval.py`, pre-registered in PREREG.md). Real demo servers; the graph is the gpt-oss demo
graph without two true prerequisites (`add_observations -> create_entities`, `write_file -> create_directory`; it never
had `git_checkout -> git_create_branch`). 12 tasks from 3 families in 3 shuffled orders, server state reset before each
task, memory kept; 120 runs. Errors / turns / prompt tokens per task:

| | 1st-2nd time a family appears | 3rd-4th time, memory on | 3rd-4th time, memory off |
|---|---|---|---|
| qwen3.6-35b-a3b | 1.11 / 7.4 / 11,109 | **0.72 / 6.3 / 8,844** | 1.06 / 7.1 / 10,296 |
| gpt-oss-120b | 0.67 / 6.5 / 7,519 | 0.67 / 6.8 / 8,497 | 0.67 / 6.8 / 8,497 |

All three promoted edges (one per qwen stream) are true: `git_checkout -> git_create_branch`; after it, qwen's new-branch
tasks stopped failing. gpt-oss learned nothing because it almost never makes the mistake (it puts the observation into
`create_entities`). The other two removed edges were not learned: qwen did the failed `add_observations` with
`create_entities` instead of retrying it (a substitute, which the rule rightly doesn't count), and `write_file` failed
and was fixed only once per stream, below the 2-run bar. The pre-registered rule asked for fewer errors on both models,
so the effect is not claimed; held-out families didn't change. Small, honest: it learns only what agents actually trip
over, and every learned edge so far was right.

**Replay: one run is enough when the sandbox agrees.** After a fail -> fix in a run, the MCP server replays the pair in
throwaway sandboxes of the same servers on a background thread (fresh directory, fresh git repository with one commit,
empty memory file; filesystem, git, memory and time only, never fetch, and never with a path outside the sandbox): T
alone must fail, and X then T must succeed. A verified edge is promoted after one run; a replay that refutes it counts
as a contradiction; pairs that can't be replayed keep the 2-run rule. On the real servers (6 checks):
`add_observations` needs `create_entities` verified, needs `search_nodes` refuted, `write_file` needs
`create_directory` verified, `git_checkout` needs `git_create_branch` verified, a path outside the sandbox and a
`fetch` call not checked. Each replay takes 2-3 s.

**The error message points to the fix.** A failed call's error words are matched against same-server tools that create
what it mentions (a creating verb plus the word) or return it as a `PRODUCES` type, and the hint names them:

```
Entity with name Ada not found
Toolgraph: ... The error points to: memory.create_entities (creates entity); memory.open_nodes (returns entitynames);
memory.search_nodes (returns entitynames).
```

These tools are also replay candidates when the agent never retries the failed call. In the first trial, qwen answered
a failed `add_observations` by putting the observation into `create_entities`, so nothing was learned; now the replay
checks `create_entities` then `add_observations` and the edge is verified in that same run.

**Alternatives.** When T fails, is never retried successfully, and a tool its error pointed to then succeeds, the memory
stores `(T)-[:ALTERNATIVE]->(S)`; after 2 runs the recovery hint and `find_tools` mention it ("in earlier runs, when
this failed, the task was done with S").

**Review, then accept.** `memory.py review <store>` lists learned edges (support, contradictions, runs, verified,
promoted) and alternatives; `memory.py accept <store> <tool> <prereq>` writes the edge into the authored graph as
`DEPENDS_ON {kind: 'learned', reason: "learned: ... failed until ... ran (runs ...; verified by replay)"}`. Only by
that command, never automatically.

**Second learning-curve trial** (`memory_eval2.py`, pre-registered in PREREG.md). The setup is the same as the first
trial, now with replay, error hints and alternatives. The error hints come from the graph, so both arms get them.
Errors / turns / prompt tokens per task, at the 3rd-4th time a family appears:

| | memory on | memory off |
|---|---|---|
| gpt-oss-120b | **0.28 / 6.3 / 8,540** (done 18/18) | 0.50 / 7.2 / 9,992 (16/18) |
| qwen3.6-35b-a3b | 1.06 / 6.3 / 9,635 | 0.78 / 7.1 / 10,345 |

- **Learning:** `add_observations -> create_entities` is now learned in all 6 streams; the first trial learned it in
  none, because the agent never retried. Over the 6 streams, 1.5 of the 3 true edges are recovered per stream (first
  trial: 0.5).
- **Not claimed.** The pre-registered rule asked for fewer errors on both models and precision of at least 0.9. qwen's
  errors went up and precision is 0.75. The extra promoted edge, `list_directory -> create_directory`, was verified by
  replay: listing a directory that doesn't exist fails. It is true for those arguments but is not one of the labelled
  edges.
- **Two causes, found after scoring:**
  - A sandbox-path bug kept qwen's file and git replays from running. It is now fixed. Re-running just those replays
    verifies the git and `write_file` edges and refutes `git_status` / `git_branch`.
  - With the memory on, qwen sometimes calls a tool by its own name instead of through `call_tool` (10 times vs 0).
    Without those calls its errors are 0.50 on vs 0.78 off (descriptive only).

**Where the idea comes from.** jexp/relate-ideas asks for this in three places: *Agent Trace Warehouse* (runs stored as
a graph and queried), *Tools as Graphs* (call-sequence edges mined from traces, with failure rates on the edges) and
*Graph-native agent memory* (corrections invalidate edges instead of deleting them). The closest published work is
FRESH (arXiv 2609.28003), a graph of tasks, tools, errors, preconditions and repairs mined offline by an LLM from
trajectories (τ-bench, AppWorld); ToolAtlas (arXiv 2607.11126) builds MCP tool memory by probing, without
prerequisite or ordering edges. Toolgraph's memory is online (it learns inside the MCP server from the calls it
forwards, no LLM involved), the learned edges are typed prerequisites with the runs that support them, and everything
sits in an embedded store next to the MCP server.

## Parallel steps and code mode

**Steps.** Each tool `find_tools` returns has a `step`: its level in the dependency subgraph. Tools with the same
step don't depend on each other, so the agent can call them at the same time; the main tool is always the last
step. A `fix` edge (`get_wifi_status -> set_wifi_status`) doesn't order anything: the fix gets its check's step and
an `only_if` field ("get_wifi_status reports a problem"), so the chain never starts with "turn Wi-Fi on".
For "write a file" on `demo.rl`:

```
step 1  filesystem.list_allowed_directories
step 2  filesystem.create_directory, filesystem.get_file_info, filesystem.read_text_file   (in parallel)
step 3  filesystem.write_file                                                              (main)
```

**Code mode.** Agents that write code to orchestrate tools, instead of one round trip per call, can ask
`plan_code(task)` for the same subgraph as a Python program. It is generated from the graph, no LLM involved: one
block per step, a step's tools in a thread pool, the reason for each prerequisite as a comment, fixes as `if`
branches after their check, results in a dict `r`. Required inputs from each tool's schema are left as `ARG("name")`
for the agent to fill. The output for "write a file", shortened:

```python
r = {}  # tool name -> result text

# Step 1
# write_file needs list_allowed_directories: path must resolve inside an allowed directory
r["filesystem.list_allowed_directories"] = call("filesystem.list_allowed_directories", {})

# Step 2, in parallel
with ThreadPoolExecutor() as ex:
    jobs = {
        # write_file needs create_directory: parent directory must exist
        "filesystem.create_directory": ex.submit(call, "filesystem.create_directory", {"path": ARG("path")}),
        # write_file needs get_file_info: checks whether a file would be overwritten
        "filesystem.get_file_info": ex.submit(call, "filesystem.get_file_info", {"path": ARG("path")}),
        # write_file needs read_text_file: reads current content before overwriting
        "filesystem.read_text_file": ex.submit(call, "filesystem.read_text_file", {"path": ARG("path")}),
    }
r.update({name: job.result() for name, job in jobs.items()})

# Step 3 (main tool)
r["filesystem.write_file"] = call("filesystem.write_file", {"path": ARG("path"), "content": ARG("content")})
```

`run_code(code)` runs such a program in the server: `call()` goes to the real MCP servers through the same sessions
as `call_tool`, and the reply holds what the program printed plus a log of every call. With the paths filled in, a
`time.get_current_time` call added for the content, the step-2 `read_text_file` left out (the file is new) and one
at the end to read it back, the run printed
(call log shortened, times in seconds from the start):

```
printed:  Successfully wrote to /tmp/tg-sandbox/hello.txt
          written by run_code at 2026-12-03T13:06:56+03:00
calls:    0.00-1.62  time.get_current_time
          1.62-3.20  filesystem.list_allowed_directories
          3.20-3.20  filesystem.create_directory   {"path": "/tmp/tg-sandbox"}
          3.20-3.21  filesystem.get_file_info      {"path": "/tmp/tg-sandbox"}
          3.21-3.21  filesystem.write_file         {"path": "/tmp/tg-sandbox/hello.txt", ...}
          3.21-3.22  filesystem.read_text_file
```

A placeholder left in fails with its line: `line 20: ValueError: ARG("path") is a placeholder: put the value in the code`. The code runs in the
server process with the same reach as `call_tool` (any tool of the configured servers, and Python itself); it is not
a sandbox, the MCP host decides whether the agent may call `run_code`, and a run stops waiting after 60 seconds.
Each server has one stdio pipe, so calls to the same server take turns; calls to different servers run in parallel.

## Try it in the browser (Relate WebAssembly)

`site/` is one static page where Relate itself runs in the tab, compiled to WebAssembly. No Python, no install, no
key: serve the folder with any static file server and open it.

```bash
cd site && python3 -m http.server 8000     # open http://127.0.0.1:8000
```

![The in-browser page: Relate WASM found git_commit and its prerequisites, and shows the Cypher it ran](docs/wasm-page.png)

- The page loads `site/graph.json` (the 43 tools and 79 dependencies of `demo.rl`, without the vectors) into an
  in-memory Relate database and creates the same full-text index, `tool_text`. Relate comes from the vendored
  `@relate/relate-wasm` 1.4.0 in `site/vendor/relate-wasm/` (Apache-2.0; the `.wasm` is 7.2 MB, 2.6 MB gzipped).
  Nothing is loaded from a CDN. The WASM build can't read `.rl` files, so `export_site.py` reads `demo.rl`
  (read-only) and writes the JSON.
- The graph on screen is read back out of Relate with Cypher, not drawn from the JSON.
- A task runs `find_tools` as three Cypher queries in Relate WASM, and the page shows each one with its parameters,
  row count and time: full-text search picks the main tool, the same two-hop `DEPENDS_ON` traversal as the MCP
  server returns its prerequisites, and a third query computes the steps (a tool's step is one more than its longest
  chain of prerequisites inside the result; `fix` edges order nothing):
  ```cypher
  MATCH (t:Tool) WHERE t.name IN $chain
  OPTIONAL MATCH p = (t)-[:DEPENDS_ON*1..9]->(:Tool)
    WHERE all(n IN nodes(p) WHERE n.name IN $chain) AND none(r IN relationships(p) WHERE r.kind = 'fix')
  WITH t, max(length(p)) AS longest
  OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(x:Tool) WHERE x.name IN $chain
  RETURN t.name AS tool, t.description AS description, coalesce(longest, 0) + 1 AS step,
         collect(CASE WHEN x IS NULL THEN NULL ELSE {tool: x.name, kind: d.kind, reason: d.reason} END) AS needs
  ```
- Search is full-text only (no embeddings or LLM in the browser), like the Python page without a key. On 24 demo
  tasks the page returns the same tools and steps as `serve.find_tools` without a key; the step query also matches
  the Python steps on 197 ToolLinkOS requests, 21 of them with `fix` steps (checked before the same-state rule
  below, which the page doesn't have; it changes no demo plan).
- A Cypher box runs your own queries on the same in-tab database.

After changing a store, rebuild the data with `.venv/bin/python export_site.py demo.rl site/graph.json`. The page
uses relative paths only and has no build step.

## Open the graph in Neo4j Browser

Needs the [Relate CLI](https://relatedb.ai). Serve the committed store over Bolt, read-only:

```bash
relate serve -d demo.rl --read-only --bolt 7687
```

At startup it prints `auth: generated token for user relate: <token>` and saves it as `relate:<token>` in
`demo.rl.auth-token` next to the store (git-ignored, reused on restart). Open
[browser.neo4j.io](https://browser.neo4j.io) and connect with:

| Field | Value |
|---|---|
| Connection URL | `bolt://localhost:7687` |
| Database user | `relate` |
| Password | the token (the part after `relate:` in `demo.rl.auth-token`) |

Relate accepts Bolt over WebSocket from browser.neo4j.io by default. In Chrome the site also needs the local network
access permission to reach localhost; allow it when asked (or in the site settings). Every write fails
(`--read-only`). Neo4j Browser's own background `CYPHER 5 SHOW PROCEDURES` calls fail, because Relate takes Cypher 25
only; that shows in the browser console, and queries run normally.

Queries to try:

```cypher
// 1. What write_file needs first, and why
MATCH (t:Tool {name: 'filesystem.write_file'})-[d:DEPENDS_ON]->(p:Tool)
RETURN p.name AS needs_first, d.kind AS kind, d.required AS required, d.reason AS reason

// 2. The longest prerequisite chains, from a tool nothing depends on to one that needs nothing
MATCH p = (a:Tool)-[:DEPENDS_ON*1..6]->(z:Tool)
WHERE NOT ()-[:DEPENDS_ON]->(a) AND NOT (z)-[:DEPENDS_ON]->()
RETURN [n IN nodes(p) | n.name] AS chain, length(p) AS hops ORDER BY hops DESC LIMIT 5

// 3. The tools most others depend on, directly or through up to 3 hops
MATCH (t:Tool)<-[:DEPENDS_ON*1..3]-(u:Tool)
RETURN t.name AS tool, count(DISTINCT u) AS needed_by ORDER BY needed_by DESC LIMIT 5

// 4. The chain for one task, as a graph: full-text search, then two hops of prerequisites
CALL db.index.fulltext.queryNodes('tool_text', 'rename a file') YIELD node, score
WITH node ORDER BY score DESC LIMIT 1
MATCH p = (node)-[:DEPENDS_ON*1..2]->(:Tool) RETURN p
```

On `demo.rl`: (2) the longest chain has 5 hops, `git_merge -> git_checkout -> git_create_branch -> git_branch ->
git_log -> time.get_time_ago`; (3) puts `list_allowed_directories` first (15 tools need it); (4) draws `move_file`
and its 5 prerequisites. Query 4 in Neo4j Browser, connected to `relate serve` over Bolt:

![Neo4j Browser connected to relate serve over Bolt, showing query 4](docs/neo4j-browser.png)

## Setup and run

Needs Python 3.10+. No API key is needed for the steps marked *no key*.

```bash
git clone https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

**1. See the graph** (*no key*). The committed `demo.rl` holds 43 tools from 5 official MCP reference servers
(filesystem, git, memory, time, fetch) and the 79 dependencies the builder found between them (first pass by Claude
Opus 5.5 through the Claude Code CLI, `opus_build.py index`; the rest of the pipeline as below). `demo-gptoss.rl` is the
same catalog built by gpt-oss-120b alone (62 dependencies).

```bash
.venv/bin/python app.py demo.rl          # open http://127.0.0.1:8000
```

Type a task, or click an example (or open `http://127.0.0.1:8000/?task=commit%20my%20changes`). The chain is
drawn in run order, one column per step, the main tool on the right. Without a key, search uses Relate's full-text index; with a key, it uses the
vector index plus an LLM pick of the main tool.

**2. Reproduce the retrieval numbers** (*no key*). The embedding ranking ships in `data/rankings.json`; the graphs
are the committed stores.

```bash
.venv/bin/python evalsplit.py test                      # embedding vs graphs v1..v5
.venv/bin/python fair_eval.py                            # the benchmark paper's metrics (recall@10, mAP@10)
.venv/bin/python pick_eval.py test toollinkos-v5.rl     # + saved LLM main-tool picks
.venv/bin/python union_eval.py test f5 f5e                     # 20 labelled examples, one and two builders
```

**3. Explore a store with Cypher** (*no key*), using the [Relate CLI](https://relatedb.ai) or its HTTP API:

```bash
relate -d demo.rl "MATCH (t:Tool {name:'git.git_commit'})-[d:DEPENDS_ON]->(p) RETURN p.name, d.kind, d.reason"
relate serve -d demo.rl --read-only --http 7474 --auth none   # POST /db/neo4j/query/v2
```

To browse it as a graph, see [Open the graph in Neo4j Browser](#open-the-graph-in-neo4j-browser).

**4. Use it from an agent** (MCP). Add this to your MCP host (Claude Desktop, Claude Code, Cursor...) with
absolute paths. The demo servers run through `npx` and `uvx` and use `/tmp/tg-sandbox` as their sandbox
(`mkdir -p /tmp/tg-sandbox && git init /tmp/tg-sandbox`).

```json
{"mcpServers": {"toolgraph": {"command": "/path/to/toolgraph/.venv/bin/python",
  "args": ["/path/to/toolgraph/serve.py", "/path/to/toolgraph/servers.demo.json", "/path/to/toolgraph/demo.rl"]}}}
```

The agent calls `find_tools("commit my changes")` and gets `git_commit` with what it needs first (`git_add`,
`git_status`...). It then runs each tool through `call_tool`, which forwards the call to the real server.

**5. Build a graph for your own MCP servers** (needs a key). Put your servers in the usual `mcpServers` JSON, then:

```bash
cp .env.example .env                                     # provider, key, models
.venv/bin/python mcp_tools.py my-servers.json > my-catalog.json
.venv/bin/python toolgraph.py index my-catalog.json my.rl
.venv/bin/python app.py my.rl
```

**Teach it your conventions** (optional). Label a few tools by hand in a JSON file and pass it as a third argument.
The builder follows the labels as examples for every other tool, and labelled tools keep exactly the
prerequisites you wrote. On ToolLinkOS, 20 labelled tools took the held-out score from 46.3% to 59.7% (61.8% with two builder models).

```bash
.venv/bin/python toolgraph.py index catalog.demo.json demo-labelled.rl labels.demo.json
```

`labels.demo.json` labels 5 demo tools, e.g. `"filesystem.write_file": [{"tool": "filesystem.list_allowed_directories",
"reason": "The path must be inside an allowed directory"}]`. From those, the builder also linked `read_text_file` and
`read_media_file` to `list_allowed_directories`, and `create_entities` to `search_nodes`.

**Let 20 requests choose the retrieval mode** (optional). If your users' requests spell out several steps ("transcribe
this, translate it, then summarize"), per-action retrieval can beat the graph (see [Generalization](#generalization)).
Write about 20 real requests with the tools each one needs, `[{"user_query": "...", "golden_function_names": [...]}]`,
and run:

```bash
.venv/bin/python decompose.py choose my.rl my-labelled-requests.json
```

It scores the three modes (`graph`, `graph+actions`, `actions`) on those requests and stores the winner in the graph
(a `:Meta` node); `find_tools` then uses it. Stores without it use the graph mode.

**Provider and key.** Any OpenAI-compatible endpoint works (OpenAI, OpenRouter, Ollama...). Set
`OPENAI_API_BASE`, `OPENAI_API_KEY`, `LLM_MODEL` and `EMBED_MODEL` in `.env` (see [.env.example](.env.example)). We
used open models on an OpenAI-compatible host: `gpt-oss-120b` builds the graph and picks the main tool, and
`qwen3-embedding-8b` embeds. The demo store's vectors come from `qwen3-embedding-8b`. If you use another
embedder, re-index first (step 5 with `catalog.demo.json`); otherwise search falls back to full text.

## Where the data lives

| Path | What |
|---|---|
| `demo.rl` | Relate store: 43 real MCP tools, 79 dependencies (Opus 5.5 first pass), vector + full-text index, typed contracts |
| `demo-gptoss.rl` | The same catalog built by gpt-oss-120b alone (62 dependencies); the demo graph until Dec 3 |
| `toollinkos-v5.rl` | Relate store: final ToolLinkOS graph without labels (573 tools, 1797 dependencies) |
| `toollinkos-f5e.rl` | Relate store: ToolLinkOS graph with 20 labelled examples, built by two models (1575 dependencies) |
| `toollinkos-f*.rl` | The other few-shot graphs from RESULTS.md (f5 = gpt-oss only, f5q = qwen only, ...) |
| `toollinkos.rl`, `-v2.rl`, `-v3.rl`, `-v4.rl` | Earlier builders, kept so every row in RESULTS.md reproduces |
| `demo-labelled.rl`, `labels.demo.json` | The demo graph built with 5 hand-labelled tools, and the labels |
| `catalog.demo.json` | Tool definitions read from the 5 MCP servers (`mcp_tools.py`) |
| `site/graph.json` | `demo.rl` as JSON for the in-browser page: tools and dependencies, no vectors (`export_site.py`) |
| `data/tl_*.json` | ToolLinkOS dataset (MIT, Lumer et al. 2025) |
| `data/rankings.json` | Embedding ranking of all tools for every ToolLinkOS request |
| `results/` | Agent-test records (per request: tools loaded, tools called), saved main-tool picks |

## Files

| File | Role |
|---|---|
| `toolgraph.py` | Builder (LLM to edges, refine pass, check -> fix pass), Relate load, retrieval, `index` / `find` |
| `serve.py` | The Toolgraph MCP server: `find_tools`, `plan_code`, `run_code`, `call_tool`; logs each call to `<store>.calls.jsonl` |
| `memory.py`, `memory_eval.py` | Experience memory (runs and learned prerequisites in `<store>.memory.rl`) and its learning-curve evaluation on the real demo servers |
| `contracts.py` | Graph type, typed contracts (`Type`, `CONSUMES`, `PRODUCES`, `FITS`), `CALLED_AFTER` / `Chain` mining, risk marks, the `check` / `next` / `why` / `learned` / `audit` / `blast` / `hot` / `author` queries |
| `test_steps.py` | Self-check for the step computation (`.venv/bin/python test_steps.py`) |
| `demo_agent.py` | Side-by-side agent runs on the real demo MCP servers (10 nearest tools / all tools / Toolgraph), scored on real state |
| `tokens.py` | Context cost: tokens of all tool definitions vs what `find_tools` returns (no key) |
| `test_site.py` | The in-browser page (Relate WASM, Node) returns the same tools and steps as `serve.find_tools` without a key, on 24 demo tasks |
| `mcp_tools.py` | Minimal MCP stdio client: lists and calls tools on real servers |
| `app.py`, `web/` | The graph page (chain by step, and the `plan_code` program) |
| `site/` | Static page with Relate WASM in the browser: `index.html`, `find.js` (the find queries), vendored `@relate/relate-wasm` 1.4.0 and cytoscape.js |
| `export_site.py` | Writes `site/graph.json` from a store, opened read-only |
| `evalsplit.py`, `fair_eval.py`, `pick_eval.py`, `fewshot_eval.py`, `fullcat.py`, `agent_eval.py`, `split.py` | Evaluation |
| `order_dev.py`, `support_dev.py` | Dev-split experiments that were rejected (kept for the record) |
| `bench_adapters.py`, `bench.py`, `decompose.py`, `decomp_eval.py`, `mode_eval.py`, `bench_build.sh`, `bench_eval.sh` | Generalization: other benchmarks in ToolLinkOS format (`data/bench/`), builds, evaluation, per-action decomposition |

## Limitations

- The builder can over-link. On real MCP catalogs a server rule limits this: servers are separate programs, so an
  edge to another server's tool is kept only if that tool produces one of the inputs (the LLM checks each one).
  With gpt-oss as the builder it dropped all 31 cross-server edges on the demo servers ("validate repo_path with
  filesystem tools"); Opus proposed one, `git_log -> time.get_time_ago` (a timestamp for an optional filter), which
  passed. `find_tools` also follows only required edges beyond the first hop, so an optional prerequisite does not
  bring its own optional ones (the evaluations above use the plain closure).
  Every edge carries its reason and is one Cypher `DELETE` away.
- ToolLinkOS was built so that prerequisites are semantically far from the request, which favours graphs. The
  agent test uses mock tool results, because ToolLinkOS tools are fictional.
- A fully hand-labelled graph still scores higher (76.2% vs 61.8% with 20 labelled examples). Most of the gap is
  optional dependencies (the weather before booking a table, the current date when a request says "tomorrow").
- In the agent test, gpt-oss with Toolgraph often calls the prerequisites and stops before the main tool (it calls
  the main tool in 57.5% of requests, Qwen in 80.8%).

## Built with

- [Relate](https://relatedb.ai) 1.4.0 (embedded Python, vector index, full-text index, CLI, `relate serve` with Bolt
  for Neo4j Browser, and the WebAssembly build `@relate/relate-wasm` for the in-browser page).
- ToolLinkOS dataset (MIT) from *Graph RAG-Tool Fusion* (Lumer et al., 2025). That paper retrieves over a
  **hand-labelled** dependency graph, the upper-bound row above. Toolgraph builds the graph automatically from
  plain tool definitions and serves it to agents over MCP.
- Official MCP reference servers (filesystem, git, memory, time, fetch) for the demo; cytoscape.js (MIT) for the page.
- LLMs: gpt-oss-120b, qwen3.6-35b-a3b, qwen3-embedding-8b (open models via an OpenAI-compatible API).
- AI coding: the code was written with Claude Code, under my direction and review.

All code was written during the contest period (Nov 11 to Dec 11, 2026). No earlier code was reused.

## License

MIT
