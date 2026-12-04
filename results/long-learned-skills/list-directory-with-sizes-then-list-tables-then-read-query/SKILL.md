---
name: list-directory-with-sizes-then-list-tables-then-read-query
description: "Use when a request needs read_query: run list_directory_with_sizes, then list_tables, then read_query. Worked in 3 runs, e.g. Write how many products are in the shop database to /tmp/tg-large/count.txt."
---

# list-directory-with-sizes-then-list-tables-then-read-query

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_directory_with_sizes`: ran before sqlite.read_query in every source run
2. `sqlite.list_tables`: ran before sqlite.read_query in every source run
3. `sqlite.read_query` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-2-sqlite_count-flat, v3-gpt-oss-120b-18-sqlite_count-flat, v3-gpt-oss-120b-34-sqlite_count-flat

## Source runs

- `v3-gpt-oss-120b-2-sqlite_count-flat`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-gpt-oss-120b-18-sqlite_count-flat`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-gpt-oss-120b-34-sqlite_count-flat`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
