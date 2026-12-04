---
name: git-log-then-git-show
description: "Use when a request needs git_show: run git_log, then git_show. Worked in 6 runs, e.g. Write the names of the files changed in the latest commit of /tmp/tg-large/repo "
---

# git-log-then-git-show

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_log`: ran before git.git_show in every source run
2. `git.git_show` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-10-git_changed-flat, v3-qwen3.6-35b-a3b-26-git_changed-flat, v3-qwen3.6-35b-a3b-42-git_changed-flat

## Source runs

- `v3-gpt-oss-120b-10-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-gpt-oss-120b-26-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-gpt-oss-120b-42-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-10-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-26-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
- `v3-qwen3.6-35b-a3b-42-git_changed-flat`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
