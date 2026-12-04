---
name: search-nodes-then-append-insight
description: "Use when a request needs append_insight: run search_nodes, then append_insight. Worked in 2 runs, e.g. Add every product in the shop database as an entity of type 'product' in the mem"
---

# search-nodes-then-append-insight

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.search_nodes`: ran before sqlite.append_insight in every source run
2. `sqlite.append_insight` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-6-memory_from_db-flat, v3-qwen3.6-35b-a3b-22-memory_from_db-flat

## Source runs

- `v3-qwen3.6-35b-a3b-6-memory_from_db-flat`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-qwen3.6-35b-a3b-22-memory_from_db-flat`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
