# Notes for merging branch skills (delete this file after pasting)

## After the merge

- `serve.find_tools` / `plan_code` are unchanged for stores without `:Skill` nodes (checked: identical output on the
  24 site tasks for demo.rl and demo-gptoss.rl, without a key; `test_site.py` 24/24, `test_steps.py` ok).
- `contracts.GRAPH_TYPE` gained `Skill`, `REQUIRES`, `USES`, `GUIDED_BY`.
- Raw benchmark data lives in `data/skills/raw/` (git-ignored, `skills.py fetch` for SkillRet; SkillsBench files
  were fetched from raw.githubusercontent.com, see `skills.py skillsbench()` for the layout).
- Vectors are cached as `.npy` in `cache/` (`emb-skillret-skills-full.npy` ~98 MB, queries ~72 MB).

## README text (new section after "Generalization")

## Skills in the same graph

Agent skills (SKILL.md files an agent loads on demand) have the tool problem: an agent sees hundreds of skill
descriptions, loads the one that sounds like the request, and misses what that skill relies on. Toolgraph puts skills
in the same Relate graph as tools:

```
(:Skill {name, description, path})-[:REQUIRES {reason}]->(:Skill)
(:Skill)-[:USES {reason}]->(:Tool)          the tools a skill's job needs (read its input, save its output)
(:Tool)-[:GUIDED_BY {reason}]->(:Skill)     a skill that explains how to call the tool (shown, not followed)
```

The same LLM builder reads each SKILL.md (name, description, the start of the body) and writes the edges; one
Cypher walk over `DEPENDS_ON|USES|REQUIRES` returns the main tool or skill with everything it needs. When a store has
skills, `find_tools` also returns them (name, why needed, path to the SKILL.md, which is loaded only when used), and
`plan_code` names them at the top of the program.

Measured on separate benchmarks (protocol in [PREREG.md](PREREG.md), "Skills"):

TBD tables

`skills/demo-skills.rl` holds the demo's 43 tools and 18 Apache-2.0 skills from
[anthropics/skills](https://github.com/anthropics/skills) (`data/skills/anthropic/`). `.venv/bin/python app.py
skills/demo-skills.rl`, or point the MCP server at it.
