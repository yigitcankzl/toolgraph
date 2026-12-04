---
name: list-allowed-directories-then-list-tables-then-read-query-then-write-query
description: "Use when a request needs write_query: run list_allowed_directories, then list_tables, then read_query, then write_query. Worked in 2 runs, e.g. Change the price of the Node Notebook to 8.5 in the shop database."
---

# list-allowed-directories-then-list-tables-then-read-query-then-write-query

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: ran before sqlite.write_query in every source run
2. `sqlite.list_tables`: sqlite.write_query needs it: Read the list of existing tables to confirm the table referenced in the query
3. `sqlite.read_query`: sqlite.write_query needs it: Optionally fetch current rows to decide how to modify them
4. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-1-sqlite_update-toolgraph, v3-qwen3.6-35b-a3b-33-sqlite_update-toolgraph

## Source runs

- `v3-qwen3.6-35b-a3b-1-sqlite_update-toolgraph`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-qwen3.6-35b-a3b-33-sqlite_update-toolgraph`: Change the price of the Node Notebook to 8.5 in the shop database.
