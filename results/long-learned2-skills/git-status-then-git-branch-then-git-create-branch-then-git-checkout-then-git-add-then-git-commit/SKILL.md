---
name: git-status-then-git-branch-then-git-create-branch-then-git-checkout-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_status, then git_branch, then git_create_branch, then git_checkout, then git_add, then git_commit. Worked in 6 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-status-then-git-branch-then-git-create-branch-then-git-checkout-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_create_branch needs it: Verifies that the given repo_path is a valid, accessible Git repository before creating a new branch
2. `git.git_branch`: git.git_checkout needs it: Provides the list of existing branches so the `branch_name` argument can be validated before checkout.
3. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
4. `git.git_checkout`: ran before git.git_commit in every source run
5. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
6. `git.git_commit` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-11-git_branch-toolgraph, v2-qwen3.6-35b-a3b-34-git_branch-all, v2-qwen3.6-35b-a3b-58-git_branch-all

## Don't

- Don't call `git.git_create_branch` with the arguments used here: it failed with "Error executing tool git_create_branch: Cannot create branch 'feature': refs/heads/feature already exists" (v2-qwen3.6-35b-a3b-34-git_branch-all step 5).

## Source runs

- `v1-qwen3.6-35b-a3b-10-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-qwen3.6-35b-a3b-58-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-10-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-11-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-34-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-58-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
