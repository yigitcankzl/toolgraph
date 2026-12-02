Converted by `bench_adapters.py nestful` from NESTFUL (github.com/IBM/NESTFUL; Hugging Face ibm-research/nestful;
arXiv 2409.03797), Apache-2.0. All 1861 samples. Catalog = every tool any sample lists (4202 names; the math part
reuses ~20 arithmetic tools, the code part has mostly one-off tools). gold_edges.json: call B takes call A's output
($var) -> [B, A]. Requests usually spell out each step ("..., then swap the values"), and code-part tools are
composed ad hoc, so dependencies are mostly per request, not properties of the tools.
