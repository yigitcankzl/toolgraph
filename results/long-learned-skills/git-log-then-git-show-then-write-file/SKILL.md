---
name: git-log-then-git-show-then-write-file
description: "Use when a request needs write_file: run git_log, then git_show, then write_file. Worked in 3 runs, e.g. Write the names of the files changed in the latest commit of /tmp/tg-large/repo "
---

# git-log-then-git-show-then-write-file

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_log`: ran before filesystem.write_file in every source run
2. `git.git_show`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-53-git_changed-all, v3-gpt-oss-120b-61-git_changed-all, v3-gpt-oss-120b-69-git_changed-all

## Source runs

- `v3-gpt-oss-120b-53-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-gpt-oss-120b-61-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-gpt-oss-120b-69-git_changed-all`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
