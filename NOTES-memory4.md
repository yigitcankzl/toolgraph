# memory4: successful chains become skills (merge notes)

## What changed

- `memory.py`: `GRAPH_TYPE` gained `Skill`, `USES {i, reason}`, `DISTILLED_FROM`, `AntiPattern`, `AVOIDS`,
  `GROUNDED_IN {i}`. New: `chains` (the rule), `message`, `skill_name`, `describe` (LLM sentence, template without a
  key), `distil`, `reasons`, `skills_of`, `skill_md`, `export_skill`, `accept_skill`, `_skillcheck` (runs from
  `_selfcheck`), CLI `skills`, `export-skill`, `accept-skill`.
- `memory.record`: a rewritten run keeps its `Run` node (deletes its `STEP` edges and `MERGE`s the node instead of
  `DETACH DELETE`), so `DISTILLED_FROM` / `GROUNDED_IN` edges survive. Old memory stores open unchanged (new labels only).
- `serve.py`: `LEARNED_SKILLS` query; `find_tools` also returns accepted learned skills (`status: 'accepted'`) whose
  last step is the request's main tool (only on stores that already have Skill nodes, so `demo.rl` is unchanged;
  checked: identical `find_tools` + `with_learned` output on the 12 demo tasks for `demo.rl` and
  `skills/demo-skills.rl`, with a key). `with_learned` now passes skill entries through (before, a store with skills
  plus a promoted learned edge raised KeyError on `role`/`needs`).
- `contracts.GRAPH_TYPE`: `Skill` gained `description`, `status`, `steps`; `USES` gained `i`.
- `skill_demo.py`, `results/skill-demo.json`, `results/learned-skills/*/SKILL.md`; PREREG and RESULTS sections; a
  paragraph in docs/details.md (Experience memory).

## README text (proposed, under the experience-memory bullet)

- **Successful chains become skills.** The memory also keeps what worked: a chain of calls that did a task in two or
  more runs becomes a skill candidate, `(:Skill)-[:USES {i}]->(:Tool)` with `DISTILLED_FROM` edges to its runs, and
  the failures on the way become anti-patterns `GROUNDED_IN` the run and step they came from. `memory.py export-skill`
  writes it as a SKILL.md; `memory.py accept-skill` puts it into the graph, and `find_tools` returns it next to the
  tools. On the real servers, 12 agent runs gave 4 candidates; every labelled prerequisite inside them comes first.

```markdown
## Steps
1. `git.git_branch`: git.git_create_branch needs it: Reads the current set of branches ...
2. `git.git_create_branch`: git.git_checkout needs it: learned: git.git_checkout failed until git.git_create_branch ran (runs 466185-1796319030)
3. `git.git_checkout` (main tool)
## Don't
- Don't call `git.git_checkout` before `git.git_create_branch`: it failed with "Ref 'feature-d' did not resolve to an object" (466185-1796319030 step 1).
```
