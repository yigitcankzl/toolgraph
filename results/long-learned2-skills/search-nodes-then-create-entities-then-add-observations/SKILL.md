---
name: search-nodes-then-create-entities-then-add-observations
description: "Use when a request needs add_observations: run search_nodes, then create_entities, then add_observations. Worked in 4 runs, e.g. Add the observation 'reviews pull requests' to Grace in the memory knowledge gra"
---

# search-nodes-then-create-entities-then-add-observations

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.search_nodes`: memory.add_observations needs it: Validates that each entityName in observations exists and checks for duplicate observations before adding
2. `memory.create_entities`: memory.add_observations needs it: Creates the entities whose names are required by `memory.add_observations`
3. `memory.add_observations` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-5-memory_obs-toolgraph, v2-gpt-oss-120b-29-memory_obs-toolgraph, v2-gpt-oss-120b-53-memory_obs-toolgraph

## Source runs

- `v1-gpt-oss-120b-53-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-5-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-29-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-53-memory_obs-toolgraph`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
