---
name: git-show-then-write-file
description: "Use when a request needs write_file: run git_show, then write_file. Worked in 6 runs, e.g. Write the names of the files changed in the latest commit of /tmp/tg-large/repo "
---

# git-show-then-write-file

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_show`: ran before filesystem.write_file in every source run
2. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-53-git_changed-all, v3-qwen3.6-35b-a3b-61-git_changed-all, v3-qwen3.6-35b-a3b-69-git_changed-all

## Don't

- Don't call `filesystem.write_file` with the arguments used here: it failed with "filesystem: Invalid tools/call request: [
  {
    "expected": "record",
    "code": "invalid_type",
    "path": [
      "params",
      "arguments"
    ],
    "message": "Invalid input: expected recor" (v3-qwen3.6-35b-a3b-27-git_changed-toolgraph step 1, v3-qwen3.6-35b-a3b-43-git_changed-toolgraph step 1).

## Source runs

- `v3-gpt-oss-120b-27-git_changed-toolgraph`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-27-git_changed-toolgraph`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-43-git_changed-toolgraph`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-53-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-61-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-69-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
