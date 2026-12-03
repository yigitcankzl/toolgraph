# Notes for merging branch memory2 (delete this file after pasting)

After the merge: nothing changes for stores without a memory store or without promoted edges (test_site 24/24,
test_steps, serve and memory self-checks pass). serve.py now opens the memory store and a read-only copy of the graph
on owner threads (`memory.Owned`): Relate connections are thread-affine, and on main `run_code` with the memory on
failed when a program called a tool from a thread.

## README text (append to "Experience memory: the graph learns from failed calls")

**Replay: one run is enough when the sandbox agrees.** After a fail -> fix in a run, the MCP server replays the pair in
throwaway sandboxes of the same servers on a background thread (fresh directory, fresh git repository with one commit,
empty memory file; filesystem, git, memory and time only, never fetch, and never with a path outside the sandbox): T
alone must fail, and X then T must succeed. A verified edge is promoted after one run; a replay that refutes it counts
as a contradiction; pairs that can't be replayed keep the 2-run rule. On the real servers (6 checks):
`add_observations` needs `create_entities` verified, needs `search_nodes` refuted, `write_file` needs
`create_directory` verified, `git_checkout` needs `git_create_branch` verified, a path outside the sandbox and a
`fetch` call not checked. Each replay takes 2-3 s.

**The error message points to the fix.** A failed call's error words are matched against same-server tools that create
what it mentions (a creating verb plus the word) or return it as a `PRODUCES` type, and the hint names them:

```
Entity with name Ada not found
Toolgraph: ... The error points to: memory.create_entities (creates entity); memory.open_nodes (returns entitynames);
memory.search_nodes (returns entitynames).
```

These tools are also replay candidates when the agent never retries the failed call. In the first trial, qwen answered
a failed `add_observations` by putting the observation into `create_entities`, so nothing was learned; now the replay
checks `create_entities` then `add_observations` and the edge is verified in that same run.

**Alternatives.** When T fails, is never retried successfully, and a tool its error pointed to then succeeds, the memory
stores `(T)-[:ALTERNATIVE]->(S)`; after 2 runs the recovery hint and `find_tools` mention it ("in earlier runs, when
this failed, the task was done with S").

**Review, then accept.** `memory.py review <store>` lists learned edges (support, contradictions, runs, verified,
promoted) and alternatives; `memory.py accept <store> <tool> <prereq>` writes the edge into the authored graph as
`DEPENDS_ON {kind: 'learned', reason: "learned: ... failed until ... ran (runs ...; verified by replay)"}`. Only by
that command, never automatically.

**Second learning-curve trial** (`memory_eval2.py`, pre-registered in PREREG.md). The setup is the same as the first
trial, now with replay, error hints and alternatives. The error hints come from the graph, so both arms get them.
Errors / turns / prompt tokens per task, at the 3rd-4th time a family appears:

| | memory on | memory off |
|---|---|---|
| gpt-oss-120b | **0.28 / 6.3 / 8,540** (done 18/18) | 0.50 / 7.2 / 9,992 (16/18) |
| qwen3.6-35b-a3b | 1.06 / 6.3 / 9,635 | 0.78 / 7.1 / 10,345 |

- **Learning:** `add_observations -> create_entities` is now learned in all 6 streams; the first trial learned it in
  none, because the agent never retried. Over the 6 streams, 1.5 of the 3 true edges are recovered per stream (first
  trial: 0.5).
- **Not claimed.** The pre-registered rule asked for fewer errors on both models and precision of at least 0.9. qwen's
  errors went up and precision is 0.75. The extra promoted edge, `list_directory -> create_directory`, was verified by
  replay: listing a directory that doesn't exist fails. It is true for those arguments but is not one of the labelled
  edges.
- **Two causes, found after scoring:**
  - A sandbox-path bug kept qwen's file and git replays from running. It is now fixed. Re-running just those replays
    verifies the git and `write_file` edges and refutes `git_status` / `git_branch`.
  - With the memory on, qwen sometimes calls a tool by its own name instead of through `call_tool` (10 times vs 0).
    Without those calls its errors are 0.50 on vs 0.78 off (descriptive only).
