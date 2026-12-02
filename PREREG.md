# Pre-registration (2026-12-02, written before any retrieval run)

Claim: a tool-dependency graph that an LLM builds automatically from plain tool definitions, stored in Relate,
lets an agent retrieve the tools it needs (the main tool plus its prerequisites) far more completely than the
standard embedding top-k retrieval that MCP gateways use.

- Data: ToolLinkOS (Lumer et al. 2025, MIT): 573 tools, 1569 queries with gold tool sets.
- The graph builder sees only tool name, description and parameters. The dataset's `depends_on` labels are removed
  before building and never shown to it; queries are never shown to it.
- Embeddings: qwen3-embedding-8b for every arm. Builder LLM: gpt-oss-120b.
- Arms (each returns a ranked list of 10 tools):
  A. embedding top-10 of the query against tool name + description.
  B. auto graph: embedding top hits as seeds, then their DEPENDS_ON closure from the auto-built graph, filled to 10.
  C. gold graph (dataset labels), as the upper bound only, not part of the decision.
- Metrics over all 1569 queries: complete@10 (every gold tool is in the 10), recall@10.
- Go: B beats A by >= 15 points complete@10. Otherwise stop.
