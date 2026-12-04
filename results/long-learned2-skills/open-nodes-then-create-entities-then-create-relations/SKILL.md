---
name: open-nodes-then-create-entities-then-create-relations
description: "Use when a request needs create_relations: run open_nodes, then create_entities, then create_relations. Worked in 4 runs, e.g. Record in the memory knowledge graph that Ada mentors Grace."
---

# open-nodes-then-create-entities-then-create-relations

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.open_nodes`: memory.create_relations needs it: Validates that the 'from' and 'to' entity names in each relation actually exist before creating them
2. `memory.create_entities`: memory.create_relations needs it: Relations need existing entity names; this tool creates the entities referenced by the 'from' and 'to' fields.
3. `memory.create_relations` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-8-memory_relation-toolgraph, v2-qwen3.6-35b-a3b-32-memory_relation-toolgraph, v2-qwen3.6-35b-a3b-56-memory_relation-toolgraph

## Don't

- Don't call `memory.open_nodes` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool open_nodes: names: Invalid input: expected array, received string" (v1-qwen3.6-35b-a3b-8-memory_relation-toolgraph step 0, v1-qwen3.6-35b-a3b-8-memory_relation-toolgraph step 1).

## Source runs

- `v1-qwen3.6-35b-a3b-8-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-8-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-32-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v2-qwen3.6-35b-a3b-56-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
