---
name: get-current-time-then-write-file
description: "Use when a request needs write_file: run get_current_time, then write_file. Worked in 15 runs, e.g. Write the current date and time in London to /tmp/tg-large/london.txt."
---

# get-current-time-then-write-file

Distilled by Toolgraph's experience memory from 15 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `time.get_current_time`: ran before filesystem.write_file in every source run
2. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-55-time_to_file-all, v3-qwen3.6-35b-a3b-63-time_to_file-all, v3-qwen3.6-35b-a3b-71-time_to_file-all

## Source runs

- `v3-gpt-oss-120b-14-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-30-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-46-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-55-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-63-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-gpt-oss-120b-71-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-14-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-15-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-30-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-31-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-46-time_to_file-flat`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-47-time_to_file-toolgraph`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-55-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-63-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
- `v3-qwen3.6-35b-a3b-71-time_to_file-all`: Write the current date and time in London to /tmp/tg-large/london.txt.
