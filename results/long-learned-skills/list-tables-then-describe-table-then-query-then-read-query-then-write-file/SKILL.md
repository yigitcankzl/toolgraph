---
name: list-tables-then-describe-table-then-query-then-read-query-then-write-file
description: "Use when a request needs write_file: run list_tables, then describe_table, then query, then read_query, then write_file. Worked in 3 runs, e.g. Write how many products are in the shop database to /tmp/tg-large/count.txt."
---

# list-tables-then-describe-table-then-query-then-read-query-then-write-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
2. `sqlite.describe_table`: ran before filesystem.write_file in every source run
3. `sqlite.query`: ran before filesystem.write_file in every source run
4. `sqlite.read_query`: ran before filesystem.write_file in every source run
5. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-49-sqlite_count-all, v3-qwen3.6-35b-a3b-57-sqlite_count-all, v3-qwen3.6-35b-a3b-65-sqlite_count-all

## Source runs

- `v3-qwen3.6-35b-a3b-49-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-qwen3.6-35b-a3b-57-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-qwen3.6-35b-a3b-65-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
