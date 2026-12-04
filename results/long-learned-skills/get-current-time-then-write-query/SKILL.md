---
name: get-current-time-then-write-query
description: "Use when a request needs write_query: run get_current_time, then write_query. Worked in 3 runs, e.g. Write the current date in Tokyo as a new note in the shop database."
---

# get-current-time-then-write-query

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `time.get_current_time`: ran before sqlite.write_query in every source run
2. `sqlite.write_query` (main tool): the main tool: the call that did the task in runs v1-gpt-oss-120b-42-time_to_db-flat, v1-gpt-oss-120b-66-time_to_db-flat, v1-qwen3.6-35b-a3b-42-time_to_db-flat

## Source runs

- `v1-gpt-oss-120b-42-time_to_db-flat`: Write the current date in Tokyo as a new note in the shop database.
- `v1-gpt-oss-120b-66-time_to_db-flat`: Write the current date in Tokyo as a new note in the shop database.
- `v1-qwen3.6-35b-a3b-42-time_to_db-flat`: Write the current date in Tokyo as a new note in the shop database.
