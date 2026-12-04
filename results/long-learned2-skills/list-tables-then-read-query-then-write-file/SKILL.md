---
name: list-tables-then-read-query-then-write-file
description: "Use when a request needs write_file: run list_tables, then read_query, then write_file. Worked in 2 runs, e.g. Write how many products are in the shop database to /tmp/tg-large/count.txt."
---

# list-tables-then-read-query-then-write-file

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `sqlite.list_tables`: ran before filesystem.write_file in every source run
2. `sqlite.read_query`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-3-sqlite_count-toolgraph, v3-qwen3.6-35b-a3b-19-sqlite_count-toolgraph

## Source runs

- `v3-qwen3.6-35b-a3b-3-sqlite_count-toolgraph`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-qwen3.6-35b-a3b-19-sqlite_count-toolgraph`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
