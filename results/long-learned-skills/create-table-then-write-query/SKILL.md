---
name: create-table-then-write-query
description: "Use when a request needs write_query: run create_table, then write_query. Worked in 12 runs, e.g. Add a product called 'Graph Mug' that costs 12.5 to the shop database."
---

# create-table-then-write-query

Distilled by Toolgraph's experience memory from 12 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.create_table`: sqlite.write_query needs it: The target table must exist before an INSERT/UPDATE/DELETE can succeed
2. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-0-sqlite_insert-flat, v2-qwen3.6-35b-a3b-24-sqlite_insert-flat, v2-qwen3.6-35b-a3b-48-sqlite_insert-flat

## Source runs

- `v1-gpt-oss-120b-0-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-24-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-48-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-qwen3.6-35b-a3b-0-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-qwen3.6-35b-a3b-24-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-qwen3.6-35b-a3b-48-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-0-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-24-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-48-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-0-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-24-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-48-sqlite_insert-flat`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
