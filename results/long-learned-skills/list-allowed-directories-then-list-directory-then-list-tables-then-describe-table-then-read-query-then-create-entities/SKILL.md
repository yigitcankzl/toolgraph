---
name: list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-read-query-then-create-entities
description: "Use when a request needs create_entities: run list_allowed_directories, then list_directory, then list_tables, then describe_table, then read_query, then create_entities. Worked in 3 runs, e.g. Add every product in the shop database as an entity of type 'product' in the mem"
---

# list-allowed-directories-then-list-directory-then-list-tables-then-describe-table-then-read-query-then-create-entities

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
2. `filesystem.list_directory`: ran before memory.create_entities in every source run
3. `sqlite.list_tables`: sqlite.describe_table needs it: Produces the table_name value needed by sqlite.describe_table
4. `sqlite.describe_table`: ran before memory.create_entities in every source run
5. `sqlite.read_query`: ran before memory.create_entities in every source run
6. `memory.create_entities` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-51-memory_from_db-all, v3-gpt-oss-120b-59-memory_from_db-all, v3-gpt-oss-120b-67-memory_from_db-all

## Source runs

- `v3-gpt-oss-120b-51-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-gpt-oss-120b-59-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
- `v3-gpt-oss-120b-67-memory_from_db-all`: Add every product in the shop database as an entity of type 'product' in the memory knowledge graph.
