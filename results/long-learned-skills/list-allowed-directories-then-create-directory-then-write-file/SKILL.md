---
name: list-allowed-directories-then-create-directory-then-write-file
description: "Use when a request needs write_file: run list_allowed_directories, then create_directory, then write_file. Worked in 12 runs, e.g. Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md."
---

# list-allowed-directories-then-create-directory-then-write-file

Distilled by Toolgraph's experience memory from 12 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.create_directory needs it: provides the set of allowed base directories so the 'path' argument can be validated against them
2. `filesystem.create_directory`: filesystem.write_file needs it: Ensures the parent directory of the target path exists before attempting to write the file
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-14-fs_nested-toolgraph, v2-qwen3.6-35b-a3b-38-fs_nested-toolgraph, v2-qwen3.6-35b-a3b-62-fs_nested-toolgraph

## Source runs

- `v1-gpt-oss-120b-14-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-38-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-62-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-14-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-38-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-62-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-14-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-38-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-62-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-14-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-38-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-62-fs_nested-toolgraph`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
