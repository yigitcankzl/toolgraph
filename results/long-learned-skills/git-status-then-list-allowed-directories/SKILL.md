---
name: git-status-then-list-allowed-directories
description: "Use when a request needs list_allowed_directories: run git_status, then list_allowed_directories. Worked in 3 runs, e.g. In the shop database, find the products that sold fewer than 5 units last month."
---

# git-status-then-list-allowed-directories

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: ran before filesystem.list_allowed_directories in every source run
2. `filesystem.list_allowed_directories` (main tool): the main tool: the call that did the task in runs long-gpt-oss-120b-2-restock-toolgraph, long-gpt-oss-120b-8-restock-toolgraph, long-gpt-oss-120b-14-restock-toolgraph

## Source runs

- `long-gpt-oss-120b-2-restock-toolgraph`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-gpt-oss-120b-8-restock-toolgraph`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-gpt-oss-120b-14-restock-toolgraph`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
