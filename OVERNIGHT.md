# Overnight run, 2026-12-02/03

Goal: show Toolgraph works beyond ToolLinkOS, improve the method from what that shows, close open work.
Only the Bulutistan API was used; nothing paid. Every step is its own commit.

## Phase 0: open work
- Fourth agent test (SIM=1, 200 test requests): code mode + keep 48.5% (qwen) / 49.0% (gpt-oss) vs plan re-run
  45.0% / 38.0%. Code mode passes earlier results on less often (data flow 20-28% vs 54-71%). In README and RESULTS.
- Code mode with 15 tools (dev): 0.660 / 0.640 vs 0.646 / 0.630 with 10. Not adopted for the agent test.

## Phase 1: adapters (bench_adapters.py -> data/bench/<name>/, SOURCE.md each)
- ToolSandbox (Apple, 33 tools, 55 requests, hidden preconditions, no published graph).
- TaskBench (MIT; dailylifeapis, huggingface, multimedia; 600 seeded requests each; published "can follow" graph).
- NESTFUL (Apache-2.0; 4202 tools, 1861 requests; gold edges from $var data flow).
- Eliminated: ToolHop (no license found; tools are per query).

## Phase 2: baselines (bench.py; test, complete@10)
| Dataset | Embedding | v5 (no labels) | f5 (few labels) | Benchmark graph |
|---|---|---|---|---|
| ToolSandbox (30) | 0.400 | **0.600** | - | - |
| dailylife (226) | **0.788** | 0.761 | 0.438 | 0.398 |
| huggingface (252) | 0.722 | **0.730** | 0.583 | 0.595 |
| multimedia (248) | **0.698** | 0.565 | 0.560 | 0.540 |
| NESTFUL (308) | 0.438 | 0.344 | 0.302 | 0.539 (request data-flow edges) |

Graph vs published graph (precision / recall): f5 dailylife 1.00 / 0.51, huggingface 0.87 / 0.44, multimedia
0.91 / 0.79. v5 adds almost no edges on TaskBench (0, 14, 94). NESTFUL: ~0 overlap with its 580 data-flow edges,
because it composes one-off code tools per request; those edges are not tool properties.

## Phase 3: analysis
- Failure split (dev, failure_split.py): ToolSandbox ok 10 / outside closure 8 / wrong main 7; TaskBench losses are
  mostly "wrong main" (dailylife 40, huggingface 45, multimedia 44) plus outside closure on multimedia (47).
- TaskBench requests name every step; a "can follow" graph fills K with followers. Research (GRTF on ToolSandbox,
  ToolQP query planning, GNN4TaskPlan) pointed to per-step retrieval.

## Phase 4: trials (dev first, adopted only if better on 2+ datasets and not worse on ToolLinkOS)
- Trial 1, decompose + seeds first: rejected (ToolLinkOS dev 0.660 -> 0.563).
- Trial 2, decompose with the main tool's closure first: adopted on dev (ToolLinkOS 0.673, ToolSandbox 0.480,
  huggingface 0.818, dailylife 0.940, multimedia 0.591). Test: ToolSandbox 0.633, dailylife 0.929, huggingface
  0.845, multimedia 0.613, but ToolLinkOS 0.602 vs 0.625 (@15 0.712 vs 0.710). Not put into find().
- Trial 3, main closure then other seeds: rejected (ToolLinkOS dev 0.600).
- Trial 4, trial 2 only for 3+ actions: never above trial 2 on dev; rejected (no test look).
- Trial 5, follow only edges marked required: breaks ToolLinkOS (dev 0.660 -> 0.100; its optional edges such as
  get_current_date are in many chains), helps multimedia and NESTFUL; rejected.
- NESTFUL test (same arms, no change for it): per-action picks without a graph 0.604 vs current 0.344, embedding
  0.438.

Bottom line: the graph generalizes where prerequisites are hidden (ToolSandbox test 0.400 -> 0.600; small sample).
Where requests spell out their steps (TaskBench, NESTFUL), the graph does not help or hurts, and per-action
retrieval is what helps (+12 to +29 points complete@10, no graph needed). No single ordering won on both kinds
without hurting ToolLinkOS, so the product's find() is unchanged.

## Fixes along the way
- bench closure is a one-hop BFS (path counting ran out of memory on the near-complete dailylife graph).
- add_vectors writes in batches (Relate's 256 MB commit cap at 4202 x 4096 vectors).
- Repaired an embedding cache that two parallel builds wrote at once (the first NESTFUL builds crashed on it).
- Old scripts give the same numbers (fair_eval.py re-run: 0.618 / 0.873 / 0.794 on test, as in README).

## Open
- A gate that picks per request between "main tool + closure" and "per-action picks" (dev trials 3-5 did not find one).
- ToolSandbox is small (55 requests); the 0.400 -> 0.600 test gain is 6 requests.
- Decomposition helps where requests list their steps; a gate that knows when to use it without hurting ToolLinkOS
  is not found yet.
