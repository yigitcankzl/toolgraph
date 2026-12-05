# For judges

Everything here runs without an API key. Agent runs need a key; their committed logs are re-scored keyless.

## 60 seconds in the browser

```bash
git clone --depth 1 https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py          # expect: a line with http://127.0.0.1:8000; open it
```

Top to bottom, the page is:

1. **The graph.** 126 real tools from 15 official MCP servers. Type a task ("Reply to the latest message in a Slack
   thread") and the tools it needs light up in run order. The Cypher that ran and its time are under the box.
2. **The demo.** The same model on the same shop database, recorded on real MCP servers: without Toolgraph it makes a
   new table and says it succeeded; with Toolgraph it reads the schema and writes to the real table.
3. **The scoreboard.** Every recorded run, passing only if it finished, ran the steps in order and did not claim a
   result it did not get. Click a cell to replay that run.
4. **The graph writes its own skills.** Press *Run it live*: a run fails on the real git MCP server, recovers, and the
   graph turns the fix into a `SKILL.md` that the next session follows with 0 failed calls (under 10 seconds, needs `uvx`).
5. **It keeps itself right.** A tool's argument is renamed upstream: its edges turn stale and the check exits 1.

The graph itself (every tool, each line's reason and source, why one tool needs another, the Cypher) is at
http://127.0.0.1:8000/explorer.

No install: a static build of the same page runs `find_tools` in the browser on Relate WebAssembly and shows the live
demos as labelled recorded runs (`.venv/bin/python scripts/export_static.py`, then `python3 -m http.server 8066 -d dist-static`
and open http://localhost:8066; [README: Static site](README.md#static-site)). The hosted link will be added at
submission.

## One command for everything

```bash
./check.sh                       # expect a progress line per stage, then after about 2 minutes: check: ok
```

Needs `uvx` ([uv](https://docs.astral.sh/uv/)) and Node 18+. It rebuilds the Results table from the committed stores,
re-scores every recorded agent run from its log, runs the self-tests and the graph invariants, and runs both live
demos on real MCP servers. Each line of `check.sh` greps for one number; the table below says which.

## Where each criterion is answered

| Criterion (weight) | Where |
|---|---|
| Relate and connected context (30) | README [How it uses Relate](README.md#how-it-uses-relate): graph types with KEY, vector and full-text `SEARCH`, a quantified path walk, `SHORTEST`, transactions, the same store in the browser through WASM. The graph is the product: every answer is a walk over `DEPENDS_ON` edges, each with its reason and source. Six invariants are Cypher queries (`contracts.py check --invariants`). |
| Functionality and completeness (25) | `./check.sh`; the MCP server `serve.py` (`find_tools`, `call_tool`, skills over MCP); `toolgraph init` wraps the servers you already use |
| Usefulness (20) | README [Results](README.md#results); [RESULTS.md](RESULTS.md) for every run, failed ones included |
| Documentation and reproducibility (15) | This file, the README, [PREREG.md](PREREG.md) (each rule written before its run), `reproduce.py` (about 20 s) |
| Creativity (10) | The idea is in the judges' own list ("tools as graphs"); README [The graph writes its own skills](README.md#the-graph-writes-its-own-skills) and its [Prior work](README.md#prior-work) section say what is new |

## Receipts

| Number | What | Source | Checked by (`check.sh`) |
|---|---|---|---|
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

Weak results are in the same files: the guard did not predict failure, the scope fence broke 153 of 288 done runs,
argument repair has no measured effect, the first two Neo4j runs lost to all tools, and MCPMark's tie with all tools rests on one repetition. See README [Limitations](README.md#limitations).
