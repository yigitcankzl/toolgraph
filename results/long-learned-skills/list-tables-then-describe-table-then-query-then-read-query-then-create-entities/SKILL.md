---
name: list-tables-then-describe-table-then-query-then-read-query-then-create-entities
description: "Use when a request needs create_entities: run list_tables, then describe_table, then query, then read_query, then create_entities. Worked in 3 runs, e.g. Add every product in the shop database as an entity of type 'product' in the mem"
---

# list-tables-then-describe-table-then-query-then-read-query-then-create-entities

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
2. `sqlite.describe_table`: ran before memory.create_entities in every source run
3. `sqlite.query`: ran before memory.create_entities in every source run
4. `sqlite.read_query`: ran before memory.create_entities in every source run
5. `memory.create_entities` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-51-memory_from_db-all, v3-qwen3.6-35b-a3b-59-memory_from_db-all, v3-qwen3.6-35b-a3b-67-memory_from_db-all

## Source runs

- `v3-qwen3.6-35b-a3b-51-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-qwen3.6-35b-a3b-59-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-qwen3.6-35b-a3b-67-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
