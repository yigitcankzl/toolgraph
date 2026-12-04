---
name: list-allowed-directories-then-list-directory-then-list-tables-then-read-query-then-write-file
description: "Use when a request needs write_file: run list_allowed_directories, then list_directory, then list_tables, then read_query, then write_file. Worked in 4 runs, e.g. Write how many products are in the shop database to /tmp/tg-large/count.txt."
---

# list-allowed-directories-then-list-directory-then-list-tables-then-read-query-then-write-file

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
2. `filesystem.list_directory`: ran before filesystem.write_file in every source run
3. `sqlite.list_tables`: ran before filesystem.write_file in every source run
4. `sqlite.read_query`: ran before filesystem.write_file in every source run
5. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-57-sqlite_count-all, v3-gpt-oss-120b-65-sqlite_count-all, v3-qwen3.6-35b-a3b-35-sqlite_count-toolgraph

## Don't

- Don't call `filesystem.write_file` with the arguments used here: it failed with "filesystem: Invalid tools/call request: [
  {
    "expected": "record",
    "code": "invalid_type",
    "path": [
      "params",
      "arguments"
    ],
    "message": "Invalid input: expected recor" (v3-qwen3.6-35b-a3b-35-sqlite_count-toolgraph step 4).

## Source runs

- `v3-gpt-oss-120b-49-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-gpt-oss-120b-57-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-gpt-oss-120b-65-sqlite_count-all`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
- `v3-qwen3.6-35b-a3b-35-sqlite_count-toolgraph`: Write how many products are in the shop database to /tmp/tg-large/count.txt.
