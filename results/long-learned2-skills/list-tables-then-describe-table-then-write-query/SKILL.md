---
name: list-tables-then-describe-table-then-write-query
description: "Use when a request needs write_query: run list_tables, then describe_table, then write_query. Worked in 17 runs, e.g. Add a product called 'Graph Mug' that costs 12.5 to the shop database."
---

# list-tables-then-describe-table-then-write-query

Distilled by Toolgraph's experience memory from 17 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
2. `sqlite.describe_table`: ran before sqlite.write_query in every source run
3. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-58-sqlite_stock-all, v3-qwen3.6-35b-a3b-64-sqlite_update-all, v3-qwen3.6-35b-a3b-66-sqlite_stock-all

## Source runs

- `v1-qwen3.6-35b-a3b-25-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-25-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-49-sqlite_insert-all`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v3-gpt-oss-120b-4-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-gpt-oss-120b-20-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-gpt-oss-120b-21-sqlite_stock-toolgraph`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-gpt-oss-120b-36-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-gpt-oss-120b-37-sqlite_stock-toolgraph`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-4-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-5-sqlite_stock-toolgraph`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-20-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-36-sqlite_stock-flat`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-48-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-qwen3.6-35b-a3b-56-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-qwen3.6-35b-a3b-58-sqlite_stock-all`: Add a stock column to the products in the shop database and set it to 10 for every product.
- `v3-qwen3.6-35b-a3b-64-sqlite_update-all`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-qwen3.6-35b-a3b-66-sqlite_stock-all`: Add a stock column to the products in the shop database and set it to 10 for every product.
