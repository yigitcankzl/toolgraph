---
name: git-branch-then-git-create-branch-then-git-checkout
description: "Use when a request needs git_checkout: run git_branch, then git_create_branch, then git_checkout. Worked in 3 runs, e.g. switch git repository in /tmp/tg-skilltransfer to a new branch named feature-a"
---

# git-branch-then-git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_branch`: git.git_create_branch needs it: Reads the current set of branches to ensure the new branch name does not already exist.
2. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 1437351-1796394947)
3. `git.git_checkout` (main tool): the main tool: the call that did the task in runs 1436097-1796394888, 1436814-1796394908, 1437351-1796394947

## Don't

- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'feature-d' did not resolve to an object" (1437351-1796394947 step 1).

## Source runs

- `1436097-1796394888`: switch git repository in /tmp/tg-skilltransfer to a new branch named feature-a
- `1436814-1796394908`: Create and checkout a new git branch named feature-b in repository at /tmp/tg-skilltransfer
- `1437351-1796394947`: switch git repository in /tmp/tg-skilltransfer to a new branch named feature-d
