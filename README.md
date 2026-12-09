# Toolgraph

<!-- TODO(video): when the video is uploaded, add " · **[Video (2 min)](<YouTube URL>)**" after the live page link. -->
**[Live page](https://yigitcankzl.github.io/toolgraph/)** (no install, runs in your browser; [Ask Relate](https://yigitcankzl.github.io/toolgraph/#ask) takes your Cypher) ·
[run it locally](#try-it-in-3-minutes-no-key) · **[For judges](JUDGES.md)** ·
**[Results](RESULTS.md)** · **[Pre-registration](PREREG.md)** · [In depth](docs/features.md)

**Your agent's tools, as a graph.** Toolgraph keeps your agent's MCP tools in Neo4j Relate, with what must run first
and the tables and folders its tools listed, hands the agent the tools a task needs in run order, and checks each
call before it runs.

Asked to add a product to "the products table" of a shop whose table is called `items`, open models with the graph's edges deleted made a new `products` table, wrote the row there and said
they were done, in 5 of 6 runs. With the edges kept, `find_tools` handed the model `list_tables` as its first step
(`sqlite.write_query -[DEPENDS_ON]-> sqlite.list_tables`), it saw `items`, and the row went there, 6 of 6
([logs](results/refusal-agent-gpt-oss-120b.jsonl), [qwen](results/refusal-agent-qwen3.6-35b-a3b.jsonl)).

Building it, we found Neo4j's `get_neo4j_schema` failing on Relate (no APOC), reported it as
[relatedb/relate#1500](https://github.com/relatedb/relate/issues/1500), and Relate added `apoc.meta.schema` in
[#1515](https://github.com/relatedb/relate/pull/1515).

| Measured, first number with Toolgraph | Result |
|---|---|
| Edges kept vs deleted, same code and search: [8 tasks, 6 naming tables the way users do](RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs), rule written before the run | **40 vs 32** of 48 done |
| Runs where the server said a table or column does not exist | **1 vs 20** |
| Runs that still made a table the shop did not have | 8 vs 15 |
| The 8 tasks the guards were written on (table below) | 46 vs 33 done, writes into a missing folder 2 vs 29 |
| 8 new tasks · 1,003 tools | 44 vs 43 · 26 vs 32 |
| [Codex CLI, 537 tools, 32 runs](RESULTS.md#codex-client-ab-run-6-a-frontier-client-on-8-new-neo4j-tasks-evalcodex_agent506py-run6-prereg-codex-client-ab-run-6) (our sixth Codex A/B, after fixes), against every server connected | 16/16 both, 38% fewer input tokens |

For anyone running an agent on MCP servers whose names differ from what users say. Not compared: an agent told in its
prompt to list the tables first.

Mostly the plan was enough: the model ran `list_tables` itself in 34 of the 36 database runs; in the other 2 the guard
ran it, refused `UPDATE products`, and the model wrote into `items`. Each listing and each refusal is kept in Neo4j
Relate, and one Cypher query joins a refusal to the edge behind it, in
[your browser tab](https://yigitcankzl.github.io/toolgraph/#ask).

**How.** Toolgraph keeps what an agent needs to know while using tools in Neo4j Relate (which tools a task needs and
in what order, which tables and folders are there, what each session did) and acts on it at the call: an MCP proxy
(`serve.py`) in front of your MCP servers runs the guards on every call that passes through it (`run_code`, off by
default, gets a lighter check), and a Claude Code plugin (`plugin/`) adds the same notes and
denials at Claude Code's own hooks. The agent sees the tables and folders before it writes; a write into a table that
isn't there is refused once (in 2 of 96 measured runs, both then done); a write is read back
where the graph names a read (files, folders, commits; a new table in the tests; not inserted rows yet). Each refusal
and read-back is kept as a decision trace, so the agent's word is not the record. It runs on your machine: Relate is
embedded, `toolgraph init` reads the MCP config you have, no API key needed. It builds on Michael Hunger's
[Tools as Graphs](https://github.com/jexp/relate-ideas/blob/main/Project/tools-as-graphs.md), William Lyon's
[From Agent Memory to Portable Skills](https://neo4j.com/blog/genai/from-agent-memory-to-portable-skills/) and Relate's
[safety guide](https://relatedb.ai/docs/guides/agents/agent-safety.md), which says of Relate's own CLI that "a read afterwards is the check"; the guards apply that
idea to MCP writes ([prior work](#prior-work)).

**Install** (Claude Code, Codex, Cursor, Claude Desktop, VS Code; needs [uv](https://docs.astral.sh/uv/)):

```bash
uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init --write
```

It finds the MCP config you already have, asks each server for its tools, builds your graph in `~/.toolgraph/` and
replaces those servers with one `toolgraph` entry, after a backup (`--undo` restores it). Restart the agent; it now
sees `find_tools` and `call_tool`. Without `--write` it only prints the change ([more](#use-it-with-your-own-agent)).
The first run downloads the repo with its history, about 430 MB by GitHub's count (the committed stores' past versions; about 1 GB in uv's cache on disk).
In Claude Code, add the plugin too: `/plugin marketplace add yigitcankzl/toolgraph`, then
`/plugin install toolgraph@toolgraph` ([what it adds](#claude-code-plugin)). From an agent framework's MCP client,
with no Toolgraph code: [examples/openai_agents_agent.py](examples/openai_agents_agent.py).

**The result** ([pre-registered, rule met](RESULTS.md#guards-and-the-environment-graph-on-graph-removed-evalnoedges_agentpy-tg_tagguards-tg_guards1-prereg-guards-and-the-environment-graph-on-graph-removed)).
8 tasks on real MCP servers (web research, reports from a database, importing web data), 126 tools, two open models x
3 runs per arm. Both arms run the same code, the same search and the same procedure to pick the main tool; one has the graph's
edges, the other a copy with every edge deleted (the guards were written after two earlier runs on these 8 tasks):

| | **Toolgraph** | Same code, no edges |
|---|---|---|
| Tasks done | **46/48** | 33/48 |
| gpt-oss-120b | **22/24** | 12/24 |
| qwen3.6-35b-a3b | **24/24** | 21/24 |
| Tool errors per run (the agent's calls) | **0.35** | 1.58 |
| Wrote into a folder that did not exist | **2 runs** | 29 runs |
| Prompt tokens per run (on the 8 new tasks below: 34.3k vs 28.9k) | **25.1k** | 34.2k |

**On tasks worded the way users word them** ([pre-registered, rule met](RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs)): "the products table" when the
shop's table is `items`, "the suppliers table" for `vendors`, and so on, 8 tasks, the same two arms. With the edges
**40/48** done, without them 32/48; a table or column that does not exist 1 run against 20. `find_tools` put
`list_tables` first in the plan, and the model ran it itself in 34 of the 36 database runs, so it mostly saw the real
tables and used them; twice it skipped it and sent `UPDATE products ...`, the guard ran the listing, refused, and the
model wrote into `items` instead. Both runs ended done, and one of
them is what the page's *Ask Relate* tab holds.

**Why the graph acts at the call.** Memory in the prompt leaves it to the model to use it. With the same edges only in
`find_tools`' answer, this comparison missed its rule twice (38 vs 29 and 41 vs 38 of 48:
[1](RESULTS.md#graph-removed-the-same-search-no-edges-evalnoedges_agentpy-prereg-graph-removed-the-same-search-no-edges),
[2](RESULTS.md#graph-removed-second-run-after-the-no-match-fix-evalnoedges_agentpy-tg_tagnoedges2-prereg-graph-removed-second-run-after-the-no-match-fix)).
With `call_tool` acting on them (the guards, on by default), 46 vs 33. In that run the environment graph's line did not
reach the model (the harness cut long tool results), so the credit goes to the edges the guards acted on. On 8 tasks
written after the guards, the same comparison was 44 vs 43 of 48 (pre-registered, not met: both arms finished almost
all; counted after the run: with the edges, half as many runs hit a missing table or folder): [new tasks](RESULTS.md#guards-ab-on-new-tasks-evalfresh_agentpy-prereg-guards-ab-on-new-tasks).
On the tasks that name tables the way users do (the opening), the plan's order did most of it: the model ran the
listing itself in 34 of the 36 database runs, and the guard acted in the other 2.
The same 8 tasks at 1,003 tools went the other way, 26 vs 32 (not met; that graph's plans sent agents to servers the
host doesn't run): [1,003 tools](RESULTS.md#guards-ab-on-1003-tools-tg_fresh1k-evalfresh_agentpy-prereg-guards-ab-on-1003-tools).
Across the three runs on the first 8 tasks the arm with no edges finished 29, 38 and 33, so the spread between runs is
large. The guards changed after the measured run (two read-back fixes, and the agent is now told when an INSERT is not
read back); not measured again.

Across sessions, keeping what the last one did and saw did not raise how many later sessions finished (64 vs 64 of 94,
8 chains of 3 sessions, pre-registered; gpt-oss 24 vs 30, qwen 40 vs 34): [sessions in a chain](RESULTS.md#sessions-in-a-chain-what-carries-from-one-session-to-the-next-evalchain_agentpy-run-3-prereg-sessions-in-a-chain).

**What your agent knows at every call**, kept in Relate as three stores joined on the tool's name:

| | Kept in Relate as | What the agent gets at the call |
|---|---|---|
| **Tools, in order** | `(:Tool)-[:DEPENDS_ON {kind, required, reason}]->(:Tool)`, `FEEDS` (which result fills which argument), `VERIFIED_BY` (the read that shows a write landed) | `find_tools(task)` returns the few tools a task needs, in run order, each with its reason. The guards act on the edges: `call_tool` runs a read-only prerequisite first, refuses, once each, a skipped required step or a write into a table the listing lacks (either may be outside what the session saw), and does the verify-read after a write |
| **What's there** | The environment graph, `<store>.env.rl`: `(:Table)-[:LISTED_BY]->(:Tool)` with its columns, `(:Dir)-[:CONTAINS]->(:File)` | The tables, columns and folders the agent saw, kept across sessions and marked stale by a DDL statement or a write; a later session gets a fresh listing from the graph instead of listing again |
| **What happened last time** | `(:Session)-[:CHANGED {verified_by, verified}]->(:Table\|:Dir\|:File)`, `(:Session)-[:LEFT_OPEN]->(:Failure)`, `(:Session)-[:REFUSED {why}]->(:Tool)`, from the calls and the guards themselves | What each session changed, whether the read-back confirmed it, and what a guard stopped and why ([query it](#ask-the-graph-what-happened)). The next session opens with one line, e.g. `Last session (…): inserted 3 rows into items; created reports/sales/; git.git_push failed: Error: remote rejected the push (non-fast-forward) (not resolved).` |
| **What worked** | The experience memory, `<store>.memory.rl`: `(:Skill)-[:USES]->(:Tool)` `DISTILLED_FROM` runs, `(:AntiPattern)`, `(:FailsHere)` facts | Skills and anti-patterns learned from runs; a tool that failed the same way in two sessions is proposed as a "fails here" fact and, once you accept it, is no longer handed over as a step; `run_workflow` replays an accepted skill with no LLM per step. In Claude Code, Bash too: ``Toolgraph: `npm test` failed here before (Cannot find module 'vitest'); `npm install` fixed it (once).`` |

The first answer of a session also says what stayed out of the context, e.g. on the 8 servers of `large.rl`:
`66 tools on 8 running servers (~11k tokens of schemas) stay out of your context; this session loaded 2 meta tools (~335)
and 1 find_tools answer with 15 tools (~3.9k).` Tokens are characters / 4, a rough figure, and a long session can load
more than the schemas would ([details](docs/features.md#how-it-works-step-by-step)). The
[explorer](#try-it-in-3-minutes-no-key) shows the three layers (tools, environment, memory) in one graph.

| At a glance | |
|---|---|
| Run it, no key | `git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python app.py`, then open http://127.0.0.1:8000 ([more](#try-it-in-3-minutes-no-key)) |
| Relate | Embedded, single-file mode: every tool graph is a committed `stores/*.rl`, with the environment and memory stores next to it ([why](#how-it-uses-relate)); Cypher 25 vector and full-text `SEARCH`, quantified path walks, `SHORTEST`, graph types with `KEY` constraints, Relate WebAssembly in the page; [query it yourself](#try-it-in-3-minutes-no-key) with the Relate CLI |
| API key | Optional. Provider, models and where the key goes: [Setup and run](#setup-and-run), `.env.example` |
| Needs | Python 3.11+ is all the page, the explorer and the MCP server need. Only `./check.sh` also uses [uv](https://docs.astral.sh/uv/) (`uvx`) and Node 18+ |
| Check the scores | `./check.sh`, keyless, about 12 minutes on 2 cores: it re-scores every agent run from the committed logs (`results/*.jsonl`), so no MCP servers or key are needed except one git server for the live demo; each run's rule was written before it in `PREREG.md` |
| Where edges come from | An LLM reads each tool definition once and writes `DEPENDS_ON` edges, each with a reason and a source; they are reviewed as a text diff (`stores/large.edges.txt`). Serving needs no LLM |
| Built | During the contest period: first commit 2026-12-02, after the Nov 11, 2026 start; no earlier code ([Built with](#built-with-ai-tools-and-third-parties)) |
| Repo | Topics `relate`, `relate-neo4j-hackathon`, `relatedb`; every store under 50 MB, no Git LFS; MIT license; AI tools and third parties: [Built with](#built-with-ai-tools-and-third-parties) |

![The recorded Graph Mug runs on the page, opening on the end frame, then replayed: with the 10 nearest tools the agent skips list_tables, a step the store marks required, makes a new table, inserts the mug there and says it added it; with Toolgraph it asks find_tools once, lists the tables, reads the schema and inserts into the shop's real table](docs/demo.gif)
*An earlier recording than the opening, with a different baseline (the 10 nearest tools from search, not the graph
with its edges deleted), made before the guards existed.*

**More results on real MCP servers, by kind of work** (two open models, three runs a task, checked on the servers
afterwards; runs done):

| Kind of work | 10 nearest tools (search) | Every tool in the prompt | **Toolgraph** |
|---|---|---|---|
| Software and git | 3/24 | 24/24 | **23/24** |
| Database writes | 7/24 | 24/24 | **23/24** |
| Reports from a database | 0/16 | 11/18 | **17/18** |
| Importing web data | 0/10 | 7/12 | **12/12** |
| Web research | 6/18 | 18/18 | **18/18** |
| Knowledge memory | 6/18 | 13/18 | **17/18** |
| Files and documents | 18/18 | 18/18 | **18/18** |
| Time and dates | 10/12 | 12/12 | **12/12** |
| Neo4j graph database, Neo4j's own MCP servers ([two](RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2) [task sets](RESULTS.md#neo4js-mcp-servers-on-relate-open-models-on-the-makerspace-evalneo4j5_agentpy-prereg-neo4js-mcp-servers-on-relate-open-models-on-the-makerspace)) | 21/96 | 72/96 | **73/96** |

Toolgraph finished 213 of 240 runs, every tool in the prompt 199 of 240, search alone 71 of 236 (4 runs incomplete),
and Toolgraph did so at about a fifth of the prompt of every tool. Split by kind of work from the recorded runs ([how](RESULTS.md#where-it-works-the-recorded-runs-by-domain-evaldomains_evalpy-after-the-fact-no-new-claim)); the Neo4j row is two pre-registered runs of 8 new tasks each.

- **[Open models, new domains, 126 tools](RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs):** Toolgraph finished 47/48 tasks (95% interval 89.1-99.6%[^wilson]),
  every tool in the prompt 36/48 (61.2-85.1%), the 10 nearest tools by search 6/44 (6.4-26.7%), at 5.1x fewer
  prompt tokens than every tool. That run was on an older `serve.py`; the same tasks on later code are the three
  graph-removed runs above: Toolgraph 38/48, 41/48 and, with the guards, 46/48.
- <!-- CODEX RUN 6, BEGIN: pooled numbers, 2 reps, 32 runs (16 per arm). The opening table repeats the 32-run accuracy and token figures. -->
  **[A frontier client, the Codex CLI, on 8 new Neo4j tasks](RESULTS.md#codex-client-ab-run-6-a-frontier-client-on-8-new-neo4j-tasks-evalcodex_agent506py-run6-prereg-codex-client-ab-run-6) (537 tools from 59 servers, 12 running and 47 listed only, 32 runs):** with
  every server connected, Codex made 12 calls to tools measured failing on Relate, in 7 of its 16 runs (`get_neo4j_schema` needs
  APOC, which Relate lacks; `write_neo4j_cypher` refuses `CREATE INDEX` and `CREATE CONSTRAINT`); with Toolgraph in
  front, none, at 38% fewer input tokens (103,113 vs 165,118 a run; uncached 10,385 vs 18,086, 43% fewer). Same
  accuracy, 16/16 either way, fewer failed calls in all (0.88 vs 1.12 a run), 35 s vs 38 s a run. The client was
  unmodified: gpt-5.6-sol in Codex's own harness, which already defers MCP tools behind its own search; Toolgraph ran
  keyless. The edge that pointed Codex to `relate.get_schema`, the schema tool of Relate's own MCP endpoint
  (`relate serve --mcp`), was written by hand after our builder missed it, and is labelled so in RESULTS.md. Reported as [relatedb/relate#1500](https://github.com/relatedb/relate/issues/1500); Relate added `apoc.meta.schema` in [#1515](https://github.com/relatedb/relate/pull/1515) (merged 2026-12-09, after 1.6.0), so from the next release `get_neo4j_schema` works on Relate and this edge is no longer needed. The method, the same
  unmodified client with and without the graph, is close to the one in William Lyon's
  [Relate post on coding agents](https://neo4j.com/blog/developer/your-coding-agent-can-read-the-code-give-it-the-history-with-relate-by-neo4j/).
  <!-- CODEX RUN 6, END -->
- **[Held-out tasks, 126 tools](RESULTS.md#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks):** 45/48 at 17.9k prompt tokens a run, against 43/48 at 87.8k for every
  tool (4.9x fewer).
- **[506 tools](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool):** 45/48 at 25.4k tokens against 41/48 at 650k (26x fewer).
- **[1,003 tools](RESULTS.md#large-real-catalog-held-out-tasks-on-1003-tools-large_agentpy-v3-1k-host-prereg-held-out-tasks-on-1003-tools-running-servers-only):** 46/48 at 17.4k tokens, searching the 66 tools of the servers the host runs (38/48 without that filter); every tool in the prompt does not fit, the API refuses it.
- **[AppWorld, which APIs a task needs](RESULTS.md#appworld-trials-the-graphs-tools-as-functions-dev-split-exploratory-prereg-appworld-trial) (457 APIs):** FEEDS edges take recall@20 from 0.47 to 0.77, about
  what AppWorld's own LLM API predictor reaches (0.675-0.791), with one LLM call that picks only the main tool. [Details](#outside-benchmarks-in-detail).

The agent runs above use two open-weight models (OpenAI's gpt-oss-120b and Alibaba's qwen3.6-35b-a3b), and OpenAI's gpt-5.6-sol in the Codex CLI for the
frontier-client run; each scored run's rule was written before it
([PREREG.md](PREREG.md)). More results (held-out tasks, catalog size, Neo4j's MCP servers, 1,003 tools) are under
[Results](#results). `./check.sh` re-scores every agent run keyless from the committed logs and stores; AppWorld's
are committed as counts only, because its data rule keeps the catalog and store out of git.

## Try it in 3 minutes, no key

```bash
git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py      # open http://127.0.0.1:8000 (another port: app.py 8011; a store too: app.py stores/demo.rl 8011)
```

Built and measured on `relate-db` 1.5.0 (pinned in `requirements.txt`). On 1.6.0 (released Dec 8, 2026) the committed
stores open read-only with the same counts, and `tests/test_acts.py` and `tests/test_guards.py` pass (checked by hand on
Dec 8, not part of `check.sh`); the agent runs were not repeated on it.

- **The landing page.** Type a task (try "Reply to the latest message in a Slack thread"): its steps light up on the
  126-tool graph in run order, each with its reason, with the Cypher Relate ran. Below: the guards A/B, what the agent
  knows at every call (tools in order, what's there, what happened last time, what worked), recorded runs replayed call
  by call (10 nearest tools vs Toolgraph), every run scored, where it works by domain, and two live demos: *Run it live*
  (the graph writes a skill from a failed run on the real git MCP server, under 10 seconds, needs `uvx`) and *Change git_add
  upstream* (its edges turn stale and the check exits 1).
- **The graph:** http://127.0.0.1:8000/explorer. Every tool of a store (126, 43, 43 with 18 skills, 1,003, or Neo4j's
  157 after fix v2) grouped by server; click a tool for what it needs first and what needs it (kind, required, reason,
  source, stale), describe a task to light its steps, ask why one tool needs another (a shortest path), each with its
  Cypher. Three layers in one graph, each toggled: the experience memory above the tools (a Skill USES its tools,
  DISTILLED_FROM done runs, AVOIDS a failed call) and the environment below (a Table LISTED_BY `list_tables`, a folder
  CONTAINS its files); on `large.rl` from a recorded session on the real sqlite and filesystem servers
  (`demos/layers_demo.py --record`), an empty layer says how to fill it.
- `./check.sh` (about 12 minutes on 2 cores, a progress line per stage; needs `uvx` from [uv](https://docs.astral.sh/uv/), e.g. `pip install uv`, Node 18+ and
  network the first time): every agent run re-scored from its committed log.

Without a key, search matches words: the main tool is right 25 of 40 times on our wordings, among the five shown 34 of
40 (one click); with a key an LLM picks (35-36 of 40). Word matching misses tasks that name a value instead of the
action: on large.rl the Graph Mug request matches "graph" and "product" to the memory server's tools, so keyless
`find_tools` returns no steps for it; with a key it returns `list_tables` then `write_query`. No Python at all: the
[static site](#static-site).

**Ask the committed graph yourself** with the [Relate CLI](https://relatedb.ai) (`curl -sSfL https://relatedb.ai/install.sh | bash`), no key.
`--load` reads the store into memory, so it works while `app.py` has the file open:

```bash
# what git_commit needs first, and why
relate --load stores/demo.rl "MATCH (:Tool {name:'git.git_commit'})-[d:DEPENDS_ON]->(p) RETURN p.name, d.kind, d.required, d.reason"
# everything move_file can depend on, up to 3 hops
relate --load stores/demo.rl "MATCH (:Tool {name:'filesystem.move_file'})-[:DEPENDS_ON]->{1,3}(p:Tool) RETURN DISTINCT p.name"
# Neo4j's MCP tools measured failing on Relate, the tool to use instead, and why
relate --load stores/neo4j3.rl "MATCH (t:Tool)-[d:DEPENDS_ON]->(f:Tool) WHERE d.instead_why IS NOT NULL RETURN t.name, f.name, d.instead_why"
```

### Ask the graph what happened

The [live page](https://yigitcankzl.github.io/toolgraph/#ask) runs queries in your browser, on Relate WebAssembly,
over a real run's environment graph (*Ask Relate*): gpt-oss-120b, asked to set a price "in the products table", sent
`UPDATE products ...`, and the guard refused it (`results/refusal-env/gpt-oss-120b-toolgraph-db_price-1.rl`, the run
the pre-registered rule picked). The tab also holds the tool graph's `DEPENDS_ON` and `VERIFIED_BY` edges among the
tools that run names (from `stores/large.rl`), so one query joins the refusal to the edge it acted on:
`sqlite.write_query` refused, because it `DEPENDS_ON` `sqlite.list_tables` ("Read the list of existing tables to
confirm the table referenced in the query"), which listed `items`, `notes`, `vendors` and `order_lines`. It takes your
own Cypher too. The model's next calls come from the run's log, shown under the answer. The agent saying "done" is not the record. Each session's effects and the guards' decisions are kept in the
environment graph: what was written, whether the read-back showed it, and what a guard refused and why (and, as
`retried_at`, when the same call was let through after). On the committed recording (scripted `serve.py`
sessions, no LLM, on the real sqlite and filesystem servers, `demos/layers_demo.py --record`: four `Session` nodes, a
fifth session only read and left none; the first sends an INSERT into a `products` table the shop doesn't have, the
table the recorded Graph Mug run made up; that run created it first, which the guards allow):

```bash
# refused, then written, in one row: the INSERT into products refused, then the script's next call wrote into items, a table list_tables listed
relate --load results/layers/large.env.rl "MATCH (s:Session)-[r:REFUSED]->(t:Tool) MATCH (s)-[c:CHANGED]->(x:Table)-[:LISTED_BY]->(l:Tool) WHERE c.at > r.at RETURN t.name AS refused, x.name AS then_wrote_into, l.name AS listed_by, split(r.why, '. ')[0] AS because"
# what a guard refused, and why
relate --load results/layers/large.env.rl "MATCH (s:Session)-[r:REFUSED]->(t:Tool) RETURN s.task, t.name, r.why"
# what each session changed, and whether the read-back showed it (null: no read whose arguments come from the
# write, so inserted rows are not read back yet; false: the read ran but did not show what was written)
relate --load results/layers/large.env.rl "MATCH (s:Session)-[c:CHANGED]->(x) RETURN c.tool, coalesce(x.name, x.path) AS target, c.verified_by, c.verified ORDER BY c.at"
```

From your own agent: Relate's MCP server hands it the same recording, read-only (tools `read_cypher` and
`get_schema`), so you can ask it "which calls did the guards refuse, and why?" or "which writes were not read back?":

```bash
relate serve -d results/layers/large.env.rl --mcp stdio --read-only   # from the repo folder; in an MCP config, the absolute path
```

On your own setup the same queries run on `~/.toolgraph/<name>.rl.env.rl` (next to the store `toolgraph init` made). The plugin's denials are not kept there; the proxy's refusals are.

## Use case

A developer's agent works through MCP servers across sessions: a shop database, a project folder, git. Three things go
wrong that no single prompt fixes. **It writes where nothing is.** Asked to *"Add a product called 'Graph Mug' that
costs 12.5 to the shop database"* with the 10 nearest tools, the same model made a new `products` table, wrote the mug
there and said it had added it; `items` was unchanged. Given `find_tools`, it listed the tables, read the schema and
inserted into `items` ([both runs](results/coldopen/), replayed by `./check.sh`;
[side by side](docs/results-table.md#the-cold-open-and-the-real-server-summary)). With the guards on, `call_tool` now
runs `list_tables` before that write itself if the agent skipped it, and refuses a write into a table the listing lacks (a CREATE TABLE is
not refused: the task may ask for a new table). On the 8 tasks of
the result above, runs without the edges wrote into a folder that did not exist in 29 of 48. **It forgets what is
there**, so every session lists the tables again or guesses; the environment graph keeps them. **It forgets what
happened**: yesterday's session inserted rows and left a push failing; the next session opens with that line.

Search alone does not supply the first steps either: a tool's prerequisites rarely sound like the request. In a pick
test on ToolLinkOS (573 fictional tools, nothing run), models shown all 573 tools and asked which ones a request needs
named the main tool and skipped its prerequisites (their picks held every needed tool 2-5% of the time, on a
300-request sample). Loading every tool costs tokens: the 573 definitions take 60,554 tokens, the 15 tools Toolgraph
returns 942 on average (`eval/tokens.py`), and on the real-server task sets our open-model harness used about 5x to
26x fewer prompt tokens with Toolgraph (MCPMark's long runs: 22% fewer on average).

Who has this problem: **developers using Claude Code, Codex or Cursor with MCP servers** day to day; **MCP gateways
and hosts** choosing which tools to expose per request; **platform teams with hundreds of internal tools**, where
"create ticket" needs "get project id" and "check permissions" first, and nobody wrote that down.

## How it works

![How Toolgraph works: your agent calls find_tools and call_tool; the Toolgraph proxy runs the guards before and after each call to your MCP servers; it reads the tool graph and reads and writes the environment graph and the experience memory, three single-file Neo4j Relate stores joined on the tool's name](docs/how-it-works.svg)

1. **Build.** An LLM reads each tool definition (any MCP server) and writes `DEPENDS_ON` edges into a Relate store,
   each with a kind (parameter, precondition, state read, fix), a one-line reason and its source. Keyless,
   `toolgraph init` reuses the shipped edges for tools it knows.
2. **Serve and act.** One MCP server gives the agent `find_tools` and `call_tool` in place of every tool of every
   server. `find_tools(task)` finds the main tool, walks its prerequisites and returns them in run steps. `call_tool`
   forwards each call to the real server and, with the guards (on by default; `TOOLGRAPH_GUARDS=0` turns them off),
   acts on the edges: it runs a read-only prerequisite first, refuses (once) a call whose required state-changing step
   has not run or an SQL write into a table the last listing lacks, and runs the `VERIFIED_BY` read after a write.
3. **Remember.** Next to the tool graph, `serve.py` keeps the environment graph (what the listing tools returned,
   marked stale by a write) and the session handoff (what each session changed, which writes the read-back confirmed,
   what a guard refused and why, and what it left failing) in `<store>.env.rl`,
   and the experience memory in `<store>.memory.rl`: failed-then-fixed calls become learned edges, chains that worked
   become skills, repeated failures become "fails here" proposals, each entering the graph only through review. A
   changed tool definition marks its edges stale. More (code mode, `feeds`, the impact report, Skills over MCP,
   mcpfs): [docs/features.md](docs/features.md).

## The graph writes its own skills

One agent stumbles once, the graph writes the lesson down as a skill, the next agent gets it right the first time.
`.venv/bin/python demos/skill_loop_demo.py` (keyless, under 10 seconds, needs `uvx`; scripted calls, real git MCP server, memory
and graph): `git_checkout` fails before `git_create_branch`; the memory writes `(:Skill)-[:USES {i}]->(:Tool)`,
`DISTILLED_FROM` its runs, with an `(:AntiPattern)` `GROUNDED_IN` the failed call; exported as a SKILL.md, accepted
and served over Skills over MCP, it leads the next agent to 0 failed calls in this scripted demo
([step by step](docs/features.md#the-graph-writes-its-own-skills), with the SKILL.md and the Cypher that traces it).
[Across models](RESULTS.md#cross-model-skill-transfer-evalskill_transferpy-prereg-cross-model-skill-transfer), following
skills learned from gpt-oss's runs, qwen's failed calls per task fell from 0.67 to 0.04 (24/24 done both ways).
An accepted skill is also a workflow: `run_workflow("skill.<name>", {"path": ...})` replays its steps with new values, no LLM per step ([how params are derived](docs/features.md#experience-memory)).

## How it uses Relate

| Relate feature | Where | What for |
|---|---|---|
| Embedded single-file store (`relate-db`) | every `.rl`; `relate.connect` | the tool graph ships and is reviewed as one file; the environment and memory stores sit next to it, joined on the tool's name |
| Cypher 25 `SEARCH` over a vector and a full-text index, filtered before the `LIMIT` | `toolgraph.search`, `NEIGHBORS` | the main tool; edges similar tools have |
| Quantified path patterns, `UNWIND` + `CALL` subqueries | `toolgraph.walk`, `walk_many`; `serve.ENTRIES` | prerequisites in one walk (edges most builders agree on first, ranked in the same query); the run order computed in the query |
| `SHORTEST` | `contracts.WHY` | why A needs B |
| `COUNT {}` / `EXISTS {}` subqueries, aggregation over run steps | `memory.RELEARN` | learned edges (support, contradictions, history) from agent runs, in one query |
| `UNWIND` + `OPTIONAL MATCH` + `UNION ALL` | `toolgraph.DRIFT` | tool definitions changed, added or removed since the graph was built |
| Graph types with `KEY` constraints | `contracts.GRAPH_TYPE`, `memory.GRAPH_TYPE`, `site/find.js` | Relate refuses malformed tools, edges and walk rules |
| Transactions | `toolgraph.reindex`, `contracts.enrich` / `mine`, `memory.atomic` | multi-statement writes land whole or not at all |
| `relate serve` (MCP `read_cypher`, Bolt), WebAssembly build | `eval/relate_mcp.py`, `site/` | the same graph for an agent, Neo4j Browser and a browser tab |

```
tool graph, <store>.rl (committed)
(:Tool {name, description, server, schema, def_hash, emb})-[:DEPENDS_ON {kind, required, reason, source, stale, votes}]->(:Tool)
(:Tool)-[:FEEDS {from_field, to_param, why, rank}]->(:Tool)   which result field fills which argument (gaps.py feeds)
(:Tool)-[:VERIFIED_BY {reason, source}]->(:Tool)   the read that shows a write landed (verify.py)
(:Tool)-[:CONSUMES]->(:Type)<-[:PRODUCES]-(:Tool)   (:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)   typed I/O; mined from call logs

environment graph and session handoff, <store>.env.rl (written by serve.py)
(:Table {server, name, seen_at, described_at, stale})-[:LISTED_BY]->(:Tool)   (:Table)-[:HAS_COLUMN]->(:Column {name, type})
(:Dir {server, path, seen_at, stale})-[:CONTAINS]->(:Dir|:File)   (:Dir)-[:LISTED_BY]->(:Tool)
(:Session {started_at, ended_at, task, handoff})-[:CHANGED {tool, at, kind, rows, verified_by, verified}]->(:Table|:File|:Dir|:Effect)
(:Session)-[:LEFT_OPEN]->(:Failure {tool, error, at})   (:Session)-[:REFUSED {at, why}]->(:Tool)   what a guard stopped

experience memory, <store>.memory.rl (written by serve.py)
(:Run)-[:STEP {i, ok, error, args}]->(:Tool)   (:Tool)-[:LEARNED {support, contra, runs}]->(:Tool)
(:Skill)-[:USES {i}]->(:Tool)   (:Skill)-[:DISTILLED_FROM]->(:Run)   (:Skill)-[:AVOIDS]->(:AntiPattern)-[:GROUNDED_IN {i}]->(:Run)
(:FailsHere {tool, error, count, runs, instead, status})   accepted: a fix edge on the tool graph (memory.py accept-fact)

Bash memory, one store per project (the Claude Code plugin)
(:Command {key, last_ok})-[:FAILED]->(:Failure)   (:Command)-[:FIXED_BY {count, last_at}]->(:Command)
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
number must persist and be committed, and the environment and memory must survive the session; not a directory,
because nothing writes to the tool graph during use (what the agent saw and did goes to the separate single-file
`<store>.env.rl` and `<store>.memory.rl`, so the reviewed file never changes under the agent). `relate serve -d stores/demo.rl --read-only --bolt 7687` ([Relate CLI](https://relatedb.ai))
opens it in Neo4j Browser ([how, with a screenshot](docs/details.md#open-the-graph-in-neo4j-browser)).

## Setup and run

Needs Python 3.11+. **Without a key:** the [3-minute steps](#try-it-in-3-minutes-no-key) above cover the page, the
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

With an OpenAI key, these three lines in `.env` (search stays full-text, since the stores hold qwen3-embedding-8b vectors):

```bash
OPENAI_API_BASE=https://api.openai.com/v1
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4.1-mini
```

A wrong key, base URL or model name never breaks a request: the answer falls back to keyless search, and the page and
`find_tools` say which call failed.

### Static site

No server, no install for the reader: `.venv/bin/python scripts/export_static.py` (Node 18+, `npm ci` in `frontend/` once)
builds `dist-static/`; `python3 -m http.server 8066 -d dist-static`, open http://localhost:8066. A task's steps, the
explorer's tool panel and *why* run in the tab on Relate WebAssembly, keyless; the live demos show recorded runs,
labelled. The explorer's Neo4j tab is local only (it reads `stores/neo4j3.rl` through app.py). Hosted at https://yigitcankzl.github.io/toolgraph/, rebuilt on each push to `main` ([publishing](docs/features.md#static-site-build-and-publish)).

## Use it with your own agent

One command (needs [uv](https://docs.astral.sh/uv/)):
`uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init` (in a clone: `.venv/bin/python init.py`).
It finds your MCP config (Claude Code, Codex, Claude Desktop, Cursor, VS Code; or `--config PATH`), asks each server for its
tools, builds `~/.toolgraph/<name>.rl` and, as a dry run, prints the one `toolgraph` entry that would replace your
servers (`--write` backs the file up, then writes it; `--undo` restores it). Keyless, a tool that matches one of the
126 in `large.rl` keeps its edges: as they are when only its arguments' descriptions changed upstream since (the current
mcp-server-git: 12 of 14 tools), marked stale when more changed; others are found by words. With a key, the LLM rebuilds
the changed tools' edges and builds the others'
([in full](docs/features.md#toolgraph-init-in-full)).

Or by hand, in your MCP host (Claude Desktop, Claude Code, Cursor...) with absolute paths; the demo servers run through
`npx` and `uvx` in `/tmp/tg-sandbox` (`mkdir -p /tmp/tg-sandbox && git init /tmp/tg-sandbox`):

```json
{"mcpServers": {"toolgraph": {"command": "/path/to/toolgraph/.venv/bin/python",
  "args": ["/path/to/toolgraph/serve.py", "/path/to/toolgraph/catalogs/servers.demo.json", "/path/to/toolgraph/stores/demo.rl"]}}}
```

The agent calls `find_tools("commit my changes")`, gets `git_commit` with what it needs first and why, and runs each
tool through `call_tool`. For your own servers (needs a key), four commands list their tools, build the graph and
serve it: [docs/features.md](docs/features.md#a-graph-for-your-own-servers). Two experimental parts, off by default
(the data graph, FEEDS): [docs/features.md](docs/features.md#experimental-off-by-default).
The first answer ends with what stayed out of the context, e.g. on the 8 servers of `large.rl`: `Toolgraph context: 66 tools on 8 running servers (~11k tokens of schemas) stay out of your context; this session loaded 2 meta tools (~335) and 1 find_tools answer with 15 tools (~3.9k).` (characters / 4, running servers only; the running total is the resource `toolgraph://session/context`; `TOOLGRAPH_CONTEXT_NOTE=off` turns it off; [details](docs/features.md#how-it-works-step-by-step)).

### Use it from an agent framework

`serve.py` is a plain stdio MCP server, so an agent framework's MCP client uses it with no Toolgraph code.
[`examples/openai_agents_agent.py`](examples/openai_agents_agent.py) (OpenAI Agents SDK: `MCPServerStdio` and
`OpenAIChatCompletionsModel` on the `.env` endpoint) gives the agent only Toolgraph's tools in front of the real sqlite
and filesystem servers, on a copy of `large.rl` in a temp sandbox. The task: add the Graph Mug to the shop database
and write a receipt into a folder that does not exist yet. It prints each call with Toolgraph's notes, then checks
the row and the file:

```bash
uv run --script examples/openai_agents_agent.py           # needs the key in .env; AGENT_MODEL=qwen3.6-35b-a3b to switch
uv run --script examples/openai_agents_agent.py --check   # keyless, no LLM: starts serve.py through the SDK, lists its tools (check.sh)
```

Run by hand 4 times on 2026-12-08 (openai-agents 0.26.2, gpt-oss-120b, `serve.py` keyless; not logged in `results/`, not a measurement). In one run the guards ran
`sqlite.list_tables` before the agent's INSERT and refused a write into a `products` table the listing lacked. The task
was done in 1 of 4: in the others the model created that table, named a tool wrongly or stopped with an empty reply.
Other MCP frameworks (LangGraph's MCP adapters, ...) should work the same way; they were not tested.

### Claude Code plugin

`/plugin marketplace add yigitcankzl/toolgraph`, then `/plugin install toolgraph@toolgraph` (needs uv). Its hooks put the
graph on every MCP tool call, even when the agent never calls `find_tools`: before a call (`mcp__<server>__<tool>`, or
`call_tool` through the proxy) the agent gets the required steps not run yet in this session, each with its edge's reason,
and a tool a store fact says fails on this setup is denied with the tool to call instead (`TOOLGRAPH_DENY=off`: a note only).
After a failed call it gets the same fact's replacement. From the experience memory, a call a skill's runs saw fail
(same tool, a step it failed without not run yet) gets that failure and the skill's steps, and the session opens with
the accepted skills listed. From the environment graph (`<store>.env.rl`, what `call_tool`'s listing tools returned in
earlier sessions; `TOOLGRAPH_ENV=off`: not read), a call on a server with fresh listings gets one line of its tables
(with columns when described) and folders, and the session opens with one such line per server. A write into a table
the listing lacks is denied as `call_tool` refuses it, once (the same call again goes through, said so;
`TOOLGRAPH_DENY=off`: a note); a read of a path in a listed folder that the listing lacks gets a note. A stale listing
(after a `CREATE TABLE` or a file write) says nothing. A direct MCP call's result goes into that environment graph as
`serve.py` would put it, so the plugin builds it without the proxy (not into the repo's own stores). The session also opens with the last `serve.py` session's handoff, one line from its calls: what it
changed and which failed call it left unresolved ([session handoff](docs/features.md#how-it-works-step-by-step)). Store: `TOOLGRAPH_STORE` or the plugin's `store` option, else
`~/.toolgraph/claude-code*.rl` from `toolgraph init`, else `stores/large.rl`; memory: `TOOLGRAPH_MEMORY` or the `memory`
option, else `<store>.memory.rl`. It reads the tool store and writes only the environment graph, about 0.3 s a call (Relate
loads the store); any error is a no-op. Self-test: `.venv/bin/python plugin/hooks/guard.py check`.
On Bash, the plugin learns per project (`${CLAUDE_PLUGIN_DATA:-~/.toolgraph}/commands-<hash>.rl`) which commands failed
and which command fixed them in the same session, and puts one line before the next run, never a deny:
``Toolgraph: `npm test` failed here before (Cannot find module 'vitest'); `npm install` fixed it (2 times).``
([Bash memory](docs/features.md#bash-memory-in-the-claude-code-plugin)).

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
| `<store>.env.rl` | The environment graph: tables, columns and directories the tools listed, with when (`TOOLGRAPH_ENV=off` turns it off), created by `serve.py`, git-ignored |
| `results/layers/large.{env,memory}.rl` | One recorded session's environment graph and experience memory on `large.rl` (`demos/layers_demo.py --record`: scripted `serve.py` sessions on the real sqlite and filesystem servers, four of them leaving a `Session` node): the explorer's layers when `stores/large.rl` has none of its own |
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
| [Catalog size: 126 / 300 / 506 tools](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool) | | 42/48, 38/45, 41/48 at 85k-650k | 43/48, 45/48, 45/48 at 18-25k |
| [1,003 tools, running servers only](RESULTS.md#large-real-catalog-held-out-tasks-on-1003-tools-large_agentpy-v3-1k-host-prereg-held-out-tasks-on-1003-tools-running-servers-only) | incomplete (API timeouts after 29 of 48 runs) | the API refuses the prompt | **46/48** at 17.4k |
| [Neo4j's MCP servers, 8 new tasks](RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2) | 9/48 | 33/48 at 183k | **36/48** at 31k |
| [Neo4j's MCP servers, 8 more new tasks](RESULTS.md#neo4js-mcp-servers-on-relate-open-models-on-the-makerspace-evalneo4j5_agentpy-prereg-neo4js-mcp-servers-on-relate-open-models-on-the-makerspace) | 12/48 | 39/48 at 138k | 37/48 at 27k |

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

## Limitations

- Not met, each pre-registered: the edges in `find_tools`' answer alone (38 vs 29, 41 vs 38 of 48); the guards on 8
  tasks written after them (44 vs 43) and at 1,003 tools (26 vs 32); carrying a session's record across a chain of sessions (64 vs 64 of 94); long
  tasks across four servers (2 of 12). Every run, with its rule: [RESULTS.md](RESULTS.md), [PREREG.md](PREREG.md),
  [JUDGES.md](JUDGES.md#receipts).
- A guard refused a real model's call in 2 of 96 runs, both in [one test](RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs): `find_tools` puts the listing first, the model
  usually runs it, and so sees the real tables. Other tools gate a call the agent already picked; Toolgraph also picks
  which tools run first, from the catalog's edges. The same answer also offers `sqlite.create_table` as a step only if
  needed (its builder edge says the table must exist before a write); all 8 runs that made a table the shop did not have
  called it after listing the tables, and the guard let them through. The baseline is the same code with the edges deleted; we did not run
  an agent told in its prompt to list the tables first. At 1,003 tools that store's required edge (`write_file` needs `create_directory`)
  refused 12 writes into folders that existed ([1,003 tools](RESULTS.md#guards-ab-on-1003-tools-tg_fresh1k-evalfresh_agentpy-prereg-guards-ab-on-1003-tools)). No read-back caught a failed write in a measured run (shown by tests and the
  scripted recording). SQL writes are not read back yet (no read takes the write's arguments), the eval harness keeps
  refusals but not the writes in the environment graph it saves, and the plugin's denials are not kept in it.
- Relate opens a store for one writer, so a second `serve.py` on the same store at the same time runs without the
  environment graph (its stderr says so; the tool graph is read-only and shared). Keyless search matches words and
  misses a task that names a value instead of the action (the Graph Mug request on `large.rl`); for the opening's shop
  task keyless `find_tools` gives no step order and labels `create_table` a main tool (the page asks you to pick one),
  where the measured runs picked the main tool with a key.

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
skills in the same graph. The skills follow William Lyon's [From Agent Memory to Portable Skills](https://neo4j.com/blog/genai/from-agent-memory-to-portable-skills/)
(distilled from recorded tool calls, reviewed before use). Relate's cookbook recipes for
[tool-call provenance](https://relatedb.ai/cookbook/tool-call-provenance/) and the
[agent trajectory timeline](https://relatedb.ai/cookbook/agent-trajectory-timeline/) log every call as nodes; the memory
store keeps runs the same way (`(:Run)-[:STEP]->(:Tool)`), while the environment graph keeps only effects and the guards'
decisions (`CHANGED {verified}`, `REFUSED {why}`). Relate's safe mode "judges the shape of a statement, not its effect";
the guards judge an MCP call against the tables and folders the agent saw. Another project on Relate, [Praveen23-kk/toolgraph](https://github.com/Praveen23-kk/toolgraph)
(a separate project with a similar name; none of its code is used here), routes tools with `SHORTEST` over their inputs
and outputs; what Toolgraph adds there is the measured agent runs on real MCP servers. [graph-tool-call](https://github.com/SonAIengine/graph-tool-call)
(MIT, PyPI) retrieves a tool together with the tools that produce its inputs, with an MCP adapter; it stops at
retrieval and leaves the call to the host, where Toolgraph's guards act at the call (the 46 vs 33 above came from
there, not from the list).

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

[^wilson]: Wilson score interval, z = 1.96: center (k + z²/2) / (n + z²), half-width z / (n + z²) ·
    sqrt(k(n - k)/n + z²/4). `python3 -c "from math import sqrt; z=1.96; f=lambda k,n: ((k+z*z/2-z*sqrt(k*(n-k)/n+z*z/4))/(n+z*z), (k+z*z/2+z*sqrt(k*(n-k)/n+z*z/4))/(n+z*z)); print([f(*x) for x in ((47,48),(36,48),(6,44))])"`.
    It treats each run as independent; runs of the same task are correlated, so a task-level interval would be wider.
