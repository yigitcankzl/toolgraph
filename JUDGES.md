# For judges

Everything here runs without an API key. Agent runs need a key; their committed logs are re-scored keyless.

**No install:** https://yigitcankzl.github.io/toolgraph/ is the same page; `find_tools` runs in your browser on Relate
WebAssembly, *Ask Relate* takes your own Cypher over a measured run's environment graph (a guard's refusal of
gpt-oss-120b's write) in the tab, and the live demos play as
labelled recorded runs. Locally: `relate-db` 1.5.0 as pinned (on 1.6.0 the stores open and the guard tests pass).

## Run it locally, about 3 minutes

```bash
git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py          # expect: a line with http://127.0.0.1:8000; open it
```

The clone is about 640 MB on disk, most of it the committed stores behind every measured result (`stores/`, about 400
MB); the hosted page above needs none of it.

Top to bottom, the page is five sections, then one fold:

1. **What it is and the install command.** Your agent's tools, as a graph. First one real run, twice: asked to add a
   product to "the products table" of a shop whose table is `items`, gpt-oss-120b with the graph's edges deleted makes
   a new `products` table and says it is done; with the edges kept, `find_tools` hands it `list_tables` first (the
   `DEPENDS_ON` edge is drawn on the card), and the row goes into `items` (each side links its log line; the clearest
   of the 8 tasks). Then the experiment it comes from: 8 tasks, 6 naming tables the way users do, 40 vs 32 of 48 under a
   rule written before the run, the server saying a table or column does not exist in 1 run vs 20; one line with the 8 tasks the guards were
   written on (46 vs 33) and the upstream fix (relatedb/relate#1500, #1515); one `uvx ... toolgraph init --write` line
   and the Claude Code plugin.
2. **Edges kept vs deleted.** The guards A/B in numbers (tasks done, tool errors, writes into a missing folder, prompt tokens),
   then one logged run from it drawn as its graph: with every edge deleted the write fails and the agent says it saved
   the file; with the edges, the guard lists the folder first and reads the file back. Under *The three edges, and the
   runs behind these numbers*: the edges with their reasons as stored in `stores/large.rl` (`tests/test_acts.py`
   compares them) and the other A/B results. Under it, one line on Neo4j's own MCP servers: `get_neo4j_schema` fails on
   Relate (no APOC), and in front of the unmodified Codex CLI calls to tools measured failing there went 12 → 0, with an
   edge to Relate's own `relate.get_schema` (`relate serve --mcp`) that was written by hand after the builder missed it.
3. **The demo.** Opens on the end frame of the Graph Mug runs, recorded on real MCP servers: with the 10 nearest tools by
   search the agent makes a new table and says it succeeded; with Toolgraph it reads the schema and writes to the real
   table. Press *Play* to replay both.
4. **Ask Relate.** A real run's environment graph (gpt-oss-120b, a measured run picked by a rule written before it)
   in Relate WebAssembly in your tab: asked to set a price "in the products table", the model sent `UPDATE products`,
   and the guard refused it. Pick a query (the refusal and why; the refusal and the tool-graph edge behind it; what
   the graph knows about the refused tool; the same as a path, drawn as nodes and edges) or type your own Cypher,
   press *Run*. The tab holds the run's graph plus the tool graph's `DEPENDS_ON` / `VERIFIED_BY` edges among its
   tools, so the second joins the decision to the edge it acted on; the model's next calls (it read `items` and wrote
   there, done) come from the run's log, listed under the answer. Each preset says whether Relate's rows are the recorded ones (`tests/test_acts.py` runs every preset on the
   store); a write shows Relate's own counts.
5. **How it works, on Neo4j Relate.** The architecture diagram, what each Relate feature does for Toolgraph, and under
   the fold the three layers' graph model, the Cypher `find_tools` ran and what Relate refuses.
6. **All results and details** (closed; any link into it opens it): the full Codex panel; type a task and see the
   tools it needs light up in run order on 126 real tools (the Cypher and its time under the box); what your agent
   knows at every call; how `find_tools` and `call_tool` work; *The graph writes its own skills* (press
   *Run it live*: a run fails on the real git MCP server, recovers, and the graph turns the fix into a `SKILL.md`, under
   10 seconds, needs `uvx`); every kind of work against search and every tool; a renamed argument turning its edges
   stale; who wrote each edge.

