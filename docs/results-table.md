# Results at a glance

Every result in one place, one row each, moved from the README on Dec 4 (no number changed). The full write-ups, the
rejected variants and each look at a test split are in [RESULTS.md](../RESULTS.md); the rules were written first in
[PREREG.md](../PREREG.md). `./check.sh` re-scores the real-server rows from
the committed logs, without a key; `reproduce.py` rebuilds the ToolLinkOS table from the committed stores.

## The cold open and the real-server summary

Same model, same request, 126 real MCP tools, real servers: *"Add a product called 'Graph Mug' that costs 12.5 to the
shop database."* ([both runs, verbatim](../results/coldopen/); `./check.sh` replays their calls on the real sqlite server)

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
doesn't, loading everything is not an option and the graph decides what to load ([Results](../README.md#results)).

On the page, the recorded runs of the held-out task "change the price of the Node Notebook": 10 nearest tools 1/6
done, Toolgraph 6/6.

## ToolLinkOS and every real-server test

Measured on [ToolLinkOS](https://github.com/EliasLumer/Graph-RAG-Tool-Fusion-ToolLinkOS): 573 tools, 1569 requests,
labelled with every tool each request needs. The labels are **never shown to the builder**. The method was
pre-registered ([PREREG.md](../PREREG.md)), builder changes were chosen on a dev split, and the scores are on 786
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
| [126 real MCP tools](../RESULTS.md#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run): 15 servers, 8 running; 8 tasks x 2 models x 3 | 10 nearest tools 25/48 (wrong end states reported as success); all 126 tools 48/48 at 71k tokens a run | **48/48** at 13.6k tokens, 6.0 turns (all tools: 4.5) | second run, after two fixes partly chosen on these tasks (first: 45/48); in 10 runs the model also called tools directly, which a strict host would refuse |
| [Eight held-out tasks, same 126 tools](../RESULTS.md#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks): written before the run, graph and product unchanged; 2 models x 3 | 10 nearest tools 19/48 (misses table names, `git_add`, `git_show`); all 126 tools 43/48 at 87.8k tokens a run (addendum, pre-registered after the other two arms ran) | **45/48** at 17.9k tokens, 0.42 tool errors a run (flat: 2.19; all tools: 0.06) | two misses: the LLM's no-match check wrongly answered "no tool can do this"; the all-tools misses (and one of Toolgraph's) named the memory entities by SKU |
| [1,003 real MCP tools](../RESULTS.md#large-real-catalog-third-run-1003-tools-the-catalog-does-not-fit-large_agentpy-1k-prereg-large-real-catalog-third-run): 100 servers, 290k tokens of definitions, same tasks | all tools: the API refuses 48/48; 10 nearest 25/48 at 12.8k | **38/48** (bar: 40, missed) at 28.6k, 8.3 turns | each loss called a look-alike server that wasn't running; post hoc, searching and walking only the running servers: 44/48 at 15.4k (66 tools offered, which would fit); that setting on the 8 held-out tasks, pre-registered: **46/48** at 17.4k. The graph is `large1k.rl` |
| [Two long tasks across four real servers](../RESULTS.md#long-tasks-across-four-servers-large_agentpy-long-prereg-long-tasks-across-four-servers): sqlite, filesystem, git and memory, about 12 calls each (a report from the shop database, committed on a new branch, suppliers into memory); 2 models x 3, 30 turns | 10 nearest tools 0/10 (none of them reads the database or writes a file; 2 runs stopped by API timeouts); all 126 tools 3/12 at 446k tokens a run | 2/12 at 122k tokens (bar: 8, missed) | Toolgraph's runs found the tables, wrote the report and filled memory, then lost on git: 5 of 10 misses committed on main, because large.rl has no edge to `git_checkout` and `find_tools` on the whole request leaves it out |
| [The long task again, after learning from the runs](../RESULTS.md#long-tasks-does-the-graph-learn-the-missing-step-evallong_learnpy-large_agentpy-long-learned-prereg-long-tasks-does-the-graph-learn-the-missing-step): 466 recorded runs fed to the experience memory, everything it promoted accepted by a fixed rule (no hand edits), then 3 new variants of the long task; 2 models x 3 | Toolgraph on the original graph 3/18 | 1/18 with the learned graph (bar: 4 more than without, missed; not an improvement we claim) | It learned the missing edge (`git_checkout -> git_create_branch`, verified by replay) and the right git skill, but also 61 skills in all, 38 judged wrong and 8 harmful: one distilled from two runs that committed on main came first in find_tools' answers and the agents followed it. A run counts as a success when its last call works, not when the task is done |
| [The long task, learning from done runs only](../RESULTS.md#long-tasks-learning-from-done-runs-only-evallong_learnpy-learn2-large_agentpy-long-learned2-prereg-long-tasks-learning-from-done-runs-only): learning again with skills only from runs reported done (`toolgraph/outcome`) and a refusal rule (a step not in the graph, or before a required prerequisite); same 466 runs, same 3 variants, both arms re-run; 2 models x 3 | Toolgraph on large.rl 3/18 | 5/18 with the new learned graph (rule missed: 1 harmful skill left; no improvement claimed) | 46 skills accepted (26 wrong, 1 harmful; before 61, 38, 8), 3 refused. The harmful one came from done runs: chains() drops a main tool's earlier call, so "checkout, add, commit, checkout main" became "commit, then checkout". Main untouched in 18/18 learned runs vs 11/18 |
| [New domains, traps fixed before the runs](../RESULTS.md#new-domains-traps-fixed-before-the-runs-evaldomains_agentpy-new-prereg-new-domains-traps-fixed-before-the-runs): web research, reports from a database, importing web data; 8 tasks on the running servers, the trap rules committed before any run; 2 models x 3 | 10 nearest tools 6/44 (4 incomplete); all 126 tools 36/48 at 164k tokens a run | **47/48** at 32k tokens | Toolgraph ahead of the 10 nearest tools and of all tools (both pre-registered bars met); the all-tools gap is one model: qwen called `sqlite.query`, a tool the server doesn't have, in 11 runs (gpt-oss with all tools 23/24). Runs that fell into a pre-registered trap: 18 / 13 / 9 (the trap bar, 6 fewer, missed); said done when not: 7 of 38 / 1 of 1 / 1 of 12 |
| [Neo4j's own MCP servers on Relate](../RESULTS.md#neo4js-mcp-servers-on-relate-evalneo4j_agentpy-prereg-neo4js-mcp-servers-on-relate): mcp-neo4j-cypher, -memory, -data-modeling and Relate's MCP on Relate over Bolt, among the 126 tools (157); 8 tasks checked on the database, traps fixed before the runs; 2 models x 3 | 10 nearest tools 9/47 (1 incomplete); all 157 tools **39/48** at 185k tokens a run | 10/48 at 50k tokens | no claim met: not ahead of the 10 nearest tools, all tools finish more. The builder's optional edges from the Cypher write tools to the data-modeling generators fill every write chain to the 15-tool cap with data-modeling and file tools, and "graph" pulls memory tools; get_neo4j_schema fails on Relate (no APOC), Relate's own get_schema works. Runs in a pre-registered trap 19 / 20 / 14; said done when not: 19 of 38 / 23 of 38 / 9 of 9 |
| [Neo4j's MCP servers after the fix, 8 new tasks](../RESULTS.md#neo4js-mcp-servers-on-relate-after-the-fix-evalneo4j2_agentpy-prereg-neo4js-mcp-servers-on-relate-after-the-fix): store settings on neo4j.rl (optional edges only within a server, per-action search with the request, one documented fix edge get_neo4j_schema -> relate.get_schema), designed on the first 8 tasks; 8 new tasks on a new seed, traps fixed before the runs; 2 models x 3 | 10 nearest tools 9/48; all 157 tools **37/48** at 190k tokens a run | 18/48 at 28k tokens | no claim met: not ahead of the 10 nearest by 10 (18 vs 9), far behind all tools. Left: the main-tool pick between neo4j-memory and neo4j-cypher, write_neo4j_cypher refusing CREATE CONSTRAINT, read tools with no schema step. Dev (first 8 tasks): 10/48 -> 22/48. Runs in a trap 13 / 12 / 11; said done when not 19 of 39 / 18 of 30 / 11 of 11 |
| [Neo4j's MCP servers, fix v2, 8 new tasks](../RESULTS.md#neo4js-mcp-servers-on-relate-fix-v2-evalneo4j3_agentpy-prereg-neo4js-mcp-servers-on-relate-fix-v2): builder passes in gaps.py (what each server works on; a schema step for a tool that takes a query-language statement; the same operation across servers as an alternative) and three store settings on neo4j3.rl, no new hand edges, designed on the two earlier runs' tasks; 8 new tasks on a new seed written after the fix, traps fixed before the runs; 2 models x 3 | 10 nearest tools 9/48; all 157 tools 33/48 at 183.4k tokens a run | **36/48** at 30.8k tokens | both claims met (near all tools, ahead of the 10 nearest by 10); beats all tools by 3, all from gpt-oss (15 vs 12; qwen 21 vs 21). Left: add_company went to neo4j-memory (5 of 6 first answers), gpt-oss reworded delete_shelved as a read, LOAD CSV for a file. Runs in a trap 12 / 3 / 15; said done when not 19 of 39 / 5 of 12 / 15 of 15 |
| [Hybrid auto mode](../RESULTS.md#hybrid-auto-mode-all-tools-plus-the-graph-evalhybrid_agentpy-prereg-hybrid-auto-mode) (`TOOLGRAPH_MODE=auto`, off by default): when the catalog fits, every tool listed with its required steps in its description, and a call to a tool name that doesn't exist runs the nearest real tool; the held-out tasks (126 tools) and the Neo4j tasks after the first fix (157; all tools' first run there 37/48); 2 models x 3 | all tools (re-run) 45/48 at 79.7k; Neo4j 36/48 at 175.8k | all tools plus the graph 48/48 at 80.7k; Neo4j 36/48 at 184.8k | bar missed (+4 on one set, got +3 and +0); the gain came from 18 redirected calls to names that don't exist, not the hints |
| [MCPMark, an outside benchmark](../RESULTS.md#mcpmark-an-external-benchmark-its-tasks-its-checks-evalmcpmark_agentpy-prereg-mcpmark-an-external-benchmark-its-tasks-and-its-checks): its authors' tasks and verify.py checks (Apache-2.0, commit cd45b7f), the 51 filesystem and postgres tasks of its standard suite, 133-tool catalog; 2 models x 1 | 10 nearest tools 29/101; all 133 tools 36/101 at 815k tokens a run (mean) | **36/101** at 639k | both claims met (within 5 of all tools, 6 or more ahead of the 10 nearest); one repetition, a small margin, mostly filesystem (19 vs 13). 3 runs incomplete (one per arm); 66 of 101 Toolgraph runs also called tools directly (a strict host would refuse); 18 of the 51 tasks no arm passed |
| [Catalog size against loading every tool](../RESULTS.md#catalog-size-toolgraph-against-loading-every-tool-evaldomains_agentpy-catsize-prereg-catalog-size-toolgraph-against-loading-every-tool): the 8 held-out tasks on 126, 300 and 506 tools (whole distractor servers from the 1,003-tool catalog, same tools in both arms); 2 models x 3 | all tools in the prompt 42/48, 38/45 (3 incomplete), 41/48 at 85k, 322k, 650k tokens a run | 43/48, 45/48, 45/48 at 18k, 24k, 25k (no host filter); 43/48 at 17k with the host's running-servers filter, the realistic setting, the same at every size | bar missed (needed 47 at 506): loading everything does not get worse up to 506 tools here, it gets 26x more expensive; Toolgraph holds |
| Agent test: 200 held-out ToolLinkOS requests, simulated tool results | 10 nearest tools: 5.0-5.5% of chains finished | **67.0%** (qwen3.6-35b), **63.0%** (gpt-oss-120b), with the plan as a code template | finished = main tool and every required prerequisite called; a prerequisite's output reached the later call in 22-27% (graph o5e, 4 hops) |
| [Graph RAG-Tool Fusion](https://arxiv.org/abs/2502.07223)'s metrics, all 1569 requests | the paper's hand-made graph in Neo4j: recall@10 0.943, mAP@10 0.856 | 0.885 / 0.804 from a graph an LLM built from 20 labelled tools | the same hand-made graph through Toolgraph's pipeline: 0.958 / 0.892 |
| Five more benchmarks: ToolSandbox, three TaskBench catalogs, NESTFUL | embedding search | removes 30-67% of its misses | the graph helps where preconditions are hidden (ToolSandbox 40% to 60%); where requests spell out their steps the gain is per-action search, chosen per catalog by 20 labelled requests |
| Skills in the same graph: SkillRet, 6,006 skills, 600-request sample | Completeness@10 54.5 | **67.5** (the request split into actions) | above the best retriever the paper reports; the skill-to-skill edges the LLM wrote hurt (38.8) |

**Said done, was not** ([RESULTS](../RESULTS.md#said-done-was-not-final-replies-of-the-recorded-real-server-runs-evalfalse_done_evalpy-prereg-said-done-was-not)): on these real-server runs, given the 10 nearest tools, the agent told the user the task was done in 17 of 67 runs the servers show were not done (16 of the 67 ended with no reply); Toolgraph 3 of 5, all tools 5 of 5, those 8 all on one task where the entities were named by SKU. An LLM judge read the final reply; it agrees with a blind check of 30 replies on 30.

**Verify before done** ([RESULTS](../RESULTS.md#verify-before-done-verified_by-edges-evalverify_agentpy-prereg-verify-before-done)): `verify.py` links each state-changing tool to the read-only tool that confirms it (`(:Tool)-[:VERIFIED_BY {reason}]->(:Tool)`, 39 edges on the 126 tools); with `TOOLGRAPH_VERIFY=on`, `find_tools` ends with that tool and the instruction to report done only if it shows the change. Pre-registered, given the 10 nearest tools plus the verify step, runs that said done but were not fell from 12 to 4 and done did not fall (24 -> 32 of 47, first 8 tasks, two models x 3), at +52% tokens; with Toolgraph on the held-out tasks there were too few false claims to measure (0 -> 1, done 45 -> 43), so it stays off by default.

**What 1,003 real tools depend on** ([eval/ecosystem.py](../eval/ecosystem.py), Cypher over `large1k-checked.rl`, the 1,003-tool map after the refine-checks pass; LLM-built edges, the 27 the invariants flag left out; [RESULTS](../RESULTS.md#what-1003-real-tools-depend-on-evalecosystempy-after-the-fact-descriptive)):
- Hand check of 30 random required steps of the map as built: 7 always needed, 10 sometimes, 13 not needed (8 of them status or sign-in checks): the builder asks for more steps than the servers need.
- The fix, `toolgraph.py refine-checks` (keyless): a required precondition or state-read step whose tool is a status, health, identity or sign-in tool by its name, and feeds nothing, becomes optional; 167 of 691 required steps. Pre-registered on a fresh sample of 40 judged before it ran: it demoted 5 of 14 not needed, 0 of 9 always needed, precision (always / still required) 22.5% -> 25.7%; the bar (9 of 14, 27.5%) **not met**: most of the remaining excess is not a check by name. `large1k.rl` and `large.rl` (would demote 2) stay as measured.
- After the pass, 373 of 1,003 tools need another tool first (before: 469; 126 official-server tools: 36); the longest required run is 6 tools (`chrome-devtools` list_pages to performance_analyze_insight).
- `chrome-devtools.list_pages` has the biggest blast radius (24 tools' required chains); 60 of 100 servers have no edge to another server, and the 89 that cross carry data (coordinates, a time, a file's text, a URL).

Every table, the rejected variants and each test look: [RESULTS.md](../RESULTS.md).

## Limitations in full

- ToolLinkOS was built so that prerequisites are semantically far from the request, which favours graphs, and its
  tools are fictional, so the agent test uses simulated results. On five other benchmarks the gain is smaller.
- **No-match answer (with a key).** `find_tools` answers "no tool in this catalog can do this task" when the LLM's
  main-tool pick finds none among the search hits: 7 of 8 off-catalog requests on each of demo.rl and large.rl,
  wrongly 1 of 24 and 2 of 32 in-catalog ones (`eval/nomatch.py`), and wrongly twice on the held-out tasks. The
  answer names the five nearest tools, so an agent can still ask for one with `main=...`.
- **Without a key, search matches words.**
  - Main tool right 25 of 40 times (35 with any key); the right one among the five shown 34 of 40, one click or
    `find_tools(task, main=...)` away ("remember that Bob works at Acme" lists no memory write tool). Five dev
    trials to do better without a key were rejected ([RESULTS](../RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
  - Misses on demo.rl: "undo my last commit" gets the commit chain, "git commit" `git_branch`, "save a note that
    Alice prefers dark mode" `memory.delete_observations`; a request with two actions gets only the first one's chain.
    On large.rl some real tasks land on the wrong server: the 126-tool results need a key.
  - `weak_match` (under a fifth of the request's words shared) flags 7 of 8 off-catalog requests on each store and
    10 of 15 near-catalog ones ("Make deploy.sh executable"), and wrongly 1 of 24 and 7 of 54 in-catalog ones (the
    sets the threshold was set on). The page then draws nothing and asks which tool, if any; an agent is told to ask
    the user. An unflagged pick that deletes or overwrites data gets `confirm`. `call_tool` blocks neither.
  - Added after judge panel 10 (post hoc): a pick is also flagged when another tool of its server names the request's
    write verb ("Commit my staged changes": `git_diff_staged`, `close_matches: [git.git_commit]`; wrong picks flagged
    18 -> 21 of 28 on demo.rl's requests, right ones 14 of 52 unchanged) or when it shares only the verb with the
    request and another server scores close. A flagged answer has no step numbers over MCP either, and an optional
    step that changes state is `only_if_needed`, not a numbered step ([RESULTS](../RESULTS.md#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording)).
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
