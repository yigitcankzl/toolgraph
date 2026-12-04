---
name: create-entities-then-create-relations
description: "Use when a request needs create_relations: run create_entities, then create_relations. Worked in 17 runs, e.g. Record in the memory knowledge graph that Ada mentors Grace."
---

# create-entities-then-create-relations

Distilled by Toolgraph's experience memory from 17 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.create_entities`: memory.create_relations needs it: Relations need existing entity names; this tool creates the entities referenced by the 'from' and 'to' fields.
2. `memory.create_relations` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-54-memory_relation-flat, v2-gpt-oss-120b-55-memory_relation-all, v2-gpt-oss-120b-56-memory_relation-toolgraph

## Source runs

- `v1-gpt-oss-120b-7-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-8-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-30-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-31-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-32-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-54-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-55-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-gpt-oss-120b-56-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-6-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-7-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-8-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-30-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-31-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-32-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-54-memory_relation-flat`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-55-memory_relation-all`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-gpt-oss-120b-56-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
