# Results (2026-12-02)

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
Reproduce: `fewshot_eval.py test toollinkos-v5.rl toollinkos-f5.rl`, `evalsplit.py test`.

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
