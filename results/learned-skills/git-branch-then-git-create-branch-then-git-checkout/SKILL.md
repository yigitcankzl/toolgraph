---
name: git-branch-then-git-create-branch-then-git-checkout
description: "Use when you need to switch a Git repository to a specific branch, creating the branch if it doesn’t exist, by invoking branch creation before checkout."
---

# git-branch-then-git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 2 successful runs (status: candidate). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_branch`: git.git_create_branch needs it: Reads the current set of branches to ensure the new branch name does not already exist.
2. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 466185-1796319030)
3. `git.git_checkout` (main tool): the main tool: the call that did the task in runs 463771-1796318921, 466185-1796319030

## Don't

- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'feature-d' did not resolve to an object" (466185-1796319030 step 1).

## Source runs

- `463771-1796318921`: Switch the git repository in /tmp/tg-skilldemo to a new branch named feature-c.
- `466185-1796319030`: Switch the git repository in /tmp/tg-skilldemo to a new branch named feature-d, creating the branch if it does not exist.
