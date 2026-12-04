---
name: git-create-branch-then-git-checkout
description: "Use when a request needs git_checkout: run git_create_branch, then git_checkout. Worked in 3 runs, e.g. In the shop database, find the products that sold fewer than 5 units last month."
---

# git-create-branch-then-git-checkout

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-5-acme-toolgraph, long-qwen3.6-35b-a3b-10-restock-flat)
2. `git.git_checkout` (main tool): the main tool: the call that did the task in runs long-qwen3.6-35b-a3b-0-restock-flat, long-qwen3.6-35b-a3b-6-restock-flat, long-qwen3.6-35b-a3b-10-restock-flat

## Don't

- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Error executing tool git_checkout: Ref 'restock' did not resolve to an object" (long-qwen3.6-35b-a3b-0-restock-flat step 0, long-qwen3.6-35b-a3b-10-restock-flat step 0).
- Don't call `memory.add_observations` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool add_observations: observations: Invalid input: expected array, received string" (long-qwen3.6-35b-a3b-0-restock-flat step 3, long-qwen3.6-35b-a3b-0-restock-flat step 4, long-qwen3.6-35b-a3b-0-restock-flat step 5, long-qwen3.6-35b-a3b-10-restock-flat step 3, long-qwen3.6-35b-a3b-10-restock-flat step 4, long-qwen3.6-35b-a3b-10-restock-flat step 5).

## Source runs

- `long-qwen3.6-35b-a3b-0-restock-flat`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-qwen3.6-35b-a3b-6-restock-flat`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-qwen3.6-35b-a3b-10-restock-flat`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
