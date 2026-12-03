# Notes for merging branch contracts2 (delete this file after pasting)

## After the merge

1. Re-run on the final demo store(s), since the .rl files were left untouched on this branch to avoid binary conflicts:
   `contracts.py enrich demo.rl` (adds FITS and Type.json), `contracts.py risk demo.rl servers.demo.json`
   (needs the git server's sandbox repo to exist, or git tools fall back to the name rule).
2. `test_steps.py` has a new case (same-state tools); `serve.py` self-checks at startup cover checked_call and check_plan.
3. site/find.js computes steps on its own and does not have the same-state rule. README's WASM step-parity claim
   (197 ToolLinkOS requests) should be re-checked; the rule changes steps in 9 of 200 ToolLinkOS dev plans
   (`set_airplane_mode_status` + `set_wifi_status`), none of the demo plans.

## README text (for "How it uses Relate", after the contracts table)

Types that fit each other are linked: `(:Type)-[:FITS]-(:Type)` when one input name's words contain the other's,
including its head word, and the JSON types agree (`path` ~ `repo_path`, `paths` ~ `path`, not `source` ~
`source_branch`). `next` follows one FITS hop, so `search_files` (returns paths) now also reaches the git tools'
`repo_path`. 9 FITS pairs on the demo graph, 84 on ToolLinkOS's 279 input names. One known false friend: `names`
(memory entity names) ~ `branch_name`.

**More queries** (`contracts.py <cmd> <store>`, no API key):

| Command | What it answers | On the demo graph / ToolLinkOS (o5e) |
|---|---|---|
| `audit` | edges another two-hop path already implies; calls saved because branches of a plan share prerequisites (diamonds); tools that change the same state put in one parallel step | demo: 19 implied edges; 12 demo plans would make 49 calls if each branch ran its own prerequisites, sharing saves 12. ToolLinkOS: 690 implied edges; 200 dev plans: 2237 vs 517 saved; 9 plans ran `set_airplane_mode_status` and `set_wifi_status` in the same step, now fixed |
| `risk [servers.json]` | which tools change state: MCP annotations (`readOnlyHint`, `destructiveHint`) from the live servers, else a name rule | demo: 18 of 43 change state, 6 destructive; the name rule agrees with the annotations on 28 of 29. ToolLinkOS: 152 of 573 |
| `blast <tool>` | what depends on a tool, i.e. what breaks if it fails or is removed | `list_allowed_directories`: 13 tools (8 through required edges); ToolLinkOS `get_wifi_status`: 516 |
| `hot [min]` | chains that recur in the call log (written by `mine`): candidates to fuse into one tool | from your call log |
| `author [log]` | hubs, tools nothing needs (and, with a log, nothing called), tools with only optional prerequisites, cross-server edges | demo hubs: `list_allowed_directories` (13), `get_file_info` (8), `git_status` (8) |

**The graph in the call loop** (serve.py):

- **Recovery hint.** When a tool fails, `call_tool` adds what the graph says it needs first, and which of those have
  not run in this session. On the real memory server, with an empty memory:
  ```
  Entity with name Ada not found
  Toolgraph: memory.add_observations failed. It needs first: memory.create_entities (Entities must exist before
  observations can be added; this tool creates the needed entity records.) [not called yet]; memory.read_graph (...)
  [optional] [not called yet]
  ```
- **Precondition gate.** A call whose required prerequisites have not run gets a warning; with `TOOLGRAPH_GATE=block`
  it is refused (`Toolgraph: not called. memory.add_observations needs first: memory.create_entities.`).
- **Plan check before run_code.** The program's `call(...)` order is read with `ast` and checked against the graph
  before it runs; the reply carries `plan_warnings`, e.g. `line 2: memory.add_observations is called before its
  prerequisite memory.create_entities (line 3)`. Toolgraph's own `plan_code` programs give 0 warnings on the 12 demo
  tasks (both demo graphs).
- **Changes state.** After `contracts.py risk`, `find_tools` marks such tools `changes_state` and `plan_code` adds a
  comment above them.
- **Parallel steps are safe.** Two tools that read the same state before changing it no longer share a step (the
  later name waits); no other plan changes.

`find_tools` takes about 3 ms per task on the demo graph without a key (full-text search, closure, steps), so plans
are not precomputed: with a key, the embedding call and the LLM's main-tool pick take far longer than the graph part.
