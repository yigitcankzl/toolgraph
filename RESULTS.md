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
