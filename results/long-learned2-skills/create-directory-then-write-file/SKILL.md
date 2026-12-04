---
name: create-directory-then-write-file
description: "Use when a request needs write_file: run create_directory, then write_file. Worked in 24 runs, e.g. Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md."
---

# create-directory-then-write-file

Distilled by Toolgraph's experience memory from 24 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.create_directory`: filesystem.write_file needs it: Ensures the parent directory of the target path exists before attempting to write the file
2. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-37-fs_nested-all, v2-qwen3.6-35b-a3b-60-fs_nested-flat, v2-qwen3.6-35b-a3b-61-fs_nested-all

## Source runs

- `v1-gpt-oss-120b-12-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-13-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-36-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-37-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-60-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-gpt-oss-120b-61-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-12-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-13-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-36-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-37-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-60-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v1-qwen3.6-35b-a3b-61-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-12-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-13-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-36-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-37-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-60-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-gpt-oss-120b-61-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-12-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-13-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-36-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-37-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-60-fs_nested-flat`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
- `v2-qwen3.6-35b-a3b-61-fs_nested-all`: Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md.
