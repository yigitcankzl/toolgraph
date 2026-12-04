---
name: list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-write-query
description: "Use when a request needs write_query: run list_allowed_directories, then list_directory, then list_tables, then describe_table, then write_query. Worked in 8 runs, e.g. Add a product called 'Graph Mug' that costs 12.5 to the shop database."
---

# list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-write-query

Distilled by Toolgraph's experience memory from 8 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
2. `filesystem.list_directory`: ran before sqlite.write_query in every source run
3. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
4. `sqlite.describe_table`: ran before sqlite.write_query in every source run
5. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-49-sqlite_insert-all, v3-gpt-oss-120b-48-sqlite_update-all, v3-gpt-oss-120b-66-sqlite_stock-all

## Don't

- Don't call `filesystem.list_directory<|channel|>commentary` before `filesystem.list_directory`, `sqlite.list_tables`, `sqlite.describe_table`: it failed with "filesystem: Tool list_directory<|channel|>commentary not found" (v1-gpt-oss-120b-49-sqlite_insert-all step 1, v2-gpt-oss-120b-1-sqlite_insert-all step 1, v2-gpt-oss-120b-25-sqlite_insert-all step 1, v2-gpt-oss-120b-49-sqlite_insert-all step 1).

## Source runs

- `v1-gpt-oss-120b-1-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-25-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-49-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-1-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-25-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-49-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v3-gpt-oss-120b-48-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-gpt-oss-120b-66-sqlite_stock-all`: Add a stock column to the products in the shop database and set it to 10 for every product.
