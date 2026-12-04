---
name: search-nodes-then-create-entities-then-create-relations
description: "Use when a request needs create_relations: run search_nodes, then create_entities, then create_relations. Worked in 13 runs, e.g. Record in the memory knowledge graph that Ada mentors Grace."
---

# search-nodes-then-create-entities-then-create-relations

Distilled by Toolgraph's experience memory from 13 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.search_nodes`: ran before memory.create_relations in every source run
2. `memory.create_entities`: memory.create_relations needs it: Relations need existing entity names; this tool creates the entities referenced by the 'from' and 'to' fields.
3. `memory.create_relations` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-31-memory_relation-all, v2-qwen3.6-35b-a3b-54-memory_relation-flat, v2-qwen3.6-35b-a3b-55-memory_relation-all

## Source runs

- `v1-gpt-oss-120b-6-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-6-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-7-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-30-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-31-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-54-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-55-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-6-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-7-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-30-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-31-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-54-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-55-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
