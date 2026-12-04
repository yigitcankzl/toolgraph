---
name: search-nodes-then-create-entities
description: "Use when a request needs create_entities: run search_nodes, then create_entities. Worked in 4 runs, e.g. Add the observation 'reviews pull requests' to Grace in the memory knowledge gra"
---

# search-nodes-then-create-entities

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.search_nodes`: ran before memory.create_entities in every source run
2. `memory.create_entities` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-5-memory_obs-toolgraph, v2-qwen3.6-35b-a3b-29-memory_obs-toolgraph, v2-qwen3.6-35b-a3b-53-memory_obs-toolgraph

## Don't

- Don't call `memory.create_entities` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool create_entities: entities: Invalid input: expected array, received string" (v1-qwen3.6-35b-a3b-53-memory_obs-toolgraph step 1, v1-qwen3.6-35b-a3b-53-memory_obs-toolgraph step 2).
- Don't call `memory.open_nodes` with the arguments used here: it failed with "Input validation error: Invalid arguments for tool open_nodes: names: Invalid input: expected array, received string" (v1-qwen3.6-35b-a3b-53-memory_obs-toolgraph step 3).

## Source runs

- `v1-qwen3.6-35b-a3b-53-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-qwen3.6-35b-a3b-5-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-qwen3.6-35b-a3b-29-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-qwen3.6-35b-a3b-53-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
