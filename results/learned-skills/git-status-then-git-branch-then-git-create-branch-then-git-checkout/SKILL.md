---
name: git-status-then-git-branch-then-git-create-branch-then-git-checkout
description: "Use when you need to create and switch to a new Git branch in a local repository."
---

# git-status-then-git-branch-then-git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 2 successful runs (status: candidate). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_create_branch needs it: Confirms that the target directory is a Git repository (and optionally that HEAD is not detached) before creating a new branch.
2. `git.git_branch`: git.git_create_branch needs it: Reads the current set of branches to ensure the new branch name does not already exist.
3. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 466185-1796319030)
4. `git.git_checkout` (main tool): the main tool: the call that did the task in runs 463134-1796318858, 464951-1796318992

## Source runs

- `463134-1796318858`: Create and checkout a new git branch named feature-b in repository /tmp/tg-skilldemo
- `464951-1796318992`: Create and checkout a new git branch named feature-a in the repository at /tmp/tg-skilldemo
