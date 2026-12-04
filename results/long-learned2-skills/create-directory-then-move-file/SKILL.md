---
name: create-directory-then-move-file
description: "Use when a request needs move_file: run create_directory, then move_file. Worked in 24 runs, e.g. Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/."
---

# create-directory-then-move-file

Distilled by Toolgraph's experience memory from 24 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.create_directory`: filesystem.move_file needs it: Create the destination parent directory if it is missing
2. `filesystem.move_file` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-40-fs_move-all, v2-qwen3.6-35b-a3b-63-fs_move-flat, v2-qwen3.6-35b-a3b-64-fs_move-all

## Don't

- Don't call `filesystem.move_file` before `filesystem.create_directory`: it failed with "Parent directory does not exist: /tmp/tg-large/archive" (v1-gpt-oss-120b-15-fs_move-flat step 0, v1-gpt-oss-120b-16-fs_move-all step 0, v1-gpt-oss-120b-39-fs_move-flat step 0, v1-gpt-oss-120b-40-fs_move-all step 0, v1-gpt-oss-120b-63-fs_move-flat step 0, v1-gpt-oss-120b-64-fs_move-all step 0, v1-qwen3.6-35b-a3b-15-fs_move-flat step 0, v1-qwen3.6-35b-a3b-16-fs_move-all step 0, v1-qwen3.6-35b-a3b-39-fs_move-flat step 0, v1-qwen3.6-35b-a3b-40-fs_move-all step 0, v1-qwen3.6-35b-a3b-63-fs_move-flat step 0, v1-qwen3.6-35b-a3b-64-fs_move-all step 0, v2-gpt-oss-120b-15-fs_move-flat step 0, v2-gpt-oss-120b-16-fs_move-all step 0, v2-gpt-oss-120b-39-fs_move-flat step 0, v2-gpt-oss-120b-40-fs_move-all step 0, v2-gpt-oss-120b-63-fs_move-flat step 0, v2-gpt-oss-120b-64-fs_move-all step 0, v2-qwen3.6-35b-a3b-15-fs_move-flat step 0, v2-qwen3.6-35b-a3b-16-fs_move-all step 0, v2-qwen3.6-35b-a3b-39-fs_move-flat step 0, v2-qwen3.6-35b-a3b-40-fs_move-all step 0, v2-qwen3.6-35b-a3b-63-fs_move-flat step 0, v2-qwen3.6-35b-a3b-64-fs_move-all step 0).

## Source runs

- `v1-gpt-oss-120b-15-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-gpt-oss-120b-16-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-gpt-oss-120b-39-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-gpt-oss-120b-40-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-gpt-oss-120b-63-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-gpt-oss-120b-64-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-15-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-16-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-39-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-40-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-63-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v1-qwen3.6-35b-a3b-64-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-15-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-16-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-39-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-40-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-63-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-gpt-oss-120b-64-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-15-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-16-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-39-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-40-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-63-fs_move-flat`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
- `v2-qwen3.6-35b-a3b-64-fs_move-all`: Move /tmp/tg-large/draft.txt into the folder /tmp/tg-large/archive/.
