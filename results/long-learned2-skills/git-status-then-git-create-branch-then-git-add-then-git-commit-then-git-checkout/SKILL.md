---
name: git-status-then-git-create-branch-then-git-add-then-git-commit-then-git-checkout
description: "Use when a request needs git_checkout: run git_status, then git_create_branch, then git_add, then git_commit, then git_checkout. Worked in 7 runs, e.g. In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feat"
---

# git-status-then-git-create-branch-then-git-add-then-git-commit-then-git-checkout

Distilled by Toolgraph's experience memory from 7 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_create_branch needs it: Verifies that the given repo_path is a valid, accessible Git repository before creating a new branch
2. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
3. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
4. `git.git_commit`: ran before git.git_checkout in every source run
5. `git.git_checkout` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-10-git_branch-all, v2-gpt-oss-120b-34-git_branch-all, v2-gpt-oss-120b-58-git_branch-all

## Source runs

- `v1-gpt-oss-120b-10-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-gpt-oss-120b-34-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-gpt-oss-120b-58-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v1-gpt-oss-120b-59-git_branch-toolgraph`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-10-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-34-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
- `v2-gpt-oss-120b-58-git_branch-all`: In the git repo /tmp/tg-large/repo, commit notes.txt on a new branch named 'feature' with the message 'Add notes'. Leave main as it is.
