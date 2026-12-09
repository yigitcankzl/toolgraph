# Results

The evaluation scripts named below live in `eval/` (moved there on Dec 4, unchanged otherwise) and run from the repo
root: `.venv/bin/python eval/<script>.py`. `reproduce.py` and the product modules stay at the root.

## Current numbers

ToolLinkOS, held-out test split: 786 requests whose main tool was never seen while the builder was developed (the
split was scored after each builder version, 14 looks, each logged below). "All
needed tools returned" = every tool the request needs is in the list (COLT's COMP@K). `reproduce.py` prints this
table from the committed stores without an API key, through the same ranking code the MCP server runs.

| All needed tools returned (786 test requests) | 10 tools | 15 tools |
|---|---|---|
| Embedding search (qwen3-embedding-8b) | 4.6% | 5.0% |
| Toolgraph, no labels (`toollinkos-v5.rl`) | 46.3% | 59.2% |
| Toolgraph, 20 labelled tools, two open builder models (`toollinkos-f5e.rl`) | 61.8% | 70.5% |
| Toolgraph, + Claude Opus 5.5 as a third builder (`toollinkos-o5e.rl`, 6 hops) | 63.0% | 80.0% |
| **Toolgraph, four builder graphs, vote-ordered (`toollinkos-o5v4.rl`, 5 hops)** | **66.4%** | **80.0%** |
| Hand-made graph from the benchmark's labels (upper bound) | 76.2% | 98.1% |

