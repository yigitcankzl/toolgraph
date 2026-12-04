---
name: git-create-branch-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_create_branch, then git_add, then git_commit. Worked in 6 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-create-branch-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_create_branch`: ran before git.git_commit in every source run
2. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
3. `git.git_commit` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-9-git_branch-flat, v2-gpt-oss-120b-33-git_branch-flat, v2-gpt-oss-120b-57-git_branch-flat

## Source runs

- `v1-gpt-oss-120b-9-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-gpt-oss-120b-33-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-gpt-oss-120b-57-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-9-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-33-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-57-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
