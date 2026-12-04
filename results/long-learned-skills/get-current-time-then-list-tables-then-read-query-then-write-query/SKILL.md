---
name: get-current-time-then-list-tables-then-read-query-then-write-query
description: "Use when a request needs write_query: run get_current_time, then list_tables, then read_query, then write_query. Worked in 3 runs, e.g. Write the current date in Tokyo as a new note in the shop database."
---

# get-current-time-then-list-tables-then-read-query-then-write-query

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `time.get_current_time`: ran before sqlite.write_query in every source run
2. `sqlite.list_tables`: sqlite.write_query needs it: Read the list of existing tables to confirm the table referenced in the query
3. `sqlite.read_query`: sqlite.write_query needs it: Optionally fetch current rows to decide how to modify them
4. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-20-time_to_db-toolgraph, v2-qwen3.6-35b-a3b-44-time_to_db-toolgraph, v2-qwen3.6-35b-a3b-68-time_to_db-toolgraph

## Source runs

- `v2-qwen3.6-35b-a3b-20-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v2-qwen3.6-35b-a3b-44-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v2-qwen3.6-35b-a3b-68-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
