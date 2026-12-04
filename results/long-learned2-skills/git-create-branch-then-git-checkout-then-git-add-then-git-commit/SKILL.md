---
name: git-create-branch-then-git-checkout-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_create_branch, then git_checkout, then git_add, then git_commit. Worked in 5 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-create-branch-then-git-checkout-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 5 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
2. `git.git_checkout`: ran before git.git_commit in every source run
3. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
4. `git.git_commit` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-57-git_branch-flat, v2-qwen3.6-35b-a3b-9-git_branch-flat, v2-qwen3.6-35b-a3b-33-git_branch-flat

## Source runs

- `v1-qwen3.6-35b-a3b-9-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-qwen3.6-35b-a3b-33-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-qwen3.6-35b-a3b-57-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-9-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-33-git_branch-flat`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
