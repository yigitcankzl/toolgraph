---
name: list-allowed-directories-then-git-status-then-list-tables-then-describe-table-then-read-query-then-create-directory-then-write-file-then-git-create-branch-then-git-add-then-git-commit-then-create-entities-then-create-relations
description: "Use when a request needs create_relations: run list_allowed_directories, then git_status, then list_tables, then describe_table, then read_query, then create_directory, then write_file, then git_create_branch, then git_add, then git_commit, then create_entities, then create_relations. Worked in 2 runs, e.g. In the shop database, find the products that sold fewer than 5 units last month."
---

# list-allowed-directories-then-git-status-then-list-tables-then-describe-table-then-read-query-then-create-directory-then-write-file-then-git-create-branch-then-git-add-then-git-commit-then-create-entities-then-create-relations

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.create_directory needs it: provides the set of allowed base directories so the 'path' argument can be validated against them
2. `git.git_status`: git.git_create_branch needs it: Verifies that the given repo_path is a valid, accessible Git repository before creating a new branch
3. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
4. `sqlite.describe_table`: ran before memory.create_relations in every source run
5. `sqlite.read_query`: ran before memory.create_relations in every source run
6. `filesystem.create_directory`: filesystem.write_file needs it: Ensures the parent directory of the target path exists before attempting to write the file
7. `filesystem.write_file`: ran before memory.create_relations in every source run
8. `git.git_create_branch`: ran before memory.create_relations in every source run
9. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
10. `git.git_commit`: ran before memory.create_relations in every source run
11. `memory.create_entities`: memory.create_relations needs it: Relations need existing entity names; this tool creates the entities referenced by the 'from' and 'to' fields.
12. `memory.create_relations` (main tool): the main tool: the call that did the task in runs long-qwen3.6-35b-a3b-2-restock-toolgraph, long-qwen3.6-35b-a3b-11-restock-toolgraph

## Don't

- Don't call `filesystem.make_directory` before `filesystem.create_directory`, `filesystem.write_file`, `git.git_create_branch`, `git.git_add`, `git.git_commit`, `memory.create_entities`: it failed with "filesystem: Tool make_directory not found" (long-qwen3.6-35b-a3b-2-restock-toolgraph step 12, long-qwen3.6-35b-a3b-11-restock-toolgraph step 11).
- Don't call `filesystem.write_file` before `filesystem.create_directory`: it failed with "Parent directory does not exist: /tmp/tg-large/repo/reports" (long-qwen3.6-35b-a3b-2-restock-toolgraph step 11).

## Source runs

- `long-qwen3.6-35b-a3b-2-restock-toolgraph`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
- `long-qwen3.6-35b-a3b-11-restock-toolgraph`: In the shop database, find the products that sold fewer than 5 units last month. Write a restock report listing them to /tmp/tg-large/repo/reports/restock.md, commit it in the git repo /tmp/tg-large/repo on a new branch named 'restock' (leave main as it is), and record each of those products with its supplier in the memory knowledge graph.
