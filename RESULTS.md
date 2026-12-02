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
