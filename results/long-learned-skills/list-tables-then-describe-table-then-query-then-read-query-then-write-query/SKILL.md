---
name: list-tables-then-describe-table-then-query-then-read-query-then-write-query
description: "Use when a request needs write_query: run list_tables, then describe_table, then query, then read_query, then write_query. Worked in 2 runs, e.g. Add a product called 'Graph Mug' that costs 12.5 to the shop database."
---

# list-tables-then-describe-table-then-query-then-read-query-then-write-query

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
2. `sqlite.describe_table`: ran before sqlite.write_query in every source run
3. `sqlite.query`: ran before sqlite.write_query in every source run
4. `sqlite.read_query`: sqlite.write_query needs it: Optionally fetch current rows to decide how to modify them
5. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-1-sqlite_insert-all, v2-qwen3.6-35b-a3b-1-sqlite_insert-all

## Source runs

- `v1-qwen3.6-35b-a3b-1-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-1-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
