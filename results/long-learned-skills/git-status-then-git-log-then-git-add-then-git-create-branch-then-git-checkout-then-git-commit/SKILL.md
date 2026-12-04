---
name: git-status-then-git-log-then-git-add-then-git-create-branch-then-git-checkout-then-git-commit
description: "Use when a request needs git_commit: run git_status, then git_log, then git_add, then git_create_branch, then git_checkout, then git_commit. Worked in 2 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-status-then-git-log-then-git-add-then-git-create-branch-then-git-checkout-then-git-commit

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_add needs it: Can be used after git_add to read the updated staging area (shows which files are now staged).
2. `git.git_log`: git.git_commit needs it: Reads the current commit history; not required but can be used to verify the latest commit before creating a new one
3. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
4. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
5. `git.git_checkout`: ran before git.git_commit in every source run
6. `git.git_commit` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-35-git_branch-toolgraph, v1-qwen3.6-35b-a3b-59-git_branch-toolgraph

## Don't

- Don't call `git.git_branch` before `git.git_create_branch`, `git.git_checkout`: it failed with "Error executing tool git_branch: 1 validation error for branchArguments
branch_type
  Field required [type=missing, input_value={'branch_name': 'feature'...': '/tmp/tg-large/repo'}, input_type=dict]" (v1-qwen3.6-35b-a3b-35-git_branch-toolgraph step 4, v1-qwen3.6-35b-a3b-35-git_branch-toolgraph step 5, v1-qwen3.6-35b-a3b-59-git_branch-toolgraph step 4, v1-qwen3.6-35b-a3b-59-git_branch-toolgraph step 5).
- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'feature' did not resolve to an object" (v1-qwen3.6-35b-a3b-35-git_branch-toolgraph step 3, v1-qwen3.6-35b-a3b-59-git_branch-toolgraph step 3, v1-qwen3.6-35b-a3b-59-git_branch-toolgraph step 6).

## Source runs

- `v1-qwen3.6-35b-a3b-35-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-qwen3.6-35b-a3b-59-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
