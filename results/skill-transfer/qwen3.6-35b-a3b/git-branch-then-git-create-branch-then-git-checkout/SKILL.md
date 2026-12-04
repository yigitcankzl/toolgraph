---
name: git-branch-then-git-create-branch-then-git-checkout
description: "Use when a request needs git_checkout: run git_branch, then git_create_branch, then git_checkout. Worked in 4 runs, e.g. Switch the git repository in /tmp/tg-skilltransfer to a new branch named feature"
---

# git-branch-then-git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_branch`: git.git_create_branch needs it: Reads the current set of branches to ensure the new branch name does not already exist.
2. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 1433148-1796394740)
3. `git.git_checkout` (main tool): the main tool: the call that did the task in runs 1434112-1796394764, 1434522-1796394784, 1434843-1796394801

## Don't

- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'feature-a' did not resolve to an object" (1433148-1796394740 step 1).

## Source runs

- `1433148-1796394740`: Switch the git repository in /tmp/tg-skilltransfer to a new branch named feature-a.
- `1434112-1796394764`: Switch the git repository in /tmp/tg-skilltransfer to a new branch named feature-b.
- `1434522-1796394784`: Switch the git repository in /tmp/tg-skilltransfer to a new branch named feature-c.
- `1434843-1796394801`: Switch the git repository in /tmp/tg-skilltransfer to a new branch named feature-d.
