---
name: list-allowed-directories-then-get-current-time-then-write-file
description: "Use when a request needs write_file: run list_allowed_directories, then get_current_time, then write_file. Worked in 3 runs, e.g. Write the current date and time in London to /tmp/tg-large/london.txt."
---

# list-allowed-directories-then-get-current-time-then-write-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.write_file needs it: Provides the list of allowed base directories so the given path can be validated against the server's access policy
2. `time.get_current_time`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-15-time_to_file-toolgraph, v3-gpt-oss-120b-31-time_to_file-toolgraph, v3-gpt-oss-120b-47-time_to_file-toolgraph

## Source runs

- `v3-gpt-oss-120b-15-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-31-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-47-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
