---
name: git-status-then-list-allowed-directories-then-git-create-branch-then-git-checkout-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_status, then list_allowed_directories, then git_create_branch, then git_checkout, then git_add, then git_commit. Worked in 2 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-status-then-list-allowed-directories-then-git-create-branch-then-git-checkout-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_create_branch needs it: Verifies that the given repo_path is a valid, accessible Git repository before creating a new branch
2. `filesystem.list_allowed_directories`: ran before git.git_commit in every source run
3. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
4. `git.git_checkout`: ran before git.git_commit in every source run
5. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
6. `git.git_commit` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-35-git_branch-toolgraph, v2-qwen3.6-35b-a3b-59-git_branch-toolgraph

## Don't

- Don't call `git.git_checkout` with the arguments used here: it failed with "Error executing tool git_checkout: 1 validation error for checkoutArguments
branch_name
  Field required [type=missing, input_value={'repo_path': '/tmp/tg-la...o', 'branch': 'feature'}, input_type=dic" (v2-qwen3.6-35b-a3b-35-git_branch-toolgraph step 3, v2-qwen3.6-35b-a3b-59-git_branch-toolgraph step 3).

## Source runs

- `v2-qwen3.6-35b-a3b-35-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-qwen3.6-35b-a3b-59-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
