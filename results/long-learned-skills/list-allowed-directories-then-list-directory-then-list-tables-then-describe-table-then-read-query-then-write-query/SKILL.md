---
name: list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-read-query-then-write-query
description: "Use when a request needs write_query: run list_allowed_directories, then list_directory, then list_tables, then describe_table, then read_query, then write_query. Worked in 2 runs, e.g. Change the price of the Node Notebook to 8.5 in the shop database."
---

# list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-read-query-then-write-query

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
2. `filesystem.list_directory`: ran before sqlite.write_query in every source run
3. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
4. `sqlite.describe_table`: ran before sqlite.write_query in every source run
5. `sqlite.read_query`: sqlite.write_query needs it: Optionally fetch current rows to decide how to modify them
6. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-56-sqlite_update-all, v3-gpt-oss-120b-64-sqlite_update-all

## Source runs

- `v3-gpt-oss-120b-56-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-gpt-oss-120b-64-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
