---
name: list-allowed-directories-then-get-file-info-then-create-directory-then-move-file
description: "Use when a request needs move_file: run list_allowed_directories, then get_file_info, then create_directory, then move_file. Worked in 3 runs, e.g. Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/."
---

# list-allowed-directories-then-get-file-info-then-create-directory-then-move-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.get_file_info needs it: Provides the list of allowed directories so the caller can validate that the 'path' argument is within an allowed location
2. `filesystem.get_file_info`: filesystem.move_file needs it: Read metadata to confirm that the source exists and the destination does not yet exist
3. `filesystem.create_directory`: filesystem.move_file needs it: Create the destination parent directory if it is missing
4. `filesystem.move_file` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-17-fs_move-toolgraph, v2-qwen3.6-35b-a3b-41-fs_move-toolgraph, v2-qwen3.6-35b-a3b-65-fs_move-toolgraph

## Don't

- Don't call `filesystem.get_file_info` with the arguments used here: it failed with "ENOENT: no such file or directory, lstat '/tmp/tg-large/archive'" (v2-qwen3.6-35b-a3b-41-fs_move-toolgraph step 2).
- Don't call `filesystem.list_directory` before `filesystem.create_directory`: it failed with "ENOENT: no such file or directory, scandir '/tmp/tg-large/archive'" (v1-qwen3.6-35b-a3b-17-fs_move-toolgraph step 2, v2-qwen3.6-35b-a3b-65-fs_move-toolgraph step 2).

## Source runs

- `v1-qwen3.6-35b-a3b-17-fs_move-toolgraph`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-41-fs_move-toolgraph`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-65-fs_move-toolgraph`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
