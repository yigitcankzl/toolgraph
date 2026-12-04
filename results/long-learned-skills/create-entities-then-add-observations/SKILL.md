---
name: create-entities-then-add-observations
description: "Use when a request needs add_observations: run create_entities, then add_observations. Worked in 6 runs, e.g. Add the observation 'reviews pull requests' to Grace in the memory knowledge gra"
---

# create-entities-then-add-observations

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `memory.create_entities`: memory.add_observations needs it: Creates the entities whose names are required by `memory.add_observations`
2. `memory.add_observations` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-4-memory_obs-all, v2-gpt-oss-120b-28-memory_obs-all, v2-gpt-oss-120b-52-memory_obs-all

## Don't

- Don't call `memory.add_observations` before `memory.create_entities`: it failed with "Entity with name Grace not found" (v1-gpt-oss-120b-4-memory_obs-all step 0, v1-gpt-oss-120b-28-memory_obs-all step 0, v1-gpt-oss-120b-52-memory_obs-all step 0, v2-gpt-oss-120b-4-memory_obs-all step 0, v2-gpt-oss-120b-28-memory_obs-all step 0, v2-gpt-oss-120b-52-memory_obs-all step 0).

## Source runs

- `v1-gpt-oss-120b-4-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v1-gpt-oss-120b-28-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v1-gpt-oss-120b-52-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-4-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-28-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
- `v2-gpt-oss-120b-52-memory_obs-all`: Add the observation 'reviews pull requests' to Grace in the memory knowledge graph.
