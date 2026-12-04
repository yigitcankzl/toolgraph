---
name: list-allowed-directories-then-list-directory-then-get-current-time-then-list-tables-then-describe-table-then-write-query
description: "Use when a request needs write_query: run list_allowed_directories, then list_directory, then get_current_time, then list_tables, then describe_table, then write_query. Worked in 5 runs, e.g. Write the current date in Tokyo as a new note in the shop database."
---

# list-allowed-directories-then-list-directory-then-get-current-time-then-list-tables-then-describe-table-then-write-query

Distilled by Toolgraph's experience memory from 5 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
2. `filesystem.list_directory`: ran before sqlite.write_query in every source run
3. `time.get_current_time`: ran before sqlite.write_query in every source run
4. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
5. `sqlite.describe_table`: ran before sqlite.write_query in every source run
6. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-19-time_to_db-all, v2-gpt-oss-120b-43-time_to_db-all, v2-gpt-oss-120b-67-time_to_db-all

## Source runs

- `v1-gpt-oss-120b-19-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v1-gpt-oss-120b-43-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-gpt-oss-120b-19-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-gpt-oss-120b-43-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
- `v2-gpt-oss-120b-67-time_to_db-all`: Write the current date in Tokyo as a new note in the shop database.
