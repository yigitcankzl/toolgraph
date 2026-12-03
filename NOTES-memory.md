# Notes for merging branch memory (delete this file after pasting)

After the merge: `*.memory.rl` is git-ignored; serve.py opens `<store>.memory.rl` next to the store (created on first
use; `TOOLGRAPH_MEMORY=off` disables it). Nothing changes for stores without promoted learned edges.

## README text (a section after "The graph in the call loop")

## Experience memory: the graph learns from failed calls

The MCP server keeps a second Relate store next to the graph, `<store>.memory.rl` (git-ignored, so the committed graph
never changes in use). Every session is a run:

```
(:Run {id, seq, task, ok})-[:STEP {i, ok, error}]->(:Tool)
(dep:Tool)-[:LEARNED {support, contra, runs, valid_from, invalidated_at}]->(pre:Tool)
```

**Evidence.** Within a run, tool T fails, other tools run, and T then succeeds: the tools that ran without error in
between share one unit of credit for "T needs X first". **Contradiction:** a later run where T succeeds although X had
not run. A learned edge is **promoted** once it has credit from 2 runs and more support than contradictions. Promoted
edges join the authored ones: `find_tools` adds the prerequisite (marked `"source": "learned"`, with the run ids as
provenance) and recomputes the steps; the precondition gate warns before the call; the recovery hint cites them
(`memory.create_entities (learned: memory.add_observations failed until memory.create_entities ran (runs ...))`).
Edges are never deleted: when contradictions catch up, the edge gets `invalidated_at` (a run number) and stays as
history; later evidence starts a new edge. `memory.py show <store.rl>` lists them.

On the real memory server, starting from a graph without `add_observations -> create_entities`: two sessions in which
`add_observations` failed ("Entity with name Ada not found") until `create_entities` ran, and the third session's
`find_tools("add an observation to Zed")` returns `create_entities` (learned) at step 1, `add_observations` at step 2.

**Learning curve** (`memory_eval.py`, pre-registered in PREREG.md). Real demo servers; the graph is the gpt-oss demo
graph without two true prerequisites (`add_observations -> create_entities`, `write_file -> create_directory`; it never
had `git_checkout -> git_create_branch`). 12 tasks from 3 families in 3 shuffled orders, server state reset before each
task, memory kept; 120 runs. Errors / turns / prompt tokens per task:

| | 1st-2nd time a family appears | 3rd-4th time, memory on | 3rd-4th time, memory off |
|---|---|---|---|
| qwen3.6-35b-a3b | 1.11 / 7.4 / 11,109 | **0.72 / 6.3 / 8,844** | 1.06 / 7.1 / 10,296 |
| gpt-oss-120b | 0.67 / 6.5 / 7,519 | 0.67 / 6.8 / 8,497 | 0.67 / 6.8 / 8,497 |

All three promoted edges (one per qwen stream) are true: `git_checkout -> git_create_branch`; after it, qwen's new-branch
tasks stopped failing. gpt-oss learned nothing because it almost never makes the mistake (it puts the observation into
`create_entities`). The other two removed edges were not learned: qwen did the failed `add_observations` with
`create_entities` instead of retrying it (a substitute, which the rule rightly doesn't count), and `write_file` failed
and was fixed only once per stream, below the 2-run bar. The pre-registered rule asked for fewer errors on both models,
so the effect is not claimed; held-out families didn't change. Small, honest: it learns only what agents actually trip
over, and every learned edge so far was right.

**Where the idea comes from.** jexp/relate-ideas asks for this in three places: *Agent Trace Warehouse* (runs stored as
a graph and queried), *Tools as Graphs* (call-sequence edges mined from traces, with failure rates on the edges) and
*Graph-native agent memory* (corrections invalidate edges instead of deleting them). The closest published work is
FRESH (arXiv 2609.28003), a graph of tasks, tools, errors, preconditions and repairs mined offline by an LLM from
trajectories (τ-bench, AppWorld); ToolAtlas (arXiv 2607.11126) builds MCP tool memory by probing, without
prerequisite or ordering edges. Toolgraph's memory is online (it learns inside the MCP server from the calls it
forwards, no LLM involved), the learned edges are typed prerequisites with the runs that support them, and everything
sits in an embedded store next to the MCP server.
