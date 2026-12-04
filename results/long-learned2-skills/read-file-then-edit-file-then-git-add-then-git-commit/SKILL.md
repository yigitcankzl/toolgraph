---
name: read-file-then-edit-file-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run read_file, then edit_file, then git_add, then git_commit. Worked in 3 runs, e.g. In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and c"
---

# read-file-then-edit-file-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.read_file`: ran before git.git_commit in every source run
2. `filesystem.edit_file`: ran before git.git_commit in every source run
3. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
4. `git.git_commit` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-52-git_edit_commit-all, v3-qwen3.6-35b-a3b-60-git_edit_commit-all, v3-qwen3.6-35b-a3b-68-git_edit_commit-all

## Source runs

- `v3-qwen3.6-35b-a3b-52-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-qwen3.6-35b-a3b-60-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-qwen3.6-35b-a3b-68-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
