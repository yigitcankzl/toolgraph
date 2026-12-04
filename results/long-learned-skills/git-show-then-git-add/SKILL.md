---
name: git-show-then-git-add
description: "Use when a request needs git_add: run git_show, then git_add. Worked in 2 runs, e.g. In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and c"
---

# git-show-then-git-add

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_show`: ran before git.git_add in every source run
2. `git.git_add` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-8-git_edit_commit-flat, v3-gpt-oss-120b-40-git_edit_commit-flat

## Don't

- Don't call `git.git_commit` with the arguments used here: it failed with "Error executing tool git_commit: No changes staged for commit. Use git_add to stage changes first; git_status shows what is currently staged." (v3-gpt-oss-120b-40-git_edit_commit-flat step 2).

## Source runs

- `v3-gpt-oss-120b-8-git_edit_commit-flat`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-gpt-oss-120b-40-git_edit_commit-flat`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