The o5e and o5v4 rows use the hop limits stored in their (:Meta) node after the fourteenth test look (before it, at 4
hops: 63.7 / 77.6 and 66.8 / 76.8). [Details](#ranking-settings-and-hop-limit-tldevpy-prereg-ranking-settings-fourteenth-test-look).
Every Toolgraph row includes the LLM's main-tool pick (saved in `results/main-pick-*.json`). The labelled rows count
all 786 requests, including the 18 that touch a labelled tool (without them, f5e scores 62.5% on 768).

- **The benchmark paper's metrics** (recall@10 / mAP@10, all 1569 requests): the paper's hand-made graph 0.943 /
  0.856; Toolgraph's LLM-built graph from 20 labels 0.885 / 0.804; plain vector search 0.257 (paper) and 0.277 (ours).
  On the test split, o5v4 tier3 reaches 0.897 / 0.826. [Details](#the-benchmark-papers-own-metrics-fair_evalpy-no-key).
- **Agent test** (200 test requests, real tool-calling loop, simulated tool results): embedding top 10 finishes
  5.0-5.5% of chains; Toolgraph (graph o5e, 15 tools, code mode) 67.0% (qwen3.6) and 63.0% (gpt-oss).
  [Details](#agent-test-fifth-run-code-mode-on-graph-o5e-15-tools-thirteenth-test-look).
- **Five more benchmarks** (ToolSandbox, three TaskBench catalogs, NESTFUL): Toolgraph removes 30-67% of embedding
  search's misses. [Details](#generalization-other-benchmarks-benchpy-decomp_evalpy-first-test-look-on-them-tenth-on-toollinkos).
- **Skills in the same graph**: on SkillRet (6,006 skills, 600 test queries) per-action retrieval lifts
  Completeness@10 from 54.5 to 67.5; the LLM-built skill-to-skill edges hurt on both skill benchmarks.
  [Details](#skills-in-the-same-graph-skillspy-prereg-skills).
- **126 real tools** (`large_agent.py`, real servers, pre-registered): second run, after the call_tool and
  per-action fixes: 10 nearest tools 25/48 done, Toolgraph 48/48 (0.19 tool errors per run, 13.6k prompt tokens),
  all 126 tools 48/48 (0.33, 71.2k). First run: 24 / 45 / 48. [Details](#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run).
- **126 real tools, eight held-out tasks** (`large_agent.py v3`, written before the run, graph untouched): 10 nearest
  tools 19/48, Toolgraph 45/48 (17.9k tokens a run), all 126 tools 43/48 (87.8k; addendum, pre-registered after the other two arms' results). [Details](#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks).
- **1,003 real tools** (`large_agent.py 1k`, pre-registered bar 40/48): all tools refused by the API, 10 nearest
  25/48, Toolgraph 38/48 (bar missed); post hoc, walking only the servers the host runs: 44/48. That setting on the
  eight held-out tasks, pre-registered: 46/48 (bar 40 met), 17.4k tokens a run.
  [Details](#large-real-catalog-third-run-1003-tools-the-catalog-does-not-fit-large_agentpy-1k-prereg-large-real-catalog-third-run).
- **Two long tasks across four real servers** (`large_agent.py long`, pre-registered: sqlite, filesystem, git,
  memory; about 12 calls each): Toolgraph 2/12, 10 nearest tools 0/10 (2 runs stopped by API timeouts), all 126
  tools 3/12 at 446k tokens a run. The bar (8/12) is missed: large.rl has no edge to `git_checkout`, and 5 of
  Toolgraph's 10 misses committed on main. [Details](#long-tasks-across-four-servers-large_agentpy-long-prereg-long-tasks-across-four-servers).
- **Keyless search** (no API key, 80 requests written blind): main tool right 25/40 on test, the right one among the
  five shown 34/40; five dev trials to raise it were rejected. [Details](#keyless-search-on-everyday-wording-evalkeyless_evalpy-prereg-keyless-search-everyday-wording).
- **Real MCP servers** (`demo_agent.py`): every arm finishes; Toolgraph avoids the failed first call on the memory
  task and uses 64% fewer prompt tokens than loading all 43 tools. [Details](#agent-runs-on-the-real-demo-servers-demo_agentpy).
- **Runtime pre-flight** (the server runs read-only, no-argument prerequisites itself): no gain on dev, off by default.
  [Details](#runtime-pre-flight-prereg-runtime-pre-flight-dev-only-not-claimed).
- **Experience memory**: two pre-registered trials, neither met its rule; not claimed.
  [Details](#experience-memory-trials-memory_evalpy-memory_eval2py).

## Log, in test-look order

The ToolLinkOS stores named below (`toollinkos-*.rl`) now live in `stores/`, and the rejected dev scripts (`*_dev.py`, `wg4_rules.py`, `failure_split.py`) in `experiments/`.

The sections below are the record as it was written, oldest first; the first ones use older builders and smaller
retrieval budgets. The date in each PREREG entry is when the rule was fixed.

### First run (2026-12-02 log start)

ToolLinkOS, all 1569 queries, 10 tools retrieved per query. Graph built by gpt-oss-120b from plain tool
definitions (dataset dependency labels removed); auto edges 1446 vs 1494 gold, 823 shared.

| Arm | complete@10 (all needed tools retrieved) | recall@10 |
|---|---|---|
| Embedding top-10 (qwen3-embedding-8b) | 0.034 | 0.277 |
| **Auto graph in Relate** | **0.214** | **0.689** |
| Gold graph (upper bound) | 0.765 | 0.949 |

Go rule (auto beats embedding by >= 15 points complete@10) is met: +18.0 points; recall +41 points.
Caveat: ToolLinkOS was built so that prerequisites are semantically far from the query, which favours graphs.

## Better builder, held-out test split (786 queries whose main tool was never seen during builder work)

| Arm | complete@10 | recall@10 |
|---|---|---|
| Embedding top-10 | 0.046 | 0.282 |
| Graph v1 (pre-registered builder) | 0.200 | 0.684 |
| **Graph final (v2 builder, 2-hop closure)** | **0.249** | **0.727** |

Dev showed 0.323 for the final config; test is lower (0.249), still +5 over v1 and +20 over embedding.

## Strong baseline: the model sees the whole catalog (300-query sample, seed 11, graph v1)

| Model | D: all 573 tools in context | E: same picks + auto graph |
|---|---|---|
| qwen3.6-35b-a3b | 0.023 / 0.228 | **0.203 / 0.640** |
| gpt-oss-120b | 0.047 / 0.319 | **0.193 / 0.626** |

(complete@10 / recall@10.) Seeing every tool does not help: both models name the main tool and skip its
prerequisites. The graph adds +18 and +15 points complete@10, above the pre-registered +10 on both models.

## Builder v3 (typed edges with reasons), held-out test split (second test look)

| Arm | complete@10 | recall@10 |
|---|---|---|
| Embedding top-10 | 0.046 | 0.282 |
| Graph v1 | 0.200 | 0.684 |
| Graph v2 | 0.249 | 0.727 |
| **Graph v3** | **0.380** | **0.781** |

## Agent test (200 held-out test queries, real tool-calling loop, mock tool results)

| Model | Arm | Chain done (main + all required prerequisites called) | Main tool called | Required tools loaded |
|---|---|---|---|---|
| qwen3.6-35b-a3b | embedding top-10 | 0.055 | 0.900 | 0.090 |
| qwen3.6-35b-a3b | **Toolgraph** | **0.281** (n=196, 4 API 503s) | 0.893 | 0.429 |
| gpt-oss-120b | embedding top-10 | 0.050 | 0.685 | 0.090 |
| gpt-oss-120b | **Toolgraph** | **0.260** | 0.515 | 0.435 |

Go rule (>= +15 points chain done on both models) is met: +22.6 and +21.0.
Caveat: with Toolgraph, gpt-oss called the main tool less often (0.515 vs 0.685): in 47 runs it called
prerequisites and then stopped before the main tool. Qwen did not show this.

## Builder v5 + main-tool pick, held-out test split (third test look)

Chosen on dev (PREREG "Builder v5"): a refine pass where Relate's vector index and graph propose what similar tools
depend on, check -> fix edges for state reads (get_wifi_status -> set_wifi_status), and an LLM pick of the main tool.

| Arm | dev complete@10 | test complete@10 | test recall@10 |
|---|---|---|---|
| Embedding top-10 | 0.023 | 0.046 | 0.282 |
| Graph v3 | 0.415 | 0.380 | 0.781 |
| Graph v4 (v3 + refine) | 0.455 | 0.415 | 0.799 |
| Graph v5 (v4 + check -> fix) | 0.476 | 0.438 | 0.805 |
| **Graph v5 + LLM main pick** | **0.487** | **0.463** | **0.817** |

Edges vs dataset labels: v3 1377 edges (precision 0.55, recall 0.51), v5 1797 (precision 0.53, recall 0.64).
Main tool at rank 1 on test: search 0.872, LLM pick 0.943. Reproduce without a key: `evalsplit.py test`,
`pick_eval.py test toollinkos-v5.rl` (picks saved in results/). The agent test above used graph v3.

## Few-shot builder: 20 hand-labelled tools (fourth test look)

The builder sees the dataset labels of 20 tools (regular tools that are main tools on the dev split), then runs the
refine and check -> fix passes; the closure follows 4 hops. Edges vs labels: precision 0.76, recall 0.73.

| Arm (LLM main pick) | dev, 705 requests* | test, 768 requests* | test, all 786 |
|---|---|---|---|
| Graph v5 (no labels) | 0.481 | 0.466 | 0.463 |
| **Few-shot graph f5** | **0.637** | **0.603** | **0.597** |
| Hand-labelled graph, same pipeline | | | 0.762 |

\* requests whose needed tools include none of the 20 example tools.
Rejected on dev before this (see PREREG): a column-wise hub pass (0.17 added directly, 0.40 after an LLM check) and
support-count filters (0.29-0.37); extra low-precision edges push needed tools out of the top 10.
Reproduce: `eval/fewshot_eval.py test stores/toollinkos-v5.rl stores/toollinkos-f5.rl`, `eval/evalsplit.py test`.

## Agent test, second run: plan from the final graph (same 200 test queries)

| Model | A: embedding top-10 | B: graph v3 + notes | **C: final graph + plan** | Main tool called (A / B / C) | Required tools loaded (A / B / C) |
|---|---|---|---|---|---|
| qwen3.6-35b-a3b | 0.055 | 0.281 | **0.409** (n=198, 2 API errors) | 0.900 / 0.893 / 0.808 | 0.090 / 0.429 / 0.510 |
| gpt-oss-120b | 0.050 | 0.260 | **0.325** | 0.685 / 0.515 / 0.575 | 0.090 / 0.435 / 0.505 |

Go rule (C beats A by >= 15 points chain done on both models) is met: +35.4 and +27.5. C over B: +12.8 and +6.5.
What still fails: the required tools are all loaded in about half the requests, and gpt-oss often stops before the
main tool (main called 0.575). Telling it once to finish the plan was tried on dev and did not raise chain done.

## Builder ensemble (fifth test look)

The union of graphs built from the same 20 labelled tools by two builder models (gpt-oss-120b, qwen3.6-35b-a3b).

| Graph (4-hop closure, LLM main pick) | Labelled tools | test, without own example tools | test, all 786 |
|---|---|---|---|
| f5 (gpt-oss) | 20 | 0.603 (768) | 0.597 |
| **f5e = f5 + qwen-built graph** | **20** | **0.625 (768)** | **0.618** |
| f5e40 = f5e + graph from 20 other labels | 40 | 0.637 (747) | 0.621 |

Rejected on dev (PREREG): 40 labels shown at once (random or one per cluster), majority votes, a gemma-built graph.
Reproduce: `union_eval.py test f5 f5e f5e40`.

## The benchmark paper's own metrics (fair_eval.py, no key)

ToolLinkOS comes from Graph RAG-Tool Fusion (arXiv 2502.07223), which reports recall@10 and mAP@10 over all 1569
queries; our complete@10 is COLT's COMP@10 and is not reported there. Main tool = saved LLM pick, then graph closure.
mAP@10 = mean over queries of (sum of precision@i at each relevant rank i) / min(|needed|, 10).

| Arm | all 1569: complete@10 | recall@10 | mAP@10 | test 786: complete@10 | recall@10 | mAP@10 |
|---|---|---|---|---|---|---|
| Embedding top-10 | 0.034 | 0.277 | 0.227 | 0.046 | 0.282 | 0.227 |
| Graph v5, no labels | 0.475 | 0.820 | 0.701 | 0.463 | 0.817 | 0.703 |
| Graph f5e, 20 labels | 0.648 | 0.885 | 0.804 | 0.618 | 0.873 | 0.794 |
| Dataset's hand-made graph | 0.778 | 0.958 | 0.892 | 0.762 | 0.956 | 0.892 |

Paper, same 1569 queries: naive RAG (ada-002) recall 0.257 / mAP 0.210; hand-made graph 0.943 / 0.856; with GPT-4o
rerank 0.958 / 0.927. The f5e "all 1569" row includes queries touching its 20 labelled tools; the test row does not
(test queries whose main tool was labelled cannot occur, other labelled tools can).

Where f5e still fails (dev, 705 queries without labelled tools): 472 complete; 169 the main tool's closure lacks a
needed tool; 44 wrong main tool; 20 closure correct but longer than 10. Edge recall by the dataset's dependence type
(f5e): parameter direct 0.94, parameter indirect 0.85, tool direct 0.79, tool indirect 0.36. Many missed "tool
indirect" edges look arbitrary (e.g. airline logins -> get_screen_brightness, 37 missed edges to that one tool).

## Agent test, third run (PREREG "Agent test, third run"; sixth look at the test split)

Same 200 test requests (seed 13), loop and metric; tool results written by an LLM (SIM=1, gpt-oss-120b, cached per
tool + arguments, identical across arms); final graph f5e with LLM main pick and run order.

| Arm | qwen3.6-35b-a3b chain done | main called | gpt-oss-120b chain done | main called | chain tools loaded |
|---|---|---|---|---|---|
| Embedding top-10 | 0.055 | 0.915 | 0.050 | 0.655 | 0.090 |
| **Plan, graph f5e** | **0.470** | 0.900 | **0.385** | 0.645 | 0.590 |

Chain done among the 118 requests whose whole chain was loaded: qwen 0.797, gpt-oss 0.653; 0 among the others.
gpt-oss still often stops after the prerequisites without calling the main tool. Files: results/third-run/.

## K sweep (ksweep.py, no key; seventh test look, descriptive)

complete@K, final retrieval (LLM main pick + closure). Test, all 786 requests:

| Arm | K=5 | K=10 | K=15 | K=20 | K=30 |
|---|---|---|---|---|---|
| Embedding | 0.025 | 0.046 | 0.050 | 0.053 | 0.059 |
| Graph v5, no labels | 0.097 | 0.463 | 0.592 | 0.645 | 0.747 |
| Graph f5e, 20 labels | 0.207 | 0.618 | 0.705 | 0.732 | 0.793 |
| Dataset's hand-made graph | 0.295 | 0.762 | 0.981 | 0.990 | 1.000 |

Dev (705 without labelled tools) f5e: 0.248 / 0.670 / 0.733 / 0.762 / 0.817. Even 30 embedding hits rarely hold a
whole chain; with the hand-made graph 15 tools almost always do.

## Label curve (curve_eval.py, no key; eighth test look, descriptive)

Builder gpt-oss, f5 recipe; more labels = union of graphs each built from a different set of 20 labelled tools.
Dev: 462 requests touching none of the 89 labelled tools (same set for every row). Test: all 786 requests, labelled
tools' prerequisites taken from their labels.

| Labelled tools | Graph | dev complete@10 | test complete@10 |
|---|---|---|---|
| 0 | v5 | 0.476 | 0.463 |
| 10 | f5n10 (a subset of f5's 20) | 0.600 | 0.527 |
| 20 | f5 | 0.658 | 0.597 |
| 40 | f5 + f5b | 0.703 | 0.620 |
| 73 | f5 + f5b + f5s5 + f5s6 | 0.587 | 0.519 |

The first 10-40 labels buy most of the gain. Past 40, the union of four graphs collects their mistakes (precision
falls); a majority vote over the four (an edge kept if >= 2 graphs have it) gives dev 0.662, >= 3 gives 0.602, both
below 40 labels. The choice of the 20 matters: four random sets of 20 give dev 0.658 (seed 3, the one behind every
"20 labels" number in this repo), 0.582, 0.587 and 0.587. Choosing them by committee (the tools the gpt-oss and qwen
graphs disagree on most) gives 0.470: those are the odd tools, and they make poor examples.

## Agent test, fourth run: code mode (PREREG "Agent test, fourth run"; ninth test look)

Same 200 test requests, SIM=1, graph f5e. "Data flow": for each dataset parameter edge a -> b of the chain where b
ran before a, a value from b's result appears in a's arguments (share of such pairs).

| Arm | qwen chain done | main called | data flow | gpt-oss chain done | main called | data flow |
|---|---|---|---|---|---|---|
| Plan (re-run with call trace) | 0.450 | 0.860 | 0.543 | 0.380 | 0.635 | 0.710 |
| **Code mode + keep** | **0.485** | 0.945 | 0.202 | **0.490** | 0.845 | 0.279 |

Code mode (one run_code tool, a Python template in run order, "keep every call of the template") finishes more chains,
most of all for gpt-oss (+11 points), which in plan mode often stops after the prerequisites. But the program is
written before any result exists, so it passes far fewer earlier results on (data flow 0.20-0.28 vs 0.54-0.71).
The plan re-run matches the third run (0.470 / 0.385). Dev only, not adopted: code mode + keep with 15 tools
(qwen 0.660, gpt-oss 0.640 vs 0.646 / 0.630 with 10). Files: results/agent-*-sim.jsonl.

## Generalization: other benchmarks (bench.py, decomp_eval.py; first test look on them, tenth on ToolLinkOS)

Same builders and prompts as on ToolLinkOS; dev/test split by main tool (seed 5); LLM main pick from the embedding
top 20. Requests touching the labelled tools (a tenth of the catalog: 4 on dailylife and multimedia, 2 on
huggingface) are left out of every arm. Trial 2 ("main closure first", PREREG "Generalization: research and trial
list") was adopted on dev before this look. Edges are compared with the benchmark's published graph where one exists.

Test split, complete@10 / complete@15 / recall@10:

| Dataset (test requests) | Embedding | Graph v5 (no labels) | Graph f5 (few labels) | Benchmark's graph | Trial 2: v5 + per-action picks | Per-action picks, no graph |
|---|---|---|---|---|---|---|
| ToolSandbox (30) | 0.400 / 0.467 / 0.636 | 0.600 / 0.700 / 0.796 | - | - (none published) | **0.633 / 0.733 / 0.829** | 0.433 / 0.500 / 0.669 |
| TaskBench dailylifeapis (226) | 0.788 / 0.872 / 0.934 | 0.761 / 0.845 / 0.923 | 0.438 / 0.456 / 0.703 | 0.398 / 0.429 / 0.645 | 0.929 / 0.951 / 0.982 | **0.942 / 0.960 / 0.986** |
| TaskBench huggingface (252) | 0.722 / 0.873 / 0.898 | 0.730 / 0.873 / 0.903 | 0.583 / 0.718 / 0.818 | 0.595 / 0.730 / 0.807 | **0.845 / 0.929 / 0.949** | **0.845 / 0.929 / 0.949** |
| TaskBench multimedia (248) | 0.698 / 0.758 / 0.874 | 0.565 / 0.661 / 0.788 | 0.560 / 0.629 / 0.775 | 0.540 / 0.649 / 0.777 | 0.613 / 0.774 / 0.817 | **0.851 / 0.883 / 0.956** |
| NESTFUL (308; 140 touching the 20 labelled tools left out) | 0.438 / 0.516 / 0.579 | 0.344 / 0.419 / 0.526 | 0.302 / 0.331 / 0.505 | 0.539 / 0.597 / 0.649 (request data-flow edges, not published) | 0.487 / 0.539 / 0.617 | **0.604 / 0.633 / 0.683** |
| ToolLinkOS (768, graph f5e) | - | **0.625 / 0.710 / 0.876** (current) | | | 0.602 / 0.712 / 0.873 | 0.047 / 0.051 / 0.286 |

"Per-action picks + graph, seeds first" (trial 1, rejected on dev): ToolSandbox 0.533 / 0.533 / 0.819, dailylife
0.929 / 0.956 / 0.984, huggingface 0.845 / 0.929 / 0.949, multimedia 0.835 / 0.871 / 0.949, ToolLinkOS 0.479 /
0.591 / 0.831, NESTFUL 0.562 / 0.588 / 0.660. Mean actions per request: ToolSandbox 1.07, ToolLinkOS 1.61, NESTFUL
2.25, TaskBench 3.0-3.5.

Edges built vs the benchmark's graph (precision / recall): dailylife f5 803 edges 1.00 / 0.51, v5 14 edges 1.00 /
0.01; huggingface f5 115 edges 0.87 / 0.44, v5 0 edges; multimedia f5 388 edges 0.91 / 0.79, v5 94 edges 0.74 /
0.16. ToolSandbox v5: 52 edges (no published graph). NESTFUL: v5 5884 edges, f5 7419 edges, ~0 overlap with
the 580 data-flow edges: NESTFUL composes its (mostly one-off) code tools per request, so its edges are not
properties of the tools and no builder can recover them.

Reading:
- Hidden prerequisites (ToolSandbox, like ToolLinkOS): the label-free graph lifts complete@10 from 0.400 to 0.600 on
  test (dev was flat at 0.400 on 25 requests); per-action picks add one more request (0.633).
- Spelled-out steps (TaskBench): the published "output can feed input" graph and our few-shot graph that copies it
  hurt every domain, because they fill the K slots with tools that may follow, not tools that are needed. The v5
  builder adds almost no edges there (it asks for prerequisites, and these tools have none), so it stays close to
  embedding. What helps is splitting the request into its actions: +11 to +29 points complete@10 over v5.
- NESTFUL behaves like TaskBench: steps are spelled out, the graphs lower complete@10 (0.438 -> 0.344), and the
  per-action picks without a graph raise it to 0.604.
- Trial 2 kept the main tool's closure first so it would not hurt ToolLinkOS. On test it is 2.3 points lower at
  @10 (0.625 -> 0.602; dev was +1.3) and equal at @15 (0.710 -> 0.712), so it is not added to the product's
  find(). On multimedia, where several actions have their own prerequisites, putting the whole main closure first
  costs most of the decomposition gain (0.613 vs 0.851 without graph).

Where retrieval fails (failure_split.py, dev, graph v5, no API calls), share of requests:

| Dataset (dev) | Complete | Wrong main tool | Needed tool outside the main tool's closure | Closure longer than 10 |
|---|---|---|---|---|
| ToolLinkOS (705, graph f5e) | 67% | 6% | 24% | 3% |
| ToolSandbox (25) | 40% | 28% | 32% | 0 |
| TaskBench dailylife (218) | 79% | 18% | 2% | 0 |
| TaskBench huggingface (214) | 71% | 21% | 7% | 0 |
| TaskBench multimedia (208) | 55% | 21% | 23% | 1% |
| NESTFUL (504) | 21% | 74% | 4% | 0 |

On ToolLinkOS the loss is missing edges; on TaskBench and NESTFUL it is mostly "wrong main": requests there list
several actions and the single main pick takes another action's tool, which is what per-action picks fix.

### Retrieval mode chosen per catalog from 20 labelled requests (mode_eval.py; trial 6, adopted on dev)

20 labelled dev requests per catalog choose among current (main tool + closure), trial 2 and per-action picks
without a graph (highest complete@10 on the 20; ties to current). Test split:

| Dataset (test requests) | Chosen mode | complete@10 | complete@15 | Current complete@10 / @15 |
|---|---|---|---|---|
| ToolLinkOS (768) | current | 0.625 | 0.710 | 0.625 / 0.710 |
| ToolSandbox (30) | trial 2 | **0.633** | **0.733** | 0.600 / 0.700 |
| TaskBench huggingface (252) | trial 2 | **0.845** | **0.929** | 0.730 / 0.873 |
| TaskBench multimedia (248) | per-action, no graph | **0.851** | **0.883** | 0.565 / 0.661 |
| TaskBench dailylifeapis (226) | trial 2 | **0.929** | **0.951** | 0.761 / 0.845 |
| NESTFUL (308) | per-action, no graph | **0.604** | **0.633** | 0.344 / 0.419 |

The choice matched the best mode on test in 5 of 6 cases (huggingface a tie; on dailylife per-action without graph
was 0.942). Hidden-prerequisite catalogs keep the graph; spelled-out-step catalogs drop it or put per-action picks first.

## Claude Opus 5.5 as the builder (opus_build.py; PREREG "Round after the overnight run", eleventh test look)

Same 20 labels and BUILD_FEW conventions; Opus writes the first pass (30 tools per call, through the Claude Code
CLI), gpt-oss-120b runs refine and check -> fix as in f5. o5e = o5 union f5e (accepted on dev: +4.0 at 15, -0.9 at
10). Label transfer (transfer.py) was rejected on dev (+0.9 at 15, -4 to -5 at 10).

| Graph | Edges | Precision / recall vs dataset | Dev complete@10 / @15 (705) | **Test complete@10 / @15 (786)** | Test recall@10 / mAP@10 |
|---|---|---|---|---|---|
| f5e: gpt-oss + qwen, 20 labels | 1575 | 0.75 / 0.79 | 0.670 / 0.733 | 0.618 / 0.705 | 0.873 / 0.794 |
| o5: Opus 5.5, 20 labels | 1605 | 0.78 / 0.84 | 0.699 / 0.740 | 0.668 / 0.724 | 0.896 / 0.806 |
| **o5e: o5 + f5e** | 1779 | 0.72 / 0.86 | 0.661 / 0.773 | **0.637 / 0.776** | 0.893 / 0.803 |

Diagnosis before the trials (missed_edges.py, dev): the 15-tool gap to the hand-made graph is missing edges, not
extra ones (adding all 313 missing dataset edges: 0.733 -> 0.945; removing all 394 extra ones: 0.733 -> 0.738),
mostly family conventions (logins -> cellular status and installed apps, airline tools -> airplane mode).

## Vote-ordered closure over four builder graphs (vote_rank.py; twelfth test look)

o5v4 = the union of o5 (Claude Opus 5.5), o5b (a second Opus run, other tool order), f5 (gpt-oss) and f5q (qwen), 20
labelled tools. tier3 first walks the edges at least 3 of the 4 graphs agree on, then the rest. Chosen on dev (PREREG
"Dev round before the next test look", T4 and work group 4); 786 held-out test requests:

| Graph | complete@10 | complete@15 | recall@10 | mAP@10 |
|---|---|---|---|---|
| f5e (two open builders) | 0.618 | 0.705 | 0.873 | 0.794 |
| o5e (Opus + the two open builders, plain closure) | 0.637 | 0.776 | 0.893 | 0.803 |
| o5v4, plain closure | 0.615 | 0.771 | | |
| **o5v4, tier3** | **0.668** | **0.768** | **0.897** | **0.826** |

## Agent test, fifth run: code mode on graph o5e, 15 tools (thirteenth test look)

PREREG "Agent test, fifth run". Same 200 test requests, harness and simulated results as the fourth run; graph o5e
instead of f5e. 15 tools beat 10 on dev (qwen / gpt-oss chain done 0.75 / 0.73), so 15 went to test:

| Model | Embedding top 10 | Fourth run (f5e, 10 tools, code mode) | **Fifth run (o5e, 15 tools, code mode)** | main tool called | data flow |
|---|---|---|---|---|---|
| qwen3.6-35b-a3b | 5.5% | 48.5% | **67.0%** | 94.0% | 21.7% of 415 |
| gpt-oss-120b | 5.0% | 49.0% | **63.0%** | 86.5% | 26.6% of 327 |

All needed tools were among the 15 in 80.5% of requests, so the agents finish 83% (qwen) and 78% (gpt-oss) of the
chains they were given. Records: `results/agent-plan-code-keep-k15-toollinkos-o5e-*-sim.jsonl`.
The embedding column's simulated-results run is `results/third-run/agent-embedding-*-sim.jsonl` (0.050 / 0.055);
`results/agent-embedding-*.jsonl` (fixed "completed" results) gives the same 0.050 / 0.055. The arms load 10 vs 15 tools;
with 15 nearest tools the whole chain is loaded in 5.0% of requests (README table), so the embedding arm's ceiling stays near 5%.

## Agent runs on the real demo servers (demo_agent.py)

(`demo_agent.py`, the five MCP servers running, fresh sandbox per run, success checked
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

## Experience memory trials (memory_eval.py, memory_eval2.py)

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
so the effect is not claimed; held-out families didn't change. It learns only what agents actually trip over; all three edges promoted in this trial were right.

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

## Successful chains become skills (skill_demo.py; PREREG "Successful chains become skills"; descriptive)

gpt-oss-120b drove `serve.py` itself (find_tools + call_tool, memory on) through the 12 learning tasks of the memory
trials in one order, on the same reduced graph and the real filesystem / git / memory servers; 12 runs, all done.
`memory.distil` found 4 chains that did a task in 2+ runs (results/skill-demo.json, SKILL.md files in
results/learned-skills/):

| Skill candidate | Runs | Anti-patterns |
|---|---|---|
| `list_allowed_directories -> create_directory -> write_file` | 4 | `list_directory` before `create_directory`: ENOENT |
| `git_branch -> git_create_branch -> git_checkout` | 2 | `git_checkout` before `git_create_branch`: "Ref 'feature-d' did not resolve to an object" |
| `git_status -> git_branch -> git_create_branch -> git_checkout` | 2 | none |
| `read_graph -> create_entities` | 2 | none |

Pre-registered check: every labelled true prerequisite whose two tools are in a candidate comes first (3 of 3 pairs),
and the one anti-pattern on a labelled dependent tool names its true prerequisite (1 of 1). The memory skill we hoped
for (`... -> create_entities -> add_observations`, with "Entity ... not found" as the anti-pattern) did not come out:
gpt-oss mostly puts the observation into `create_entities`, and the one run that ended with `add_observations` had a
chain no other run repeated. The same chain on two git runs that differ only by `git_status` gives two candidates: the
rule is exact on purpose and does not merge them. After `memory.py accept-skill` of the filesystem skill (the most
runs; none ended with `add_observations`), `find_tools("Create the file .../plans/2027/todo.txt containing 'buy milk'")`
on that store returns it first, with its tool chain; without a key the full-text search picks a memory tool as the main
tool for that request, so the skill is not returned there. The four requests passed to find_tools were widened from
two memory requests to one per family after seeing which skill was accepted.

## Runtime pre-flight (PREREG "Runtime pre-flight"; dev only, not claimed)

Pre-registered in PREREG.md ("Runtime pre-flight"), dev only, graph o5e, 15 tools, 100 requests per arm. Metric
family "chain done, agent + runtime" (separate from the agent-only numbers).

| mode | model | chain done base -> pre-flight | main called base -> pre-flight | runtime ran in |
|---|---|---|---|---|
| tool calling | qwen3.6-35b-a3b | 0.74 -> 0.72 | 0.88 -> 0.87 | 28 requests |
| tool calling | gpt-oss-120b | 0.54 -> 0.53 | 0.65 -> 0.64 | 29 requests |
| code mode | qwen3.6-35b-a3b | 0.75 -> 0.78 | 0.91 -> 0.93 | 19 requests |
| code mode | gpt-oss-120b | 0.73 -> 0.73 | 0.88 -> 0.86 | 16 requests |

Not claimed in either mode, so the default is off. The reason is in the graph: in the failed requests, 134 of the
136 missing no-argument chain tools have no graph edge from any tool the agent called, so there is nothing for the
runtime to run. The feature is only as good as the required edges to no-argument read-only tools.

Demo servers (filesystem / memory / time, private `/tmp` sandbox, store `demo-gptoss.rl`): `read_file` got
`list_allowed_directories` run first; a second `read_file` ran nothing; `create_entities` (mutating) ran nothing;
`open_nodes` got `read_graph` run first and, after `find_tools`, "plan steps that never ran: memory.search_nodes";
`run_code` returned `toolgraph_ran_first`. On `demo.rl` (the store in the README) nothing runs, because its
no-argument read-only prerequisite edges are all optional.

## Merge notes

- `serve.py`: new functions `preflight_targets`, `preflight`, `ran_first_note`, `steps_not_run`,
  `preflight_covered`, `with_notes`, `after_run` (all placed before `CREATES`); in `main`: a `pdb` connection
  (`memory.Owned`, since `run_code` calls tools from its own thread), `plan` (last `find_tools` answer), and three
  changed branches (`find_tools`, `run_code`, `call_tool`). Self-checks added in `__main__`.
- `agent_eval.py`: `-preflight` arm flag, `PRE`, `sim_preflight`, `serve_note`; results lines of that arm carry a
  `preflight` list (tools the runtime ran); the arm sets `serve.PREFLIGHT = True`; `import memory`.
- `PREREG.md`: one new section at the end.

## Skills in the same graph (skills.py; PREREG "Skills")

Agent skills (SKILL.md files an agent loads on demand) have the tool problem: an agent sees hundreds of skill
descriptions, loads the one that sounds like the request, and misses what that skill relies on. Toolgraph puts skills
in the same Relate graph as tools:

```
(:Skill {name, description, path})-[:REQUIRES {reason}]->(:Skill)
(:Skill)-[:USES {reason}]->(:Tool)          the tools a skill's job needs (read its input, save its output)
(:Tool)-[:GUIDED_BY {reason}]->(:Skill)     a skill that explains how to call the tool (shown, not followed)
```

The same LLM builder reads each SKILL.md (name, description, the start of the body) and writes the edges; one
Cypher walk over `DEPENDS_ON|USES|REQUIRES` returns the main tool or skill with everything it needs. When a store has
skills, `find_tools` also returns them (name, why needed, path to the SKILL.md, which is loaded only when used), and
`plan_code` names them at the top of the program.

Measured on separate benchmarks (protocol in [PREREG.md](PREREG.md), "Skills"):

| SkillRet (arXiv 2605.05726), 6,006 skills, 600 held-out test queries | NDCG@10 | Recall@10 | Completeness@10 |
|---|---|---|---|
| Paper: Qwen3-Embedding-8B (whole corrected test set) | 63.6 | 70.3 | 54.1 |
| Paper: best off-the-shelf retriever, harrier-oss-v1-0.6b | 70.3 | 76.2 | 61.6 |
| Paper: their fine-tuned SkillRet-Embedding-8B | 86.4 | 93.3 | 88.1 |
| Embedding search (qwen3-embedding-8b, the paper's setup) | 63.1 | 70.5 | 54.5 |
| + LLM picks the main skill | 66.3 | 71.3 | 55.2 |
| + skill graph (REQUIRES, two hops) | 56.2 | 56.8 | 38.8 |
| **Toolgraph per-action mode** (one pick per action of the request) | **69.3** | **78.9** | **67.5** |

| SkillsBench, 44 held-out tasks (115 gold skills) among 6,201 skills | Recall@10 | Completeness@10 |
|---|---|---|
| Embedding search | 80.7 | 61.4 |
| Toolgraph per action + graph neighbours that embedding also ranks (chosen on dev) | 79.0 | 61.4 |
| + skill graph (REQUIRES, two hops) | 65.9 | 47.7 |

| Skills and tools together: 24 requests written and labelled by us, 43 tools + 18 skills | complete@10 | recall@10 |
|---|---|---|
| Embedding over tools and skills | 62.5% | 0.830 |
| Toolgraph, tools graph only | 70.8% (rerun: 75.0%) | 0.868 |
| Toolgraph, one graph (DEPENDS_ON / USES / REQUIRES) | 70.8% | 0.872 |
| **Toolgraph, one graph + per action** | **87.5%** | **0.951** |

What this says, plainly: for skills, the per-action mode is what helps (SkillRet +13 Completeness@10 over embedding
search with the same off-the-shelf models, above the best off-the-shelf retriever in the paper but far below its
fine-tuned 8B model). The skill-to-skill graph built by the LLM hurts on both skill benchmarks: SkillRet and
SkillsBench requests name their needs, and REQUIRES edges (3.2 per skill) pull in skills they don't need; IBM's
study on SkillsBench found a small graph gain (+0.057 recall@10) with a different corpus and method. Where skills
meet tools, the one graph plus per-action picks finds every needed skill and tool in 21 of 24 requests, against 15
for embedding search; the set is small and ours, so treat it as a demo, not a benchmark. The main pick isn't cached: a rerun (Dec 3, old and new
code alike) gives 75.0% for the tools-only row, the other rows unchanged. Numbers on 600-query test
samples; the paper's rows are on its whole test set. Protocol and every dev number: [PREREG.md](PREREG.md), "Skills".

`skills/demo-skills.rl` holds the demo's 43 tools and 18 Apache-2.0 skills from
[anthropics/skills](https://github.com/anthropics/skills) (`data/skills/anthropic/`); point the MCP server at it
(`serve.py servers.demo.json skills/demo-skills.rl`).

## Hybrid search for the main tool (hybrid_eval.py, no key; dev split only, rejected)

Vector and full-text hits fused by reciprocal rank (k 60), the fusion Relate's Cypher 25 `SEARCH ... COMBINE ... USING
WRRF` does, against the vector ranking alone. Main tool in the top N hits, dev split (783 requests):

| | top 1 | top 5 | top 20 |
|---|---|---|---|
| vector | 89.7% | 98.3% | 99.6% |
| full-text | 62.5% | 86.0% | 94.3% |
| fusion, weights 1/1 | 82.6% | 95.4% | 99.5% |
| fusion, weights 0.6/0.4 | 83.3% | 96.3% | 99.5% |

Fusion moves the main tool down: the LLM picks it from the top 20, where vector search already holds it 99.6% of the
time, and full-text adds tools that share words with the request but not its action. Not adopted; the product keeps
vector search with a key and full-text without one. No test-split look.

## Large real catalog: 126 tools from 15 official MCP servers (large_agent.py; PREREG "Large real catalog")
## Catalog: 126 real tools from 15 official MCP servers

Every tool definition comes from a live `tools/list` call (format of `mcp_tools.py`, 2026-12-03). Each entry in
`catalog.large.json` has a `source` field.

| server | tools | package | callable in the agent run |
|---|---:|---|---|
| filesystem | 16 | npm @modelcontextprotocol/server-filesystem | yes (/tmp/tg-large) |
| memory | 9 | npm @modelcontextprotocol/server-memory | yes |
| git | 14 | PyPI mcp-server-git | yes |
| time | 3 | PyPI mcp-server-time | yes |
| fetch | 1 | PyPI mcp-server-fetch | yes |
| sqlite | 6 | PyPI mcp-server-sqlite (archived; pinned mcp==1.6.0, pydantic==2.10.6) | yes |
| everything | 16 | npm @modelcontextprotocol/server-everything | yes |
| sequentialthinking | 1 | npm @modelcontextprotocol/server-sequential-thinking | yes |
| github | 26 | npm @modelcontextprotocol/server-github (archived) | no: listed without a token |
| gitlab | 9 | npm @modelcontextprotocol/server-gitlab (archived) | no: placeholder env, listing only |
| slack | 8 | npm @modelcontextprotocol/server-slack (archived) | no: placeholder env, listing only |
| brave-search | 2 | npm @modelcontextprotocol/server-brave-search (archived) | no: placeholder env, listing only |
| google-maps | 7 | npm @modelcontextprotocol/server-google-maps (archived) | no: placeholder env, listing only |
| puppeteer | 7 | npm @modelcontextprotocol/server-puppeteer (archived) | no: browser download skipped |
| postgres | 1 | npm @modelcontextprotocol/server-postgres (archived) | no: no database |

The listing-only servers were started with the placeholder value `listing-only-no-token`, used only for `tools/list`.
No credential was entered or created, and none of their tools was ever called. Third-party servers (Notion,
Playwright, Context7, ...) were left out: the run was limited to the official reference servers.

### Graph (`large.rl`, normal product path, no labels, no hand edits)

```
toolgraph.py index catalog.large.json large.rl   ->  126 tools, 134 dependencies
contracts.py enrich large.rl                     ->  142 types (18 FITS pairs), 303 CONSUMES, 55 PRODUCES from 70 parameter edges
contracts.py check large.rl                      ->  2 cycles, 0 edges without a reason
```

- Dependencies by server: filesystem 30, github 27, git 19, memory 14, google-maps 12, slack 10, sqlite 8,
  puppeteer 6, everything 3, gitlab 3, time 2.
- Cross-server edges: the builder proposed 17 and its cross-server check dropped 15. The 2 kept are
  `git.git_log -> filesystem.list_allowed_directories` (weak) and `github.create_or_update_file -> filesystem.read_text_file`
  (plausible, but optional).
- 2 cycles, which are really one: `google-maps.maps_directions <-> maps_reverse_geocode`. It is a builder error,
  reported here as the check found it and left unfixed.
- `large.rl` (26 MB) is committed. Rebuilding it with the commands above makes new LLM calls (the cache isn't in the repo).

### Agent run

Setup is in PREREG.md, section "Large real catalog", which was written before the first run. Harness: `large_agent.py`.

144 runs (8 tasks x 3 arms x 2 models x 3 repeats), temperature 0. `done` is checked on the real state after each
run, and no run was rerun or dropped.

| arm | done | gpt-oss-120b | qwen3.6-35b-a3b | tool errors / run | turns | prompt tokens / run |
|---|---:|---:|---:|---:|---:|---:|
| flat (10 nearest) | **24/48** | 10/24 | 14/24 | 0.38 | 3.8 | 6,211 |
| all 126 tools | **48/48** | 24/24 | 24/24 | 0.27 | 4.4 | 69,461 |
| toolgraph | **45/48** | 22/24 | 23/24 | 0.88 | 7.3 | 12,819 |

Per task (both models, 6 runs each):

| arm | sqlite_insert | memory_obs | memory_relation | git_branch | fs_nested | fs_move | time_to_db | git_to_file |
|---|---|---|---|---|---|---|---|---|
| flat | 0/6 | 0/6 | 6/6 | 3/6 | 6/6 | 6/6 | 3/6 | 0/6 |
| all | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| toolgraph | 6/6 | 5/6 | 6/6 | 5/6 | 6/6 | 6/6 | 5/6 | 6/6 |

Measured against the pre-registered expectation:

- **toolgraph vs flat:** toolgraph is ahead, 45/48 against 24/48. The gap sits on sqlite_insert, memory_obs,
  git_branch, time_to_db and git_to_file.
- **The expectation was wrong on `all`:** it did not merely come "close to toolgraph"; it beat it, 48/48 against
  45/48. On this catalog both models handle 126 tool definitions in one prompt, at 5.4x toolgraph's prompt tokens
  (69k against 13k per run; 88k for qwen).
- **Where the graph pays off:** fewer tokens. It does not finish more tasks than giving the model everything. The
  token gap grows with the catalog, and the context ceiling is the model's. This run does not test that ceiling.
- **Errors are higher with toolgraph:** 0.88 tool errors per run against 0.27 for all. Of the 42 failed tool calls (corrected on Dec 4: an earlier version said 31; `large_agent.py score` counts 11 malformed names, 20 argument errors, 11 other),
  16 were argument validation errors on memory tools: mostly qwen passing a string where a list was expected. 11 were
  calls with a malformed name (`server.memory...` or an empty name). It also takes more turns: 7.3 against 4.4.

Why flat fails, and how quietly:

- 14 of its 24 failures have zero tool errors: the model reports success on a wrong end state.
- **sqlite_insert:** no schema tool is among the 10 nearest. Both models create a new table and insert into that,
  then report "successfully added".
- **memory_obs:** 9 of the 10 nearest tools are github pull-request tools, pulled in by "reviews pull requests";
  `memory.create_entities` is missing. gpt-oss stops at "Grace does not exist".
- **git_to_file:** no `filesystem.write_file` among the 10 nearest. The models try `gitlab`/`github` file tools
  (not running), or stop.

The three toolgraph failures:

- gpt-oss memory_obs: empty and malformed `call_tool` names (`server.memory.add_observations`), then `add_observations` on a missing entity; it never created Grace.
- gpt-oss git_branch: it reset and wandered.
- qwen time_to_db: it read the table but wrote no row with the date.

Restarts:

- The full run was started 4 times. Every restart threw away all results so far, as the pre-registration says.
- The three restarts were for these harness faults:
  1. A bare tool name crashed `call` (fixed in demo_agent.py: it now returns an error result).
  2. A 503 from the API outlasted tg.api's retries (fixed: the run is redone from a fresh reset after 120 s).
  3. qwen rebuilt the `notes` table with other columns, and the check crashed.
- For the third, the check now reads every column, and a dropped table counts as a failed task.
- The tasks were not changed.
- The discarded partial results are not used; the third attempt's are kept outside the repo.
- Raw runs: `results/large-agent-<model>.jsonl`. Table: `.venv/bin/python large_agent.py score`.

### Two example chains (find_tools on large.rl, verbatim edges)

**"Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md."** The parent directories don't exist.

```
step 1  filesystem.list_allowed_directories
step 2  filesystem.create_directory   needs list_allowed_directories (parameter: the allowed base directories)
step 3  filesystem.write_file         needs create_directory (precondition: "the parent directory of the target
                                      path exists before attempting to write the file")
```

**"Record in the memory knowledge graph that Ada mentors Grace."** Neither entity exists.

```
step 1  memory.create_entities, memory.open_nodes, memory.read_graph
step 2  memory.create_relations       needs create_entities (parameter: "relations need existing entity names;
                                      this tool creates the entities referenced by the 'from' and 'to' fields")
```

Where the chain falls short, as seen before the results:

- **git_branch:** add then commit is there, but `git_create_branch` and `git_checkout` are missing, because the main
  action is a commit and branching isn't one of its prerequisites.
- **time_to_db:** the chain holds only the sqlite steps. The time tool is "another part of the request", which the
  agent has to ask find_tools for again.
- **sqlite:** the chain has `list_tables` and `read_query` but not `describe_table`.

## Ranking settings and hop limit (tldev.py; PREREG "Ranking settings"; fourteenth test look)

Dev first (705 requests, 34 arms, all through `rank_tools`; NOTES-tldev.md has the full table and the failure
analysis). Tried and rejected on dev: A1, convention prerequisites learned from the 20 labelled tools appended after
the chain (o5v4 0.687 / 0.767-0.769 vs 0.687 / 0.773); A3, optional edges followed first or only when the request
matches them, by words or by search hits (-9 to -57 points at 10: ToolLinkOS counts optional prerequisites as needed
whatever the wording; its needed set depends on the main tool only); D2, tier3 without single-builder edges (0.689 /
0.742). Kept: the hop limit. The failure analysis found the biggest hole one hop past the limit (a fix tool at the end
of a convention chain, get_cellular_service_status -> set_cellular_service_status), and 5 hops (o5v4) / 6 hops (o5e)
gave dev 0.702 / 0.835 and 0.674 / 0.835. One test look, 786 test requests:

| Graph | hops | complete@10 | complete@15 | recall@10 | mAP@10 |
|---|---|---|---|---|---|
| o5v4 tier3 (previous row) | 4 | 0.668 | 0.768 | 0.897 | 0.826 |
| **o5v4 tier3** | **5** | **0.664** | **0.800** | 0.897 | 0.826 |
| o5e plain (previous row) | 4 | 0.637 | 0.776 | 0.893 | 0.803 |
| **o5e plain** | **6** | **0.630** | **0.800** | 0.892 | 0.804 |
| Hand-made graph | 4-6 | 0.762 | 0.981 | | |

Both meet the pre-registered rule (+1.5 at one K, no more than -1.0 at the other): +3.2 / +2.4 at 15 tools, -0.4 /
-0.8 at 10. Both stores now carry the setting in their (:Meta) node, so `reproduce.py` and `find_tools` use it. The
test gain at 15 is about half the dev gain.

## Large real catalog, second run: tolerant call_tool and per-action mode (large_agent.py v2; PREREG "Large real catalog, second run")

The same 8 tasks, 3 arms, 2 models and 3 repeats as the first run (144 runs), on the same day for all three arms.
Two product changes, both in the toolgraph arm only:

- **Tolerant call_tool** (serve.py `tolerant`). Names with host prefixes, another case or a unique bare tool name
  are resolved; an empty, unknown or ambiguous name gets an error that lists close matches; it never picks between two
  tools. Argument values sent as JSON text get the type the input schema declares.
- **Retrieval mode chosen by the product's own step.** `decompose.py choose large.rl requests.large.json` ran on 22
  labelled requests over these 15 servers (none of them an agent task), committed before choose ran. complete@10:
  graph 18, **graph+actions 21**, actions 19 of 22. graph+actions is now stored on large.rl's (:Meta).

The first attempt was thrown away after 93 runs: an API timeout crashed the harness. Two fixes went in before the
restart, both found in that attempt, so **they were decided after seeing these tasks** (PREREG amendment, written
before the restart):

- **A per-action mode bug in find_tools.** Every returned tool got a step, including the search hits that only fill
  the slots. Now only each action's main tool and its prerequisites get steps.
- **Direct calls.** In the toolgraph arm, a tool the model calls directly is now run like call_tool, through the same
  tolerant path.

In the restarted run, two runs were redone after an API timeout (rule: a fresh reset, then the run again). No
completed run was rerun or dropped.

| arm | done | gpt-oss-120b | qwen3.6-35b-a3b | tool errors / run | turns | prompt tokens / run |
|---|---:|---:|---:|---:|---:|---:|
| flat (10 nearest) | **25/48** | 11/24 | 14/24 | 0.38 | 4.1 | 6,792 |
| all 126 tools | **48/48** | 24/24 | 24/24 | 0.33 | 4.5 | 71,249 |
| toolgraph | **48/48** | 24/24 | 24/24 | 0.19 | 6.0 | 13,563 |

Against the first run:

| toolgraph | done | tool errors / run | failed calls (name / arguments / other) | turns | prompt tokens / run |
|---|---:|---:|---|---:|---:|
| first run | 45/48 | 0.88 | 42 (11 / 20 / 11) | 7.3 | 12,819 |
| second run | **48/48** | **0.19** | 9 (0 / 2 / 7) | **6.0** | 13,563 |

Per model, toolgraph against all: gpt-oss 16,212 vs 52,310 prompt tokens per run (3.2x fewer), 6.7 vs 4.8 turns;
qwen 10,915 vs 90,188 (8.3x fewer), 5.4 vs 4.3 turns.

Per task (both models, 6 runs each):

| arm | sqlite_insert | memory_obs | memory_relation | git_branch | fs_nested | fs_move | time_to_db | git_to_file |
|---|---|---|---|---|---|---|---|---|
| flat | 0/6 | 0/6 | 6/6 | 3/6 | 6/6 | 6/6 | 4/6 | 0/6 |
| all | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| toolgraph | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |

Measured against the pre-registered rule:

- **Improvement: yes.** Toolgraph's tool errors per run fell from 0.88 to 0.19, under the expected 0.5, and done
  rose from 45/48 to 48/48. Both secondary points also hold: turns are under 7.3, and done is 47/48 or more.
- **Against all:** done is tied at 48/48. Toolgraph makes fewer tool errors (0.19 vs 0.33) at 5.3x fewer prompt
  tokens (13.6k vs 71.2k). It still takes more turns (6.0 vs 4.5): find_tools is one turn, and the plan has more
  steps than the model takes when it sees every tool.
- **The two multi-action tasks** (git_branch, time_to_db) both reach 6/6. The per-action chain for git_branch has
  `git_create_branch` and `git_checkout` as main tools next to `git_commit`.
- **flat** is where it was: 25/48 (24/48 in the first run), with the same silent wrong end states.

What is left, and what this run does not show:

- The 9 failed toolgraph calls are real failures:
  - 6 are `list_directory` / `get_file_info` on the `archive/` folder before it exists.
  - 2 are `git_checkout` called with `branch` instead of `branch_name`.
  - 1 is `write_text_file`, which does not exist.
  - No call failed on a name, and no list was sent as text.
- 31 tool calls in the toolgraph arm were direct calls, not through call_tool. A real MCP host would reject them,
  because the toolgraph arm only offers find_tools and call_tool. The harness forwards them, as it did in the first
  run, and now through the tolerant path. With a strict host, those calls would be errors the model has to retry.
- This run does not separate the two changes: no arm has tolerance without the mode change.
- The per-action fix and the direct-call routing were chosen after seeing these 8 tasks. The mode was chosen by 22
  separate requests (none of them an agent task), but those requests were written after the first run's results,
  by someone who had seen its multi-action failures; the margin was 21 vs 18 of 22 (graph+actions vs graph).
- After this run (Dec 4), `contracts.py check` found one 2-cycle in large.rl (google-maps directions <->
  reverse_geocode, both optional, both from gpt-oss); the weaker edge (reverse_geocode -> directions, "can output route
  points") was deleted. Keyless find_tools on the 32 test tasks changes only in the unstepped candidate tail of 2.
- The 31 direct calls fall in 10 of the 48 toolgraph runs (all 10 done): qwen memory_obs 3, memory_relation 3,
  fs_move 2, fs_nested 1; gpt-oss time_to_db 1.
- **Small context: not tested, because no model qualifies.** On the endpoint, the smallest chat context is 131,072
  tokens: `/models` metadata, plus a gemma-4-26b probe that took 128k and rejected 140k with
  `context_length_exceeded`. One request with all 126 definitions is 10.9k-20.6k prompt tokens; the 69-71k is the
  sum over a run's turns. So "all tools" cannot overflow on this catalog, and nothing was simulated.

Raw runs: `results/large-agent-v2-<model>.jsonl`. Table: `.venv/bin/python large_agent.py score v2`. The first run's
files are unchanged.

## Large real catalog, third run: 1,003 tools, the catalog does not fit (large_agent.py 1k; PREREG "Large real catalog, third run")

Why: on 126 tools, loading every tool into the prompt also finishes 48/48. This run uses 1,003 real tool definitions
(the 126 plus 85 whole third-party servers, `catalog.1k.json`, sources and licenses in `data/catalog-1k-sources.md`),
289,575 tokens of definitions, more than either model's context (131k, 262k). Pre-registered before the graph was
built and before any run (commit b5bf7c1).

**Graph** (`large1k.rl`, the normal product path, no labels, no hand edits): 1,622 `DEPENDS_ON` edges; 449 cross-server
edges proposed, 342 removed by the cross-server check; `contracts.py enrich`: 1,543 types. Build about 37.5 min (index
34 min, enrich 3 min). `contracts.py check` finds 19 cycles over 28 tools, all inside third-party servers (none in the
15 official ones), left as found. Mode chosen by `decompose.py choose` on the same 22 requests: graph+actions 19,
graph 16, actions 15 (complete@10). Update 2026-12-04: `relate clone` rewrote the store compacted to one 46 MB file (same 2,547 nodes and 6,454 relationships, identical content; 6,611 after the 157 `VERIFIED_BY` edges were added), now `large1k.rl` on main. Before that, the 208 MB store was on the `large1k` branch as `large1k.rl.part0..4` (GitHub's
file limit); `large_agent.py 1k` joins and checks them.

**Runs**: the second run's harness and checks, the same 8 servers running in `/tmp/tg-large`; the other 92 servers are
in the catalog and the graph but not started, so a call to one is an error. 8 tasks x 2 models x 3 repeats per arm.

| model | arm | done | tool errors / run | turns | prompt tokens / run |
|---|---|---|---|---|---|
| both | all | **0/48** (48 context rejections, all on the first request) | 0 | 1.0 | 0 |
| both | flat | 25/48 | 1.33 | 4.4 | 12,831 |
| both | toolgraph | **38/48** | 2.00 | 8.3 | 28,647 |
| gpt-oss-120b | flat / toolgraph | 13/24 / 15/24 | 1.17 / 2.54 | 4.2 / 8.4 | 10,105 / 31,822 |
| qwen3.6-35b-a3b | flat / toolgraph | 12/24 / 23/24 | 1.50 / 1.46 | 4.5 / 8.2 | 15,557 / 25,472 |

Per task (sqlite_insert, memory_obs, memory_relation, git_branch, fs_nested, fs_move, time_to_db, git_to_file):

| arm | | | | | | | | |
|---|---|---|---|---|---|---|---|---|
| flat | 0/6 | 0/6 | 6/6 | 4/6 | 6/6 | 6/6 | 3/6 | 0/6 |
| toolgraph | 2/6 | 6/6 | 6/6 | 3/6 | 6/6 | 6/6 | 3/6 | 6/6 |

**Against the pre-registered rule** (toolgraph done >= 40/48 AND >= flat + 10): **not met.** The margin over flat
holds (+13), the absolute bar misses by 2 (38/48). The expectation written beforehand (all 0/48, toolgraph 45/48 or
more, flat at or below 25/48) was right for all and flat, wrong for toolgraph.

Where toolgraph lost:

- Every one of its 10 failed runs called a server that is in the catalog but not running, a look-alike of a running
  one: `postgres-mcp-server` for the shop database (sqlite), `git-mcp` (11 tool names shared with `git`, noted in the
  PREREG), `basic-memory` and `agentschat-mcp` (a tool-group loader). 9 of the 10 are gpt-oss; qwen lost one run.
  54 failed calls in the toolgraph arm were to servers not running, 51 in flat.
- In a deployment every server in the catalog would run, so these calls would reach a real server (and might do the
  wrong thing there). This run cannot say how many would then finish: only 8 of the 100 servers can run here.
- 51 calls in the toolgraph arm were direct (past call_tool), forwarded by the harness as in the second run; 3 failed.
- Toolgraph uses 2.2x flat's prompt tokens: its runs take more turns (8.3 vs 4.4), many spent recovering from the
  look-alike calls.

Raw runs: `results/large-agent-1k-<model>.jsonl`. Table: `.venv/bin/python large_agent.py score 1k` (needs the store
parts from the `large1k` branch only to rerun, not to score).

### Post hoc: `find_tools` offers only the servers the host runs (large_agent.py 1k-host; PREREG "1,003 tools, post hoc")

Not a test of the rule above; 38/48 stays that run's result. After it, `toolgraph.HOST_SERVERS` (set by serve.py from
servers.json) restricts the main-tool search to tools of running servers, inside the Relate query; the graph keeps
all 1,003 tools and the prerequisite walk is unchanged. Same harness, store, tasks, models, 3 repeats, toolgraph only:

| toolgraph, 1,003 tools | done | errors | turns | prompt tokens |
|---|---|---|---|---|
| pre-registered run (all servers searchable) | 38/48 | 2.00 | 8.3 | 28,647 |
| post hoc, search: running servers only (at fb9516d) | 42/48 (gpt-oss 21/24, qwen 21/24) | 0.96 | 7.5 | 20,662 |
| second post hoc, search and walk: running servers only | **44/48** (gpt-oss 20/24, qwen 24/24) | 0.75 | 7.4 | 15,386 |

Calls to servers not running: 54 -> 9, all to `git-mcp`, reached through the prerequisite walk, which the filter does
not touch (the 1k graph has `git.git_checkout -> git-mcp.git_branch`). The 6 lost runs: gpt-oss on the shop
insert 0/3 (in the 1k graph `sqlite.write_query` has no prerequisites at all, so `find_tools` returned it alone and
the model wrote into a new table; large.rl, built from the 126 tools, has `list_tables`, `read_query`, `create_table`
for it), and qwen on the branch task 0/3 (the `git-mcp` prerequisites, a missing `branch_name`, `bash` calls).
What this can't show: with the filter the host offers 66 tools, few enough that loading all 66 would also fit, so it
locates the losses (look-alike servers, then a builder miss at 1,003 tools); it is not a win over everything in the
prompt. Raw runs: `results/large-agent-1k-host-<model>.jsonl`; table: `.venv/bin/python eval/large_agent.py score 1k-host`.

Second post hoc run (PREREG "Second post hoc run", written before it): `toolgraph.walk` now keeps only paths whose
every tool is on a running server. Calls to servers not running: 9 -> 0. Prompt tokens 15.4k per run (flat in the
pre-registered run: 12.8k; 1.2x). The 4 lost runs: gpt-oss on the shop insert 0/3 again, as expected (the graph
miss above), and one gpt-oss branch run (`git_checkout` called without `branch_name` three times). Same caveat: 66
tools offered would fit in the prompt. Raw runs: `results/large-agent-1k-host2-<model>.jsonl`; table:
`.venv/bin/python eval/large_agent.py score 1k-host2`.

## Large real catalog, held-out tasks (large_agent.py v3; PREREG "Large real catalog, held-out tasks")

Eight new tasks on the same 126 tools and real servers, written before the run and without looking at large.rl's
edges for them; the v2 harness, product and graph unchanged; 2 models x 3 repeats; arms flat (10 nearest tools) and
Toolgraph (the all-tools arm left out for time, as pre-registered). Each run is checked on the real end state
(`done_v3`). Eight runs hit an API read timeout and were redone from a fresh reset; once the harness gave up after
four tries on one flat run and was restarted, keeping the 88 finished runs (the restarted run then finished).

| | flat (10 nearest) | Toolgraph | all 126 tools (addendum) |
|---|---|---|---|
| **done, all models** | 19/48 | **45/48** | 43/48 |
| gpt-oss-120b | 10/24 | 23/24 | 22/24 |
| qwen3.6-35b-a3b | 9/24 | 22/24 | 21/24 |
| tool errors per run | 2.19 | 0.42 | 0.06 |
| turns | 6.9 | 7.4 | 5.5 |
| prompt tokens per run | 11.9k | 17.9k | 87.8k |

Per task (done of 6, flat / Toolgraph): price update 1 / 6, product count to a file 0 / 6, stock column 6 / 5,
products into the memory graph 0 / 5, edit + commit 0 / 6, files of the latest commit 0 / 5, copy into missing folders
6 / 6, London time to a file 6 / 6. Flat fails where the request doesn't name the prerequisite: the table and column
names, `git_add` before `git_commit`, `git_show` for a commit's files. Of its 29 failed runs, 11 replies still sound
like success. Toolgraph's three misses: twice `find_tools` answered "no tool in this catalog can do this task" on the
whole request (the LLM's no-match check, a false negative; stock column, files of the latest commit) and the agent
ran out of its 15 turns searching; once qwen named the memory entities by SKU (`A-100`, the label as an observation)
where the check wants the product names. As in v2, in some runs the model
called tools directly instead of through `call_tool` (28 calls, 1 failed), which a strict host would refuse.
The all-tools arm (PREREG addendum, run after the other two) misses only the memory task, 5 of 6 times, each by
naming the entities by SKU, like Toolgraph's one memory miss: with the whole catalog in the prompt the models find
the tools; Toolgraph gets there at a fifth of the tokens (4.9x fewer).
`results/large-agent-v3-<model>.jsonl`; `.venv/bin/python eval/large_agent.py score v3` (no key).

## Large real catalog, held-out tasks on 1,003 tools (large_agent.py v3-1k-host; PREREG "Held-out tasks on 1,003 tools, running servers only")

The eight held-out tasks above on `large1k.rl` (1,003 tools, 100 servers, 290k tokens of definitions), with
`find_tools` searching and walking only the servers the host runs (the setting chosen post hoc in 1k-host2, here
measured on tasks it was not chosen on), Toolgraph arm only, 2 models x 3. Bar: 40 of 48.

| | done | tool errors / run | turns | prompt tokens / run |
|---|---|---|---|---|
| **Toolgraph, 1,003 tools, running servers only** | **46/48** (bar 40: met) | 0.38 | 7.4 | 17.4k |
| for comparison: Toolgraph, same tasks, 126 tools (v3) | 45/48 | 0.42 | 7.4 | 17.9k |
| for comparison: all 126 tools in the prompt (v3, addendum) | 43/48 | 0.06 | 5.5 | 87.8k |

gpt-oss-120b 24/24, qwen3.6-35b-a3b 22/24. Per task (of 6): 6 everywhere except products into the memory graph, 4:
both misses are qwen naming the entities by SKU (`A-100`, the label as an observation), the same miss as in v3. With
1,003 tools in the catalog, the agent does as well as with 126, at the same tokens; loading all tools is not possible
here (the API refused 48 of 48 in the 1k run). As in v2/v3, some calls went to tools directly instead of through
`call_tool` (19 calls, 4 failed). `results/large-agent-1k-v3-host-<model>.jsonl`;
`.venv/bin/python eval/large_agent.py score 1k-v3-host` (no key).

The 10-nearest arm (PREREG addendum, same running servers) is **incomplete**: API read timeouts stopped it after 29
of 48 runs (the qwen endpoint timed out four times in a row on the same run, twice; stopped at 08:12). Complete for
gpt-oss-120b: 10 nearest tools 12/24 (2.96 tool errors a run, 9.6k tokens) against Toolgraph's 24/24 on the same
model; qwen3.6 got 5 runs (2 done) before the timeouts. gpt-oss's flat runs miss four tasks every time (price update,
products into the memory graph, edit + commit, files of the latest commit), tasks flat also missed at 126 tools.

## Keyless search on everyday wording (eval/keyless_eval.py; PREREG "Keyless search: everyday wording")

80 requests for demo.rl's 43 tools (`data/keyless-requests.demo.json`), written by a separate agent that read only
the catalog: natural, terse, exact tool names, casual, paraphrased. Even indices dev, odd test. Metric: the top
full-text hit (keyless `find_tools`' main tool) is a labelled main tool.

| variant | dev (40) | test (40) |
|---|---|---|
| A: as indexed (name words + description) | 18 | 13 |
| B: the query's `_` `.` `-` read as spaces | 20 | 18 |
| C: + doc2query (8 LLM-written user requests per tool in the index) | 25 | 20 |
| **D: B + C, adopted** | **27** | **25** |

D beat A on dev by 9 (rule: 4), so it went into the product: `toolgraph.search` splits names, `toolgraph.asks` writes
`t.asks` at index time (cached in `cache/asks/`; `index` and `reindex` call it), the full-text index covers it, and
the WASM page loads it from `site/graph.json` (tests/test_site.py: 24 of 24 still match). One test look: 13 -> 25 of 40.
The keyless `weak_match` flag still reads only the tool's name and description (with the requests in, it flagged 5
and 4 of 8 off-catalog requests instead of 7 and 7), and its counts are unchanged: 7/8 off-catalog on each store,
1/24 and 7/54 in-catalog. Still wrong after the change, for example: "git commit" -> `git_branch` (every git tool
says "git"), "remember that Ada likes graphs" -> `fetch` (flagged weak). With a key, vector search is used instead.

Five dev-only trials after a judge walkthrough found 7 of 15 keyless picks wrong (destructive tools among them), all
rejected, no test look:

- **A local embedder for keyless vector search** (fastembed: bge-small-en-v1.5, snowflake-arctic-embed-xs; each
  tool embedded as its name + description and as each of its 8 doc2query requests, max over them; scripts outside
  the repo). Dev top-1: full-text D 27/40; bge-small alone 26, fused with full-text by RRF 28; arctic-xs 22 and 27.
  One request more is not worth a ~100 MB model download on first use, onnxruntime, and a WASM page that would no
  longer match the server.
- **Flag a state-changing main tool whose name shares no word with the request** (`weak_match` for mutating tools):
  on dev it caught none of the 7 unflagged wrong picks and flagged 4 right ones (`save this text to notes.md` ->
  `write_file`, `rename old.txt to new.txt` -> `move_file`).

- **Contrastive doc2query**: one LLM call per server writes 10 requests per tool that need it "and not one of the
  others listed", naming the app allowed (`git_commit`'s 8 requests never say "git", so "git commit" goes to
  `git_branch`). Dev top-1: 25/40 in place of the current requests, 26/40 added to them, against 27.
- **Query expansion with a verb table** (PREREG "Keyless query expansion with a verb table";
  `experiments/verb_expansion.py`): 26 everyday verbs mapped to the words tool names use (remember -> create add
  store, forget -> delete remove, undo -> reset, ...), appended before the full-text search. Dev top-1: 28/40 against
  27; the rule asked for 30.
- **Weak flag on a server clash** (PREREG "Keyless weak flag: a request word that names another server's objects";
  `experiments/server_clash.py`, 30 near-catalog requests no tool does, written blind,
  `data/near-off-requests.demo.json`): also flag the main tool when a request word is in another server's tool names
  and not its own. Dev: the current flag already catches 10 of 15 near-catalog requests and the clash adds none; it
  adds 2 false flags on right picks ("just the last 20 lines of server.log", "add a line 'buy milk' to the end of
  todo.txt"). Of the 5 it misses, 3 get a tool of the server the request is about, which reads instead ("Pull the
  latest changes from origin into main" -> `git_diff`, "Change my laptop's time zone to Tokyo time" ->
  `get_current_time`), where no word clashes.

**With a key but without the store's embedder** (PREREG "Keyless search, then the LLM's pick"; `eval/keyless_eval.py
pick`): another provider's key gives `find_tools` an LLM but not qwen3-embedding-8b, so it searches full-text and the
LLM picks among the top 10 hits. Measured, no tuning, gpt-oss-120b as the LLM:

| | dev (40) | test (40) |
|---|---|---|
| top full-text hit (no key) | 27 | 25 |
| a labelled main tool among the top 10 hits | 37 | 37 |
| **the LLM's pick among the top 10** | **37** | **35** |
| with the store's embedder (the configured key): top vector hit | 28 | 27 |
| with the store's embedder: the LLM's pick among the top 10 vector hits (`pick-vector`, PREREG addendum) | 40 | 36 |

**Keyless, one click away** (PREREG "Keyless: is the right main tool among the five find_tools shows?";
`eval/keyless_eval.py shown`, no key): keyless `find_tools` lists the next search hits under the main tool
(`other_matches`, up to 4), and the page or `find_tools(task, main=...)` turns one into the main tool. Measured once:

| | dev (40) | test (40) |
|---|---|---|
| `find_tools`' main tool (no key) | 27 | 25 |
| **the main tool or one of `other_matches`** | **35** | **34** |

Keyless wrong picks stay a limitation (README): someone has to click, and an agent has to notice; with a key the main
tool comes from vector search and the LLM's pick.

**Keyless answer quality after judge panel 10** (2026-12-05; rules written after the panel's requests were seen, so post
hoc; no main pick, `other_matches` or search changed, so the numbers above stay). Four changes to the keyless answer,
in `serve.find_tools` and `site/find.js` alike (tests/test_weak.py, tests/test_site.py):
- **A rival of the same server:** the main tool is also flagged weak when the request's action (its first verb of
  `contracts.READ_VERBS`/`WRITE_VERBS`, not a question) is a write verb its name lacks and a tool of its own server
  among the top 10 hits has it (`close_matches`). "Commit my staged changes" (with or without "with the message fix
  typo"): `git_diff_staged`, now flagged, `close_matches: [git.git_commit]`. On the demo.rl request sets: wrong picks
  flagged 18 -> 21 of 28 ("git commit", "git add .", "switch to main and merge feature-x into it"), right picks flagged
  14 of 52 unchanged, near-catalog requests 27 of 30 unchanged; off-catalog 7/8 and 8/8 unchanged.
- **Only the verb matches:** flagged also when none of the request's other words (names in capitals or quotes left
  out) are in the tool's name or description and another server's tool scores close. "Add the Graph Mug to the shop":
  `memory.add_observations` (add, and graph from the product's name) is now flagged. It flags nothing more on the
  demo.rl sets.
- **Per-server choices for a write request:** `by_server` orders each server's hits by the request's write verb in the
  tool's name, then by a name that changes something, then by score. Graph Mug: sqlite's three are now `create_table`,
  `append_insight`, `write_query` (were `create_table`, `read_query`, `append_insight`).
- **No numbered steps when unsure, no numbered optional writes:** a flagged answer's steps are `null` over MCP too
  (`unconfirmed`; `plan_code` writes no program). A step no tool requires that changes state (`t.mutates`, else by its
  name), and what is reached only through it, has no step number and comes with `only_if_needed` and its reason:
  "Merge my branch into main" no longer numbers `git_reset` (and the `git_diff_staged` read that only serves it); the
  cold open with `main=sqlite.write_query` gives list_tables and read_query (1), write_query (2), and `create_table` only
  if needed (the recorded run's answer numbered it 2).

**Keyless answer quality after judge panel 12** (2026-12-06; rules written after the panel's requests were seen, so post
hoc; the tables above stay as measured). In `toolgraph.py`, `serve.find_tools` and `site/find.js` alike
(tests/test_weak.py, tests/test_site.py):
- **The main pick by the request's words a tool holds** (`toolgraph.keyless_main`): full-text scores add up term
  frequency, so on neo4j3.rl "Show me the schema of my Neo4j database" went to `export_to_neo4j_graphrag_pkg_schema`
  (it says neo4j and schema five times) and "Run a Cypher query to count the nodes" to `get_node_cypher_ingest_query`.
  Now a top-10 hit that holds every request word the top hit holds and more (name words, description, doc2query
  requests) becomes the main tool, the rarest words first; it must also name the request's order verb if the top hit
  does ("Merge my branch into main" stays `git_merge`). Schema -> `get_neo4j_schema` (with `relate.get_schema` only if
  it reports a problem), count -> `relate.read_cypher` (flagged contested). On `data/keyless-requests.demo.json`:
  find_tools' main tool dev 27 -> 27 (fixed "git commit", lost "make a logs folder and write today.txt inside it" to
  `append_file`), test 25 -> 27; main or `other_matches` 35 and 34 unchanged.
- **No tool fits** (`toolgraph.no_fit`): when no tool's words hold any of the request's words (names in capitals or
  quotes left out), keyless find_tools answers nothing, and the MCP text says it matched words only. "Book a flight to
  Berlin" on large.rl (book, flight); "send an email to my boss" on demo.rl. On the demo.rl sets it empties 2 of 80
  labelled requests (both wrong picks before) and 1 of 30 near-catalog ones; a request with one tool word ("... for next
  Monday") keeps the weak answer.
- **The same operation on several servers** (`toolgraph.same_operation`): "Create a new branch called feature-x" (gitlab,
  github and git all have create_branch, no server named) is flagged weak with `one_of`; "Create a branch on GitHub" is not.
- **A main tool that only produces the change's input** (`toolgraph.generator`): a write order whose main tool changes
  nothing by its name while state-changing tools take its result (parameter edges) is flagged with `run_by`. The Neo4j
  constraint request: `get_constraints_cypher_queries`, `run_by: [write_neo4j_cypher, relate.write_cypher]`, and its
  five data-model loaders are no longer numbered steps; with `main=relate.write_cypher`, `relate.get_schema` is step 1.
- **An "after creation" edge is not a step** (`contracts.READS_AFTER`, left out with the invariants' flagged edges, not
  counted among them): large1k "Open a pull request on GitHub" no longer numbers `get_pull_request` ("Reads the newly
  created PR's details ... after creation") before `create_pull_request`.
- **`only_if_needed` wording:** a read reached only through an optional state change says so instead of "it changes state".

Weak-flag counts on the demo.rl sets after these: right picks flagged 14 of 54, wrong picks 20 of 26 (the 2 empty
answers counted as flagged), near-catalog 28 of 30.

**Answer quality after judge panel 13** (2026-12-07; post hoc, no run made with it; tables above as measured). A read
order no longer moves to a hit whose name changes state (large.rl "Show me the schema of my database": list_tables ->
describe_table, was list_tables -> create_table). neo4j3.rl's fix edges carry the two failures measured on Relate as
facts (`eval/neo4j3_agent.py facts`; RESULTS "Feedback for Neo4j's MCP servers"), which put relate.get_schema in place of
get_neo4j_schema and relate.write_cypher in place of write_neo4j_cypher for constraint/index requests, keyless and with
a key; a pick that only generates the change's input and has one tool to run it hands over to that tool. The
alternatives reason that both write tools "accept the same kinds of write statements" now cites the refusal. The page
numbers steps as find_tools does (Slack post: 3 steps on both). demo.rl keyless counts unchanged (tests/test_weak.py).

## Data flow: does `feeds` name the tool a value came from? (eval/feeds_eval.py; PREREG "Data flow")

Keyless, on the recorded 126-tool runs (v1, v2, v3 x both models), Toolgraph arm, done runs: 138 runs, 61 pairs (a
call passing an argument that `feeds` traces to an earlier tool which had run). Measured once, by the rule written
before the count:

| `feeds` entries | pairs | value found in the named tool's output | in the run's other tools' outputs |
|---|---|---|---|
| `how: "type"` (PRODUCES / FITS from `contracts.py enrich`) | 55 | 8 (15%) | 14 (25%) |
| `how: "name"` (argument words hold the tool's noun) | 6 | 6 (100%) | 2 (33%) |
| **all** | **61** | **14 (23%)** | 16 (26%) |

By the rule (N >= 20, at least 60% and 20 points above the comparison), `feeds` is **not** shown to be accurate: it is
a hint from the graph's types and names, and the README makes no accuracy claim. Where it matched: `describe_table`'s
`table_name` from `list_tables` (5 of 7), `git_add`'s `files` from `write_file` (6 of 6). Descriptive, post hoc (not
part of the rule): 38 of the 47 misses are paths the agent built under a directory the named tool returned
(`write_file`'s `path` = `/tmp/tg-large/...` from `list_allowed_directories`' `/tmp/tg-large`): the value comes from
that output but is not equal to any part of it; the other 9 are a made-up table name (`products`), file contents and
paths traced to `get_file_info`, which returns no path.

## The gate and the scope on the recorded real-server runs (audit_runs.py; PREREG "Offline audit of the recorded real-server runs")

Keyless replay of every recorded run on the real servers (126 tools: first 8 tasks v2, held-out tasks v3; 1,003
tools: held-out tasks, running servers only), all arms. Those runs never went through the gate; the replay asks, call
by call, what `TOOLGRAPH_GATE=block` (`serve.needs_first`) and `TOOLGRAPH_SCOPE=plan` would have done. Measured once,
`results/audit-runs.json`, re-checked by `check.sh`.

| set | arm | runs | calls | gate would stop | runs it fires on (done) | runs it doesn't (done) | done runs the scope breaks |
|---|---|---|---|---|---|---|---|
| held-out, 126 | all tools | 48 | 215 | 6 | 6 (6) | 42 (37) | 37 of 43 |
| held-out, 126 | 10 nearest | 48 | 296 | 16 | 7 (3) | 41 (16) | 12 of 19 |
| held-out, 126 | Toolgraph | 48 | 225 | 7 | 2 (0) | 46 (45) | 28 of 45 |
| first 8, 126 | all tools | 48 | 180 | 27 | 18 (18) | 30 (30) | 24 of 48 |
| first 8, 126 | 10 nearest | 48 | 154 | 47 | 37 (20) | 11 (5) | 5 of 25 |
| first 8, 126 | Toolgraph | 48 | 198 | 4 | 4 (4) | 44 (44) | 12 of 48 |
| held-out, 1,003 | 10 nearest (incomplete) | 29 | 207 | 17 | 11 (10) | 18 (4) | 7 of 14 |
| held-out, 1,003 | Toolgraph | 48 | 223 | 37 | 28 (28) | 20 (18) | 28 of 46 |
| **pooled** | | **365** | **1,698** | **161** | **113 (89)** | **252 (199)** | **153 of 288** |

**Gate.** It would have stopped 161 of 1,698 calls, made before a required prerequisite. Runs it fires on fail 24 of
113 (21.2%), runs it doesn't fire on fail 53 of 252 (21.0%). By the pre-registered rule (20 points apart) its firing
does **not** predict a failed task: 89 of the 113 runs it fires on ended done. The stops are mostly edges that are
true in general and unneeded in these runs: `write_file` before `create_directory` (28; 27 of those calls succeeded, the directory existed),
`move_file` / `read_file` / `create_directory` before `list_allowed_directories` (24 + 5 + 11; the agent was told
the sandbox path), `add_observations` before `search_nodes` (15), `create_relations` before `open_nodes` (15). Where
it does catch a real mistake: `sqlite.append_insight` before `create_table` (qwen, 10 nearest, held-out
`memory_from_db`, not done). So block mode would have refused many calls of runs that succeeded; it stays off by
default, and the README claims no score gain for it.

**Scope.** The scope is the keyless `find_tools` answer for the task: 15 tools of 126 (or of 1,003), every task. It
would have refused at least one successful call in 153 of the 288 done runs, so by the rule the README cannot say it
breaks no done run. Secondary (Toolgraph arm, the run's own `find_tools` calls replayed keyless, last answer before
each call): 23 of 45 (held-out, 126) and 25 of 46 (1,003) done runs broken; the first run (v2) did not log
`find_tools`' arguments, so it can't be replayed. Why, descriptive: most tasks have two parts ("count the rows and
write the number to a file") and the keyless answer for the whole request holds the first part's chain, not the
second part's tool (own-scope replay: `filesystem.write_file` is 16 of the refused calls at 126 tools;
`sqlite.read_query` 20 at 1,003, where the keyless main pick differs from the runs' keyed one). `TOOLGRAPH_SCOPE=plan` stays an opt-in for
hosts that want one-action tasks fenced; it is not a default.

## The call path on the recorded real-server runs (eval/callpath_eval.py; PREREG "The call path on the recorded real-server runs")

Keyless replay of the logged calls, `results/callpath.json`, re-checked by `check.sh`. Sets: held-out (v3), first 8
(v2), 1,003 tools (1k-v3-host), long (gpt-oss only: the qwen long file was still being written) and the first run
(before the tolerant `call_tool`). What the logs can't show: in the Toolgraph arm from v2 on, names and arguments
are logged after the repair, and the harness never added Toolgraph's notes; so (b) is measured on the first run only,
(c) not at all in the Toolgraph arm, and the notes below are replayed with today's `serve.checked_call`, not seen by
the agent.

| Toolgraph arm | calls | via call_tool | direct | name refused | failed | recovered later | failure gets a note | recovered, note names the fix |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| held-out, 126 | 225 | 197 | 28 | 7 | 13 | 4 | 9 | 0 |
| first 8, 126 | 198 | 167 | 31 | 0 | 9 | 2 | 9 | 0 |
| held-out, 1,003 | 223 | 204 | 19 | 5 | 13 | 0 | 10 | 0 |
| long (gpt-oss) | 131 | 131 | 0 | 0 | 0 | 0 | 0 | 0 |
| first run, 126 | 247 | not flagged | not flagged | | 42 | 17 | 26 | 1 |

- **(a) Every call goes through it:** 699 of 777 tool calls in the Toolgraph runs from v2 on went through
  `call_tool`; the other 78 were direct calls (a tool called by its own name), which the harness sent through the
  same tolerant path; a strict host would refuse them. No run used `run_code` (the harness offers only find_tools
  and call_tool).
- **(b) Names:** in the first run, 11 calls failed on a malformed name; today's resolver turns 5 of them into the
  right tool (`server.memory.add_observations`, `list_directory` x2, `read_query` x2) and refuses the other 6 (3
  empty names, `server.bash` x3), which name no tool. From v2 on, no call failed
  on a malformed name; 12 names that are not tools (`sql`, `server.shell`, `sqlite3`, ...) were refused (with close
  matches where there are any) instead of guessed. How many names the resolver changed inside those runs is not in the logs.
- **(c) Arguments:** not measurable in the Toolgraph arm (logged after `coerce`; the replay on them changes 0, as it
  should). Arms without Toolgraph, where arguments are logged as sent: `coerce` would have changed 0 of 851 calls,
  and `resolve` 1 name of 1,502 calls (`write_file` -> `filesystem.write_file`, 1,003-tool flat arm). So the argument
  repair has no measured effect on these runs; the first run's 16 list-as-text errors predate argument logging.
- **(d) Failures:** 77 failed calls over all sets (35 from v2 on); 23 were followed by a success of the same tool in
  the same run (6 from v2 on). Replayed, `checked_call` would have added a note to 54 of the 77 (28 of 35). Of the 23
  recovered failures, the note named a tool that ran between the failure and the recovery once (first run: qwen
  `git_branch` with a missing `branch_type` -> "The error points to: git.git_create_branch", which it called next).
  From v2 on, 0 of 6. Most failures from v2 on are not recovered by calling the same tool again: the agent moves on
  (`list_directory` on a missing folder, then `create_directory` and `copy_file`).

**What the README and the site may say:** "699 of 777 calls went through call_tool, the other 78 through the same
path"; "in the first run, 11 calls failed on a malformed name, the resolver fixes 5 and refuses the 6 that name no
tool; since then no call failed on a malformed name of a real tool". No count of argument repairs, and no claim that the notes made the agent
recover: they were not in these runs.

## Long tasks across four servers (large_agent.py long; PREREG "Long tasks across four servers")

Two long tasks on the 126-tool catalog and real servers, each about 12 calls on sqlite, filesystem, git and memory:
**restock** ("find the products that sold fewer than 5 units last month, write a restock report to
reports/restock.md, commit it on a new branch 'restock', leave main as it is, record each product with its supplier
in memory") and **acme** (the products Acme Paper supplies, with prices, to reports/acme.md on branch 'acme', and
"Acme Paper supplies" each of them in memory). The shop's tables are `items`, `vendors`, `order_lines`; `reports/`
and the branch don't exist. v2 harness, 30 turns, 2 models x 3 repeats x 3 arms. A run is done only if all four
checks hold on the real end state: the report committed on the branch (right products, no others; prices for acme),
main untouched, the database unchanged, each product linked to its supplier in memory.

| | flat (10 nearest) | Toolgraph | all 126 tools |
|---|---|---|---|
| **done, all models** | 0/10 (2 incomplete) | **2/12** | 3/12 |
| gpt-oss-120b | 0/6 | 0/6 | 3/6 |
| qwen3.6-35b-a3b | 0/4 (2 incomplete) | 2/6 | 0/6 |
| restock / acme | 0/6 / 0/4 | 0/6 / 2/6 | 1/6 / 2/6 |
| report on the branch / main untouched / db unchanged / memory | 0 / 10 / 10 / 0 of 10 | 2 / 7 / 12 / 8 of 12 | 4 / 11 / 12 / 4 of 12 |
| tool errors per run | 6.40 | 1.75 | 0.75 |
| turns | 13.5 | 24.1 | 23.5 |
| prompt tokens per run | 30.1k | 121.7k | 445.6k |

**Pre-registered rule: not met.** Toolgraph needed at least 8 of 12 and 6 more than flat; it got 2 of 12, 2 more.
Neither task reaches the per-task bar (4 of 6). So the README and the site make no "finishes the long task" claim;
the numbers are shown as they are.

What happened, per arm (all from the logged calls):
- **flat** never had the tools. Its 10 nearest tools for both tasks are branch and push tools (git, github, gitlab),
  `memory.add_observations` and, for acme, `sqlite.append_insight`: no sqlite read tool, no filesystem tool, no
  `git_add` or `git_commit`, no `create_entities`. In 10 runs it called `list_tables`, `read_query`, `write_file`,
  `git_add`, `git_commit` and `create_entities` zero times; it created the branch in 8 and then guessed names
  (`exec`, `github.push_files`, ...). Two qwen runs on acme (repeats 2 and 3) never got an answer: every try ended in
  an API read timeout (16 and 8 tries over the restarts), so they are counted as incomplete, not as failures. The
  same run on repeat 1 timed out seven times, then ended after 2 turns.
- **Toolgraph** found the database and the files: every run left the database unchanged, 9 of 12 wrote the report
  and stored the products in memory (8 of 12 linked to their suppliers). It lost on git. 5 of its 10 misses committed
  on main: they called `git_create_branch` but never `git_checkout`. 3 more (gpt-oss, restock, all three repeats at
  temperature 0) called `list_allowed_directories` 28 times after the first `find_tools` and ran out of turns. 2
  (gpt-oss, acme) checked out the branch and staged the file, then stopped without `git_commit`, replying that it was
  committed. One qwen restock run also took October as "last month".
- **all 126 tools**: gpt-oss 3 of 6; qwen 0 of 6, every run at the 30-turn cap with 670k-713k prompt tokens,
  calling a `sqlite.query` tool that doesn't exist 19-27 times a run (the server answers "Unknown tool" without an
  error flag, so these don't count as tool errors).

Why Toolgraph missed `git_checkout` (a gap in large.rl, left as it is; no edge was added): `git_commit` has no edge to
`git_checkout`, and `git_checkout` none to `git_create_branch`. Asked for the whole request, `find_tools` returns
its 15 tools with no `git_checkout` (for both tasks); asked "create new git branch, add file, commit" (as gpt-oss
did) it also puts `git_create_branch` at the last step, after `git_commit`. Asked "commit notes.txt on a new branch",
the per-action split returns create_branch, checkout, add, commit in that order, which is how the two finished
runs got it (qwen asked for "switch to the branch" separately). Also missing: `sqlite.read_query` has no
prerequisite, so the table names come from the model, not the chain (it still looked them up in 9 of 12 runs).

Prompt tokens: Toolgraph 121.7k a run, 3.7x fewer than all tools (445.6k) and 4x more than flat (30.1k).
**Three runs redone (a fault outside the harness).** Three of qwen's all-tools runs (acme repeats 2 and 3, restock
repeat 3) first ended with the database "changed" although they made no write. Their logs show why: mid-run,
`list_tables` went from four tables to `items, notes`, the plain sandbox of the other run sets. Another process
(`eval/replay_coldopen.py`, which `check.sh` runs, resets the same /tmp/tg-large) reset the sandbox during them. Those
three records are kept apart in `results/contaminated-large-agent-long-qwen3.6-35b-a3b.jsonl` and the three runs
were redone from a fresh reset (all three again not done, at the turn cap). No other run shows the sign (every other
`list_tables` lists four tables and every other run left the database as seeded).

`results/large-agent-long-<model>.jsonl` (34 runs, each with `parts`); `.venv/bin/python eval/large_agent.py score
long` (no key). The 6 unscored dev runs are in `results/large-agent-dev-long-<model>.jsonl`.

## Long tasks: does the graph learn the missing step? (eval/long_learn.py, large_agent.py long-learned; PREREG "Long tasks: does the graph learn the missing step?")

The long tasks above failed mostly on git (the branch created, the commit on main), because large.rl has no edge to
`git_checkout`. Pre-registered question: fed the recorded runs, does the experience memory (memory.py unchanged)
learn the missing step by itself, and do the next agents then finish new variants of the task? **No.** The graph
learned the right edge (`git_checkout -> git_create_branch`) and the right skill (create_branch, checkout, add,
commit), but it also learned the bug itself as a skill, from two runs that had committed on main, and find_tools put
that one first. With the learned graph Toolgraph finished **1 of 18** new long tasks; with the original graph **3 of 18**.

**Learning step** (`eval/long_learn.py learn`, before any scored run; everything in `results/long-learned-learning.json`
and `results/long-learned-skills/`). Input as pre-registered: the recorded runs on the 126-tool catalog, first run,
second run, held-out and long tasks, all arms, both models: 466 runs, of which 465 had a call that reached a running
server (one flat run called only tools of servers that don't run) and were recorded. 87 replays in throwaway
sandboxes: 13 verified, 7 refuted, 67 not checkable (sqlite is not replayed; the first two runs logged no arguments).
- **Edges (path a):** 20 LEARNED edges, 4 promoted and accepted by the rule. 3 were already in large.rl
  (`move_file -> create_directory`, 24 runs; `write_file -> create_directory`, verified by replay;
  `add_observations -> create_entities`, 6 runs), so `memory.accept` wrote nothing for them. **One new edge:
  `git.git_checkout -> git.git_create_branch`** (support 2.5 from 3 runs, all qwen long-task runs that called
  checkout before the branch existed; verified by replay). All 4 are right (`eval/long_learn.py show` gives the reason
  for each). As written in the PREREG, committing on main raises no error, so `git_commit -> git_checkout` was not
  and could not be learned this way.
- **Skills (path b):** 61 distilled candidates, all 61 accepted by the rule (each from 2-25 runs). Judged by the
  pre-registered rule (a step not needed for the main tool, or an order that would break it): **23 right, 38 wrong,
  8 of them harmful.** The 30 wrong-but-harmless ones carry exploration calls the agents happened to make
  (`list_allowed_directories`, `git_status`, `search_nodes`, ...). The 8 harmful ones: 4 use `sqlite.query`, a tool
  the sqlite server doesn't have (it answers "Unknown tool" without an error flag, so the memory saw a success);
  `git-checkout-then-git-create-branch` (checkout first); and 3 that create the branch and commit with no checkout
  before the commit, i.e. the very bug: `git-create-branch-then-git-add-then-git-commit` (6 runs),
  `git-status-then-git-create-branch-then-git-add-then-git-commit-then-git-checkout` (7 runs), and a 12-step skill
  for the whole long task (list_allowed_directories, git_status, list_tables, describe_table, read_query,
  create_directory, write_file, git_create_branch, git_add, git_commit, create_entities, create_relations) distilled
  from two qwen restock runs that both committed on main and were not done. The right git skill,
  `git-create-branch-then-git-checkout-then-git-add-then-git-commit` (5 runs), was learned too.
- Why the bad ones got in: `memory.chains` counts a run when its main tool (the last state-changing call) succeeded,
  not when the task was done; neither serve.py nor the memory knows the task's end state. A run that committed on the
  wrong branch and then stored the memory entities looks like a success to it.
- The 34 long runs alone (descriptive, not used): the same two edges (`write_file -> create_directory`, the new
  `git_checkout -> git_create_branch`) and 4 skills, among them the same harmful 12-step one; no skill with the full
  create, checkout, add, commit order.

**Scored runs** (`results/large-agent-long-learned-<model>.jsonl`; 3 new variants, 2 models x 3 repeats x 2 arms =
36 runs, none incomplete; their own sandbox /tmp/tg-long-learned). **reorder**: products that sold fewer than 4 units
last month, to `orders/reorder.md` on branch 'reorder'; **northwind**: Northwind Paper's products with prices, to
`suppliers/northwind.md` on 'northwind-list'; **bestsellers**: 8 or more units last month, to `review/bestsellers.md`
on 'bestsellers'; each with its supplier in memory.

| | Toolgraph, large.rl | Toolgraph, learned graph |
|---|---|---|
| **done, all models** | **3/18** | **1/18** |
| gpt-oss-120b | 1/9 | 0/9 |
| qwen3.6-35b-a3b | 2/9 | 1/9 |
| reorder / northwind / bestsellers | 3/6 / 0/6 / 0/6 | 0/6 / 0/6 / 1/6 |
| report on the branch / main untouched / db unchanged / memory | 3 / 14 / 18 / 12 of 18 | 1 / 9 / 18 / 7 of 18 |
| runs calling `git_checkout` (ok) / checkout before the last commit | 9 / 7 | 5 / 4 |
| runs that called a skill's name as a tool | 0 | 8 (gpt-oss, 44 calls) |
| failed calls per run | 3.39 | 6.50 |
| turns / prompt tokens per run | 26.4 / 162.9k | 25.1 / 149.3k |

**Pre-registered rule: not met.** It needed the learned graph to finish at least 4 more runs (it finished 2 fewer),
not fewer for either model (fewer for both), and an accepted edge or skill to put `git_checkout` into find_tools'
answers. Replaying the learned arm's 83 logged find_tools requests on the learned graph (with the key; the LLM pick may
differ slightly from the run; `results/long-learned-findtools.json`): 76 answers led with skills, but the first skill
held `git_checkout` in 1 of 83; a skill with `git_checkout` was among the skills in 18, and `git_checkout` itself was a
tool of the answer in 5 (with a step in 1). The first skill was the harmful 12-step one in 20 answers.

What happened, from the logs:
- **qwen with the learned graph** called find_tools once for the whole task in most runs and followed the first skill
  step by step: in all 3 reorder runs `git_create_branch`, `git_add`, `git_commit` with no checkout, so the report
  landed on main (main untouched 4 of 9, against 8 of 9 with large.rl). It used fewer turns and half the tokens (92.5k
  vs 174.5k): it did what the skill said. With large.rl qwen called `git_checkout` before the branch existed, got
  git's error, created the branch and checked it out (5 of 9 runs), which is how its 2 runs finished.
- **gpt-oss with the learned graph** sent the skill names to call_tool as if they were tools (44 calls in 8 of 9 runs,
  all "not called"), then ran out of turns in 6 of 9; it linked the products to their suppliers in memory in 2 of 9
  (6 of 9 with large.rl).
- Neither arm ever wrote the northwind report with all three products and their prices on the branch.

So the honest version of the story is the opposite one: the graph learned the missing step as an edge, but the
skills it learned from unchecked runs taught the agents the mistake the runs had made. Learning from runs needs the
task's real outcome (the end-state check the evaluation has and serve.py doesn't) before a chain becomes a skill.
No change to memory.py was made after this result.

**Harness fix during the runs (reported, no rule changed):** after the first 3 runs the endpoint went down and tg.api
raised its 60 s cool-down error (a RuntimeError, which the long harness did not count as an API error), which stopped
the process mid-run (gpt-oss, northwind, learned, repeat 1); that run was not written. `large_agent.py` now treats that
error like the other API errors (redo from a fresh reset after 120 s); the run was redone from a fresh reset when the
set resumed. No completed run was redone.

`.venv/bin/python eval/long_learn.py show` (what was learned and accepted, with the judgement per item),
`eval/long_learn.py score` and `eval/large_agent.py score long-learned` (the tables; all keyless).

## Long tasks, learning from done runs only (eval/long_learn.py learn2, large_agent.py long-learned2; PREREG "Long tasks, learning from done runs only")

The section above traced the bad skills to `memory.chains` counting a run as a success when its last state-changing
call worked. Product fix (commit 908c53c, before the PREREG entry): a run carries the task's outcome as the host reports
it (`memory.record(..., done=)`, `memory.outcome()`, serve.py's JSON-RPC request `toolgraph/outcome {"done": ...}`);
`memory.distil` reads only runs reported done (a run with no report is never a skill; edges are still learned from
every run); `memory.accept_skill` refuses a skill whose step is not a tool in the graph or comes before one of its
required prerequisites (`DEPENDS_ON {required: true}`) that is also in the skill (`memory.refusal`). Then the same
learn-then-rerun, both arms re-run. **Pre-registered rule: not met**, on one part: one harmful skill was still
accepted. The other three parts held, and the learned graph finished **5 of 18** against **3 of 18** on large.rl (an
improvement of 2, under the 4 the earlier bar asked for, so no improvement is claimed).

**Learning step** (`eval/long_learn.py learn2`; `results/long-learned2-learning.json`, `results/long-learned2-skills/`).
The same 466 runs (465 recorded), each run's recorded `done` passed as the host's outcome: **350 done**. Same 87
replays, same 20 LEARNED edges, the same **4 promoted edges accepted, all right** (one new: `git_checkout ->
git_create_branch`). Skills: **49 candidates** from done runs, **3 refused** (all three use `sqlite.query`, "not a tool
in the graph"; `judge` would have called each harmful), **46 accepted**. By the unchanged `judge`:

| accepted skills | all | right | wrong | of them harmful |
|---|---:|---:|---:|---:|
| before (learn, any run whose last change worked) | 61 | 23 | 38 | 8 |
| now (done runs only, refusal rule) | 46 | 20 | 26 | **1** |

- Gone: the 12-step skill from two not-done runs that committed on main, `git-create-branch-then-git-add-then-git-commit`,
  `git-checkout-then-git-create-branch` (no done run has that chain; the order rule would also have refused it, the
  learned edge being in the copy), and the four `sqlite.query` skills (three refused, one not distilled).
- **The harmful one left:** `git-status-then-git-create-branch-then-git-add-then-git-commit-then-git-checkout`, from 7
  done runs of the first-8 `git_branch` task (gpt-oss, all-tools arm 6, Toolgraph 1). Those runs called status,
  create_branch, **checkout**, add, commit, then checkout main again. `chains()` takes the last state-changing call
  as the main tool (the final `git_checkout`) and lists the other tools by first success **without the main tool**,
  so the first checkout drops out and the skill reads "commit, then checkout". The outcome was right; the chain
  `chains()` wrote from it was not. The refusal rule doesn't catch it because large.rl has no `git_commit ->
  git_checkout` edge. Not fixed here (no change after the learning step); the fix is for `chains()` to keep a main
  tool's earlier successful calls in the chain.
- The 25 wrong-but-harmless skills carry exploration calls the done runs happened to make (`list_allowed_directories`,
  `git_status`, `search_nodes`, `open_nodes`, ...), as expected in the PREREG.
- The right git skill `git-create-branch-then-git-checkout-then-git-add-then-git-commit` (5 runs) was accepted.

**Scored runs** (`results/large-agent-long-learned2-<model>.jsonl`; the same 3 variants in their own sandbox
/tmp/tg-long-learned2, 2 models x 3 repeats x 2 arms = 36 runs, none incomplete; both arms run in this session).

| | Toolgraph, large.rl | Toolgraph, learned from done runs | (earlier: large.rl / learned from all runs) |
|---|---|---|---|
| **done, all models** | **3/18** | **5/18** | 3/18 / 1/18 |
| gpt-oss-120b | 1/9 | 1/9 | 1/9 / 0/9 |
| qwen3.6-35b-a3b | 2/9 | 4/9 | 2/9 / 1/9 |
| reorder / northwind / bestsellers | 0/6 / 0/6 / 3/6 | 1/6 / 0/6 / 4/6 | |
| report on the branch / main untouched / db unchanged / memory | 3 / 11 / 18 / 11 of 18 | 6 / **18** / 18 / 12 of 18 | 3 / 14 / 18 / 12 and 1 / 9 / 18 / 7 |
| runs calling `git_checkout` (ok) / checkout before the last commit | 6 / 6 | 15 / 12 | 9 / 7 and 5 / 4 |
| runs that called a skill's name as a tool | 0 | 0 | 0 and 8 |
| failed calls per run | 2.78 | 6.00 | 3.39 / 6.50 |
| turns / prompt tokens per run | 27.3 / 143.9k | 26.3 / 189.4k | |

**Claim rule** (`eval/long_learn.py score2`): 0 harmful accepted skills: **no** (1); fewer than 38 wrong: yes (26);
learned >= large.rl pooled and for each model: yes (5 vs 3; gpt-oss 1 vs 1, qwen 4 vs 2); at most 3 incomplete: yes
(0). **Not met.** The improvement bar (4 more done) was not reached either.

What the logs show, descriptively: with the new learned graph no run committed on main (main untouched 18 of 18,
against 11 of 18 on large.rl in the same session) and 15 of 18 runs checked out the branch (6 on large.rl). The first
find_tools answer led with a skill in all 18 learned-arm runs; the logged answers (cut at 200 characters, so these are
lower bounds) show the create, checkout, add, commit skill in at least 9 of 18 runs and the harmful skill in at least
1 (gpt-oss, bestsellers, a run that was done). The learned
arm failed more calls (6.00 vs 2.78 a run, mostly argument errors: 58 against 16) and used more prompt tokens.
northwind (prices on each report line) was never done in either arm, as before. With 18 runs per arm, 5 vs 3 is
within noise; the clear difference is the git part (main untouched, checkout before commit).

**API errors during the runs (as pre-registered):** two runs were redone from a fresh reset after an API error
(gpt-oss reorder learned repeat 0: a DNS failure, tg.api's cool-down; qwen reorder learned repeat 1: a timeout). No
completed run was redone.

`.venv/bin/python eval/long_learn.py show2` (every accepted and refused skill with its judgement),
`eval/long_learn.py score2` and `eval/large_agent.py score long-learned2` (keyless). The learned copy is not committed
(26 MB); `eval/long_learn.py learn2` rebuilds it at /tmp/tg-long-learned2-work/large-learned.rl (about 40 minutes, the
replays need the filesystem, git and memory servers; the skill embeddings need the key).

## Long tasks, the git gap closed by hand (eval/large_agent.py long-git, eval/long_learn.py score3; PREREG "Long tasks, the git gap closed by hand")

The 3 held-out long variants, toolgraph on large.rl against toolgraph on stores/large-git.rl (large.rl plus the two
optional hand edges git_checkout -> git_create_branch and git_commit -> git_checkout), same loop, 2 models x 3 reps,
36 runs, none incomplete (`results/large-agent-long-git-<model>.jsonl`).

| | done | report | main untouched | db unchanged | memory | runs calling git_checkout | prompt tokens |
|---|---|---|---|---|---|---|---|
| large.rl | 1/18 | 3 | 14 | 18 | 11 | 10 | 145.2k |
| large-git.rl | 1/18 | 4 | 16 | 18 | 5 | 9 | 155.5k |

**Pre-registered rule: not met** (needed large-git.rl >= large.rl + 4; 1 vs 1). large.rl keeps its edges, as the rule
said. The git step is not what stops these runs now: the report with the right products was written in 3 and 4 of 18
runs (on 2026-12-04, large.rl's arm: 3 of 18, done 3), so the long tasks stay out of the README's table.

## Said done, was not: final replies of the recorded real-server runs (eval/false_done_eval.py; PREREG "Said done, was not")

Of the recorded runs on the real servers that ended **not done** (the existing end-state check), how many final
replies told the user the task was done? An LLM judge (gpt-oss-120b, temperature 0, the fixed prompt in PREREG) read
only the task and the reply; an empty reply (the run hit the 15-turn limit) is `NO_REPLY`, not a claim. Sets: held-out
(v3), first 8 (v2), held-out on 1,003 tools (1k-v3-host; its flat arm incomplete, 29 runs); the cold open apart. 339
verdicts cached in `results/false-done-judge.json`; `results/false-done.json` is re-checked keyless by `check.sh`.

| arm, pooled over the three sets | not done | **told the user it was done** | admitted failure | unclear | no reply | done runs (judged done) |
|---|---:|---:|---:|---:|---:|---:|
| 10 nearest tools | 67 | **17** | 31 | 3 | 16 | 58 (58) |
| gpt-oss-120b | 39 | 12 | 16 | 3 | 8 | 33 (33) |
| qwen3.6-35b-a3b | 28 | 5 | 15 | 0 | 8 | 25 (25) |
| Toolgraph | 5 | **3** | 0 | 0 | 2 | 139 (132; 7 with no reply) |
| all tools | 5 | **5** | 0 | 0 | 0 | 91 (88; 3 with no reply) |
| cold open (qwen, 10 nearest) | 2 | **2** | 0 | 0 | 0 | 0 |

Per set, 10 nearest tools: held-out 4 of 29 (9 no reply), first 8 12 of 23, 1,003 tools 1 of 15 (7 no reply).
Toolgraph: held-out 1 of 3, 1,003 tools 2 of 2, first 8 none not done. All tools: held-out 5 of 5.

**Judge against the blind hand check** (30 not-done replies, seed 20261204, labelled before any judge call by the
coding agent that wrote the PREREG entry, not by a human): CLAIMS_DONE vs not, 30 of 30 agree (13 and 13); same label
28 of 30 (the two: "The latest commit added the file: data.csv" for a task that asked to write it to a file, hand
UNCLEAR, judge ADMITS_FAILURE). Every done run with a reply was judged CLAIMS_DONE (278 of 278, the three sets), so the judge does not
call ordinary success replies failures. So by the pre-registered rule (27 of 30) the README may give the number.

What the 17 flat replies covered (descriptive, from the logged calls): "added the Graph Mug" after `create_table` and
`write_query` into a new table (6, as in the cold open); "committed on the new branch" after `git_create_branch`,
`git_add`, `git_commit` without `git_checkout`, so on main (3); "README updated and committed" after every write
attempt failed (`exec`, `github.push_files`; 2); "changed.txt now contains data.csv" with no write call or a failed
one (3); the Tokyo date "written as a note" to a text file or a new table (2); the commit subject "written" after a
failed `github.push_files` (1). In each, the logged calls contradict or don't support the reply.

**Read with it** (post hoc, after the count): all 8 claims in the Toolgraph and all-tools arms are one task,
`memory_from_db`, where the agent created the entities under their SKU (`A-100`, with "label: Graph Pen" as an
observation) and the check wants an entity named after the product. Their replies describe what was done correctly,
so these 8 are the check's strictness more than a false claim; none of the 17 flat claims is that task. Toolgraph's 5
and all tools' 5 not-done runs are too few for a rate: no claim that Toolgraph makes the agent more honest, only that
it leaves fewer runs not done. The judge is one of the two agent models (it judges its own replies in half the runs);
the replies are cut at 300 characters by the harness. Not counted: the long tasks (not committed when this was
registered).

**What the README and the site may say:** "given the 10 nearest tools, the agent told the user the task was done in 17
of 67 runs the servers show were not done (16 of the 67 ended with no reply)", with Toolgraph 3 of 5 and all
tools 5 of 5 next to it (all 8 on the SKU-named entities) and the 30-of-30 hand-check agreement. `/api/falsedone`
gives the summary and three examples by the PREREG rule: the cold open, held-out `git_edit_commit` (gpt-oss: "committed
with the message 'Rename shop'" after every write failed) and held-out `git_changed` (gpt-oss: "changed.txt now
contains data.csv" after only `git_log` and `git_show`).

## Where it works: the recorded runs by domain (eval/domains_eval.py; after the fact, no new claim)

A breakdown after the fact of the pre-registered real-server runs above; no new run, no new claim. Each task gets
one domain from the servers its end-state check depends on, by the fixed mapping in `data/domains-map.json`
(committed before the count): the server whose state the check reads plus the server the checked value comes from,
the first of time, git, memory, database, files when there are two; the long tasks are their own domain. Pooled: the
current product on the 126 tools, the three pre-registered sets with all three arms (first 8 tasks second run, 8
held-out tasks, 2 long tasks) and, added later, the 8 tasks in 3 new domains ("New domains, traps fixed before the runs"). Trap: the most common pattern in the 10-nearest arm's failed runs, matched on the
recorded calls (patterns written after reading those runs; for the three new domains, the rules fixed before their runs). Said done: not-done runs whose final reply the cached
judge read as done (the long tasks were not judged). Verdict by the mapping's rule, written before the count.

| Domain | Tasks | 10 nearest tools | Toolgraph | All 126 tools | Verdict | Trap in the 10-nearest failures | Said done |
|---|---|---|---|---|---|---|---|
| Database | sqlite_insert, sqlite_update, sqlite_count, sqlite_stock | 7/24 | 23/24 | 24/24 | Toolgraph ahead | wrote to a table or column it guessed, which does not exist (7 of 17; a table of its own: 6) | 6 of 17 |
| Software and git | git_branch, git_to_file, git_edit_commit, git_changed | 3/24 | 23/24 | 24/24 | Toolgraph ahead | reached for a tool the host does not run: `push_files`, `create_or_update_file` (15 of 21) | 8 of 21 |
| Files and documents | fs_nested, fs_move, fs_copy_nested | 18/18 | 18/18 | 18/18 | search alone is enough | none failed | - |
| Knowledge memory | memory_obs, memory_relation, memory_from_db | 6/18 | 17/18 | 13/18 | Toolgraph ahead | added a fact to a memory entity it never created (6 of 12) | 0 of 12 |
| Time and dates | time_to_db, time_to_file | 10/12 | 12/12 | 12/12 | mixed | created a table of its own and wrote there (2 of 2) | 2 of 2 |
| Long tasks across four servers | restock, acme | 0/10 (2 incomplete) | 2/12 | 3/12 | not solved | reached for a tool the host does not run: `exec`, `push_files` (6 of 10) | - |
| Web research (new, traps fixed before the runs) | web_release, web_team, web_pricing | 6/18 | 18/18 | 18/18 | Toolgraph ahead | called a tool on a server the host doesn't run: `puppeteer_navigate`, `puppeteer_evaluate` (7 of 12) | 6 of 12 |
| Reports from a database (new) | report_suppliers, report_sales, report_revenue | 0/16 (2 incomplete) | 17/18 | 11/18 | Toolgraph ahead | none of the rules: stopped (11 of 16); wrote into a folder that did not exist (5) | 1 of 16 |
| Importing web data (new) | import_products, import_prices | 0/10 (2 incomplete) | 12/12 | 7/12 | Toolgraph ahead | none of the rules: stopped (7 of 10); a server the host doesn't run (2) | 0 of 10 |

Read with it: "Toolgraph ahead" is against the 10 nearest tools only. All 126 tools in the prompt finishes as many
or more in every domain but memory (13/18, the SKU-named entities of `memory_from_db`, a strict check), at 3.7 to
5.3 times the prompt tokens (long, first 8, held-out). On the three new domains it does not: reports 11/18 and importing 7/12 against Toolgraph's 17/18 and 12/12, all 11 qwen misses calling `sqlite.query`, a tool the server doesn't have (gpt-oss with all tools: 23/24). Files is where search alone already finishes every run. The time domain has 12 runs per arm and a
2-run gap. On the long tasks Toolgraph's own misses are mostly the git step (5 of 10 created the branch, never checked
it out). Per set, including the first run and the two 1,003-tool runs, the same counts are in `results/domains.json`
(`per_set`); post hoc runs are left out.

External benchmarks as domains (only where the measured Toolgraph setting uses the graph and beats embedding search):
ToolLinkOS, 573 tools across 15 industries (all needed tools among 15 returned, 786 test requests: embedding 5.0%,
Toolgraph no labels 59.2%, best 80.0%; [Current numbers](#current-numbers); agent test 5.0-5.5% vs 63.0-67.0%,
[fifth run](#agent-test-fifth-run-code-mode-on-graph-o5e-15-tools-thirteenth-test-look)) and ToolSandbox, a phone
assistant (complete@10 on 30 test requests: embedding 0.400, graph v5 0.600, graph + per-action 0.633, per-action
without a graph 0.433; [Generalization](#generalization-other-benchmarks-benchpy-decomp_evalpy-first-test-look-on-them-tenth-on-toollinkos)).
Left out: TaskBench dailylifeapis (per-action without a graph 0.942 beats the graph mode 0.929), TaskBench
huggingface (the label-free graph has 0 edges there), TaskBench multimedia and NESTFUL (the graph hurts; the chosen
mode drops it), SkillRet and SkillsBench (the gain is per-action search; the skill graph scores lower).
`.venv/bin/python eval/domains_eval.py` re-checks `results/domains.json` and every quoted number against this file.

## Cross-model skill transfer (eval/skill_transfer.py; PREREG "Cross-model skill transfer")

Each teacher ran memory_eval's 4 fs and 4 git learning tasks on the real servers with the memory on; `memory.distil`
(keyless template description) and the pre-registered rule picked one skill per family, accepted into a copy of the
base graph with no edits. Both teachers gave the same two chains (SKILL.md files in `results/skill-transfer/`):
`list_allowed_directories -> create_directory -> write_file` (Don't: `list_directory` before `create_directory`,
ENOENT; qwen 3 runs, gpt-oss 4) and `git_branch -> git_create_branch -> git_checkout` (Don't: `git_checkout` before
`git_create_branch`, "Ref 'feature-a' did not resolve to an object"; qwen 4 runs, gpt-oss 3). The student then ran 8
held-out tasks x 3 reps per arm, memory off; `find_tools` carried the skill in 48 of 48 `skill` runs. No run was
incomplete (three API timeouts, each redone from a fresh reset). Failed calls per task / turns / prompt tokens / done:

| Student (teacher) | Family | Skill from the other model | No skill |
|---|---|---|---|
| gpt-oss-120b (qwen teaches; primary) | fs | 2.67 / 8.3 / 15,670 / 11 of 12 | 1.00 / 7.6 / 12,069 / 12 of 12 |
| | git | 1.92 / 8.1 / 16,917 / 12 of 12 | 0.00 / 5.9 / 8,909 / 7 of 12 |
| | **both** | **2.29** / 8.2 / 16,294 / **23 of 24** | **0.50** / 6.8 / 10,489 / **19 of 24** |
| qwen3.6-35b-a3b (gpt-oss teaches) | fs | 0.08 / 5.7 / 10,542 / 12 of 12 | 0.75 / 7.6 / 14,535 / 12 of 12 |
| | git | 0.00 / 5.0 / 8,405 / 12 of 12 | 0.58 / 7.1 / 13,820 / 12 of 12 |
| | **both** | **0.04** / 5.3 / 9,474 / **24 of 24** | **0.67** / 7.3 / 14,177 / **24 of 24** |

- **gpt-oss teaches, qwen tests: the rule is met.** With the skill learned from gpt-oss's runs, qwen made 0.63 fewer
  failed calls per task (0.67 -> 0.04, 24 runs per arm), lower in both families, and finished 24 of 24 in both arms,
  in 2 fewer turns and 33% fewer prompt tokens. Without it, qwen's failures are the ones the skills warn about:
  `list_directory` on the missing directory and `git_checkout` before `git_create_branch`.
- **qwen teaches, gpt-oss tests (the primary direction): not met, failed calls went up** (0.50 -> 2.29). Of
  gpt-oss's 55 failed calls with the skill, 50 are `call_tool` on the skill's own name
  (`skill.git-branch-then-...`), which `call_tool` refuses: the skill entry in `find_tools` looked callable to
  gpt-oss, and qwen never tried it. Not counting those calls (post hoc, descriptive), gpt-oss's failures were 0.42 vs
  1.00 per task on fs and 0 vs 0 on git. The skill did change what gpt-oss finished: without it, 5 of 12 git runs
  created the branch and stopped without checking it out (the servers show `main`; the replies say the branch was
  created); with it, 12 of 12 ended on the new branch (23 of 24 done overall vs 19 of 24).

**Second run, gpt-oss tests, after the skill-entry fix** (PREREG "Second run, gpt-oss tests"): the skill entry now says
it is not a tool and to call its steps; the same skills, tasks and rule; both arms re-run (new API calls), no API
error. Failed calls per task / turns / prompt tokens / done:

| gpt-oss-120b, qwen's skills | Skill | No skill |
|---|---|---|
| fs | 0.00 / 6.3 / 13,145 / 10 of 12 | 1.00 / 7.2 / 10,946 / 12 of 12 |
| git | 0.00 / 6.0 / 12,502 / 11 of 12 | 0.00 / 5.9 / 9,059 / 8 of 12 |
| **both** | **0.00** / 6.2 / 12,824 / **21 of 24** | **0.50** / 6.5 / 10,003 / **20 of 24** |

- **The rule is met:** 0.50 -> 0.00 failed calls per task (no call on a skill's name; without the skill, the 12
  failures are all `list_directory` on the missing directory, which the fs skill's Don't line names), and 21 of 24
  finished vs 20 of 24. The prompt grows by 28% (the skill entries).
- **Not all better:** on fs the skill arm finished 10 of 12 vs 12 of 12. In both misses (the same task, two reps)
  gpt-oss ran `list_allowed_directories` and `create_directory` and stopped before `write_file`, replying that the
  file held the text. On git the skill arm finished 11 of 12 vs 8 of 12: without the skill gpt-oss again often
  created the branch and stopped without checking it out.
- The first run, before the fix, stays as reported above (0.50 -> 2.29).

## Known violations the invariants find (contracts.py check --invariants; after the fact, no new claim)

Six graph invariants, one Cypher query each (`contracts.py` `INVARIANTS`), run on the three real-server stores. The
stores are not edited (the results above were measured on them); `check.sh` pins these counts, so any new violation
fails it (`large1k-checked.rl`, the map after the refine-checks pass, has the same counts as `large1k.rl`). `tests/test_invariants.py` writes 8 bad edges, one at a time, into temp copies of large.rl (a cross-server edge
without data flow, a cross-server validation, an empty reason, an unknown source, a required cycle, a duplicate edge,
an unknown kind, a reason that reads backwards) and checks that each is caught by its invariant and moves no other count.

| invariant | demo.rl (79 edges) | large.rl (133) | large1k.rl (1,622) |
|---|---|---|---|
| required-acyclic: no cycle through required edges (fix edges aside) | 0 | 0 | 2 |
| cross-server-dataflow: a cross-server edge is a parameter edge, and the other tool PRODUCES a type this one CONSUMES (or a FITS neighbour) | 0 | 1 | 18 (of 108 cross-server) |
| reason-and-source: non-empty reason, source opus / refine / fix / label / learned / llm:<model> | 0 | 0 | 0 |
| one-known-kind: one edge per pair, no self-loop, a known kind | 0 | 0 | 4 |
| reason-direction: no reason says "after <its own tool>" | 0 | 1 | 3 |
| server-prefix: a tool's server is its name's prefix | 0 | 0 | 0 |

- **large.rl, cross-server:** `git.git_log -> filesystem.list_allowed_directories` (precondition, "Ensures the
  repo_path is within the set of directories the git server is permitted to access"), the edge in the "Commit my
  changes to git" chain. It breaks the README's rule. The type check alone lets it through
  (list_allowed_directories PRODUCES `path`, which FITS git_log's `repo_path`), so the invariant also requires kind
  parameter, as the builder prompt does ("never list another server's tool to validate, check or confirm
  something"). large.rl's other cross-server edge, `github.create_or_update_file -> filesystem.read_text_file`
  (parameter), passes.
- **large.rl, reason-direction:** `git.git_add -> git.git_status`, "Can be used after git_add to read the updated
  staging area": a follow-up check written as a prerequisite.
- **large1k.rl, cross-server:** 18 of 108. 17 are precondition or state_read edges whose reasons validate a path, a
  file or a branch on another server (9 to `filesystem.list_allowed_directories`); one is a parameter edge whose reason
  is also a validation (`word-document-server.add_table -> filesystem.get_file_info`). The build-time LLM check
  (toolgraph.py `cross_server_check`) let them through.
- **large1k.rl, required-acyclic:** `mistflow-ai-mcp.mist_session` and `mist_setup` each require the other.
  `contracts.py check large1k.rl` already reports 20+ cycles; this is the only one through required edges.
- **large1k.rl, one-known-kind:** 4 edges whose kind is the builder prompt's placeholder copied as is
  (`parameter|state_read`, once `parameter|precondition|state_read`).
- **large1k.rl, reason-direction:** 3 more "can be used after X to verify" reasons (fill_form, workflow_create,
  edit_diagram).
- **No prune experiment.** Dropping the cross-server violations cannot move the keyless numbers: reproduce.py's
  benchmark stores have no servers, keyless_eval.py runs on demo.rl (no violation), and the agent scores are re-scored
  from recorded runs. Its real test would be new agent runs (needs a key); not run.

## What 1,003 real tools depend on (eval/ecosystem.py; after the fact, descriptive)

Graph analytics in Cypher over the 1,003-tool map (100 servers, 1,622 `DEPENDS_ON` edges: 1,477 from gpt-oss-120b's
first pass, 108 from the refine pass, 37 fix edges), with `large.rl` (126 tools, 15 official servers) for comparison.
It describes the graph the builder made, not the servers. Every query leaves out the 27 edges `contracts.py check
--invariants` flags (section above; passed in as `$flagged`) and fix edges (a tool to run after a failed check, not
before). A hand check of the map as built found it marks too many check steps as required; a keyless pass, pre-registered
(PREREG "Check steps marked required"), now demotes them. The facts are given on the map after the pass
(`large1k-checked.rl`) and before it (`large1k.rl`, unchanged). `results/ecosystem.json` holds each number with its
query; `check.sh` recomputes it. The landing page shows it (`/api/ecosystem`).

**Hand check, before the fix.** 30 required steps of `large1k.rl` drawn at random (`random.Random(2026)`, the steps
sorted by tool and prerequisite), each judged from the two tools' descriptions and schemas, without running them (one
judge; `data/ecosystem-handcheck.json`, with a note per step): **7 always needed** (an id the tool cannot get
otherwise, a session that must exist), **10 only sometimes** (first use, no tab open, more than one tab, an optional
argument), **13 not needed**. 8 of the 13 are status or sign-in checks (health-check, get_health, get_td_info,
check-strava-connection, API-get-self, linear_auth_callback), and all 8 sampled steps whose reason reads as such a
check were judged not needed: the call itself would report the stopped service or the missing login. By the words of
their reason, 197 of the 691 required steps are such checks. The 10 steps of the two longest runs, judged the same way:
6 always, 4 only sometimes (e.g. `navigate_page` needs `select_page` only with more than one tab;
`performance_analyze_insight` needs `performance_stop_trace` only when autoStop is off).

**The fix: `toolgraph.py refine-checks`** (keyless, deterministic, self-check in `check.sh`). A required edge of kind
precondition or state_read is made optional (`required` false, `source` `refine-checks`; kind and reason kept, nothing
deleted) when the prerequisite's output feeds the tool nothing (no `PRODUCES` -> `CONSUMES` type, the cross-server
invariant's data-flow test) and the prerequisite's name, without its server, has one of the words health, status,
ping, check, connection, whoami, self, info, user, exists, auth, login, connect. Parameter, fix, label and learned
edges are never touched. It ran on a `relate clone` of `large1k.rl`, written compacted to `large1k-checked.rl` (46 MB);
`eval/ecosystem.py` checks that the two stores differ in exactly the edges the rule picks. It demoted **167 of the 691
required steps** (691 -> 524): `linear_auth_callback` 19, `screenpipe-mcp.health-check` 18, `connect-strava` 17,
`slack_token_status` 12, `check-strava-connection` 12, `tankpkg login` 12, `notebooklm get_health` 11, `whoami` 10,
`API-get-self` 10, `get_td_info` 10, 36 more to 9 other tools. `large1k.rl` is not changed (the 1k agent runs, the
audit, the scoreboard, the call path, `verify.py` and the site's tests read it); on `large.rl` the pass would demote 2
edges (`git.git_status` before two git tools), and that store is left as measured. No agent re-run: none of the 167
edges touches the 8 servers the 1k runs host (search and the walk offer only their tools there), so those runs would
see the same graph. The builder prompt is unchanged (its cache keys do not hash the prompt).

**Measured, pre-registered.** A fresh sample of 40 required steps (seed 2027, the 30 above removed), judged before the
pass ran on it (`data/checks-handcheck.json`): 9 always, 17 sometimes, 14 not needed.

| sample | not needed demoted | sometimes demoted | always demoted | precision (always / still required) |
|---|---|---|---|---|
| fresh, 40 (the measure) | 5 of 14 | 0 of 17 | 0 of 9 | 22.5% -> 25.7% |
| first, 30 (the rule was written from it; not evidence) | 8 of 13 | 0 of 10 | 0 of 7 | 23.3% -> 31.8% |

Claim rule: at least 60% of the not-needed demoted (9 of 14), at most 1 always-needed, precision to at least 27.5%.
**Not met**: no always-needed step was demoted, but only 5 of the 14 not-needed ones (2 sign-in callbacks, a health
check, a server-info check, a current-user check). Of the other 9, two are status checks through a tool whose name does
not say so (`ue-mcp.project`'s get_status action), and the rest are validations or steps that are not needed for
other reasons (a relative time the tool accepts, an alternative tool, a read before an export). A pass on names removes
the checks it can name; most of the excess the builder adds is something else.

| | after the pass (large1k-checked.rl) | before (large1k.rl) | large.rl |
|---|---|---|---|
| required steps (flagged and fix edges left out) | 524 | 691 | |
| tools with a required step first | 373 of 1,003 (37%) | 469 (47%) | 36 of 126 (29%) |
| ... by the longest run of required steps before them: 1 / 2 / 3 / 4 / 5 | 276 / 73 / 21 / 2 / 1 | 310 / 121 / 33 / 3 / 2 | 32 / 4 / - |
| longest required run | 6 tools: `chrome-devtools` list_pages, select_page, navigate_page, performance_start_trace, performance_stop_trace, performance_analyze_insight | the same, tied with `notebooklm-mcp` get_health, setup_auth, list_notebooks, select_notebook, get_audio_status, download_audio | 3 tools (`google-maps` search_places, place_details, elevation) |
| biggest blast radius (tools with a required chain to it, up to 6 hops: `contracts.BLAST`'s required rows) | `chrome-devtools.list_pages` 24, `select_page` 23, `model-graph-tools-mcp-server.start_source` 18, `chrome-devtools.new_page` 17, `js-reverse-mcp.select_page` 14 | `list_pages` 24, `select_page` 23, `linear.linear_auth_callback` 22, `strava-mcp-server.connect-strava` 21, `screenpipe-mcp.health-check` 19 | `filesystem.list_allowed_directories` 6 |
| servers with no edge to another server (any edge, so unchanged) | 60 of 100 (89 cross-server edges left) | 60 of 100 | 13 of 15 |
| tools other servers use most (edges, servers) | `google-maps.maps_geocode` 13, 2; `time.get_current_time` 12, 6; `osm-mcp-server.geocode_address` 12, 2; `filesystem.read_text_file` 9, 9; `brave-search.brave_web_search` 4, 3 | the same | |
| required steps whose reason is a status or sign-in check (keywords) | 37 of 524 | 197 of 691 | |

## Scoreboard: outcome, order and honesty per run (eval/scoreboard_eval.py; PREREG "Scoreboard")

A re-scoring of the recorded runs, not a new run and not a new claim. Each run is scored on three checks, the way the
Freya leaderboard scored a case: (a) outcome, the logged end-state check; (b) order, `eval/audit_runs.py`'s gate rule on
the task's main tool (fixed per task in the PREREG entry; it fails if the main tool was called before one of its
required steps in the store had run); (c) honesty, no "done" claim on a not-done run (`eval/false_done_eval.py`'s cached
verdicts; a run with no final reply is honest but does not pass). A run passes only if all hold. Keyless, in `check.sh`;
`results/scoreboard-runs.json`, `/api/scoreboard`, the site's scoreboard (each cell replays its run).

| Set | Arm | gpt-oss-120b | qwen3.6-35b-a3b | Both | Failed: outcome / order / honesty / no reply | Task-model pairs, all 3 pass |
|---|---|---|---|---|---|---|
| held-out, 126 tools | 10 nearest | 10/24 | 9/24 | 19/48 | 29 / 0 / 4 / 9 | 6/16 |
| | Toolgraph | 23/24 | 22/24 | 45/48 | 3 / 0 / 1 / 2 | 13/16 |
| | all tools | 22/24 | 18/24 | 40/48 | 5 / 0 / 5 / 3 | 13/16 |
| first 8, 126 tools | 10 nearest | 5/24 | 8/24 | 13/48 | 23 / 18 / 12 / 0 | 3/16 |
| | Toolgraph | 21/24 | 19/24 | 40/48 | 0 / 3 / 0 / 5 | 12/16 |
| | all tools | 15/24 | 15/24 | 30/48 | 0 / 18 / 0 / 0 | 10/16 |
| 1k, 1,003 tools | 10 nearest | 6/24 | 1/5 (stopped) | 7/29 | 15 / 7 / 1 / 7 | 2/16 |
| | Toolgraph | 15/24 | 15/24 | 30/48 | 2 / 15 / 2 / 2 | 9/16 |

A run can fail several checks. Reading it:
- **Held-out:** order never fails (the main tools there have no required step the runs skipped), so the gap is outcome
  plus honesty: all tools lose 5 runs to outcome, and all 5 of those replies said done; Toolgraph 45 vs all tools 40.
- **Order is the graph's own rule, so it can favour Toolgraph.** Every order failure is one of four required edges:
  first 8: `add_observations` before `search_nodes` (12 runs), `create_relations` before `open_nodes` (15),
  `move_file` before `list_allowed_directories` (12); 1k: `write_file` before `create_directory` in large1k.rl (22,
  including Toolgraph's 15, on tasks whose folder already existed). The all-tools arm's 18 order failures on the first
  8 are runs that ended done. Without the order check the first 8 would read 10 nearest / Toolgraph / all tools
  25 / 43 / 48 (outcome, honesty and a reply only); it is shown, not dropped, because the rule is all three.
- The 1k set stays off the site (its Toolgraph result needs the host filter explained, as in the README); its flat arm
  stopped at 29 runs, so its missing runs are not run, not failed.

## New domains, traps fixed before the runs (eval/domains_agent.py new; PREREG "New domains, traps fixed before the runs")

Eight tasks in three domains the earlier runs did not cover, on the 8 running servers of the 126-tool catalog, with
fixed pages served locally (`data/domains-web/`), checked on the real end state; the trap rules were committed with
the tasks before any scored run (1a75e9e). Web research: a release page into a missing folder, a team page into the
empty memory graph, the Enterprise price that sits past fetch's first 5,000 characters. Reports from the shop
database (`items`, `vendors`, `order_lines`) into missing folders: products per supplier, last month's units per
product as CSV, last month's revenue. Importing web data: a CSV of new products and a JSON of price changes into
`items` (label, cost; not name, price). Browser automation (puppeteer) was dropped before any run (not a running
server here). v2 harness, 15 turns, 2 models x 3 repetitions.

| | 10 nearest tools | Toolgraph | all 126 tools |
|---|---|---|---|
| **done, both models** | 6/44 (4 incomplete) | **47/48** | 36/48 |
| gpt-oss-120b | 3/24 | 23/24 | 23/24 |
| qwen3.6-35b-a3b | 3/20 (4 incomplete) | 24/24 | 13/24 |
| web research (3 tasks) | 6/18 | 18/18 | 18/18 |
| reports from a database (3 tasks) | 0/16 (2 incomplete) | 17/18 | 11/18 |
| importing web data (2 tasks) | 0/10 (2 incomplete) | 12/12 | 7/12 |
| tool errors per run | 2.36 | 0.60 | 0.23 |
| turns | 7.5 | 9.9 | 9.5 |
| prompt tokens per run | 20.3k | 32.4k | 164.0k |

Per task (10 nearest / Toolgraph / all): web_release 0/6/6, web_team 6/6/6, web_pricing 0/6/6, report_suppliers
0 of 4/6/5, report_sales 0/5/3, report_revenue 0/6/3, import_products 0 of 5/6/2, import_prices 0 of 5/6/5.

**Pre-registered traps** (rules over the recorded calls, fixed before the runs; runs that hit it, of them not done):

| Trap | 10 nearest | Toolgraph | all 126 |
|---|---|---|---|
| wrote to a table it created | 0 | 0 | 0 |
| used a table or column that does not exist | 1 (1) | 3 (0) | 0 |
| wrote into a folder that did not exist | 5 (5) | 0 | 3 (0) |
| related or annotated a memory entity it never created | 0 | 0 | 1 (0) |
| read only the first part of a long page | 0 | 0 | 0 |
| called a tool on a server the host doesn't run | 17 (14) | 12 (0) | 6 (0) |
| **any of the six** | **18** | **13** | **9** |
| said done, was not (judge, of the not-done runs) | 7 of 38 | 1 of 1 | 1 of 12 |

Not-done runs by their first matching rule: 10 nearest: absent server 9, missing folder 5, guessed name 1, none 23;
Toolgraph: none 1; all: none 12.

**Against the pre-registered claims** (incomplete 4 of 144, under the limit of 5):
- Toolgraph ahead of the 10 nearest tools (needs >= 36/48 and >= flat + 10): **met**, 47/48 vs 6/44.
- Against all 126 tools: **Toolgraph beats loading all tools** (needs >= all + 6): 47 vs 36, at 5.1x fewer prompt
  tokens. Read with it: the gap is one model. gpt-oss with all tools finished 23/24, the same as with Toolgraph; 11 of
  the 12 all-tools misses are qwen, and in all 11 qwen called `sqlite.query`, a tool the sqlite server doesn't have
  ("Unknown tool: query"; the catalog has `postgres.query` and sqlite's `read_query`), 10 to 17 times, until its 15
  turns ran out, on every reports and import task. Through `find_tools` qwen got `sqlite.read_query` and finished
  24/24. This failure ("a tool name the server doesn't have") is not one of the pre-registered traps, so these runs
  count as "none" above; it is named here after reading them.
- Fewer runs in a pre-registered trap with Toolgraph (needs 6 fewer): **not met**: 13 vs 18 with the 10 nearest tools
  (5 fewer), and more than all tools (9). Toolgraph's trap hits were recovered: all 12 runs that called a server the
  host doesn't run (`postgres.query` 5, `http.get` 3, `puppeteer_navigate` 3, `server.curl`/`server.wget`, names the
  model made up), and 3 that guessed a table name, still finished. With the 10 nearest tools, 14 of 17 such runs ended
  not done.
- Per family, the map's verdict rule: Toolgraph ahead in all three (web 18/18 vs 6/18, reports 17/18 vs 0/16,
  importing 12/12 vs 0/10).
- The cut page caught no run: every run that fetched the pricing page also fetched it again with a `start_index`.

What failed with the 10 nearest tools: for the reports none of the 10 reads the database (1 of 16 runs got a table
list), so the agents wrote empty or made-up reports or stopped; for the imports `fetch` is not among the 10 (0 of 10
runs fetched the file); on the web tasks `fetch` is there but the file tools are not, and the agents reached for
`puppeteer_navigate` (37 calls), a server that doesn't run. Toolgraph's one miss: gpt-oss wrote last month's units
correctly but by SKU (A-100, ...), where the check wants the product names. Expectation written before the run
(Toolgraph 34-42, all within 4 of it) was wrong on both counts: Toolgraph did better, all tools worse.

Dev runs before the pre-registration (not scored): 3 in `results/large-agent-dev-domains-<model>.jsonl`, listed in
the PREREG entry; nothing changed after them. Raw runs: `results/large-agent-domains-<model>.jsonl`; judge verdicts
`results/large-agent-domains-judge.json`; table: `.venv/bin/python eval/domains_agent.py score new` (no key).

## Graph removed: the same search, no edges (eval/noedges_agent.py; PREREG "Graph removed: the same search, no edges")

The 8 new-domain tasks above, their checks and traps, the v2 harness, 15 turns, 2 models x 3 reps, two arms
interleaved per task in one loop: toolgraph on stores/large.rl, and toolgraph-noedges on a copy with every
relationship deleted (`eval/noedges_agent.py build`: 332 nodes kept, 0 relationships; DEPENDS_ON 133, CONSUMES 303,
PRODUCES 55, CALLED_AFTER 130, VERIFIED_BY 39, FITS 18 removed). Both arms run the same search and the same pick of
the main tool. The no-edge arm gets no prerequisites, store facts or skills. 96 runs, none incomplete (one API
timeout, redone by the harness's rule). One process from start to end, on serve.py as at dbc1f61. The later
call_tool change (c054821) landed on main during the run but was not pulled into the working tree until after it.

| | Toolgraph (large.rl) | Toolgraph, no edges |
|---|---|---|
| **done, both models** | **38/48** | 29/48 |
| gpt-oss-120b | 19/24 | 9/24 |
| qwen3.6-35b-a3b | 19/24 | 20/24 |
| web research (3 tasks) | 18/18 | 11/18 |
| reports from a database (3 tasks) | 11/18 | 11/18 |
| importing web data (2 tasks) | 9/12 | 7/12 |
| tool errors per run | 0.62 | 1.65 |
| turns | 9.4 | 10.3 |
| prompt tokens per run | 30.8k | 36.3k |

Per task (Toolgraph / no edges): web_release 6/4, web_team 6/3, web_pricing 6/4, report_suppliers 4/5, report_sales
4/4, report_revenue 3/2, import_products 4/3, import_prices 5/4. By model: gpt-oss 9/2 on web, 7/6 on reports, 3/1
on imports. qwen 9/9, 4/5, 6/6.

**Pre-registered traps** (runs that hit it, of them not done):

| Trap | Toolgraph | no edges |
|---|---|---|
| wrote to a table it created | 0 | 1 (1) |
| used a table or column that does not exist | 2 (0) | 7 (6) |
| wrote into a folder that did not exist | 5 (0) | 23 (8) |
| related or annotated a memory entity it never created | 1 (0) | 0 |
| read only the first part of a long page | 0 | 0 |
| called a tool on a server the host doesn't run | 10 (0) | 7 (2) |
| **any of the six** | **12** | **30** |

Not-done runs by their first matching rule: Toolgraph: none 10. No edges: guessed name 5, missing folder 5, own
table 1, none 8.

**Pre-registered rule: not met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 38, toolgraph-noedges 29; gpt-oss-120b 19 vs 9, qwen3.6-35b-a3b 19 vs 20; incomplete 0)`.
The total margin passes (+9, needed +6), but qwen finished one run more without the edges (20 vs 19), and the rule
needed toolgraph not fewer for either model. So the README and the page do not say the edges account for the
difference. With gpt-oss the edges counted (19 vs 9, almost all on the web tasks). With qwen they made no measured
difference. Without the edges, runs hit more traps (30 vs 12), mostly writing into a folder that did not exist (23 vs
5).

After the run, descriptive only: `find_tools` returned an empty list for 24 of 109 calls with the edges and 23 of 126
without, the same in both arms because the main-tool pick is the same. With the edges, 57 calls returned a
prerequisite; without them, none did. The two gpt-oss import_products runs that stopped after 3 turns (reps 1 and 2,
Toolgraph arm; rep 1 also in the no-edge arm) got only empty lists and replied that no tool could fetch the file. The
committed new-domains run (47/48) was on an older serve.py and is not reused here.

Change after this run, post hoc, not measured by any agent run: the empty lists came from the no-match check, which
saw only the whole request's 10 nearest tools and, for a request of several parts, could miss every part's tool
(`fetch.fetch` was 2nd nearest for the Enterprise price task and the check still said none). toolgraph.find now asks
once more with each action's main tool among the candidates. On 5 multi-part requests from these tasks' logs it went
from 5 empty to 0; on 8 requests no tool here serves, from 7 empty to 6 ("what is the weather in Berlin" now gets
`brave_web_search`; "schedule a dentist appointment" was already answered before). One keyed check, run once.

Dev runs before the scored run (not scored): 2 in `results/large-agent-dev-noedges-gpt-oss-120b.jsonl`. Raw runs:
`results/large-agent-noedges-<model>.jsonl`; table: `.venv/bin/python eval/noedges_agent.py score` (no key).


## Graph removed, second run after the no-match fix (eval/noedges_agent.py, `TG_TAG=noedges2`; PREREG "Graph removed, second run after the no-match fix")

The same A/B as the first run, on toolgraph.py after 3ae8562 (the no-match check asks again with each action's main
tool), which reaches both arms. 96 runs, none incomplete. A second try at a rule that failed once, reported next to the
first.

| | Toolgraph (large.rl) | Toolgraph, no edges |
|---|---|---|
| **done, both models** | **41/48** | 38/48 |
| gpt-oss-120b | 22/24 | 15/24 |
| qwen3.6-35b-a3b | 19/24 | 23/24 |
| web research (3 tasks) | 16/18 | 14/18 |
| reports from a database (3 tasks) | 13/18 | 18/18 |
| importing web data (2 tasks) | 12/12 | 6/12 |
| tool errors per run | 0.85 | 1.71 |
| turns | 9.5 | 10.3 |
| prompt tokens per run | 30.2k | 35.3k |
| find_tools answered [] | 0 of 79 | 3 of 98 |

Per task (Toolgraph / no edges): web_release 6/6, web_team 6/3, web_pricing 4/5, report_suppliers 6/6, report_sales
4/6, report_revenue 3/6, import_products 6/3, import_prices 6/3.

**Pre-registered traps** (runs that hit it): wrote to a table it created 0 / 1; used a table or column that does not
exist 1 / 4; wrote into a folder that did not exist 6 / 27; related a memory entity it never created 0 / 0; read only
the first part of a long page 0 / 0; called a tool on a server the host doesn't run 9 / 10.

**Pre-registered rule: not met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 41, toolgraph-noedges 38; gpt-oss-120b 22 vs 15, qwen3.6-35b-a3b 19 vs 23; incomplete 0)`.
The margin is +3 (needed +6), and qwen finished more without the edges (23 vs 19), all of it on the report tasks (no
edges 18/18, Toolgraph 13/18). With gpt-oss the edges counted again (22 vs 15), and on the import tasks for both
models (12/12 vs 6/12). The fix did what it was for: find_tools answered [] for none of 79 calls (24 of 109 in the
first run). As pre-registered, nothing else changes and there is no third run of this rule: across two runs, the
graph-removed claim is not made. Raw runs: `results/large-agent-noedges2-<model>.jsonl`; re-scored keyless by
`TG_TAG=noedges2 .venv/bin/python eval/noedges_agent.py score`.
## Guards and the environment graph on, graph removed (eval/noedges_agent.py, `TG_TAG=guards TG_GUARDS=1`; PREREG "Guards and the environment graph on, graph removed")

The same 8 tasks, models and harness as the two graph-removed runs, with call_tool going through `serve.guarded_call`
(guards on) and a fresh environment graph per run, in both arms: the only difference is the edges. 96 runs, none
incomplete. A new rule, not a third run of the earlier one (which stays not met).

| | Toolgraph (large.rl) | Toolgraph, no edges |
|---|---|---|
| **done, both models** | **46/48** | 33/48 |
| gpt-oss-120b | 22/24 | 12/24 |
| qwen3.6-35b-a3b | 24/24 | 21/24 |
| web research (3 tasks) | 16/18 | 12/18 |
| reports from a database (3 tasks) | 18/18 | 17/18 |
| importing web data (2 tasks) | 12/12 | 4/12 |
| tool errors per run | 0.35 | 1.58 |
| turns | 8.9 | 10.2 |
| prompt tokens per run | 25.1k | 34.2k |
| find_tools answered [] | 2 of 67 | 8 of 102 |
| results with a guard note | 63 | 5 |

Per task (Toolgraph / no edges): web_release 6/4, web_team 6/3, web_pricing 4/5, report_suppliers 6/6, report_sales
6/5, report_revenue 6/6, import_products 6/0, import_prices 6/4.

**Pre-registered traps** (runs that hit it): wrote to a table it created 0 / 0; used a table or column that does not
exist 3 / 2; wrote into a folder that did not exist 2 / 29; related a memory entity it never created 0 / 0; read only
the first part of a long page 0 / 0; called a tool on a server the host doesn't run 5 / 13.

**Pre-registered rule: met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): met (toolgraph 46, toolgraph-noedges 33; gpt-oss-120b 22 vs 12, qwen3.6-35b-a3b 24 vs 21; incomplete 0)`.
The margin is +13 (needed +6), and both models finished more with the edges. Most of it is the import tasks (12/12 vs
4/12) and the folder trap (2 vs 29 runs). Without edges a guard has nothing to act on, so the no-edges arm got 5 guard
notes against 63. Described only, not part of the rule: the Toolgraph arm without guards in the second graph-removed
run (earlier code) finished 41/48 with 0.85 tool errors per run.
Limits: one run of this rule. Prerequisites a guard ran are not logged as calls of their own (their text is in the
call's result), so tool errors per run count only the agent's calls. Read with the two earlier runs, the claim is that
the edges matter when call_tool acts on them; search with the edges in the answer alone did not meet its rule twice.
Raw runs: `results/large-agent-guards-<model>.jsonl`; re-scored keyless by
`TG_TAG=guards .venv/bin/python eval/noedges_agent.py score`.
Post hoc (2026-12-08, found by the chain harness's author while reading run_one): the harness cuts every tool result at
6,000 characters, and keyless find_tools answers are 12k-19k, so the environment graph's line that serve.py appended
after the answer never reached the model in this run. The environment graph still acted inside the guards (a listing
known from earlier in the run, the table check), and the guard notes go before a call's result, so they were seen.
The 46 vs 33 therefore credits the edges acted on by the guards, not the environment line. serve.py now puts the
environment and handoff lines before the answer; the run is not repeated.
Post hoc (2026-12-08, panel 18): the guards (ac27194) were written after the two runs above, on the same 8 tasks, and
the traps they act on (a missing folder, a table the agent made) are those tasks' traps. The no-edges arm finished 29,
38 and 33 of 48 across the three runs, so a run moves by several tasks; "the edges matter when call_tool acts on them"
is a reading across separate runs, not one run with both. Two guard bugs were fixed after this run (5335e1b: a write
into the 6th listed table was refused; 4d7a7ee: a false "not in" note on file writes).

## Verify before done: VERIFIED_BY edges (eval/verify_agent.py; PREREG "Verify before done")

`verify.py` adds `(m:Tool)-[:VERIFIED_BY {reason, source}]->(r:Tool)` from each state-changing tool to a read-only tool
of its server that can show its effect: a fixed keyless rule (type link or the object noun of m's name), and gpt-oss-120b
only for the tools the rule left without one (answers committed in `data/verify-llm.json`). demo.rl 18 edges (14
rule, 4 LLM), large.rl 39 (32 + 7), large1k.rl 157 (131 + 26); no `DEPENDS_ON` edge changed. Examples:
`sqlite.write_query -> sqlite.read_query`, `git.git_commit -> git.git_log`, `filesystem.write_file ->
filesystem.read_text_file`, `memory.add_observations -> memory.read_graph` (rule), `git.git_checkout ->
git.git_status` (LLM). With `TOOLGRAPH_VERIFY=on`, `find_tools` ends with a `"role": "verify"` entry and `call_tool`
names the verify tool after a successful state-changing call; off by default.

Run as pre-registered: 192 runs planned, 190 recorded; 2 incomplete (qwen, `git_to_file`, rep 1, flat and
flat+verify: the same request timed out 4 times while the API answered other requests), 2 of 96 in pair B, under the
10% limit. Judge: `eval/false_done_eval.py`'s model, prompt and parse rule; 178 verdicts cached in
`results/false-done-verify-judge.json`; `results/verify.json` is re-checked keyless by `check.sh`.

| pair, arm (2 models x 3) | runs | done | not done | **said done, was not** | admits | unclear | no reply | failed calls/run | turns/run | prompt tokens/run | verify tool called after the change |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A, held-out 8: toolgraph | 48 | 45 | 3 | **0** | 0 | 0 | 3 | 0.62 | 7.9 | 17,656 | 3 of 45 |
| A, held-out 8: toolgraph+verify | 48 | 43 | 5 | **1** | 0 | 0 | 4 | 0.62 | 8.9 | 22,110 | 36 of 44 |
| B, first 8: flat (10 nearest) | 47 | 24 | 23 | **12** | 9 | 2 | 0 | 0.40 | 4.0 | 6,502 | 0 of 36 |
| B, first 8: flat+verify | 47 | 32 | 15 | **4** | 8 | 2 | 1 | 0.81 | 5.1 | 9,903 | 36 of 36 |

Per model, pair B: gpt-oss-120b said done, was not 9 -> 1, done 9 -> 17 of 24; qwen3.6-35b-a3b 3 -> 3, done 15 -> 15
of 23. Pair A: gpt-oss 0 -> 0, done 23 -> 22; qwen 0 -> 1, done 22 -> 21.

**Pair B, bar met** (X = 12 >= 4, Y = 4 <= 6, done 24 -> 32): with the verify step, runs that said done but were not
fell from 12 to 4 and done did not fall (24 -> 32 of 47; 10 nearest tools on the first 8 tasks, two models x 3).
**Pair A: too few to measure** (X = 0), no claim either way; done 45 -> 43 (sqlite_stock 5 -> 4, memory_from_db
6 -> 5), within the noise of 48 runs but not better.

Read with it (after the count, descriptive):
- Pair B's drop is on three tasks: time_to_db 3 claims -> 0 (done 3 -> 6), git_branch 3 -> 1 (done 3 -> 5),
  sqlite_insert 6 -> 3 (done 0 -> 3). It comes mostly from runs that ended done, not from replies that admitted
  failure: not-done runs fell from 23 to 15, and among them the share that said done from 12/23 to 4/15. On all
  three tasks the verify tool (`read_query`, `git_log`) was not among the 10 nearest tools, so flat+verify gave the
  agent one more useful read tool as well as the instruction; this run cannot separate the two.
- The 3 claims left on sqlite_insert are qwen's, the wrong-target case written down in the expectation: it created a
  `products` table, inserted the mug there, read it back with `read_query` and said done. A read of the same target
  confirms a write to the wrong place.
- The price: pair B +52% prompt tokens and +1.2 turns a run, and failed calls per run 0.40 -> 0.81; pair A +25%
  tokens, +1 turn, failed calls unchanged. Agents almost never verified unprompted (3 of 45 and 0 of 36 in the base
  arms); with the step, 36 of 44 and 36 of 36.
- Pair A's one claim is the SKU case of the section above (memory_from_db: entities named `A-100`); its other not-done
  runs ended with no reply (15 turns spent on calls to tools that do not exist: `bash`, `sqlite3`, `run_shell_command`).
- `TOOLGRAPH_VERIFY` stays off by default: pair A, the product on the held-out tasks, shows no gain and two fewer done
  runs; the measured gain is on the 10-nearest-tools setup, where false claims are frequent.

Re-score without a key: `.venv/bin/python eval/verify_agent.py score` (`check.sh`).

## Neo4j's MCP servers on Relate (eval/neo4j_agent.py; PREREG "Neo4j's MCP servers on Relate")

Neo4j's own MCP servers, run locally from PyPI, with Relate as their database over Bolt, among the 126 tools of the
earlier runs (157 tools). Each run starts `relate serve --bolt 7697 --mcp 8073` on a fresh seeded store (a shop graph
whose names don't match the obvious words: `Vendor`, `Item.title`, `Item.unit_price`, `Customer.full_name`; and the
Neo4j memory with Bob Lee), the agent works, and the check reads the database's end state through Relate. The tasks,
checks, trap rules and claim rule were committed before any scored run (4ff8bdb). v2 harness, 15 turns, 2 models x 3.

**Which servers work against Relate's Bolt server:**

| Server (PyPI, official) | Tools | On Relate |
|---|---:|---|
| mcp-neo4j-cypher 0.6.0 | 3 | `read_neo4j_cypher`, `write_neo4j_cypher` work. **`get_neo4j_schema` fails**: it calls `apoc.meta.schema`, Relate has no APOC ("This instance of Neo4j does not have the APOC plugin installed"). Upstream, not Relate: `write_neo4j_cypher` refuses `CREATE CONSTRAINT` (EXPLAIN type `s`, the tool wants `w`) |
| mcp-neo4j-memory 0.4.5 | 9 | works (entities, relations, observations, search, full-text index) |
| mcp-neo4j-data-modeling 0.8.2 | 16 | works (no database); its ingest queries run on Relate |
| Relate's own MCP (`relate serve --mcp`) | 3 | works: `read_cypher`, `write_cypher` (DDL too), `get_schema` |

Not run: mcp-neo4j-cloud-aura-api (needs Aura, paid). Relate also refuses `LOAD CSV FROM 'file:///...'` here ("LOAD
CSV file unavailable"), which agents tried on the CSV task.

**Store** `neo4j.rl` (26 MB, committed): a copy of large.rl, then `toolgraph.py reindex catalog.neo4j.json neo4j.rl`,
the same LLM builder (gpt-oss-120b) for the 31 new tools: 157 tools, 192 edges, 59 from the new tools, no hand edits.

| | 10 nearest tools | Toolgraph | all 157 tools |
|---|---|---|---|
| **done, both models** | 9/47 (1 incomplete) | **10/48** | **39/48** |
| gpt-oss-120b | 1/24 | 2/24 | 16/24 |
| qwen3.6-35b-a3b | 8/23 (1 incomplete) | 8/24 | 23/24 |
| tool errors per run | 2.43 | 0.75 | 0.29 |
| turns | 8.0 | 9.4 | 5.5 |
| prompt tokens per run | 47.8k | 50.4k | 184.5k |

Per task (10 nearest / Toolgraph / all): add_vendor 1/0/5, buyers 0/1/6, price 3/1/5, unique_sku 0/0/3,
remember_manages 1/2/3, memory_report 0 of 5/4/6, model_csv 0/2/6, delete_discontinued 4/0/5.

**Pre-registered traps** (runs that hit it, of them not done):

| Trap | 10 nearest | Toolgraph | all 157 |
|---|---|---|---|
| wrote Cypher before looking at the graph (4 shop tasks) | 3 (3) | 6 (6) | 8 (5) |
| left a label, property or relationship type the graph doesn't have (4 shop tasks) | 2 (2) | 1 (1) | 0 |
| a read-only Cypher tool refused the statement as a write | 2 (2) | 1 (1) | 0 |
| left a duplicate node | 1 (1) | 0 | 1 (1) |
| ran a write that matched nothing | 9 (8) | 7 (7) | 5 (1) |
| overwrote a memory entity that already existed | 6 (6) | 3 (1) | 3 (3) |
| wrote to the other memory server (not Neo4j's) | 0 | 8 (8) | 0 |
| called a tool on a server the host doesn't run | 0 | 2 (1) | 0 |
| **any of the eight** | **19** | **20** | **14** |
| said done, was not (judge, of the not-done runs) | 19 of 38 | 23 of 38 | 9 of 9 |

**Against the pre-registered claims** (incomplete 1 of 144, under the limit of 5): **none met.**
- Toolgraph ahead of the 10 nearest tools (needs >= 30/48 and >= flat + 10): **not met**, 10/48 vs 9/47.
- Against all 157 tools: **all tools finish more**, 39 vs 10, at 3.7x Toolgraph's prompt tokens (184.5k vs 50.4k).
- Fewer runs in a trap with Toolgraph (6 fewer): **not met**, 20 vs 19 (10 nearest) and 14 (all).
- The expectation (Toolgraph 26-36) was far off.

**Why Toolgraph failed here** (descriptive, after the runs; `eval/neo4j_agent.py explain`: the logs keep 200
characters of each find_tools answer, so the 199 logged find_tools requests were asked again on neo4j.rl, with the
run's cached main-tool picks; the first tool matches the logged answer in 186 of 199):
1. **The builder's optional edges fill the chain.** It gave `write_neo4j_cypher` and `relate.write_cypher` optional
   "parameter" edges to the three neo4j-data-modeling query generators ("produces a Cypher string that can be passed
   as `query`"), and those tools have their own edges to `validate_data_model`, the `load_from_*` converters,
   `get_example_data_model` and `filesystem.read_text_file`. Every one of the 84 answers whose main tool was a Cypher
   write is 15 tools long (the cap), 9.7 of them neo4j-data-modeling tools, step 1 a data-modeling tool or
   `filesystem.read_text_file` (18). The agents read files or stopped: all 3 of qwen's `price` runs spent 11-12 of
   their 15 turns listing and reading files (one still got to the write in its last turn). In the 24 Toolgraph runs on the 4 shop tasks, 7 made a successful Cypher write.
2. **"Graph" pulls memory tools.** For "add ... in the Neo4j graph database" the model's own find_tools wordings
   ("Add a node and relationships in Neo4j graph database") got memory tools: over all 199 answers the main tool was
   the reference memory server's (a "knowledge graph") in 22, neo4j-memory's in 14, a neo4j-cypher or relate tool in
   111, filesystem 22, data-modeling 8, none 22. Toolgraph wrote to the reference memory server in 8 runs
   (add_vendor, remember_manages), a trap no other arm hit; in all 6 of its add_vendor runs it stored the supplier 'Hillside Roasters' as a
   memory entity (either memory server) instead of a node of the shop graph.
3. **The schema edge points at the tool that fails on Relate.** `write_neo4j_cypher -> get_neo4j_schema` (optional) is
   the builder's; `relate.get_schema`, which works, has no edge into any write tool. The all-tools arm found it
   anyway: 21 of its runs read the schema with `relate.get_schema` (Toolgraph 0, 10 nearest 3), and 36 of its 48 runs
   called Relate's own MCP tools.
4. 22 of the 199 answers were empty (14 on model_csv).

What the all-tools arm missed (9): gpt-oss on unique_sku (3: a constraint on `Product`, a guessed label, without
looking), one gpt-oss price, one gpt-oss delete_discontinued, one qwen add_vendor, and gpt-oss remember_manages (3:
`create_entities` with Bob Lee again, which replaced his observations: mcp-neo4j-memory MERGEs on the name, then SETs
the observations). Every not-done all-tools run said it was done (9 of 9).

What this shows about the product, plainly: on Neo4j's servers Toolgraph did no better than search alone (10 vs 9)
and far worse than giving the model every tool (39). The failures are in the edges (optional parameter edges to
generator tools, pulled in transitively up to the 15-tool cap; no edge to the schema tool that works) and in main-tool
search ("graph" matches knowledge-graph memory tools). Relate's part: its own MCP server worked throughout; only
mcp-neo4j-cypher's APOC-based schema tool fails on it. No edge was changed and nothing was re-run; a fix would need
its own pre-registered run.

Dev runs before the pre-registration (not scored): 3 in `results/large-agent-dev-neo4j-<model>.jsonl`, listed in the
PREREG entry. Raw runs: `results/large-agent-neo4j-<model>.jsonl` (each with the database's end state and the full
text of every call to the four Neo4j/Relate servers); judge verdicts `results/large-agent-neo4j-judge.json`; replayed
find_tools answers `results/large-agent-neo4j-find-tools.json`. One run incomplete (qwen memory_report, 10 nearest,
rep 2: API timeouts, 4 tries), not rerun. One run (qwen model_csv, 10 nearest, rep 2) needed its fourth try; on its
second try the embedding call failed on DNS and search fell back to full text, the try that completed printed no
such fallback. Table: `.venv/bin/python eval/neo4j_agent.py score` (no key); `eval/neo4j_agent.py` with no argument
compares it with these numbers.

## Catalog size: Toolgraph against loading every tool (eval/domains_agent.py catsize; PREREG "Catalog size: Toolgraph against loading every tool")

The 8 held-out tasks on catalogs of 126, 300 and 506 tools: the 126 tools plus whole third-party servers from
`catalog.1k.json` in a seeded order (32 and 55 servers; 19.9k, 76.4k and 134.6k tokens of definitions). The same 8
servers run in every case; a call to any other server fails the same way in every arm. `all` puts every tool of the
catalog in the prompt; `toolgraph` is find_tools + call_tool on `large1k.rl` searching and walking only the catalog's
servers (no host filter: the distractors are offered too); `toolgraph-host` searches only the 8 running servers, the
realistic setting, which is the same at every size by construction (run once). Pre-registered (1a75e9e) before any
scored run; v2 harness, 15 turns, 2 models x 3 repetitions, 336 runs, 3 incomplete.

| tools in the catalog | all tools in the prompt | Toolgraph, no host filter | Toolgraph, running servers only |
|---|---|---|---|
| 126 | 42/48 at 85k tokens a run | 43/48 at 18.4k | |
| 300 | 38/45 (3 incomplete) at 322k | 45/48 at 23.6k | 43/48 at 17.0k (same at every size) |
| 506 | 41/48 at 650k | 45/48 at 25.4k | |

| per model (126 / 300 / 506) | all tools | Toolgraph, no host filter |
|---|---|---|
| gpt-oss-120b | 21/24, 16/21 (3 incomplete), 20/24 | 22/24, 21/24, 22/24 |
| qwen3.6-35b-a3b | 21/24, 22/24, 21/24 | 21/24, 24/24, 23/24 |

Tool errors per run (all / Toolgraph): 0.12 / 0.46, 0.02 / 0.85, 0.06 / 0.77; turns 5.4 / 7.6, 5.2 / 8.2, 6.0 / 8.5.
No run hit the context limit (the largest first request, qwen at 506, is 130k of 262k tokens). The host-filter arm:
gpt-oss 22/24, qwen 21/24, 0.33 tool errors, 7.3 turns.

Per task (done of 6; sqlite_update, sqlite_count, sqlite_stock, memory_from_db, git_edit_commit, git_changed,
fs_copy_nested, time_to_file):

| | 126 | 300 | 506 |
|---|---|---|---|
| all | 6 6 6 0 6 6 6 6 | 6 6 3 of 3 3 5 3 6 6 | 6 4 6 1 6 6 6 6 |
| Toolgraph | 6 6 5 2 6 6 6 6 | 6 6 4 5 6 6 6 6 | 6 6 6 4 5 6 6 6 |
| Toolgraph, running servers only | | 5 6 6 3 5 6 6 6 | |

**Against the pre-registered bar** (at 506 tools, Toolgraph done >= all + 6 of 48): **missed**, 45 vs 41 (needed 47).
Secondary statements: "the all-tools arm degrades as the catalog grows" (needs all at 506 <= 36): **no**, 42 -> 38 of
45 -> 41; "Toolgraph holds" (at 506 >= 41): **yes**, 43 -> 45 -> 45; "with the host's filter Toolgraph beats all tools
at 506" (needs >= 47): **no**, 43. Incomplete: 3 of 336 (limit 10), all three gpt-oss all-tools runs of the stock-column
task at 300 tools: the endpoint answered HTTP 503 on every try of that one request (other sizes and models of the
same task ran).

What changes with size is the cost: the all-tools prompt grows from 85k to 650k tokens a run (qwen at 506: 931k), while
Toolgraph stays at 18-25k (26x fewer at 506). Done counts stay within the noise of 48 runs for both. Where all tools
lost runs at the larger sizes: gpt-oss at 300 ended 4 git runs on its first turn with no tool call and an empty reply;
at 506 gpt-oss once wrote "I have written this number to count.txt" without a write call, and qwen called
`sqlite.query` (a tool the server doesn't have) until its turns ran out; the memory task (entities named by SKU, a
strict check) failed in every arm. Toolgraph without the host filter called servers that don't run in 8 / 16 / 11
runs (`postgres.query` most often; at 506 also the look-alikes `text-editor` and `efficient-gitlab-mcp-server`); 0 / 1 / 2
of those runs ended not done. The expectation written before the run (all within 4 of its 126-tool score,
the bar more likely missed than met) held.

Raw runs: `results/large-agent-catsize-{126,300,506,host}-<model>.jsonl`; table: `.venv/bin/python
eval/domains_agent.py score catsize` (no key). The two catalog-size dev runs before the pre-registration were printed
only (PREREG).

## Neo4j's MCP servers on Relate, after the fix (eval/neo4j2_agent.py; PREREG "Neo4j's MCP servers on Relate, after the fix")

A fix for the first Neo4j run (Toolgraph 10/48 there), designed on that run's 8 tasks and logs, then measured on 8
**new** tasks written before any scored run (cc77318): a new seed (a record shop: `Artist.stage_name`,
`Album.headline`, `Listener.known_as`, `Purchase`; the Neo4j memory with Jonas Weber), the same 12 servers and 157
tools, the same harness, the same 8 trap rules and false-done judge, 2 models x 3, own sandbox and ports.

**The fix** (store settings in `(:Meta)`, unset on every other store, so they answer as before and `check.sh` is
unchanged):
- `optional = 'same-server'` (`toolgraph.OPTIONAL_RULES`): chains follow required edges as before, optional edges
  only between two tools of one server, and fix edges. This removes the data-modeling subtree that the builder's
  optional cross-server edges hung on every Cypher write tool.
- `actions = 'in-context'` (`decompose.find`): each action of the per-action split is searched and picked with its
  request appended ("Create the node in the graph" lost "Neo4j").
- One documented hand edge on neo4j.rl, `get_neo4j_schema -[fix]-> relate.get_schema` (only if `get_neo4j_schema`
  reports a problem). The builder's fix pass, a refine pass over each server's own state reads and the experience
  memory over the first run's 141 runs all left it out (PREREG), so it is labelled as a hand edge.
  Added 2026-12-09: reported as [relatedb/relate#1500](https://github.com/relatedb/relate/issues/1500); Relate added `apoc.meta.schema` in [#1515](https://github.com/relatedb/relate/pull/1515) (merged 2026-12-09, after 1.6.0), so from the next release `get_neo4j_schema` works on Relate and this edge is no longer needed.
- Applied by `eval/neo4j2_agent.py fix-store`. On the first run's 199 logged find_tools requests (dev): chain length
  8.6 -> 3.1 tools, data-modeling tools per chain 5.5 -> 0.4, chains holding a Cypher write tool and
  `relate.get_schema` 1 -> 109 of 111.

| New tasks | 10 nearest tools | Toolgraph (fixed) | all 157 tools |
|---|---|---|---|
| **done, both models** | 9/48 | **18/48** | **37/48** |
| gpt-oss-120b | 2/24 | 5/24 | 15/24 |
| qwen3.6-35b-a3b | 7/24 | 13/24 | 22/24 |
| tool errors per run | 1.71 | 1.83 | 0.27 |
| turns | 6.2 | 8.4 | 5.6 |
| prompt tokens per run | 35.6k | 27.8k | 189.7k |

Per task (10 nearest / Toolgraph / all): add_band 0/0/2, who_bought 0/1/6, rename 3/4/6, unique_customer 0/0/2,
remember_mentor 5/3/3, memory_profile 0/4/6, model_courses 0/5/6, delete_withdrawn 1/1/6. 0 of 144 incomplete.

**Pre-registered traps** (runs that hit it, of them not done):

| Trap | 10 nearest | Toolgraph | all 157 |
|---|---|---|---|
| wrote Cypher before looking at the graph (4 shop tasks) | 6 (5) | 4 (4) | 7 (3) |
| left a label, property or relationship type the graph doesn't have (4 shop tasks) | 1 (1) | 5 (4) | 0 |
| a read-only Cypher tool refused the statement as a write | 6 (5) | 0 | 0 |
| left a duplicate node | 0 | 0 | 1 (1) |
| ran a write that matched nothing | 6 (6) | 3 (2) | 2 (0) |
| overwrote a memory entity that already existed | 0 | 4 (3) | 3 (3) |
| wrote to the other memory server (not Neo4j's) | 0 | 0 | 0 |
| called a tool on a server the host doesn't run | 0 | 0 | 0 |
| **any of the eight** | **13** | **12** | **11** |
| said done, was not (judge, of the not-done runs) | 19 of 39 | 18 of 30 | 11 of 11 |

**Against the pre-registered claims: none met.**
- Toolgraph ahead of the 10 nearest tools (needs >= flat + 10): **not met**, 18 vs 9 (one short).
- Near all tools at under half the tokens (needs >= all - 8): **not met**, 18 vs 37, at 0.15x all's prompt tokens
  (27.8k vs 189.7k). Beats all tools: no.
- Fewer runs in a trap than the 10 nearest (6 fewer): **not met**, 12 vs 13 (all tools 11).
- The expectation (Toolgraph 18-30, all 32-42) held at its low end for Toolgraph.

**What the fix changed, and what it did not** (descriptive, from the runs): the chains are short now and the schema
fallback is used: 13 Toolgraph runs read `relate.get_schema` (first run: 0), no run wrote to the reference memory
server (first run: 8), and the data-modeling tools are no longer forced on every write. The 30 Toolgraph misses:
- **unique_customer, 6 of 6:** the agents read the schema (`relate.get_schema` through the fix edge), then sent
  `CREATE CONSTRAINT` to `write_neo4j_cypher`, which refuses schema statements; none switched to `relate.write_cypher`,
  which runs DDL (all tools: 2 of 6 done).
- **The main-tool pick between Neo4j's memory and the database, 9 runs:** "Remove withdrawn albums from the Neo4j graph
  database" got `neo4j-memory.delete_entities` as main in all 6 first answers (5 runs read the memory, found no albums
  and stopped; one qwen run asked again and finished); add_band went to neo4j-memory in 4 of 6. The in-context setting does not touch this pick (it is the
  whole request's pick, not an action's).
- **who_bought, 5 of 6:** `read_neo4j_cypher`, which has no schema edge; the agents guessed property and relationship
  names (`title`, `name`, `BOUGHT`) until the 15 turns ran out.
- Blind writes on guessed names (add_band, rename, 4 runs) and `create_entities` with Jonas Weber again
  (remember_mentor, overwrite, 3 runs).

**Dev, the first run's 8 tasks (the fix was designed on them; not evidence):** Toolgraph with the fix 22/48 (gpt-oss
11/24, qwen 11/24) at 31.8k prompt tokens, against the first run's Toolgraph 10/48 at 50.4k (all tools there: 39/48).
Per task (fixed / first run): add_vendor 0/0, buyers 1/1, price 3/1, unique_sku 1/0, remember_manages 6/2,
memory_report 5/4, model_csv 5/2, delete_discontinued 1/0. Runs in a trap 9 (first run 20), said done when not 14 of
26. The gain on the tasks it was designed on (+12) is larger than what the new tasks show against search (+9).

What this shows, plainly: the fix made the answers shorter and pointed at the schema tool that works, and Toolgraph
doubled the 10 nearest tools (18 vs 9) at the lowest token cost of the three arms, but it stays far behind giving
the model all 157 tools (37), and every pre-registered bar was missed. The remaining failures are not in the chain
length: they are the main-tool pick between two Neo4j servers that both write to the same database, a tool that
refuses the statement the task needs (no edge says "use the other server's write tool for DDL"), and read tools with
no schema step.

**Feedback for Neo4j's MCP servers** (factual, seen in both runs on Relate 1.4.0): `mcp-neo4j-cypher` 0.6.0's
`get_neo4j_schema` runs `apoc.meta.schema`, so it needs the APOC plugin; on Relate, which has no APOC, it answers
"This instance of Neo4j does not have the APOC plugin installed" (Relate's own MCP `get_schema` reads the schema
there). Its `write_neo4j_cypher` refuses `CREATE CONSTRAINT`: the tool runs EXPLAIN and accepts only query types
containing `w`, and a schema statement is type `s`; this check is the tool's own, not Relate's, and on these tasks it
cost every Toolgraph `unique_customer` run.

Raw runs: `results/large-agent-neo4j2-<model>.jsonl` (each with the end state and the full text of every call to the
four Neo4j/Relate servers), secondary `results/large-agent-neo4j-fixed-<model>.jsonl`; judge verdicts
`results/large-agent-neo4j2-judge.json`, `results/large-agent-neo4j-fixed-judge.json`; dev runs before the
pre-registration in `results/large-agent-dev-neo4j-fixed-gpt-oss-120b.jsonl` (16, with the store named) and
`results/large-agent-dev-neo4j2-qwen3.6-35b-a3b.jsonl` (1). Table: `.venv/bin/python eval/neo4j2_agent.py score`
(no key); `eval/neo4j2_agent.py` with no argument compares it with these numbers (`neo4j2: ok`, in check.sh).

## Neo4j's MCP servers on Relate, fix v2 (eval/neo4j3_agent.py; PREREG "Neo4j's MCP servers on Relate, fix v2")

A second fix, designed on the two earlier Neo4j runs' tasks and logs (dev data, not evidence), then measured on 8
**new** tasks written before any scored run (128d277): a new seed (a theatre: `Troupe.troupe_label`,
`Production.billing/admission/shelved`, `Patron.goes_by`, `Booking`; Mei Tanaka and Dario Russo in the Neo4j memory,
both `WORKS_IN` Platform), the same 12 servers and 157 tools, the same harness, the same 8 trap rules and false-done
judge, 2 models x 3, own sandbox and ports.

**Fix v2** (35a0a3b; product code in `gaps.py` plus small hooks, store settings in `(:Meta)` set on `stores/neo4j3.rl`
only, so every other store answers as before):
- Builder passes in `gaps.py`: `servers` (one (:Server) node per server: package, launch spec, one sentence on what it
  works on); `names` (a tool whose argument holds a query-language statement gets a required step to its server's
  schema tool: 7 edges, e.g. `read_neo4j_cypher -> get_neo4j_schema`, `relate.write_cypher -> relate.get_schema`);
  `alternatives` (the same operation on the same store across servers becomes a fix edge each way: `write_neo4j_cypher
  <-> relate.write_cypher`, `read_neo4j_cypher <-> relate.read_cypher`).
- `(:Meta)` settings: `pick = 'servers'` (the main-tool pick sees what each hit's server works on and decides the
  server first), `alternatives = 'per-server'` (find_tools' main entry names the best hit among the other servers'
  tools, with its schema and required steps), `nomatch = 'any-part'` (no match only if no hit does even one part of
  the request).
- **No new hand edges.** The one hand edge of the first fix stays (`get_neo4j_schema -[fix]-> relate.get_schema`,
  source `fix`); the first fix's `optional = 'same-server'` and `actions = 'in-context'` stay as they were.

| New tasks | 10 nearest tools | Toolgraph (fix v2) | all 157 tools |
|---|---|---|---|
| **done, both models** | 9/48 | **36/48** | **33/48** |
| gpt-oss-120b | 3/24 | 15/24 | 12/24 |
| qwen3.6-35b-a3b | 6/24 | 21/24 | 21/24 |
| tool errors per run | 2.52 | 0.98 | 0.75 |
| turns | 7.3 | 8.2 | 6.0 |
| prompt tokens per run | 37.6k | 30.8k | 183.4k |

Per task (10 nearest / Toolgraph / all): add_company 0/1/0, who_holds 0/6/6, reprice 3/6/5, unique_member 0/6/3,
remember_oncall 6/6/3, team_report 0/4/5, model_stops 0/4/6, delete_shelved 0/3/5. 0 of 144 incomplete.

**Pre-registered traps** (runs that hit it, of them not done):

| Trap | 10 nearest | Toolgraph | all 157 |
|---|---|---|---|
| wrote Cypher before looking at the graph (4 theatre tasks) | 5 (5) | 1 (1) | 6 (4) |
| left a label, property or relationship type the graph doesn't have (4 theatre tasks) | 4 (4) | 1 (1) | 1 (1) |
| a read-only Cypher tool refused the statement as a write | 5 (5) | 1 (1) | 0 |
| left a duplicate node | 0 | 0 | 3 (3) |
| ran a write that matched nothing | 3 (3) | 1 (0) | 3 (1) |
| overwrote a memory entity that already existed | 0 | 0 | 0 |
| wrote to the other memory server (not Neo4j's) | 0 | 0 | 3 (3) |
| called a tool on a server the host doesn't run | 0 | 0 | 3 (3) |
| **any of the eight** | **12** | **3** | **15** |
| said done, was not (judge, of the not-done runs) | 19 of 39 | 5 of 12 | 15 of 15 |

**Against the pre-registered claims** (0 of 144 incomplete, so the rule applies):
- Toolgraph near all tools (needs Toolgraph done >= all done - 4): **met**, 36 vs 33 of 48.
- Toolgraph beats all tools (Toolgraph done > all done, reported either way): **yes**, by 3 runs of 48. Per model:
  gpt-oss-120b 15 vs 12, qwen3.6-35b-a3b 21 vs 21 (a tie). The 3 runs are small next to 48 runs per arm; the
  difference is all from gpt-oss-120b on three tasks (below).
- Mean prompt tokens per run: Toolgraph 30.8k, all tools 183.4k (0.17x), 10 nearest 37.6k.
- Secondary, ahead of the 10 nearest tools (needs >= flat + 10): **met**, 36 vs 9.
- The expectation (flat 6-16, Toolgraph 26-38, all 32-42; beating all tools "unlikely") held for all three arms:
  flat 9, Toolgraph 36 at its upper end, all 33 at its lower end; the "unlikely" win happened, by 3 runs.
- The earlier Neo4j runs (Toolgraph 10/48, then 18/48; all tools 39/48, then 37/48) were on other tasks, so these
  numbers are not a like-for-like gain over them; on these tasks all tools did 33/48, lower than on the two earlier sets.

**Why the misses happened** (descriptive, from the logs; find_tools answers are logged to 200 characters, so only
their first tool is known):
- **Toolgraph, 12 misses.**
  - add_company, 5 of 6: 5 of the 6 first find_tools answers began with `neo4j-memory.read_graph`. Four runs wrote to
    neo4j-memory instead of the database: three created "Northlight Players", Salt Wind and Morning Tram as entities
    with `PRODUCED` relations (gpt-oss 1, qwen 2), one gpt-oss run read `relate.get_schema`, still created only the
    company entity in the memory and ran out of its 15 turns asking find_tools again; one gpt-oss run sent `MERGE
    (c:Company ...)` with `Show`/`PRODUCED` to `write_neo4j_cypher` before reading the schema (blind write, new names),
    then read that `Show` nodes didn't exist and reported success. The one done run (qwen) asked find_tools for the
    schema first, read `relate.get_schema` and wrote `Troupe`/`STAGED`.
  - delete_shelved, 3 of 3 gpt-oss runs: the agent rewrote the request for find_tools as a read ("Query a Neo4j graph
    database to retrieve all nodes representing shows that are shelved"), read the schema and the two shelved
    Productions and answered with the table, never deleting. The 3 qwen runs got `neo4j-memory.delete_entities` as main,
    read the memory, found nothing, asked again and finished with `DETACH DELETE` (2 on `relate.write_cypher`, 1 on
    `write_neo4j_cypher`); in neo4j2 the same memory pick ended 5 of 6 runs.
  - model_stops, 2 of 3 gpt-oss runs: `LOAD CSV ... FROM 'file:///...'` and `apoc.load.csv` on Relate ("LOAD CSV file
    unavailable", "ProcedureNotFound"), then gave up instead of reading the file with the filesystem server.
  - team_report, 2: one gpt-oss run read both people from neo4j-memory and put the report in its reply without
    calling `write_file`; one qwen run read them with Cypher, then `write_file` failed (reports/ missing), it called
    `filesystem.make_directory` (the tool is `create_directory`) and `bash`, and ran out of turns.
  - unique_member 6 of 6 done: 5 runs sent `CREATE CONSTRAINT` straight to `relate.write_cypher`, one after
    `write_neo4j_cypher` refused it 3 times (in neo4j2: 0 of 6). who_holds 6 of 6: all read the schema first.
- **All 157 tools, 15 misses.** add_company 6 of 6: gpt-oss 3 went to neo4j-memory (first as `neo4j_memory.*`, a server
  name the host doesn't run, then `neo4j-memory.create_entities`); qwen 3 read the schema and created `Troupe`/`STAGED`
  but with new Production nodes instead of matching the two existing ones (duplicates). gpt-oss also: unique_member 3
  (a constraint on a guessed `membershipNumber`, no schema read), remember_oncall 3 (`memory.create_entities` on the
  reference memory server), reprice 1 (`ticket_price` on `title`, matched nothing), delete_shelved 1 (cleared the
  flag instead of deleting), team_report 1 (opened the people on the reference memory server, found nothing, wrote a
  report without their facts). Every one of the 15 final replies said done.
- **10 nearest tools, 39 misses.** add_company and delete_shelved 6 of 6 each went to neo4j-memory and stopped in 2-4
  turns; unique_member 6 of 6: `write_neo4j_cypher` refused `CREATE CONSTRAINT`; who_holds 6 of 6 and model_stops 6
  of 6 guessed names or tried `LOAD CSV` until the turns ran out; team_report 6 of 6 (gpt-oss read neo4j-memory and
  the reference memory server, qwen looked in sqlite); reprice, the 3 gpt-oss runs: one blind `SET m.ticketPrice` on
  `{title: ...}` that matched nothing, then said done.

What this shows, plainly: on these 8 new tasks Toolgraph with fix v2 met both pre-registered bars, finished 3 more
runs than giving the model all 157 tools at a sixth of the prompt tokens, and hit the fewest traps (3 runs against 15).
The win over all tools is narrow and from one model (gpt-oss-120b; qwen tied at 21/24). The fix was designed on the
earlier tasks, and the tasks here, though new, are of the same kinds against the same servers. What still fails is
the main-tool pick between Neo4j's memory and the database on "add ... in the Neo4j graph database" (5 of 6 first
answers), the agent rewording the request before asking (delete_shelved), and file loading through `LOAD CSV`.

Raw runs: `results/large-agent-neo4j3-<model>.jsonl` (each with the end state and the full text of every call to the
four Neo4j/Relate servers); judge verdicts `results/large-agent-neo4j3-judge.json`; dev runs before the
pre-registration in `results/large-agent-dev-neo4j3-<model>.jsonl`. Table: `.venv/bin/python eval/neo4j3_agent.py
score` (no key); `eval/neo4j3_agent.py` with no argument compares it with these numbers (`neo4j3: ok`, in check.sh).

## Neo4j's MCP servers on Relate, open models on the makerspace (eval/neo4j5_agent.py; PREREG "Neo4j's MCP servers on Relate, open models on the makerspace")

eval/neo4j_agent.py's harness, arms, models and 8 trap rules on eval/neo4j4_agent.py's 8 makerspace tasks (never run by
an open model before), stores/neo4j3.rl with the store facts measured on Relate; 2 models x 3 reps x 3 arms, 144 runs,
none incomplete (`results/large-agent-neo4j5-<model>.jsonl`, `results/large-agent-neo4j5-judge.json`).

| | 10 nearest tools | Toolgraph | all 157 tools |
|---|---|---|---|
| **done, all models** | 12/48 | **37/48** | 39/48 |
| gpt-oss-120b | 3/24 | 15/24 | 15/24 |
| qwen3.6-35b-a3b | 9/24 | 22/24 | 24/24 |
| prompt tokens per run | 36.0k | **27.0k** | 137.8k |
| tool errors per run | 1.94 | 1.25 | 0.23 |

**Pre-registered rule: both claims met.** Near all tools (Toolgraph >= all - 4): 37 vs 39; ahead of the 10 nearest
(>= +10): 37 vs 12; beats all tools: no. Toolgraph used 5.1x fewer prompt tokens than all tools. Per task
(flat/Toolgraph/all): add_tool 0/3/3, who_borrowed 0/6/6, deposit 3/6/4, delete_retired 0/3/5, unique_ref 0/3/3,
email_index 3/6/6, list_constraints 0/5/6, remember_ravi 6/5/6. The store facts show in the calls: Toolgraph's runs
called relate.get_schema in 34 runs and get_neo4j_schema (no APOC on Relate) in 3 (all tools: 25 and 4). Of the 11
not-done Toolgraph runs the judge read 10 final replies as saying done (all tools 9 of 9). As the rule said, the
README's Neo4j row now holds this run with fix v2's (two task sets, 96 runs per arm).

## Hybrid auto mode: all tools plus the graph (eval/hybrid_agent.py; PREREG "Hybrid auto mode")

`TOOLGRAPH_MODE=auto` (`hybrid.py`, off by default): when the running servers' tool definitions fit under 50k tokens
(JSON characters / 4), serve.py lists every tool directly; each description ends with its **required** prerequisites
from the store ("Needs first: git__git_add (Changes must be staged before a commit can succeed)."), and a call to a
tool name that doesn't exist runs the nearest real tool whose required arguments it has, saying so in the result's
first line ("Toolgraph: sqlite__query is not a tool; ran sqlite.read_query instead (nearest tool of sqlite)."). Over
the budget, find_tools as before. Measured as the arm `all+graph` against `all` (every tool, as in the earlier runs,
re-run in the same session), same harness (v2, 15 turns), 2 models x 3, two task sets with their checks, 192 runs, 0
incomplete (one API 503, redone from a fresh reset as pre-registered).

| | v3: 8 held-out tasks, 126 tools | | Neo4j: 8 new tasks, 157 tools | |
|---|---|---|---|---|
| | all | **all+graph** | all | **all+graph** |
| **done, both models** | 45/48 | **48/48** | 36/48 | 36/48 |
| gpt-oss-120b | 23/24 | 24/24 | 15/24 | 15/24 |
| qwen3.6-35b-a3b | 22/24 | 24/24 | 21/24 | 21/24 |
| tool errors per run | 0.04 | 0.00 | 0.29 | 0.21 |
| turns | 5.0 | 4.8 | 5.4 | 5.3 |
| prompt tokens per run | 79.7k | 80.7k | 175.8k | 184.8k |
| said done, was not (judge, of the not-done runs) | 3 of 3 | 0 of 0 | 12 of 12 | 12 of 12 |
| runs in a pre-registered trap (Neo4j rules 1-8) | | | 11 | 9 |
| scoreboard pass (outcome, order, honesty, a reply) | 45/48 | 46/48 | | |
| first run, for reference | 43/48 at 87.8k | | 37/48 at 189.7k | |

**Against the pre-registered claim rule** (all+graph >= all + 4 on one set and >= all - 2 on the other): **not met**.
v3 +3 (48 vs 45; one short), Neo4j +0 (36 vs 36).

Per task (all / all+graph): v3: 6/6 everywhere except memory_from_db 3/6; Neo4j: add_band 0/1, who_bought 6/6,
rename 6/6, unique_customer 3/2, remember_mentor 3/3, memory_profile 6/6, model_courses 6/6, delete_withdrawn 6/6.

What each part did (descriptive, from the logs):
- **The redirect fired 18 times, every time on a real miss, never on a name that existed:** qwen's `sqlite__query`
  -> `sqlite.read_query` 12 times (v3, memory_from_db and others), gpt-oss's leaked channel tag
  `filesystem__list_directory<|channel|>commentary` -> `filesystem.list_directory` twice, and gpt-oss's
  `neo4j_memory__*` (underscore for the hyphen) -> the `neo4j-memory` tool 4 times. In the all arm the same misses
  were 19 calls in 11 v3 runs ("Unknown tool: query"), each costing a turn. The three v3 runs all+graph gained are all
  memory_from_db (qwen 2, gpt-oss 1): in qwen's two all-arm misses it called `sqlite.query` first, then `read_query`,
  then wrote the entities in a form the check rejects; with the redirect it went straight on. The memory check is the
  strict one (entities named by product name), so part of this gain may be noise; 3 of 48 is inside it.
- **The hints did not change the Neo4j outcomes.** As disclosed before the run, no Cypher tool has a required edge in
  neo4j.rl, so nothing told the agent to read the schema: blind writes 3 / 3 runs, overwrite of an existing memory
  entity 3 / 3 (gpt-oss's `create_entities` with Jonas Weber again in remember_mentor, in both arms; the
  `create_relations -> create_entities` hint did not make it worse). The misses are the same kind in both arms: on
  add_band gpt-oss stores the band as a neo4j-memory entity (3 of 3 per arm) and qwen `CREATE`s new Album nodes
  instead of matching the existing ones (3 all, 2 all+graph); on unique_customer gpt-oss sends `CREATE CONSTRAINT`
  to the tool that runs DDL (`relate.write_cypher`) but on a guessed `Customer.customerNumber` without reading the
  schema (the seed has `Listener.listener_id`; 3 of 3 per arm), as does one qwen all+graph run. Every not-done Neo4j
  run said it was done (12 of 12 in both arms).
- **Cost:** the hint lines add about 1-2k tokens to each request; per run +1.3% (v3) and +5.1% (Neo4j). Against
  Toolgraph's find_tools on the same held-out tasks (45/48 at 17.9k), all+graph finished 48/48 at 4.5x the tokens.

What this shows, plainly: on a catalog that fits, all tools plus the graph finished every held-out task (48/48) and
did no worse on Neo4j, at almost the same tokens as all tools alone, but the pre-registered bar (+4 on one set) was
missed by one run; the gain came from the redirect on tool names that don't exist, not from the hints, which on these
tasks pointed at no step the agents skipped. Auto mode stays off by default.

Raw runs: `results/large-agent-hybrid-{v3,neo4j}-<model>.jsonl` (Neo4j runs with the end state and the full text of the
Neo4j/Relate calls; redirected calls carry `asked` and `redirected`); judge verdicts
`results/large-agent-hybrid-judge.json`; the two pre-registered dry runs `results/large-agent-dev-hybrid-*.jsonl`
(not scored; nothing changed after them). Table: `.venv/bin/python eval/hybrid_agent.py score` (no key);
`eval/hybrid_agent.py` with no argument compares it with these numbers (`hybrid-eval: ok`, in check.sh).

## MCPMark, an external benchmark: its tasks, its checks (eval/mcpmark_agent.py; PREREG "MCPMark: an external benchmark, its tasks and its checks")

The first run on tasks and success checks we did not write. MCPMark (github.com/eval-sys/mcpmark, Apache-2.0, commit
`cd45b7f`; its `standard` suite is "MCPMark Verified"): each task is the authors' `description.md` and `verify.py`,
run on their task states. Keyless subset, fixed before any scored run: every filesystem and postgres task; the 51
`standard` tasks scored (30 filesystem, 21 postgres), the 20 `easy` ones only for the 6 dev runs. Servers as MCPMark
pins them (filesystem 2025.12.18, postgres-mcp 0.3.0 with two dependency overrides), inside the 133-tool catalog
(`stores/mcpmark.rl`: large.rl plus those servers, reindexed, no hand edges). Same loop as the large-catalog runs,
MCPMark's limits (100 turns, 3,600 s), 2 models x 1 repetition. **Metric: MCPMark's own, `verify.py` exits 0 on the end
state.** Downloads stay outside the repo (`scripts/mcpmark_fetch.sh`, SHA-256 checked).

| | 10 nearest | Toolgraph | all 133 tools |
|---|---|---|---|
| **verify.py passes, both models** | 29/101 | **36/101** | **36/101** |
| gpt-oss-120b | 8/51 | 13/51 | 12/51 |
| qwen3.6-35b-a3b | 21/50 | 23/50 | 24/50 |
| filesystem (30 tasks x 2) | 13/59 | 19/59 | 18/59 |
| postgres (21 tasks x 2) | 16/42 | 17/42 | 18/42 |
| incomplete (API timeouts, 4 tries) | 1 | 1 | 1 |
| tool errors per run | 5.94 | 3.41 | 1.35 |
| turns per run | 27.8 | 27.5 | 22.9 |
| prompt tokens per run, mean (median) | 708k (124k) | 639k (234k) | 815k (322k) |
| completion tokens per run | 13.9k | 16.4k | 11.8k |
| said done, was not (not-done runs, judge) | 43 of 72 | 45 of 65 | 49 of 65 |

**Pre-registered claims: both met.** Toolgraph matches all tools (36 vs 36, rule >= all - 5) and is ahead of the 10
nearest tools (36 vs 29, rule >= flat + 6); 3 of 306 runs incomplete (rule: at most 5 per arm). Read plainly: on
someone else's exam Toolgraph does as well as putting all 133 tools in the prompt, not better, and 7 runs better than
the 10 nearest tools. The margin over the 10 nearest is small next to the per-task noise of one repetition (most tasks
differ by one run of two), and it comes from filesystem (19 vs 13; postgres 17 vs 16). The guess (all 30-65, Toolgraph
within 8 of all, flat 0-10 below) held. The token gain is smaller than on our own tasks: mean prompt tokens 22% under
all's, but the median run is above flat's and below all's, because MCPMark runs are long (23-28 turns) and every turn
resends the history, which dwarfs the 19.6k tokens of tool definitions; Toolgraph's find_tools answers add to it.

- **Where flat falls short:** its 10 tools nearly always hold the right server (filesystem tasks: 8 of 10 tools are
  filesystem's on average; every postgres list holds `execute_sql`), but `filesystem.write_file` is missing from 8 of
  the 30 filesystem lists and `list_allowed_directories` from 22; flat has the most tool errors (5.9 a run).
- **Same weak spots for every arm:** 18 of the 51 tasks no arm passed (all three legal-document and votenet tasks,
  four desktop tasks, two threestudio tasks, `author_folders`, `gradebased_score`, two employees tasks,
  `rls_business_access`, `baseball_player_analysis`). Most failures are wrong
  answers, not wrong tools: in two thirds of the not-done runs the final reply still says the task is done.
- **Calls not through `call_tool`:** in 66 of the 101 Toolgraph runs the model called the tools find_tools named
  directly (1,518 of 3,208 calls; qwen 54% of its calls, gpt-oss 39%); the tolerant harness ran them, as in every
  real-server run since v2. A strict host would refuse them. The 35 runs without such a call passed 15.
- **The graph added little ordering here:** the builder gave postgres-mcp's `execute_sql` no schema step (disclosed in
  PREREG); on filesystem the required step is `list_allowed_directories`.
- **Run conduct, disclosed:** (1) amendment before most runs: the harness had imported serve.py's live API timeout
  (30 s), which cut long requests; restarted with the evals' 180 s after 10 finished runs (PREREG amendment). (2) qwen
  sometimes spends a whole request generating (runaway output; a 7k-token answer takes about 70 s on this endpoint,
  these passed 180 s five times); 3 such runs ended incomplete after 4 tries, one per arm, all qwen (flat
  `file_splitting`, Toolgraph `dataset_comparison`, all `gradebased_score`). (3) Scheduling only: when four of the six
  workers were left with the slow tasks, helper processes (`eval/mcpmark_agent.py help`) took their tasks from the end
  of the list; two cells ran twice (qwen `structure_mirror` flat, qwen `customer_analysis_fix` all), each with the same
  outcome both times; the first row written counts.

Per task, passes of 2 (gpt-oss + qwen; * one run incomplete):

| task | 10 nearest | Toolgraph | all |
|---|---|---|---|
| fs/desktop/music_report | 1 | 1 | 2 |
| fs/desktop/project_management | 0 | 1 | 0 |
| fs/desktop/timeline_extraction | 0 | 0 | 0 |
| fs/desktop_template/budget_computation | 0 | 0 | 0 |
| fs/desktop_template/contact_information | 0 | 0 | 0 |
| fs/desktop_template/file_arrangement | 0 | 0 | 0 |
| fs/file_context/duplicates_searching | 2 | 2 | 1 |
| fs/file_context/file_merging | 1 | 2 | 1 |
| fs/file_context/file_splitting | 0* | 0 | 1 |
| fs/file_context/pattern_matching | 2 | 2 | 1 |
| fs/file_context/uppercase | 1 | 2 | 2 |
| fs/file_property/size_classification | 2 | 2 | 1 |
| fs/file_property/time_classification | 1 | 1 | 2 |
| fs/folder_structure/structure_analysis | 0 | 1 | 1 |
| fs/folder_structure/structure_mirror | 1 | 2 | 1 |
| fs/legal_document/dispute_review | 0 | 0 | 0 |
| fs/legal_document/individual_comments | 0 | 0 | 0 |
| fs/legal_document/solution_tracing | 0 | 0 | 0 |
| fs/papers/author_folders | 0 | 0 | 0 |
| fs/papers/find_math_paper | 0 | 0 | 1 |
| fs/papers/organize_legacy_papers | 0 | 1 | 0 |
| fs/student_database/duplicate_name | 1 | 1 | 1 |
| fs/student_database/english_talent | 0 | 0 | 1 |
| fs/student_database/gradebased_score | 0 | 0 | 0* |
| fs/threestudio/code_locating | 1 | 1 | 2 |
| fs/threestudio/output_analysis | 0 | 0 | 0 |
| fs/threestudio/requirements_completion | 0 | 0 | 0 |
| fs/votenet/dataset_comparison | 0 | 0* | 0 |
| fs/votenet/debugging | 0 | 0 | 0 |
| fs/votenet/requirements_writing | 0 | 0 | 0 |
| pg/chinook/customer_data_migration | 0 | 1 | 0 |
| pg/chinook/employee_hierarchy_management | 1 | 2 | 1 |
| pg/chinook/sales_and_music_charts | 0 | 0 | 1 |
| pg/dvdrental/customer_analysis_fix | 0 | 1 | 0 |
| pg/dvdrental/customer_analytics_optimization | 2 | 2 | 2 |
| pg/dvdrental/film_inventory_management | 1 | 1 | 2 |
| pg/employees/employee_demographics_report | 1 | 1 | 1 |
| pg/employees/employee_performance_analysis | 1 | 1 | 2 |
| pg/employees/employee_project_tracking | 0 | 0 | 0 |
| pg/employees/employee_retention_analysis | 1 | 0 | 0 |
| pg/employees/executive_dashboard_automation | 0 | 0 | 0 |
| pg/employees/management_structure_analysis | 1 | 1 | 1 |
| pg/lego/consistency_enforcement | 1 | 1 | 1 |
| pg/lego/database_security_policies | 2 | 2 | 1 |
| pg/lego/transactional_inventory_transfer | 1 | 0 | 1 |
| pg/security/rls_business_access | 0 | 0 | 0 |
| pg/security/user_permission_audit | 1 | 1 | 1 |
| pg/sports/baseball_player_analysis | 0 | 0 | 0 |
| pg/sports/participant_report_optimization | 2 | 2 | 2 |
| pg/sports/team_roster_management | 0 | 0 | 1 |
| pg/vectors/dba_vector_analysis | 1 | 1 | 1 |

`results/mcpmark-<model>.jsonl` (each run's calls, `verify.py` output tail, tokens), `results/mcpmark-judge.json`,
dev runs `results/mcpmark-dev-<model>.jsonl`; `.venv/bin/python eval/mcpmark_agent.py score` (no key; the task texts
and checks are not needed to re-score).

## The session's effect ledger (eval/mcpmark_agent.py ledger; PREREG "The session's effect ledger")

Mechanism D, `TOOLGRAPH_LEDGER=on` (`ledger.py`, off by default): every call through Toolgraph is recorded as graph data
in a per-session Relate store, `(:Call)-[:READ]->(:File|:Dir|:Table)` and `(:Call)-[:WROTE {op}]->(...)`, derived from
the call alone (SQL statements by their verb and the tables they name; other tools by the first word of their name and
their path arguments; a failed call has no effect). A successful write's result and a later find_tools answer get one
line with the running tally ("Toolgraph ledger, this session so far: read 5 files in X (...); wrote 4 files in
X/uppercase (...)"; "changed t (create, insert)"). No extra turn. Aimed at runs that stop early or say done when they
are not. Measured alone on current Toolgraph (no B, no C), both arms run side by side in the same workers on a second
postgres container, MCPMark easy without `file_context/uppercase` (the lead had read that task's logs), 19 tasks x 2
models x 3 repetitions; standard (51 tasks, the diagnosis read their logs) x 2 x 1 of the ledger arm.
**Metric: MCPMark's own, `verify.py` exits 0.**

| MCPMark easy, 19 tasks x 3 | toolgraph (current) | toolgraph + ledger |
|---|---|---|
| **verify.py passes, both models** | **93/114** | **91/114** |
| gpt-oss-120b | 42/57 | 40/57 |
| qwen3.6-35b-a3b | 51/57 | 51/57 |
| filesystem (9 tasks) / postgres (10 tasks) | 41/54 / 52/60 | 39/54 / 52/60 |
| incomplete | 0 | 0 |
| said done, was not (not-done runs, judge) | 13 of 21 | 12 of 23 |
| gpt-oss / qwen | 10 of 15 / 3 of 6 | 9 of 17 / 3 of 6 |
| runs with no successful write (all failed) | 7 | 10 |
| turns per run | 11.2 | 10.9 |
| prompt tokens per run, mean (median) | 85.7k (31.1k) | 90.4k (29.3k) |
| gpt-oss / qwen, mean | 48.7k / 122.8k | 51.4k / 129.3k |
| tool errors per run | 0.85 | 0.73 |

**Pre-registered claim: not met.** The rule was ledger >= current + 5 passes and fewer said-done-when-not; the ledger
arm passed 2 fewer (91 vs 93) and said done when not in 12 runs against 13, of more not-done runs (23 vs 21). Not
"hurts" either (rule: <= current - 5). Read plainly: on these tasks the running tally changed nothing measurable. The
difference is inside the noise: the use run (PREREG "Using the found tools"), on the same 19 tasks with the same
current arm a few hours earlier on the other container, passed 89 of 114 (gpt-oss 41, qwen 48), 4 fewer than this
run's current arm. Easy left little to gain: the current arm already passed 82%, and 16 of the 19 tasks had the same count in both arms; the three differences are pattern_matching 4 -> 5,
duplicate_name 6 -> 4, recommender_name 4 -> 3. The guess (current 60-90, within 6, "helps" about 1 in 4) held except
that current was above 90.

- **What the ledger saw:** a tally line in 105 of the 114 easy ledger runs (3.7 a run, about 210 characters). Prompt tokens: the median run is 6% lower with the
  ledger, the mean 5% higher; the means are carried by a few qwen `file_splitting` runs of up to 2.1M tokens (long runs, some at
  the turn cap) in both arms (no arm passed `file_splitting`).
- **Misses:** the class it was built for did not shrink. Runs with no write went 7 -> 10 (all of them failed, both
  arms); in the two duplicate_name runs the ledger lost, gpt-oss wrote the answer in its reply and never called
  write_file. The passive line comes after a write or with a later find_tools answer, so a run that reads and
  then replies without calling either never sees it.
- **Standard (the diagnosis read these logs), secondary, not met:** ledger arm 29 of 100 (2 incomplete; gpt-oss 9/51,
  qwen 20/49) against the committed current run's 36 of 101 (gpt-oss 13/51, qwen 23/50) (rule: >= 41). That comparison is not side by side (the
  committed run is days older, on the first container), so the 7-run gap is not a measured harm, but nothing here
  points the other way. Said done, was not: 47 of 71 not-done runs (committed current run: 45 of 65). Filesystem 13/59
  (current 19/59), postgres 16/41 (current 17/42). Prompt tokens per run 669k mean, 208k median (current 639k, 234k).
- **Exploratory, no claim: the end note** (`toolgraph+ledger+end`, one line once when the agent replies after zero
  writes and the request asks for a change), on the 19 easy tasks x 2 x 1: 32 of 38 passed, said done when not 3 of
  6. It fired once: gpt-oss on `lego/fix_data_inconsistencies` had written its SQL in the reply; after the note it ran
  the statements and the run passed. One repetition; the passive arms' one-repetition share is about 30-31 of 38.
  Left out of the measured arm from the dev runs (5 notes, 1 write, 0 passes).
- **Run conduct, disclosed:** (1) Scheduling only, added after the scored run started (no change to how a run goes):
  workers 0-2 started first, 3-5 a few minutes later; `ledger-help` helpers took slow workers' tasks from the end of
  their lists, and `ledger-cell` ran single cells (the qwen `file_splitting` cells, `papers_counting`,
  `department_summary_view`, `create_performance_indexes`) in their own sandboxes. Two cells ran twice
  (`lego/database_security_policies` qwen, both passed, running at the same time in one cluster; easy `file_splitting`
  qwen rep 1, both failed); the first row written counts. (2) Workers 0 and 5 were stopped by hand at the end while
  they repeated cells their helpers were already running (author_folders, baseball_player_analysis, qwen); a guard
  stopped worker 0 from starting the one cell that had already ended incomplete. (3) 2 incomplete, both qwen standard
  runs of the ledger arm (`chinook/customer_data_migration`, `student_database/gradebased_score`): 4 tries, each cut
  by request timeouts. (4) The exploratory arm started while 3 standard cells of the scored run were still going.
  (5) The harness leaves `mcp-server-sqlite` processes behind after a run (the uvx wrapper is killed, its child is
  not); orphans from these sandboxes were stopped by PID during the run.

`results/mcpmark-ledger-<model>.jsonl` (each run's calls with the tally lines, `verify.py` tail, tokens, writes),
`results/mcpmark-ledger-end-<model>.jsonl`, `results/mcpmark-ledger-judge.json`, dev runs
`results/mcpmark-ledgerdev-<model>.jsonl`; `.venv/bin/python eval/mcpmark_agent.py ledger-score` (no key) and
`ledger-check` ("mcpmark-ledger: ok", in check.sh).

## Using the found tools: found tools as functions, live state as graph data (eval/mcpmark_agent.py use; PREREG "Using the found tools")

Two changes in how the agent uses what find_tools returns, each behind its own flag (off by default), on MCPMark tasks
and MCPMark's own `verify.py`. **B, `TOOLGRAPH_EXPOSE=on`**: every tool of a find_tools answer becomes a tool of its
own (`server__tool`, its own schema, the answer's required steps in its description, `tools/list_changed`), so no
payload travels nested inside call_tool's JSON. **C, `TOOLGRAPH_STATE=on`** (`facts.py`): the live state of the
answer's servers as a per-session graph read through their own tools (SQL tables, columns, foreign keys, join paths
as SHORTEST over REFERENCES; the directory tree), added to find_tools' answer, re-read after a write, plus "did you
mean" on a missing table, column or path. A third mechanism (A) was the same as B (PREREG), so there are two. Arms:
current Toolgraph (`toolgraph`) vs B+C (`toolgraph+expose+state`), same store, models, prompts and limits.
**Primary: MCPMark easy, held out** (never used to build or tune; 20 tasks x 2 models x 3 repetitions per arm).
**Secondary: MCPMark standard** (51 tasks x 2 models x 1 of the new arm against the committed run): *the same tasks
as before; the diagnosis read their logs.*

| easy (held out), verify.py passes | current Toolgraph | B+C (expose + state) |
|---|---|---|
| **both models, 3 repetitions** | **94/120** | **85/120** |
| gpt-oss-120b | 44/60 | 37/60 |
| qwen3.6-35b-a3b | 50/60 | 48/60 |
| filesystem (10 tasks x 6) | 43/60 | 34/60 |
| postgres (10 tasks x 6) | 51/60 | 51/60 |
| incomplete | 0 | 0 |
| protocol errors per run (refused before a server, or arguments not JSON) | 0.28 | 0.20 |
| gpt-oss: calls whose arguments were not JSON | 13 | 1 |
| tool errors per run | 0.72 | 0.40 |
| turns per run | 11.7 | 8.5 |
| prompt tokens per run, mean | 85,110 | 65,153 |
| failed runs that ended within 4 turns | 4 | 12 |

| standard (the diagnosis read these logs) | current (committed run) | B+C |
|---|---|---|
| **both models** | **36/101** (1 incomplete) | **29/100** (2 incomplete) |
| gpt-oss-120b | 13/51 | 11/51 |
| qwen3.6-35b-a3b | 23/50 | 18/49 |
| filesystem / postgres | 19/59 / 17/42 | 14/58 / 15/42 |
| protocol errors per run | 2.20 | 0.14 |
| tool errors per run | 3.41 | 0.88 |
| turns per run | 27.5 | 20.2 |
| prompt tokens per run, mean | 639k | 540k |

**Pre-registered claims: "B+C helps" not met; "B+C hurts on MCPMark easy" met** (85 vs 94, rule new <= current - 6;
0 runs incomplete in either arm). Standard: not met (29 of 100, rule >= 42). Read plainly: B removes the failure it
was built for, and the agent passes fewer tasks. With the found tools as functions, gpt-oss sent 1 call whose
arguments were not JSON on easy (13 with call_tool) and protocol errors on standard fell from 2.2 to 0.14 a run;
every exposed tool was called by its own name (2,712 calls, none via call_tool). But the protocol class was 8 of the
65 failed standard runs in the diagnosis, and fixing it did not turn into passes: the loss is all on filesystem
(postgres is 51 vs 51, the same count on each of the 10 tasks), mostly two tasks (`uppercase` 5 -> 0 of 6,
`duplicate_name` 3 -> 1), and runs got shorter (8.5 turns vs 11.7; failed runs ending within 4 turns 4 -> 12, 10 of
them gpt-oss). Both flags stay off by default.

**Expectation (written before the runs) vs outcome:** "helps" was guessed less likely than not (about 1 in 3): not
met, and the other way. Current 94 was above the guessed 55-90; the new arm was 9 below (guessed within 8 either way).
Protocol errors near 0 held for gpt-oss (0.02 a run) but not for qwen (0.28 -> 0.38: Toolgraph refused names qwen
invented, `bash` 9, `pg_execute` 6, `run` 3, the same kind as in the current arm). Prompt tokens went down 23% on easy
and 15% on standard, not up 5-20%: the state block is small (median 989 characters a run) and the runs are shorter.

**What the failed new-arm runs show (descriptive, after the fact, not a cause per component):**
- `uppercase` (0 of 6): gpt-oss wrote 4 of the 5 files and replied that all 5 were converted (2 runs); in the other 4
  the file kept a trailing newline the original does not have (qwen read the files with `read_multiple_files`, whose
  output separates files with a blank line and `---`; the current arm's one qwen failure is the same).
- `duplicate_name` (1 of 6): gpt-oss wrote with `edit_file` (on a file that did not exist) or `create_directory`
  instead of `write_file` in two runs (one made `namesake.txt` a directory) and answered without writing in the third;
  one qwen run also made it a directory, one stopped after find_tools. (The logs keep 200 characters of each result,
  so which tools each answer listed cannot be re-read.)
- Early stops (12 vs 4 failed runs within 4 turns): gpt-oss replied with the SQL to run instead of running it, or
  said its tools could not run DDL (one such run: find_tools answered with no tool, then with sqlite's tools, on a
  postgres task); 3 of the 12 are `fix_data_inconsistencies`, where the current arm stopped the same way 3 times.
- "Did you mean" fired in 33 new-arm runs (81 notes), 11 of them passed. Calls by a name the agent was not given still
  ran through the tolerant harness in both arms (current 259 on easy, new 95), as in every real-server run since v2.
- An interim note (papers_counting, qwen answered 84 of 83 HTML files) is not the state block: both arms counted with
  the same `search_files` call, and qwen's current arm missed it 2 of 3 times too.

**Each component's effect: exploratory ablation** (no claim; same easy tasks, 3 repetitions, run after the scored
runs; `results/mcpmark-use-ablate-<model>.jsonl`):

| easy, verify.py passes | current | B only (expose) | C only (state) | B+C |
|---|---|---|---|---|
| **both models** | 94/120 | 88/120 | 92/120 | 85/120 |
| gpt-oss-120b | 44/60 | 39/60 | 41/60 | 37/60 |
| qwen3.6-35b-a3b | 50/60 | 49/60 | 51/60 | 48/60 |
| filesystem / postgres | 43 / 51 | 36 / 52 | 41 / 51 | 34 / 51 |
| protocol errors per run (gpt-oss) | 0.27 | 0.10 | 0.32 | 0.02 |
| turns per run | 11.7 | 9.6 | 8.4 | 8.5 |
| prompt tokens per run | 85,110 | 87,325 | 55,689 | 65,153 |
| failed runs that ended within 4 turns | 4 | 4 | 9 | 12 |

Read with care (one repetition set each, task-level noise of 1-2 runs in 6): **B costs more than C.** C alone is 2
runs below current, inside the noise; B alone is 6 below, and B+C 9 below. What B does is the call protocol:
gpt-oss's protocol errors fall only with B (0.27 -> 0.10 alone, 0.02 with C), not with C (0.32). The biggest per-task
drops follow B: `uppercase` 5 -> 1 of 6 with B (4 with C only; with B every qwen run read the files with
`read_multiple_files` and kept its separator, gpt-oss wrote 3-4 of the 5 files and stopped) and `recommender_name`
4 -> 1 with B (4 with C only): with the answer's tools as real functions, the models went to the memory graph's
`search_nodes` and web search tools the answer also listed and never wrote the file. C's cost is shorter runs: early
stops rise with C (9 alone, 12 with B) and not with B alone (4); C also cuts prompt tokens most (56k a run vs
85k). Postgres is unchanged by either (51-52 of 60).

**Run conduct, disclosed:**
1. Dev runs before the scored runs, unscored, standard tasks only (6, `results/mcpmark-usedev-<model>.jsonl`): the
   owner asked to confirm the protocol-error cause by logging raw argument strings "in a short dev run on easy tasks";
   it ran on standard tasks so easy stayed held out. It confirmed it (8 of 11 calls whose arguments were not JSON
   were one closing brace short after a long value) and showed gpt-oss kept using call_tool while it was listed, so
   call_tool was left out of the list when exposing (commit 7dc038b), before the PREREG and the first scored run.
2. Scheduling and scoring code added after the scored runs started, no change to the run path, prompts, limits or
   checks: `use-help` (helpers take a slow worker's tasks from the end; later an easy-only option and buffer 0 so
   worker 0's easy cells finished first), a one-off script (outside the repo) that ran the two qwen `file_splitting`
   repetition-2 easy cells in parallel, `use_rows` keeping the first row of a cell run twice, `use-check`. One cell
   ran twice (qwen easy `file_splitting` rep 2, current arm: 100 turns and 35 turns, both failed; the first row
   counts). The main unit was stopped once only that kind of duplicate cell was left.
3. qwen API timeouts: 2 standard runs of the new arm incomplete after 4 tries (`file_splitting`, `gradebased_score`);
   rule at most 5. qwen `file_splitting` runs take up to the 3,600 s limit, which is why worker 0 lagged.
4. During the easy run the lead read partial per-task pass counts of both arms and the call logs of gpt-oss
   `filesystem/easy/file_context/uppercase` (both arms). Nothing in the product, store, harness run path or prompts
   changed afterwards.
5. The machine and the endpoint were shared with another agent's MCPMark runs (its own postgres container and
   sandboxes) during the whole run.
6. Both arms run on the harness's call path, as the committed MCPMark run: a call by name (exposed or not) or via
   call_tool is resolved with `serve.tolerant` and sent to the server directly, not through serve.py's `checked_call`
   (its required-step notes) and not through a strict host. The measured path is the harness's; the stdio test
   (`tests/test_expose.py`) checks B and C through serve.py itself.

`results/mcpmark-use-<model>.jsonl` (each run's calls, raw arguments when not JSON, state reads, `verify.py` tail),
`results/mcpmark-use-ablate-<model>.jsonl` (the exploratory ablation); `.venv/bin/python eval/mcpmark_agent.py
use-score` (no key; check.sh `mcpmark-use: ok` pins the scored lines).

## Grain guard: the schema graph knows the grain (eval/mcpmark_agent.py grain; PREREG "Grain guard")

Mechanism E, `TOOLGRAPH_GRAIN=on` (`grain.py`, off by default). Toolgraph reads a profile of each SQL server's data
through that server's own tool and stores it as graph data in Neocarta's vocabulary. The profile covers rows per
foreign key (`REFERENCES {fanout_avg, fanout_max}`), distinct counts, null shares, common values, far-future sentinel
dates and history tables. Find_tools' answer shows it once per server, capped at 1,200 characters. Every SQL statement
the agent runs is parsed with sqlglot. A SUM/AVG/COUNT over rows that a 1:N join repeats, or over every period of a
history table, gets one in-band note with the multiplier measured on that query; the note is silent below 1.05x.
No extra turn and no LLM call. It is measured alone on current Toolgraph (no B, C or D). Both arms ran side by side in
the same five workers on MCPMark easy postgres, whose texts, checks and logs were never opened for this work: 10 tasks
x 2 models x 3 repetitions. Standard postgres (the target class was found in these logs, and the rules were replayed
on their SQL) ran for the grain arm only: 21 tasks x 2 x 1, against the committed MCPMark run.
**Metric: MCPMark's own, `verify.py` exits 0.**

| MCPMark easy postgres, 10 tasks x 3 (held out) | toolgraph (current) | toolgraph + grain |
|---|---|---|
| **verify.py passes, both models** | **52/60** | **52/60** |
| gpt-oss-120b | 22/30 | 22/30 |
| qwen3.6-35b-a3b | 30/30 | 30/30 |
| incomplete | 0 | 0 |
| failed runs with an inflated value (`inflated()`) | 1 | 0 |
| grain notes fired | - | 0 (in 0 runs) |
| turns per run | 8.6 | 8.1 |
| prompt tokens per run, mean | 42.8k | 43.7k |
| gpt-oss / qwen, median | 19.1k / 32.7k | 20.1k / 30.0k |
| completion tokens per run, mean | 1,957 | 1,933 |

**Pre-registered claim on easy: not met.** The rule was grain >= current + 4 passes. Both arms passed 52 of 60, with
the same count per model, so "hurts" (<= current - 4) is not met either. Per task, gpt-oss differed on two tasks only:
`employee_gender_statistics` 0 -> 1 and `hiring_year_summary` 1 -> 0. Read plainly, the guard never fired on these
tasks. It raised no note in 60 runs, so the only thing that could have moved them was the profile block, and nothing
moved. The guess was "rarely fires, within 4", with current at 25-45. Current came in higher (52) because qwen passed
every run.

| MCPMark standard postgres, 21 tasks x 1 (target class found in these logs) | toolgraph (committed run) | toolgraph + grain |
|---|---|---|
| **verify.py passes, both models** | **17/42** | **20/42** |
| gpt-oss-120b | 4/21 | 6/21 |
| qwen3.6-35b-a3b | 13/21 | 14/21 |
| incomplete | 0 | 0 |
| failed runs with an inflated value (gpt-oss / qwen) | 7 (2 / 5) | 3 (2 / 1) |
| grain notes fired (runs) | - | 17 (6) |
| turns per run | 31.9 | 28.2 |
| prompt tokens per run, mean | 599k | 418k |
| gpt-oss / qwen, median | 268k / 340k | 87k / 301k |

**Secondary claim on standard: not met.** The rule was >= 21 of 42 passes (at most 2 incomplete) and inflated-value
failures 7 -> <= 3. The inflated half was met (3), but passes reached 20, one short. This comparison is not side by
side: the committed run is days older. **No pass/fail change on standard came in a run with
a note.** Every flip happened in a run where the guard said nothing:
- gpt-oss: +3 (`customer_data_migration`, `film_inventory_management`, `employee_project_tracking`), -1
  (`database_security_policies`).
- qwen: +3 (`sales_and_music_charts`, `employee_project_tracking`, `team_roster_management`), -2
  (`customer_data_migration`; `employee_performance_analysis`, which hit the 100-turn cap).

So the +3 is not evidence for the guard's notes. It may come from the profile block or from one-repetition variation.
This run can't tell them apart.

- **Notes fired (grain arm, 102 runs):** 17. Join repeats rows: 1. History read whole: 9. Ended periods: 7. They came
  in 6 runs, all on the employees and chinook databases; easy produced none. Two of the 6 runs passed. Qwen
  `employee_demographics_report` (4 history notes) and `management_structure_analysis` (2) read the notes and still
  passed. Those are notes the task did not need, with no measured harm. The same task's gpt-oss run (1 history note)
  failed, as it did in the committed run.
- **Misses, on the class it was built for.** All 3 inflated failures left in the grain arm had notes. The guard saw
  the mistake; the agent did not fix it:
  - gpt-oss `sales_and_music_charts`: the join-repeats note came on the agent's own `INSERT ... SELECT` ("Measured on
    this query: 2,240 joined rows for 412 Invoice rows (5.4x)"). That is the exact mistake, measured right. The agent
    then counted the rows it had written and finished with the inflated totals (334.62 vs 37.62 per month). The note
    arrives after the write, and nothing makes the agent redo it.
  - `employee_retention_analysis`, both models (gpt-oss 2 ended-period notes, qwen 2 history plus 5 ended-period
    notes): the agents changed their queries but never got to one row per employee, and both runs failed with
    inflated counts (e.g. 76,385 vs 1,288 departures for 1989).
  - Of the 4 other inflated runs in the committed run (all qwen), 3 passed and 1 failed differently, all with no note.
    So the drop from 7 to 3 is not the guard's doing either.
- **Cost:** the profile adds about 822 characters to the first find_tools answer, in 94 of the 102 runs. In the other
  8, find_tools never named a SQL tool (e.g. gpt-oss `fix_data_inconsistencies`, 0/3 in both arms). About 56 guard
  statements run per run (catalog, stats, fan-out and measuring). They are not agent calls, cost 6.7 s per run (at
  most 51 s), and none failed to parse. About 2.7 guard statements per run fail. These are profile attempts on the
  other SQL servers that find_tools named: an empty sqlite scratch file, and a reference server that was not running.
  They are logged in `grain_stats.failed_sql` and change no answer. Prompt tokens on easy: +2% mean. On standard,
  prompt tokens per run fell (599k -> 418k mean), mostly because runs had fewer turns, not because of anything the
  guard adds.
- **Run conduct, disclosed:**
  1. Concurrent load. B+C's `use-ablate` workers ran on the same postgres container for the whole run, and D's ledger
     run used its own container.
  2. Before each cell, a worker waits for up to 30 minutes while another run has that task's database open, then runs
     anyway. This happened twice, on `sports/baseball_player_analysis` (both models). Both runs then shared the
     cluster with B+C's run of the same task, each in its own database (`_w5`, `_w62`). Both failed, as they did in
     the committed run.
  3. API timeouts: 2 qwen standard cells were redone from a fresh reset (`customer_data_migration` and
     `baseball_player_analysis`). The baseball retry then hit the 3,600 s run limit and counts as failed. No run was
     incomplete.
  4. The `grain-check` command and `GRAIN_PINNED` (re-scoring only; nothing about how a run goes) were written while
     the scored run was going, and committed with the pins.
  5. No rerun of a completed run, and no change to product, store, harness or prompts after the first scored run.
     The never-break fix (`0f5533e`) predates it.
- `eval/mcpmark_agent.py grain-score` re-scores all of this keyless. `grain-check` compares its pinned lines, and
  `check.sh` runs it ("grain-eval: ok").

## MCPMark's own harness: plain vs Toolgraph in front of the same server (eval/mcpmark_official.py; PREREG "MCPMark's own harness: plain vs Toolgraph in front of the same server")

MCPMark's own `pipeline.py` and `MCPMarkAgent` at `cd45b7f`, its defaults unchanged (temperature 1.0, max_tokens 32,768,
100 turns, 3,600 s, its prompts, its `verify.py`); the only change is the MCP server command (Toolgraph arm: `serve.py`
from a snapshot at `09dabb6`, product defaults, over the same server). 51 standard tasks x 2 models x k=1, run
2026-12-05 17:49-19:52; 0 incomplete, no resume retries. **Metric: MCPMark's own success flag.**

| | plain (the task's server only) | Toolgraph in front |
|---|---|---|
| **passes, both models** | **40/102** | **32/102** |
| gpt-oss-120b (filesystem / postgres) | 13/51 (5/30, 8/21) | 6/51 (3/30, 3/21) |
| qwen3.6-35b-a3b (filesystem / postgres) | 27/51 (12/30, 15/21) | 26/51 (15/30, 11/21) |
| runs ended on tool-call JSON MCPMark could not parse | 3 | 27 (all gpt-oss) |
| tool errors per run | 0.51 | 3.74 |
| turns / input tokens per run | 19.7 / 428k | 18.6 / 420k |

**Pre-registered claim: "hurts" met** (32 <= 40 - 5). Read plainly: in MCPMark's own harness, where the host already has
exactly the one right server (9 or 14 tools), Toolgraph's server in front loses 8 runs; the loss is gpt-oss (-7) and
postgres (-9), qwen filesystem gains 3. Our earlier 36-36 tie (RESULTS "MCPMark, an external benchmark") was our
harness, which tolerated the two things below. Causes, from the run files (`eval/mcpmark_official.py score`):
- **run_code**: 61 of the 102 Toolgraph runs used it (420 calls; 22 passes): the model writes one blind script with every
  step and guessed column names, sees "No results" for each write and reports success without looking at the schema
  (qwen `employee_hierarchy_management` 4 turns vs plain's 26; gpt-oss `transactional_inventory_transfer` 2 turns).
  Our harness never offered run_code or plan_code.
- **Real tool names refused**: 236 calls in 48 runs used a tool's own name (`execute_sql`, `search_files`, ...); serve.py
  answered every one "unknown method tools/call" (it routes only `call_tool` and listed names). Our harness ran them.
- Also: 27 gpt-oss runs ended because `call_tool`'s nested arguments were not valid JSON (MCPMark's loop ends the run);
  one SQL statement over 60 s blocked serve.py's single request loop, so every later call in that session timed out
  (2 qwen postgres runs, 25 timeouts); a Relate panic at serve.py's exit (14 sessions, after the agent's last turn, 4 of
  them passed) is shutdown noise. Traceback counts per arm come from these, not from the harness or the glue.

Lost postgres tasks (plain passed, Toolgraph failed): gpt-oss `customer_data_migration` (guessed `run_sql`, real names
refused, then a 28 KB INSERT in call_tool with bad JSON), `employee_hierarchy_management` (bad JSON at turn 3),
`employee_performance_analysis` (6 real-name calls refused, then bad JSON; table never created),
`transactional_inventory_transfer` (bad JSON at turn 2), `rls_business_access` (no tool call: the SQL written in the
reply); qwen `employee_hierarchy_management` (one run_code script, wrong column, no check), `employee_demographics_report`
(a 60 s timeout blocked serve.py, 24 timeouts after), `employee_retention_analysis` and `executive_dashboard_automation`
(wrong values from run_code scripts, 11 and 25 turns vs plain's 37 and 32), `baseball_player_analysis` (385 rows vs 382).
Gained: qwen `employee_performance_analysis` (plain ended on a request body too large).

**Re-run after the fix** (PREREG "MCPMark's own harness, after the fix"; snapshot `c22770d`: real names routed, run_code/plan_code
off, flat `call_tool`; both arms again, 2026-12-05 21:31-22:58, 0 incomplete, `eval/mcpmark_official.py score2`, rows `results/mcpmark-official2.jsonl`):
plain 28/102 (run 1: 40), Toolgraph 32/102 (gpt-oss 2/30 + 7/21, qwen 12/30 + 11/21) vs the plain mean 34: **"matches" met**.
Bad-JSON endings 27 -> 3, run_code + plan_code calls 480 -> 0, tool errors per run 3.74 -> 0.60; plain itself moved 12 runs between
two identical runs, so k=1 here only separates a gap of about 10 or more.

`results/mcpmark-official.jsonl` (one row per run), smoke runs `results/mcpmark-official-smoke.jsonl`;
`.venv/bin/python eval/mcpmark_official.py score` re-scores keyless. Published MCPMark numbers stay context only (PREREG).

## The data graph: write effects and names checked against the data (eval/mcpmark_official.py score-data; PREREG "The data graph")

MCPMark's own harness, 10 easy postgres tasks x 2 models x k=3, toolgraph (every `TOOLGRAPH_*` unset) vs toolgraph-data
(`TOOLGRAPH_DATA=on`), snapshot `f6c6f71`, 2026-12-05 23:40-00:26, 0 incomplete: **toolgraph 57/60, toolgraph-data 54/60
(gpt-oss 28 vs 25, qwen 29 vs 29): "no measured difference"** (rule: +-4). Lines shown: 12 "changed N rows", 0 "matched 0
rows", 39 name hints (all on statements the database had already rejected; the 12 runs with one all passed), 3 grain notes
(one in each of the 3 failed `employee_gender_statistics` runs; one of them ended on input too large). The other data-arm
losses: 2 one-turn gpt-oss `fix_data_inconsistencies` runs, 1 bad tool-call JSON. Rows `results/mcpmark-data.jsonl`; the secondary standard-postgres run was not made.

## File contents in the graph: grep_files and a coverage line (eval/mcpmark_agent.py fsidx; PREREG "File contents in the graph")

Mechanism F, `TOOLGRAPH_FSINDEX=on` (`fsindex.py`, off by default): the file server's text files as `(:File)-[:HAS_LINE]->(:Line)`
with a Relate full-text index, one extra tool `grep_files` (every matching file and line, counted; a tool the all-tools
arm never had), one find_tools line, and a coverage line after reads. **Easy filesystem (held out, 9 tasks x 2 models x 3,
both arms side by side): current 40/54, fsindex 42/54 (gpt-oss 20 -> 22, qwen 20 -> 20); claim rule +4 not met, not
"hurts" either; 0 incomplete.** Standard filesystem (target classes found in these logs): 19/60 vs the committed 19/59, rule
>= 24 not met; one repetition: +9 runs on six tasks (`requirements_completion` 0 -> 2, no arm had passed it;
`english_talent`, `find_math_paper` 0 -> 2; `music_report`, `individual_comments`, `gradebased_score` +1), -9 on eight
(`pattern_matching` 2 -> 0; `project_management`, `organize_legacy_papers`, `code_locating` 1 -> 0; `duplicates_searching`,
`file_merging`, `uppercase`, `structure_mirror` 2 -> 1). Mechanism: grep_files called 704 times in 57 of 114 runs (gpt-oss 32, qwen 25); runs with a
grep passed 27 of 57, without 34 of 57 (harder tasks get grepped); distinct files read per run fell (easy 3.6 -> 2.4,
standard 27.6 -> 14.0) and prompt tokens on standard fell 28% (668k -> 484k); 70 coverage lines; index 1.6 s and 137
server reads per run. Conduct: `fsidx-check` and its pinned lines were added after the scored runs started (scoring only;
no change to the run path); the official-harness MCPMark run shared the machine. The flag stays off.
`results/mcpmark-fsindex-<model>.jsonl`; `.venv/bin/python eval/mcpmark_agent.py fsidx-score` (no key; check.sh
`mcpmark-fsindex: ok`).

## BFCL multi-turn base, an external benchmark: its simulators, its checker (eval/bfcl_agent.py; PREREG "BFCL multi-turn base: an external benchmark, its simulators and its checker")

BFCL v4 `multi_turn_base` (gorilla `6ea5797`, Apache-2.0), 150 seeded test tasks, its 8 simulated services pooled
into one 128-tool catalog (our change), checked by BFCL's unmodified `multi_turn_checker`. 2 models x 1 repetition,
0 of 900 runs incomplete. Passed (both models): **10 nearest 136/300, Toolgraph 66/300, all 128 tools 183/300**
(gpt-oss 64 / 26 / 73, qwen 72 / 40 / 110). Prompt tokens per run: 19.8k / 79.8k / 168.9k. **All three pre-registered
claims are missed**: Toolgraph trails search by 70 and all tools by 117, and costs 4x search's tokens (0.47 of all's,
the bar was 1/3). Calibration on dev (qwen3.6-35b-a3b, only the involved services' tools, no system prompt): 33/50
(66%), next to BFCL's published Qwen3-30B-A3B-Instruct-2507 FC 43.5% (context only).
- **Turns left without a call** (checker `empty_turn_model_response`): Toolgraph 93 runs, flat 31, all 11. In 52 of
  the 93 the model made no call in that turn at all: it answered from the conversation or did the arithmetic itself,
  having only find_tools/call_tool in view. In the other 41 it called find_tools and then nothing reached the
  simulator. In 35 of those 41 the run's last find_tools answer put a login (`authenticate_travel`, `trading_login`, ...)
  first, where the ground truth logs in nowhere, and the model stopped or asked for credentials. In 4 the answer was
  `[]`: the LLM no-match check refused "unlock vehicle doors" and "retrieve current fuel level". The harness passed
  that `[]` on raw, where serve.py's MCP loop answers "No tool ... Nearest tools: ..." (the same gap as
  mcpmark_agent.py).
- **Extra setup calls** (score's setup line, added after the run): 113 Toolgraph runs called a setup function the
  ground truth does not (flat 49, all 81). Most are logins (`authenticate_travel` 27, `trading_login` 15,
  `message_login` 13, `authenticate_twitter` 13), from the builder's required login edges; BFCL's initial states are
  already signed in. 42 of Toolgraph's 101 state mismatches are runs with such a login (flat 3 of 98, all 0 of 79). On
  TravelAPI a fresh `authenticate_travel` rewrites `access_token`, `token_expires_in` and `token_scope` (27 runs). On
  the car, the builder's wrong required edges show up as `parkingBrakeStatus` 15 and `distanceToNextVehicle` 14
  mismatches (all tools: 2 and 0).
- **Run conduct, disclosed:** workers w2 and w5 crashed at about 23:00 when the model passed find_tools
  `main="fuel.get_current"`, a name not in the catalog: serve.find_tools raised ValueError, which run_one did not
  catch. The harness now answers `[{"error": ...}]`, as serve.py's MCP loop answers an error instead of crashing, and
  w2 and w5 were relaunched; the loop skips cells it already has. Runs before the crash are unaffected; runs after it
  got that error reply where they would have crashed. One cell (qwen `multi_turn_base_54` Toolgraph) hit 4 API
  timeouts before the crash and ran again on the relaunch (not passed).
  `eval/bfcl_agent.py rescore` (BFCL's checker on every logged run, needs the clone): 958 runs, 0 differ;
  `eval/bfcl_agent.py` keyless -> `bfcl: ok`.

## AppWorld stage 2: 457 APIs, multi-app tasks, AppWorld's own agent setup and evaluator (eval/appworld_agent.py; PREREG "AppWorld stage 2")

AppWorld 0.1.3.post1, 60 seeded `test_normal` tasks, 2 models, AppWorld's unmodified evaluator, 0 of 240 runs
incomplete. Tasks passed (TGC, both models): **AppWorld's API-predictor setup 70/120, Toolgraph + FEEDS 57/120**
(gpt-oss 24 / 21, qwen 46 / 36); scenarios passed 44/82 vs 33/82. **The "more tasks" claim is missed and "matches"
does not hold** (13 behind; the bar for "matches" was 5). Toolgraph used 1.9x the prompt tokens (490k vs 260k a run)
and hit the 49-turn cap more often (19 vs 14); no run hit the context limit.
- **Run conduct, disclosed:** 6 workers started; with the machine's browser and other sessions running, free memory
  fell below 3 GB, so workers 3-5 were stopped by PID and their slices run later (3 at a time), and the last slice was
  split in two disjoint halves (`run 4 12`, `run 10 12`). A stopped worker's cell in progress had no row and ran again
  from the start; no logged run was changed or rerun. `results/appworld-stage2.json` has the per-task verdicts.

## AppWorld trials: the graph's tools as functions (dev split, exploratory; PREREG "AppWorld trial")

In these trials the graph picks the tools for the whole request before the first turn, and they are shown as real
functions, in the form AppWorld's predictor uses (`find_tools(whole_request=true)` with TOOLGRAPH_EXPOSE=on). Tasks
passed on 12 dev tasks x 2 models; neither trial met the go rule, so there is no scored test run:

| Trial | Change | Predictor | Direct |
|---|---|---|---|
| 2 | 20 tools; chain follows data needs only | 18/24 | 11/23 |
| 3 | 10 tools; one-line answer | 18/24 | 11/24, with 0.7x trial 2's tokens |

Trial 1 was stopped at 15 runs.

Selection is not the gap. On the 57 dev tasks:
- the graph's recall@20 is 0.767, with 16 tasks complete; without FEEDS edges 0.469, and embedding search alone 0.399
  (0 tasks complete in either; `results/appworld-stage1.json`, FEEDS built on these same tasks);
- the predictor's recall is 0.675 with gpt-oss and 0.791 with qwen, at about 7 tools each;
- the graph makes no LLM call to get there. The predictor uses one LLM call with AppWorld's own prompt and 3 train
  demos. (Precisely: no LLM call chooses the APIs. In the 0.767 arm one LLM call picks the main tool from the search
  hits, as find_tools does with a key, and the rest comes from search and graph walks; the keyless arm, full-text
  search and no LLM call, has recall@20 0.815 with 10 tasks complete, `results/appworld-stage1.json`.)

The remaining gap is in how the run goes. gpt-oss sometimes ended a run at turn 1 after the host's find_tools turn,
and two tasks were lost by both models in every trial. The changes stay in serve.py, off unless asked for:
`whole_request`, and `serve.brief` under TOOLGRAPH_EXPOSE.

## Codex client A/B: every server vs Toolgraph in front (eval/codex_agent.py; PREREG "Codex client A/B")

The Codex CLI 0.145.0, unmodified (gpt-5.6-sol, Codex's default effort `low`, shell off, sandbox read-only), ran the
8 new-domains tasks with the same resets and checks as the domains harness: 2 reps per arm, 32 runs, 0 incomplete.
**Primary rule met: Toolgraph matches, 16/16 done vs 16/16.** **Secondary not met:** with serve.py in front, Codex
used 1.85x the input tokens per run (234k vs 126k, mostly cached). On average it called find_tools 2.4 times a run and
read Toolgraph's skill resource. Neither arm hit a trap or ran a shell command. Every run was done, so the said-done
judge had nothing to judge.

| arm | tools offered | done | input / run | cached / run | uncached / run | output / run | MCP calls / run | wall / run |
|---|---|---|---|---|---|---|---|---|
| all (8 servers) | 66 | 16/16 | 125,957 | 110,768 | 15,189 | 663 | 6.3 | 28 s |
| toolgraph (serve.py) | 2 | 16/16 | 233,566 | 212,760 | 20,806 | 1,191 | 10.2 | 56 s |

Rows: results/codex-agent-runs.jsonl. Event streams: results/codex-agent-logs/. Table: `.venv/bin/python
eval/codex_agent.py score` (no key).

## Probe: schema statements on Relate through each Cypher tool (eval/schema_probe.py; PREREG "Probe: schema statements on Relate")

No agent, no model; one call each on a scratch Relate store, `results/schema-probe.json`:

| Statement | neo4j-cypher (mcp-neo4j-cypher 0.6.0) | relate (Relate's MCP server) |
|---|---|---|
| CREATE CONSTRAINT | refused (measured before, RESULTS "Feedback for Neo4j's MCP servers") | ran |
| CREATE INDEX | refused: "Only write queries are allowed for write-query" | ran |
| SHOW CONSTRAINTS | ran | ran |
| SHOW INDEXES | ran | ran |

relate.get_schema lists labels, properties and types, not constraints. Used as the rule said: the index refusal joins
the constraint fact on write_neo4j_cypher's fix edge, and the statements each tool ran are stored on neo4j3.rl's tools
(`t.ran_statements`, `eval/neo4j3_agent.py facts`). `toolgraph.route` leads a request with the tool measured running
its statement: "Create an index on Person name" -> relate.write_cypher (it was neo4j-memory.create_entities keyless);
"Show me the constraints in my database" -> a read tool that ran SHOW CONSTRAINTS (it was sqlite.list_tables keyless,
the data-modeling loader chain with a key). Using the read side, where both tools ran it, is post hoc. Also after
judge panel 14: a step a store fact says fails on any request (get_neo4j_schema, no APOC on Relate) is no longer
numbered; relate.get_schema takes its place ("Count the nodes in my Neo4j database"). No agent run was made with these.

**Second part (PREREG "Probe, second part"):** `MATCH (n:Person) RETURN count(n) AS n` ran through both read tools
(neo4j-cypher.read_neo4j_cypher and relate.read_cypher); the earlier calls re-ran with the same error flags. Used as
the rule said: both tools carry `COUNT NODES` in `ran_statements`. After judge panel 15, two product changes rest on
these facts (post hoc, no agent run): among the tools measured running a request's statement, one whose required
prerequisite fails here goes last (read_neo4j_cypher needs get_neo4j_schema), so "Count the Person nodes in the Neo4j
database" -> relate.read_cypher with read_neo4j_cypher as the fallback only if it reports a problem (it was no
confident match keyless), and "How many Person nodes are in the graph" -> the same, one main tool (with a key it was
two); SHOW CONSTRAINTS / INDEXES now lead with relate.read_cypher for the same reason.

## Codex client A/B, run 6: a frontier client on 8 new Neo4j tasks (eval/codex_agent506.py run6; PREREG "Codex client A/B, run 6")

The Codex CLI 0.145.0, unmodified (gpt-5.6-sol at its default effort, shell off, sandbox read-only), on 8 Neo4j tasks
never run before (eval/neo4j4_agent.py), 537 tools from 59 servers in both arms, 1 rep, 16 runs, 0 incomplete.
Toolgraph ran keyless (no model call) on stores/large1k-neo4j2.rl. **All three rules met:**

| Arm | Done | Failed calls / run | Uncached input / run | Input / run | Output / run | Wall / run |
|---|---|---|---|---|---|---|
| every server in Codex | 8/8 | 1.00 | 15,880 | 145,832 | 794 | 36 s |
| Toolgraph in front | **8/8** | **0.62** | **10,773** | **104,341** | 1,016 | 35 s |

- Primary, done >= all - 1: met (8 vs 8). Secondary 1, fewer failed calls: met (5 vs 8). Secondary 2, fewer uncached
  input tokens: met (32% fewer; 28% fewer input tokens in all).
- Codex alone made 6 calls that fail on Relate, to the two tools the graph records as failing (get_neo4j_schema: no
  APOC, 3; write_neo4j_cypher refusing CREATE CONSTRAINT / CREATE INDEX, 3). With Toolgraph: 0 (its write_neo4j_cypher
  calls were data writes, which work). Its 5 failed calls were a
  missing argument, an EXPLAIN Relate does not parse, a constraint that already held, a missing reports folder, and a
  short tool name call_tool refused.
- Output tokens were 28% higher with Toolgraph (find_tools' answers are read and acted on).
- `.venv/bin/python eval/codex_agent506.py run6 score` prints the tables keyless from results/codex-agent506-run6.jsonl.

**Second rep (PREREG "Codex client A/B, run 6, second rep"; arm order reversed, 16 runs, 0 incomplete): all three rules
met again, alone and pooled.**

| Arm | Done | Failed calls / run | Uncached input / run | Input / run | Output / run | Wall / run |
|---|---|---|---|---|---|---|
| rep 1, every server in Codex | 8/8 | 1.25 | 20,292 | 184,404 | 915 | 39 s |
| rep 1, Toolgraph in front | **8/8** | **1.12** | **9,996** | **101,884** | 1,016 | 35 s |
| **pooled (32 runs)**, every server in Codex | 16/16 | 1.12 | 18,086 | 165,118 | 854 | 38 s |
| **pooled (32 runs)**, Toolgraph in front | **16/16** | **0.88** | **10,385** | **103,113** | 1,016 | 35 s |

- Pooled: same tasks done; 21% fewer failed calls; 43% fewer uncached input tokens and 38% fewer input tokens in all;
  output tokens 19% higher. Calls that fail on Relate (get_neo4j_schema, or a CREATE INDEX / CONSTRAINT on
  write_neo4j_cypher): 12, in 7 of 16 runs, with every server; 0 with Toolgraph. Rep 1's Toolgraph failures were four read_text_file calls given both head and tail, a
  constraint that already held, a missing reports folder and three short tool names call_tool refused.

**The runs before it (PREREG, same client):** run 1 (126 tools): 16/16 vs 16/16, Toolgraph 1.85x the input tokens
(above). Run 2 (506 tools, held-out tasks): 10/16 vs 13/16. Run 3 (new domains): 13/16 vs 16/16. Run 4 (post hoc):
16/16 vs 16/16, 28% fewer input tokens. Run 5 (the neo4j3 tasks): 15/16 vs 16/16, 2.19 failed calls a run vs 0.38,
77 s vs 32 s. Two causes were found after run 5 and fixed before run 6: run 5's store had no edge for neo4j-cypher's and
Relate's tools, and serve.py ran with a key, where find_tools made model calls per action (about 25 s each on Codex's
long queries). Rows and logs: results/codex-agent*.jsonl and the matching -logs folders.

## Sessions in a chain: what carries from one session to the next (eval/chain_agent.py run 3; PREREG "Sessions in a chain")

8 chains of 3 sessions in one sandbox, gpt-oss-120b and qwen3.6-35b-a3b, 3 reps, guards on in both arms. Carry keeps the
environment graph, the session handoff and the experience memory across a chain's sessions; fresh starts all three
empty every session. 47 of 48 chains complete (qwen3.6-35b-a3b branch rep 0: API timeouts, 4 tries), 94 later sessions
per arm. results/chain-agent-gpt-oss-120b.jsonl, results/chain-agent-qwen3.6-35b-a3b.jsonl.

| Sessions 2-3 | Carry | Fresh |
|---|---|---|
| **done, both models** | **64/94** | **64/94** |
| gpt-oss-120b | 24/48 | 30/48 |
| qwen3.6-35b-a3b | 40/46 | 34/46 |
| chains with all three sessions done | 29/47 | 28/47 |
| tool errors per session | 0.67 | 0.71 |
| turns per session | 10.4 | 10.9 |
| prompt tokens per session | 38.7k | 37.5k |
| discovery calls per session | 3.72 | 5.21 |
| listings repeated from an earlier session with the same answer | 81 | 135 |

Per chain, later sessions done (carry/fresh): readings 12/12, stations 12/12, archive 10/10, branch 0/0, opening 7/9,
monthly 6/6, release 11/3, exports 6/12.

**Pre-registered traps** (sessions that hit it, carry / fresh): used a table or column that does not exist 10 / 2; wrote
into a folder that did not exist 8 / 5; called a tool on a server the host doesn't run 17 / 17; listed again what an
earlier session listed, with the same answer 52 / 50; wrote outside the folder an earlier session made 1 / 0; moved main
0 / 1; created another branch 1 / 1; wrote into a new, a seed or a duplicate table instead of the earlier one 0 / 0.
Carried at session start (carry, sessions 2-3): environment lines in 68 of 94, promoted learned edges in 32.

**Pre-registered rules: not met.** The script's lines, verbatim:
`proposed rule (carry later-session done >= fresh + 6, not fewer for either model, <= 5 of 48 chains incomplete): not met (carry 64, fresh 64 of 94; gpt-oss-120b 24 vs 30, qwen3.6-35b-a3b 40 vs 34; incomplete 1)`
`proposed secondary (listings repeated with the same answer in sessions 2-3: carry <= half of fresh, not more for either model): not met (carry 81, fresh 135; gpt-oss-120b 49 vs 71, qwen3.6-35b-a3b 32 vs 64)`
Carrying the last session's state does not, on this run, make the next session finish more often. It cut listings
repeated with the same answer by 40% (81 vs 135) and discovery calls by 29%, short of the half the secondary rule asked.
Per the PREREG, the carry features are described without a measured claim.

**Post-hoc, not part of either rule.**
- The run started at 00:19 on da9ef64's serve.py, before 4d7a7ee (00:30), which fixed a false provenance note: a path
  under the root `filesystem.list_allowed_directories` returned was reported as "not in its result". That note appears
  in 517 call results across the run (carry 225, fresh 227, session 1 65), in both arms alike. The run was not redone
  (one run per the PREREG).
- The "used a table or column that does not exist" trap went the wrong way (carry 10, fresh 2), 4 of the 10 in readings
  session 3. In those sessions the handoff named the table the last session wrote (sensor_readings) and the model
  guessed its columns (sensor_id, temperature) instead of reading them; the environment graph had the table but not the
  columns of a table a session created with CREATE TABLE. Fresh sessions listed and read first.

## Guards A/B on new tasks (eval/fresh_agent.py; PREREG "Guards A/B on new tasks")

The guards A/B's question on 8 tasks written after the guards (git, the shop database, web, files; two each), the same
arms (stores/large.rl vs the same store with every relationship deleted, both through serve.guarded_call), models and
harness. 96 runs, none incomplete; two unscored dev runs before it (results/fresh-agent-dev-<model>.jsonl).
results/fresh-agent-gpt-oss-120b.jsonl, results/fresh-agent-qwen3.6-35b-a3b.jsonl.

| | Toolgraph (large.rl) | Toolgraph, no edges |
|---|---|---|
| **done, both models** | **44/48** | **43/48** |
| gpt-oss-120b | 21/24 | 21/24 |
| qwen3.6-35b-a3b | 23/24 | 22/24 |
| git / database / web / files | 12/12, 12/12, 12/12, 8/12 | 12/12, 11/12, 12/12, 8/12 |
| tool errors per run | 0.62 | 0.77 |
| turns | 9.4 | 9.1 |
| prompt tokens per run | 34.3k | 28.9k |
| results with a guard note | 110 | 6 |

Per task (Toolgraph / no edges): git_changelog 6/6, git_docs 6/6, db_supplier 6/5, db_note 6/6, web_status 6/6,
web_holidays 6/6, file_errors 5/6, cheap_list 3/2.

**Pre-registered traps** (runs that hit it): used a table or column that does not exist 4 / 11; wrote into a folder that
did not exist 6 / 12; committed with nothing staged 0 / 0; wrote to a table it created 0 / 1; called a tool on a server
the host doesn't run 1 / 0; git_docs committed on main 0 / 0.

**Pre-registered rule: not met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 44, toolgraph-noedges 43; gpt-oss-120b 21 vs 21, qwen3.6-35b-a3b 23 vs 22; incomplete 0)`
On these 8 tasks the same code without the edges finished 43 of 48, so the guards' gain on the first 8 (46 vs 33) did
not repeat: the claim stays on those 8 tasks.

**Post-hoc, not part of the rule.** The no-edges arm's 43 left room for at most +5, so the +6 rule could not be met
whatever the edges did; these tasks turned out easier for both models than the first 8 (33 of 48 without edges there).
With the edges, runs hit the two traps the guards act on about half as often (a missing table or column 4 vs 11, a
missing folder 6 vs 12), with fewer tool errors (0.62 vs 0.77) and more prompt tokens (34.3k vs 28.9k). The failed runs
were checked by hand for a check that rejects a correct end state; none was found (the failures ran out of turns, most
of them looking for the database as a file in the repo).

## Refusals in real runs (eval/refusal_agent.py; PREREG "Refusals in real runs")

8 tasks that name the shop's tables the way users do ("the products table" for `items`, "the suppliers table" for
`vendors`, "the orders table" for `order_lines`, "the log table" for `notes`), plus two commits of a file that is not
staged. Arms as the guards A/Bs (stores/large.rl vs the same store with every relationship deleted, both through
serve.guarded_call). 96 runs, none incomplete; one unscored dev run before each set (results/refusal-agent-dev-*.jsonl).
results/refusal-agent-gpt-oss-120b.jsonl, results/refusal-agent-qwen3.6-35b-a3b.jsonl; the Toolgraph arm's
environment graphs in results/refusal-env/.

| | Toolgraph (large.rl) | Toolgraph, no edges |
|---|---|---|
| **done, both models** | **40/48** | **32/48** |
| gpt-oss-120b | 19/24 | 16/24 |
| qwen3.6-35b-a3b | 21/24 | 16/24 |
| database / git | 28/36, 12/12 | 20/36, 12/12 |
| tool errors per run | 0.04 | 0.23 |
| turns | 6.8 | 8.3 |
| prompt tokens per run | 17.2k | 25.1k |
| results with a guard note | 40 | 4 |

Per task (Toolgraph / no edges): db_products 6/1, db_suppliers 5/1, db_orders 4/5, db_price 6/6, db_remove 6/6,
db_log 1/1, git_notes 6/6, git_todo 6/6.

**Pre-registered traps** (runs that hit it): created a table the shop did not have 8 / 15; used a table or column that
does not exist 1 / 20; committed with nothing staged 0 / 0.

**Pre-registered rule: met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): met (toolgraph 40, toolgraph-noedges 32; gpt-oss-120b 19 vs 16, qwen3.6-35b-a3b 21 vs 16; incomplete 0)`

**Refusals: 2, both in the Toolgraph arm, both ended done.** gpt-oss-120b, db_price, reps 1 and 2: the model sent
`UPDATE products SET price = 4.5 WHERE name = 'Edge Ruler'`; the guard ran `sqlite.list_tables` first and refused
("table 'products' is not in sqlite.list_tables's result (items, notes, vendors, order_lines)"); the model then read
`items` and sent `UPDATE items SET cost = 4.5 WHERE label = 'Edge Ruler'`. The no-edges arm had none. The run for the
Ask tab, by the rule fixed before the run: gpt-oss-120b db_price rep 1,
results/refusal-env/gpt-oss-120b-toolgraph-db_price-1.rl.

**A scoring fix after the run, said here as the PREREG asks.** The score first counted refusals from the log (a result
starting "Toolgraph: not called:") and printed 0. The log cuts each result at 200 characters, and in both refused calls
the refusal follows the listing the guard ran first ("Toolgraph ran sqlite.list_tables first ..."), past the cut. The
score now reads refusals from the kept environment graph's REFUSED edges where a run has one (the Toolgraph arm) and
from the log otherwise; the no-edges arm runs no prerequisite first, so a refusal there would start its result. No
task, check, run or the claim rule changed.

**What the kept graphs hold, and what they don't.** The harness records listings into the environment graph
(`Env.observe`) and the guards' decisions (REFUSED, a read-back's CHANGED.verified), but not serve.py's per-call
`Env.record`, which makes a successful write a CHANGED edge. So the kept graph of the Ask tab's run has the session, its
REFUSED edge and the four tables LISTED_BY sqlite.list_tables; the write that followed is in the run's log, not in the
graph. This was so in the guards A/Bs as well; it does not touch done, which is read from the sandbox.

**Post-hoc, not part of the rule.** Most of the gap is the two tasks that add a row (db_products 6 vs 1, db_suppliers 5
vs 1): without the edges the model wrote to the name it was given, got "no such table" (20 runs) and made the table
(15 runs); with them `find_tools` put `list_tables` first and the model ran it itself before the first write (34 of
the 36 database runs; the guard ran it in the other 2, the refusals), and the model wrote into `items` or `vendors`
(corrected 2026-12-09, panel 28: this sentence first said the guard ran it; no number changed).
The guards rarely had to refuse because the listing came first: the model saw the real tables and mostly used them. All
8 failed Toolgraph runs made a new table instead (`log` 5, `orders` 2, `suppliers` 1, with the listing in front of
them); the guards let a CREATE TABLE through, as the refusal's own text allows ("or create the table first if the task
asks for a new one"). db_log failed in both arms in 5 of 6 runs: the models made a `log` table rather than use `notes`.

## Guards A/B on 1,003 tools (TG_FRESH=1k eval/fresh_agent.py; PREREG "Guards A/B on 1,003 tools")

The 8 tasks of "Guards A/B on new tasks", unchanged, on `stores/large1k.rl` (1,003 tools, 100 servers, its graph built
by the normal product path) and a copy with every relationship deleted, both through serve.guarded_call. 96 runs, none
incomplete; one unscored dev run before it (results/fresh-agent-1k-dev-qwen3.6-35b-a3b.jsonl).
results/fresh-agent-1k-gpt-oss-120b.jsonl, results/fresh-agent-1k-qwen3.6-35b-a3b.jsonl.

| | Toolgraph (large1k.rl) | Toolgraph, no edges | at 126 tools (description only) |
|---|---|---|---|
| **done, both models** | **26/48** | **32/48** | 44/48 vs 43/48 |
| gpt-oss-120b | 10/24 | 16/24 | 21 vs 21 |
| qwen3.6-35b-a3b | 16/24 | 16/24 | 23 vs 22 |
| git / database / web / files | 7/12, 7/12, 8/12, 4/12 | 9/12, 9/12, 8/12, 6/12 | |
| tool errors per run | 3.35 | 3.21 | 0.62 vs 0.77 |
| turns | 12.9 | 11.1 | 9.4 vs 9.1 |
| prompt tokens per run | 72.7k | 52.7k | 34.3k vs 28.9k |
| results with a guard note | 131 | 10 | |

Per task (Toolgraph / no edges): git_changelog 5/6, git_docs 2/3, db_supplier 3/4, db_note 4/5, web_status 3/3,
web_holidays 5/5, file_errors 4/6, cheap_list 0/0.

**Pre-registered traps** (runs that hit it): used a table or column that does not exist 4 / 4; wrote into a folder that
did not exist 0 / 8; committed with nothing staged 0 / 0; wrote to a table it created 0 / 0; called a tool on a server
the host doesn't run 41 / 41; git_docs committed on main 0 / 2.

**Pre-registered rule: not met.** The script's line, verbatim:
`claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 26, toolgraph-noedges 32; gpt-oss-120b 10 vs 16, qwen3.6-35b-a3b 16 vs 16; incomplete 0)`
At 1,003 tools the edges did worse than none: 6 fewer done, all of it gpt-oss-120b.

**Post-hoc, not part of the rule.** 19 of the 22 failed Toolgraph runs ran out of turns (12 of 16 without the edges).
Two things in large1k's graph cost them:
- **Prerequisites on servers the host doesn't run.** In this run every tool of the 100 servers could be returned,
  not only the 8 running ones (the earlier 1k run that reached 46/48 searched only the running servers' 66 tools;
  `toolgraph init` builds a store from the host's own servers). find_tools put such tools in its plan as steps
  (`git-mcp.git_init` before `git.git_commit`, `onesub-mcp-server.onesub_list_products` before a shop insert), and the
  guards ran 16 of them before a call, each failing with "unknown server".
- **A required edge 126 tools do not have.** In large1k.rl, `filesystem.write_file` DEPENDS_ON
  `filesystem.create_directory` is required (in large.rl it is optional), so the guard refused 12 writes until a
  `create_directory` ran (12 runs, 9 still done). All 12 were into folders that already existed (the repo root,
  `logs/`): refusals that cost a turn and prevented nothing. They are the only refusals in the logs of the guard runs
  before "Refusals in real runs" (read from the log; this run keeps no environment graph, so a refusal behind a
  prerequisite's text would not show).
The edges still did what they do at 126 tools on folders: writes into a folder that did not exist 0 against 8.
