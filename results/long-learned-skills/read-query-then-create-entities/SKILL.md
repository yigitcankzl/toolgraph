---
name: read-query-then-create-entities
description: "Use when a request needs create_entities: run read_query, then create_entities. Worked in 5 runs, e.g. Add every product in the shop database as an entity of type 'product' in the mem"
---

# read-query-then-create-entities

Distilled by Toolgraph's experience memory from 5 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.read_query`: ran before memory.create_entities in every source run
2. `memory.create_entities` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-39-memory_from_db-toolgraph, v3-qwen3.6-35b-a3b-7-memory_from_db-toolgraph, v3-qwen3.6-35b-a3b-23-memory_from_db-toolgraph

## Source runs

- `v3-gpt-oss-120b-7-memory_from_db-toolgraph`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-gpt-oss-120b-23-memory_from_db-toolgraph`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-gpt-oss-120b-39-memory_from_db-toolgraph`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-qwen3.6-35b-a3b-7-memory_from_db-toolgraph`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-qwen3.6-35b-a3b-23-memory_from_db-toolgraph`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
