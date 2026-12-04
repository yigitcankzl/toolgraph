---
name: git-checkout-then-git-create-branch
description: "Use when a request needs git_create_branch: run git_checkout, then git_create_branch. Worked in 2 runs, e.g. In the shop database, find the products that sold fewer than 5 units last month."
---

# git-checkout-then-git-create-branch

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_checkout`: ran before git.git_create_branch in every source run
2. `git.git_create_branch` (main tool): the main tool: the call that did the task in runs long-gpt-oss-120b-6-restock-flat, long-gpt-oss-120b-12-restock-flat

## Source runs

- `long-gpt-oss-120b-6-restock-flat`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-gpt-oss-120b-12-restock-flat`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
