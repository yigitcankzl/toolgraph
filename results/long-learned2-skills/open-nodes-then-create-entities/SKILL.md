---
name: open-nodes-then-create-entities
description: "Use when a request needs create_entities: run open_nodes, then create_entities. Worked in 2 runs, e.g. Add the observation 'reviews pull requests' to Grace in the memory knowledge gra"
---

# open-nodes-then-create-entities

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.open_nodes`: ran before memory.create_entities in every source run
2. `memory.create_entities` (main tool): the main tool: the call that did the task in runs v1-qwen3.6-35b-a3b-5-memory_obs-toolgraph, v1-qwen3.6-35b-a3b-29-memory_obs-toolgraph

## Source runs

- `v1-qwen3.6-35b-a3b-5-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v1-qwen3.6-35b-a3b-29-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
