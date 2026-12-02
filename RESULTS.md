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
