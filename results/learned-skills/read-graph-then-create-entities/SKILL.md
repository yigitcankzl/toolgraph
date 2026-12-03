---
name: read-graph-then-create-entities
description: "Use when you need to add a new attribute or observation to an existing entity in the memory knowledge graph."
---

# read-graph-then-create-entities

Distilled by Toolgraph's experience memory from 2 successful runs (status: candidate). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.read_graph`: ran before memory.create_entities in every source run
2. `memory.create_entities` (main tool): the main tool: the call that did the task in runs 464049-1796318941, 466013-1796319014

## Source runs

- `464049-1796318941`: Add observation 'grows tomatoes' to Dov in the memory knowledge graph
- `466013-1796319014`: Add the observation 'likes graphs' to Ada in the memory knowledge graph.
