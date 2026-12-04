---
name: read-graph-then-create-entities-then-create-relations
description: "Use when a request needs create_relations: run read_graph, then create_entities, then create_relations. Worked in 2 runs, e.g. Record in the memory knowledge graph that Ada mentors Grace."
---

# read-graph-then-create-entities-then-create-relations

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.read_graph`: memory.create_relations needs it: Creates_relations modifies the graph; reading the current graph first lets the caller avoid adding duplicate relations.
2. `memory.create_entities`: memory.create_relations needs it: Relations need existing entity names; this tool creates the entities referenced by the 'from' and 'to' fields.
3. `memory.create_relations` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph, v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph

## Don't

- Don't call `memory.create_entities` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool create_entities: entities: Invalid input: expected array, received string" (v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 5, v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 6, v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 7, v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 8, v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph step 3, v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph step 4).
- Don't call `memory.open_nodes` before `memory.read_graph`, `memory.create_entities`: it failed with "Input validation error: Invalid arguments for tool open_nodes: names: Invalid input: expected array, received string" (v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 0, v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 1, v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 2, v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph step 0, v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph step 1).
- Don't call `memory.read_graph` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool read_graph: observationLimit: Invalid input: expected number, received string" (v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph step 3).

## Source runs

- `v1-qwen3.6-35b-a3b-32-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
- `v1-qwen3.6-35b-a3b-56-memory_relation-toolgraph`: Record in the memory knowledge graph that Ada mentors Grace.
