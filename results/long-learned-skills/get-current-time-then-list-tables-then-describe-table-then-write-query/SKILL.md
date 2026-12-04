---
name: get-current-time-then-list-tables-then-describe-table-then-write-query
description: "Use when a request needs write_query: run get_current_time, then list_tables, then describe_table, then write_query. Worked in 6 runs, e.g. Write the current date in Tokyo as a new note in the shop database."
---

# get-current-time-then-list-tables-then-describe-table-then-write-query

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `time.get_current_time`: ran before sqlite.write_query in every source run
2. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
3. `sqlite.describe_table`: ran before sqlite.write_query in every source run
4. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-19-time_to_db-all, v2-qwen3.6-35b-a3b-43-time_to_db-all, v2-qwen3.6-35b-a3b-67-time_to_db-all

## Source runs

- `v1-qwen3.6-35b-a3b-19-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-43-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-67-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-qwen3.6-35b-a3b-19-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-qwen3.6-35b-a3b-43-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-qwen3.6-35b-a3b-67-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