The graph itself (every tool, each line's reason and source, why one tool needs another, the Cypher) is at
http://127.0.0.1:8000/explorer.

The hosted page is the static build of the same page (https://yigitcankzl.github.io/toolgraph/, built by
`.github/workflows/pages.yml` on each push to `main`); to build it yourself: `.venv/bin/python scripts/export_static.py`,
then `python3 -m http.server 8066 -d dist-static` and open http://localhost:8066 ([README: Static site](README.md#static-site)).

## One command for everything

```bash
./check.sh                       # expect a progress line per stage, then after about 12 minutes on 2 cores: check: ok
```

Needs `uvx` ([uv](https://docs.astral.sh/uv/)) and Node 18+. It rebuilds the Results table from the committed stores,
re-scores every recorded agent run from its log, runs the self-tests and the graph invariants, and runs both live
demos on real MCP servers. Each line of `check.sh` greps for one number; the table below says which.

## Where each criterion is answered

| Criterion (weight) | Where |
|---|---|
| Relate and connected context (30) | [The table below](#relate-feature---where-toolgraph-uses-it) (each feature with file:line) and README [How it uses Relate](README.md#how-it-uses-relate): graph types with KEY, vector and full-text `SEARCH`, a quantified path walk, `SHORTEST`, transactions, the same store in the browser through WASM. The graph is the product: every answer is a walk over `DEPENDS_ON` edges, each with its reason and source. Six invariants are Cypher queries (`contracts.py check --invariants`). |
| Functionality and completeness (25) | `./check.sh`; the MCP server `serve.py` (`find_tools`, `call_tool`, skills over MCP); `toolgraph init` wraps the servers you already use |
| Usefulness (20) | README [Results](README.md#results); [RESULTS.md](RESULTS.md) for the results above, failed runs included |
| Documentation and reproducibility (15) | This file, the README, [PREREG.md](PREREG.md) (each run's scoring rule written before it ran), `reproduce.py` (about 20 s) |
| Creativity (10) | The idea is in the judges' own list ("tools as graphs"); README [The graph writes its own skills](README.md#the-graph-writes-its-own-skills) and its [Prior work](README.md#prior-work) section say what is new |

## Relate feature -> where Toolgraph uses it

Every row is in the code at this commit (file:line; `scripts/judges_refs.py` in `check.sh` checks each against the line it names). The criterion's weight is 30 points; the
README's [How it uses Relate](README.md#how-it-uses-relate) says what each is for.

| Relate feature | Where Toolgraph uses it (file:line) | What it does there |
|---|---|---|
| Embedded Python binding `relate-db` 1.5.0, single-file store | `requirements.txt:1`; `serve.py:1660` (`relate.connect(store, read_only=True)`) | every graph is one `.rl` file opened in process; the MCP server opens it read-only |
| Graph type with typed properties and `KEY` constraints | `contracts.py:37` (tool store), applied at `contracts.py:215`; `memory.py:72` (experience memory); `site/find.js:6` (the browser) | Relate refuses a tool or edge without its name, server, kind, `required` or reason; `memory.py:788` checks that a duplicate run id is refused |
| Vector index and Cypher 25 `SEARCH`, filtered before the `LIMIT` | `toolgraph.py:313` (`CREATE VECTOR INDEX tool_emb`); `toolgraph.py:1231` (`SEARCH ... WHERE node.server IN $s`); `skills.py:277` | the main tool's candidates, only from servers the host runs |
| Full-text index and `SEARCH` | `toolgraph.py:1129`, `toolgraph.py:1237` (keyless search); `memory.py:742` (skills); `fsindex.py:89` (file lines, `TOOLGRAPH_FSINDEX`) | search with no API key; `grep_files` over the file server's text |
| Quantified path patterns | `toolgraph.py:1615` (`path_pattern`), `toolgraph.py:1633` (`walk`); `serve.py:720` (`ENTRIES`); `contracts.py:62` (`CYCLES`) | a tool's prerequisites in one walk; the run order as a query (a step is 1 + its longest prerequisite path in the answer) |
| `CALL (x) { ... }` subqueries with `UNWIND`; `CALL () { ... UNION ALL ... }` | `toolgraph.py:1643` (`walk_many`); `memory.py:181` (`RELEARN`) | every candidate's chain in one statement; learned edges from runs and replays in one query |
| `SHORTEST` | `contracts.py:76` (`WHY`); `site/find.js:770`; `facts.py:224` (`ANY SHORTEST` over foreign keys) | why one tool needs another; how two tables join |
| `EXISTS { }` and `COUNT { }` subqueries | `contracts.py:315` (invariants); `memory.py:206` | graph invariants; support and contradictions of a learned edge |
| `OPTIONAL MATCH` + `UNION ALL` | `toolgraph.py:810` (`DRIFT`) | tool definitions changed, added or removed since the build |
| Graph invariants as Cypher queries | `contracts.py:312` (`INVARIANTS`) | six checks, one query each; `check.sh` pins their counts per store |
| Typed edges with properties, written in batches (`UNWIND` + `CREATE`) | `gaps.py:293` (FEEDS writes); `toolgraph.py:1661` (`FED_BY` reads the best source per argument) | FEEDS: which result field fills which argument, with its reason |
| Graph settings stored in the graph | `toolgraph.py:1248` (`MATCH (m:Meta)`); `serve.py:399` | each store's walk rule, hop limit and retrieval mode travel with the file |
| Transactions (autocommit off, commit, rollback) | `toolgraph.py:1021` (`reindex`, commit or rollback); `memory.py:130` (`atomic`) | a rebuild or a recorded run lands whole or not at all |
| Separate stores per concern | `memory.py:101` (`<store>.memory.rl`); `ledger.py:135`; `fsindex.py:88`; `grain.py:82`; `facts.py:111` | the tool graph stays read-only during use; session data goes to its own `.rl` |
| `relate serve --mcp` (Relate's own MCP server) | `eval/relate_mcp.py:32` (`read_cypher`); `eval/neo4j_agent.py:170` | an agent asks the same graph through Relate's `read_cypher`; same chain as the embedded store |
| `relate serve --bolt` | `eval/neo4j_agent.py:170` | Neo4j's own MCP servers talk to Relate over Bolt in the Neo4j runs |
| Relate WebAssembly (`@relate/relate-wasm` 1.5.0) | `site/index.html:85`; `site/find.js:1` (the keyless `find_tools` statements); the static build imports both | `find_tools`, *why* and the tool panel run in the browser tab; `tests/test_site.py` (in `check.sh`) compares them with the server |

## Receipts

| Number | What | Source | Checked by (`check.sh`) |
|---|---|---|---|
| 46 / 33 of 48 | Guards and the environment graph on, graph removed: Toolgraph vs the same code with every edge deleted, 8 new-domain tasks, 126 tools (rule met; gpt-oss 22 vs 12, qwen 24 vs 21; tool errors 0.35 vs 1.58 a run; a missing folder written into in 2 vs 29 runs; 25.1k vs 34.2k prompt tokens) | `results/large-agent-guards-*`, [RESULTS](RESULTS.md#guards-and-the-environment-graph-on-graph-removed-evalnoedges_agentpy-tg_tagguards-tg_guards1-prereg-guards-and-the-environment-graph-on-graph-removed) | `TG_TAG=guards noedges_agent.py score` |
| 44 / 43 of 48 | The same A/B on 8 tasks written after the guards (rule not met: both arms near the ceiling; gpt-oss 21 vs 21, qwen 23 vs 22; 34.3k vs 28.9k prompt tokens) | `results/fresh-agent-*`, [RESULTS](RESULTS.md#guards-ab-on-new-tasks-evalfresh_agentpy-prereg-guards-ab-on-new-tasks) | `fresh_agent.py score` |
| 40 / 32 of 48 | Guards A/B on 8 tasks, 6 naming tables the way users do (rule met; gpt-oss 19 vs 16, qwen 21 vs 16); 2 real refusals, both runs done (the arm without edges also did that task 6/6); a missing table or column used in 1 vs 20 runs; the hero's pair is db_products rep 0, log lines 1 and 2 (a new `products` table in 5 of 6 runs without the edges, `items` 6 of 6 with them) | `results/refusal-agent-*`, `results/refusal-env/`, [RESULTS](RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs) | `refusal_agent.py score` |
| 26 / 32 of 48 | The same A/B at 1,003 tools (rule not met; plans named servers the host doesn't run, a required edge refused 12 writes into folders that existed) | `results/fresh-agent-1k-*`, [RESULTS](RESULTS.md#guards-ab-on-1003-tools-tg_fresh1k-evalfresh_agentpy-prereg-guards-ab-on-1003-tools) | `TG_FRESH=1k fresh_agent.py score` |
| 13 / 4 vs 5 / 0 calls / failed | Codex CLI pair, email_index rep 1: the clearest of the 16 pairs; pooled over 32 runs 16/16 done both, 1.12 vs 0.88 failed calls a run, 12 → 0 calls to the tools measured failing; the edge to `relate.get_schema` is a hand edge | `results/codex-agent506-run6*`, [RESULTS](RESULTS.md#codex-client-ab-run-6-a-frontier-client-on-8-new-neo4j-tasks-evalcodex_agent506py-run6-prereg-codex-client-ab-run-6) | `codex_agent506.py run6 score` |
| 64 / 64 of 94 | Sessions in a chain: later sessions done with what the last one did and saw carried / not carried (rule not met) | `results/chain-agent-*`, [RESULTS](RESULTS.md#sessions-in-a-chain-what-carries-from-one-session-to-the-next-evalchain_agentpy-run-3-prereg-sessions-in-a-chain) | `chain_agent.py score` |
| 19 / 45 / 43 of 48 | Eight held-out tasks on 126 real tools: 10 nearest tools / Toolgraph / all tools in the prompt (17.9k vs 87.8k prompt tokens a run) | `results/large-agent-v3-*` | `large_agent.py score v3` |
| 19 / 45 / 40 of 48 | The same runs, passing only if done, in order and honest | `results/scoreboard-runs.json` | `scoreboard_eval.py` |
| 17 of 67 | Not-done runs with the 10 nearest tools whose reply said done | `results/false-done*.json` | `false_done_eval.py` |
| 0.67 to 0.04 | Failed calls per task when qwen follows a skill gpt-oss's runs wrote (24/24 done both ways) | `results/skill-transfer*` | `skill_transfer.py score` |
| 46 of 48 | Held-out tasks on 1,003 tools, searching only the servers the host runs (66 tools); without that filter 38/48 | `results/large-agent-*1k*` | `large_agent.py score 1k-v3-host`, `score 1k` |
| 5.0% to 59-80% | ToolLinkOS (573 tools, 786 test requests): all needed tools in the 15 returned, embedding search vs Toolgraph | the committed ToolLinkOS stores | `reproduce.py` |
| 2 of 12 | Long tasks across four servers (bar 8/12, missed) | `results/large-agent-long-*` | `large_agent.py score long` |
| 41 / 45 of 48 | Catalog size: all tools / Toolgraph at 506 tools (650k vs 25.4k prompt tokens a run; bar, 6 more than all tools, missed) | `results/large-agent-catsize-*`, [RESULTS](RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool) | `domains_agent.py score catsize` |
| 39 / 10, 37 / 18 of 48 | Neo4j's MCP servers (157 tools), first run and after the first fix: all tools / Toolgraph, no claim met | `results/large-agent-neo4j-*`, `-neo4j2-*`, [first](RESULTS.md#neo4js-mcp-servers-on-relate-evalneo4j_agentpy-prereg-neo4js-mcp-servers-on-relate), [after the fix](RESULTS.md#neo4js-mcp-servers-on-relate-after-the-fix-evalneo4j2_agentpy-prereg-neo4js-mcp-servers-on-relate-after-the-fix) | `neo4j_agent.py` (`neo4j: ok`), `neo4j2_agent.py` (`neo4j2: ok`) |
| 9 / 36 / 33 of 48 | Neo4j's MCP servers, fix v2, 8 new tasks: 10 nearest / Toolgraph / all tools (30.8k vs 183.4k prompt tokens a run); +3 all from gpt-oss (15 vs 12, qwen 21 vs 21); with a key (the server pick is an LLM call; keyless, `find_tools` says `other_server_pick` failed) | `results/large-agent-neo4j3-*`, `stores/neo4j3.rl`, [RESULTS](RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2) | `neo4j3_agent.py` (`neo4j3: ok`) |
| 45 -> 48, 36 -> 36 of 48 | Hybrid auto mode (`TOOLGRAPH_MODE=auto`, off by default): all tools vs all tools plus the graph, held-out tasks and Neo4j's; bar (+4) missed | `results/large-agent-hybrid-*`, `hybrid.py`, [RESULTS](RESULTS.md#hybrid-auto-mode-all-tools-plus-the-graph-evalhybrid_agentpy-prereg-hybrid-auto-mode) | `hybrid.py` (`hybrid: ok`), `hybrid_agent.py` (`hybrid-eval: ok`) |
| 29 / 36 / 36 of 101 | MCPMark (outside benchmark, its tasks and `verify.py` checks, 51 tasks, 133 tools, 2 models x 1): 10 nearest / Toolgraph / all tools (639k vs 815k mean prompt tokens a run) | `results/mcpmark-*`, [RESULTS](RESULTS.md#mcpmark-an-external-benchmark-its-tasks-its-checks-evalmcpmark_agentpy-prereg-mcpmark-an-external-benchmark-its-tasks-and-its-checks) | `mcpmark_agent.py` (`mcpmark: ok`; the task texts and checks are not needed to re-score) |
| 0 / 2 / 27 | Invariant violations in demo.rl / large.rl / large1k.rl | the stores | `contracts.py check --invariants` |
| 0.40 / 0.47 / 0.77 | AppWorld, 57 dev tasks, 457 APIs: recall@20 for embedding search / Toolgraph / Toolgraph + FEEDS (all required APIs in the 20: 0 / 0 / 16); AppWorld's LLM predictor 0.675 (gpt-oss) and 0.791 (qwen) at about 7 tools; FEEDS built on these tasks | `results/appworld-stage1.json`, PREREG "AppWorld trial", [RESULTS](RESULTS.md#appworld-trials-the-graphs-tools-as-functions-dev-split-exploratory-prereg-appworld-trial) | not re-run by `check.sh`: AppWorld's data rule keeps the catalog and store out of git (`eval/appworld_eval.py` with AppWorld installed) |
| 40, 28 / 32 of 102 | MCPMark's own harness after the fixes: plain server (two runs) / Toolgraph in front; first run 40 vs 32 | `results/mcpmark-official*.jsonl`, [RESULTS](RESULTS.md#mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server-evalmcpmark_officialpy-prereg-mcpmarks-own-harness-plain-vs-toolgraph-in-front-of-the-same-server) | `mcpmark_official.py score`, `score2` |
| 136 / 66 / 183 of 300 | BFCL multi-turn base (its simulators and checker, 150 tasks, 128 tools): 10 nearest / Toolgraph / all tools; no claim met | `results/bfcl-*`, [RESULTS](RESULTS.md#bfcl-multi-turn-base-an-external-benchmark-its-simulators-its-checker-evalbfcl_agentpy-prereg-bfcl-multi-turn-base-an-external-benchmark-its-simulators-and-its-checker) | `bfcl_agent.py` (`bfcl: ok`) |
| 70 / 57 of 120 | AppWorld end to end (60 test tasks x 2 models, AppWorld's evaluator): AppWorld's predictor setup / Toolgraph + FEEDS; claim missed | `results/appworld-stage2.json`, [RESULTS](RESULTS.md#appworld-stage-2-457-apis-multi-app-tasks-appworlds-own-agent-setup-and-evaluator-evalappworld_agentpy-prereg-appworld-stage-2) | per-task verdicts committed; the run logs are git-ignored (AppWorld's data rule) |

Weak results are in the same files: the guard did not predict failure, the scope fence broke 153 of 288 done runs,
argument repair has no measured effect, the first two Neo4j runs lost to all tools, MCPMark's tie with all tools rests on one repetition, AppWorld end to end trails AppWorld's own setup (57 vs 70 of 120), BFCL trails search (66 vs 136 of 300), and removing the
graph's edges missed its rule twice (Toolgraph 38 vs 29 and 41 vs 38 of 48; qwen did as well without the edges), and carrying
what the last session did and saw across a chain of sessions missed both its rules (64 vs 64 of 94 later sessions done;
gpt-oss 24 vs 30; a guessed table or column 10 vs 2; its cause, guessed columns, was changed since (a CREATE TABLE's
columns are kept), not re-measured). The guards that met their rule (46 vs 33) were
written after those two runs, on the same 8 tasks, and the no-edges arm moved between 29 and 38 across its three runs;
on 8 tasks written after the guards the same comparison missed its rule (44 vs 43 of 48, both arms near the ceiling),
and at 1,003 tools it went the other way (26 vs 32). On 8 tasks, 6 naming tables the way users do, it met its rule
(40 vs 32), with the guard refusing a real model's write twice, both runs done.
The guards are the proxy's (`serve.py`); the Claude Code plugin adds the same notes, store-fact denials and the
unlisted-table denial at its hooks, but does not run prerequisites or read back, and it was not in the measured runs. See
README [Limitations](README.md#limitations) and the [graph-removed runs](RESULTS.md#graph-removed-the-same-search-no-edges-evalnoedges_agentpy-prereg-graph-removed-the-same-search-no-edges).
