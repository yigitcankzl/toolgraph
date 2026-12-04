---
name: list-allowed-directories-then-create-directory-then-copy-file
description: "Use when a request needs copy_file: run list_allowed_directories, then create_directory, then copy_file. Worked in 3 runs, e.g. Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md."
---

# list-allowed-directories-then-create-directory-then-copy-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.create_directory needs it: provides the set of allowed base directories so the 'path' argument can be validated against them
2. `filesystem.create_directory`: filesystem.copy_file needs it: Destination's parent directory must exist before copying the file
3. `filesystem.copy_file` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-13-fs_copy_nested-toolgraph, v3-gpt-oss-120b-29-fs_copy_nested-toolgraph, v3-gpt-oss-120b-45-fs_copy_nested-toolgraph

## Source runs

- `v3-gpt-oss-120b-13-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-29-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-gpt-oss-120b-45-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
