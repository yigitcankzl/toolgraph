---
name: create-directory-then-copy-file
description: "Use when a request needs copy_file: run create_directory, then copy_file. Worked in 12 runs, e.g. Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md."
---

# create-directory-then-copy-file

Distilled by Toolgraph's experience memory from 12 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.create_directory`: filesystem.copy_file needs it: Destination's parent directory must exist before copying the file
2. `filesystem.copy_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-54-fs_copy_nested-all, v3-qwen3.6-35b-a3b-62-fs_copy_nested-all, v3-qwen3.6-35b-a3b-70-fs_copy_nested-all

## Don't

- Don't call `filesystem.copy_file` before `filesystem.create_directory`: it failed with "Parent directory does not exist: /tmp/tg-large/backup/2026" (v3-qwen3.6-35b-a3b-12-fs_copy_nested-flat step 0, v3-qwen3.6-35b-a3b-28-fs_copy_nested-flat step 0, v3-qwen3.6-35b-a3b-44-fs_copy_nested-flat step 0).
- Don't call `filesystem.list_directory` before `filesystem.create_directory`: it failed with "ENOENT: no such file or directory, scandir '/tmp/tg-large/backup'" (v3-qwen3.6-35b-a3b-54-fs_copy_nested-all step 0, v3-qwen3.6-35b-a3b-62-fs_copy_nested-all step 0, v3-qwen3.6-35b-a3b-70-fs_copy_nested-all step 0).

## Source runs

- `v3-gpt-oss-120b-12-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-28-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-44-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-54-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-62-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-70-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-12-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-28-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-44-fs_copy_nested-flat`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-54-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-62-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-70-fs_copy_nested-all`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
