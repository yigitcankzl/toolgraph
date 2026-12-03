# Notes for merging branch skills (delete this file after pasting)

## After the merge

- `serve.find_tools` / `plan_code` are unchanged for stores without `:Skill` nodes (checked: identical output on the
  24 site tasks for demo.rl and demo-gptoss.rl, without a key; `test_site.py` 24/24, `test_steps.py` ok).
- `contracts.GRAPH_TYPE` gained `Skill`, `REQUIRES`, `USES`, `GUIDED_BY`.
- Raw benchmark data lives in `data/skills/raw/` (git-ignored, `skills.py fetch` for SkillRet; SkillsBench files
  were fetched from raw.githubusercontent.com, see `skills.py skillsbench()` for the layout).
- `web/` (app.py page) does not draw skill entries yet (they have no `step`); the README text points at the MCP server.
- Product path on a skills store: the tool chain is the usual `find` (graph mode); skills come from `skills.find_all`
  (main pick over tools + skills, then DEPENDS_ON / USES / REQUIRES, no search fill). The REQUIRES edges over-link
  (e.g. brand-guidelines -> docx, pptx, canvas-design, theme-factory), which is what the skill benchmarks measure.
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

| SkillRet (arXiv 2605.05726), 6,006 skills, 600 held-out test queries | NDCG@10 | Recall@10 | Completeness@10 |
|---|---|---|---|
| Paper: Qwen3-Embedding-8B (whole corrected test set) | 63.6 | 70.3 | 54.1 |
| Paper: best off-the-shelf retriever, harrier-oss-v1-0.6b | 70.3 | 76.2 | 61.6 |
| Paper: their fine-tuned SkillRet-Embedding-8B | 86.4 | 93.3 | 88.1 |
| Embedding search (qwen3-embedding-8b, the paper's setup) | 63.1 | 70.5 | 54.5 |
| + LLM picks the main skill | 66.3 | 71.3 | 55.2 |
| + skill graph (REQUIRES, two hops) | 56.2 | 56.8 | 38.8 |
| **Toolgraph per-action mode** (one pick per action of the request) | **69.3** | **78.9** | **67.5** |

| SkillsBench, 44 held-out tasks (115 gold skills) among 6,201 skills | Recall@10 | Completeness@10 |
|---|---|---|
| Embedding search | 80.7 | 61.4 |
| Toolgraph per action + graph neighbours that embedding also ranks (chosen on dev) | 79.0 | 61.4 |
| + skill graph (REQUIRES, two hops) | 65.9 | 47.7 |

| Skills and tools together: 24 requests written and labelled by us, 43 tools + 18 skills | complete@10 | recall@10 |
|---|---|---|
| Embedding over tools and skills | 62.5% | 0.830 |
| Toolgraph, tools graph only | 70.8% | 0.868 |
| Toolgraph, one graph (DEPENDS_ON / USES / REQUIRES) | 70.8% | 0.872 |
| **Toolgraph, one graph + per action** | **87.5%** | **0.951** |

What this says, plainly: for skills, the per-action mode is what helps (SkillRet +13 Completeness@10 over embedding
search with the same off-the-shelf models, above the best off-the-shelf retriever in the paper but far below its
fine-tuned 8B model). The skill-to-skill graph built by the LLM hurts on both skill benchmarks: SkillRet and
SkillsBench requests name their needs, and REQUIRES edges (3.2 per skill) pull in skills they don't need; IBM's
study on SkillsBench found a small graph gain (+0.057 recall@10) with a different corpus and method. Where skills
meet tools, the one graph plus per-action picks finds every needed skill and tool in 21 of 24 requests, against 15
for embedding search; the set is small and ours, so treat it as a demo, not a benchmark. Numbers on 600-query test
samples; the paper's rows are on its whole test set. Protocol and every dev number: [PREREG.md](PREREG.md), "Skills".

`skills/demo-skills.rl` holds the demo's 43 tools and 18 Apache-2.0 skills from
[anthropics/skills](https://github.com/anthropics/skills) (`data/skills/anthropic/`); point the MCP server at it
(`serve.py servers.demo.json skills/demo-skills.rl`).
