---
name: list-allowed-directories-then-get-file-info-then-create-directory-then-copy-file
description: "Use when a request needs copy_file: run list_allowed_directories, then get_file_info, then create_directory, then copy_file. Worked in 3 runs, e.g. Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md."
---

# list-allowed-directories-then-get-file-info-then-create-directory-then-copy-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.get_file_info needs it: Provides the list of allowed directories so the caller can validate that the 'path' argument is within an allowed location
2. `filesystem.get_file_info`: filesystem.copy_file needs it: Reads metadata of the newly created file to confirm the copy succeeded
3. `filesystem.create_directory`: filesystem.copy_file needs it: Destination's parent directory must exist before copying the file
4. `filesystem.copy_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-13-fs_copy_nested-toolgraph, v3-qwen3.6-35b-a3b-29-fs_copy_nested-toolgraph, v3-qwen3.6-35b-a3b-45-fs_copy_nested-toolgraph

## Don't

- Don't call `filesystem.list_directory` before `filesystem.create_directory`: it failed with "ENOENT: no such file or directory, scandir '/tmp/tg-large/backup'" (v3-qwen3.6-35b-a3b-13-fs_copy_nested-toolgraph step 2, v3-qwen3.6-35b-a3b-29-fs_copy_nested-toolgraph step 2, v3-qwen3.6-35b-a3b-45-fs_copy_nested-toolgraph step 2).

## Source runs

- `v3-qwen3.6-35b-a3b-13-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-29-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
- `v3-qwen3.6-35b-a3b-45-fs_copy_nested-toolgraph`: Copy /tmp/tg-large/repo/README.md to /tmp/tg-large/backup/2026/README.md.
