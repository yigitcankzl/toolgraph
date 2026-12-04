---
name: list-tables-then-read-query-then-write-query
description: "Use when a request needs write_query: run list_tables, then read_query, then write_query. Worked in 21 runs, e.g. Add a product called 'Graph Mug' that costs 12.5 to the shop database."
---

# list-tables-then-read-query-then-write-query

Distilled by Toolgraph's experience memory from 21 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: sqlite.write_query needs it: Read the list of existing tables to confirm the table referenced in the query
2. `sqlite.read_query`: sqlite.write_query needs it: Optionally fetch current rows to decide how to modify them
3. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-17-sqlite_update-toolgraph, v3-gpt-oss-120b-33-sqlite_update-toolgraph, v3-qwen3.6-35b-a3b-21-sqlite_stock-toolgraph

## Source runs

- `v1-gpt-oss-120b-2-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-20-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v1-gpt-oss-120b-26-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-44-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v1-gpt-oss-120b-50-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-gpt-oss-120b-68-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-2-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-qwen3.6-35b-a3b-20-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-26-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v1-qwen3.6-35b-a3b-44-time_to_db-toolgraph`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-50-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-2-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-26-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-gpt-oss-120b-50-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-2-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-26-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v2-qwen3.6-35b-a3b-50-sqlite_insert-toolgraph`: Add a product called 'Graph Mug' that costs 12.5 to the shop database.
- `v3-gpt-oss-120b-1-sqlite_update-toolgraph`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-gpt-oss-120b-17-sqlite_update-toolgraph`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-gpt-oss-120b-33-sqlite_update-toolgraph`: Change the price of the Node Notebook to 8.5 in the shop database.
- `v3-qwen3.6-35b-a3b-21-sqlite_stock-toolgraph`: Add a stock column to the products in the shop database and set it to 10 for every product.
