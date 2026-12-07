# Toolgraph in detail

The README is the short version. This page has the graph model, every query, the call loop, experience memory,
code mode, the in-browser page, Neo4j Browser and the full setup. Numbers are in [RESULTS.md](../RESULTS.md).

## How it uses Relate

**Mode: embedded, single-file stores (`.rl`).** Relate runs inside the Python process (`relate-db`). There is no
server to start, and the MCP server and the web page open the store directly. Each graph is one file committed to
this repo, so judges can clone it and inspect the exact graph behind every number. In-memory mode would lose the
graph on exit, and a directory store adds nothing for a file this size.

**Graph model**

```
(:Tool {name, description, server, schema, emb, words})
   -[:DEPENDS_ON {kind, required, reason}]->
(:Tool)
```

`kind` is `parameter` (it produces a value the tool needs), `precondition` (a state that must hold), `state_read`
(the current value of what the tool changes) or `fix` (what to run when a check fails, e.g. `get_wifi_status ->
set_wifi_status`). `reason` is the builder's one-line explanation, shown to the agent.

**Only the servers the host runs.** A graph can describe more servers than one host starts (the 1,003-tool graph:
100 servers, 8 running in the test). serve.py sets `toolgraph.HOST_SERVERS` from its servers.json; the main-tool
search filters inside the index query (`YIELD node WITH node WHERE $s IS NULL OR node.server IN $s`) and the walk
keeps only paths whose every tool runs (`all(x IN nodes(p) WHERE x.server IN $s)`). The graph itself is unchanged.

`contracts.py` adds three more relations to a store (done for `demo.rl` and `demo-gptoss.rl`), and a graph type that
Relate enforces on every write (a `DEPENDS_ON` edge to a non-`Tool`, an edge without a kind or a reason, a `required` that
isn't a boolean, a second tool with the same name: all rejected):

```
(:Tool)-[:CONSUMES {required}]->(:Type {name})     each input in the tool's JSON Schema
(:Tool)-[:PRODUCES {via}]->(:Type)                 the LLM names, per parameter edge, the inputs whose value it returns
(:Tool)-[:CALLED_AFTER {n, ok}]->(:Tool)           mined from serve.py's call log (<store>.calls.jsonl) or agent runs
```

| Question | Query (`contracts.py <cmd> demo.rl ...`) | On `demo.rl` |
|---|---|---|
| What can use what this tool returns? | `next memory.search_nodes`: `(:Tool {name})-[:PRODUCES]->(v:Type)<-[:CONSUMES]-(t)` | `open_nodes` (names), `create_relations`, `delete_relations` (relations), `delete_entities` (entityNames), `delete_observations` (deletions) |
| Why does A need B? | `why git.git_commit git.git_add`: `SHORTEST 1 (a)-[:DEPENDS_ON]->+(b)` | "changes must be staged before a commit" |
| Is the graph sound? (CI gate, exit 1 on failure) | `check`: cycles that don't go through a `fix` edge, edges without a reason, a kind outside the known ones or two edges between the same pair (what the graph type can't say) | 0 of each (also on the ToolLinkOS graphs v5, f5e, o5e) |
| What did real use teach? | `learned`: tools called before a tool but not linked to it (not siblings in one plan), prerequisites never called first | from your own call log |

Mined from the agent-test records instead of real use, `learned` finds no missing edges (0 of 48 candidates seen
twice are in the benchmark's labels): those agents follow Toolgraph's own plan, so their order adds nothing new.
The call log is for real deployments, where agents also call tools no plan suggested. demo.rl and large.rl carry
`CALLED_AFTER` and `(:Chain)` mined from the real-server agent runs in `results/` (`contracts.py mine stores/demo.rl
results/demo-agent-*.jsonl results/memory-eval*.jsonl`: 51 edges, 32 chains from 1,056 calls; large.rl from the
126-tool runs: 130 edges, 63 chains from 1,096 calls; calls to names that are not tools are skipped). There `learned` flags `write_file` called after `fetch` in
18 runs with no edge between them: the "fetch a page and save it" tasks, two actions rather than a missing
prerequisite, which is the kind of judgement the review step is for. `check` does catch real
problems in other committed graphs: two-tool loops such as `get_user_settings <-> get_user_profile` (o5v4) and many
cycles in the TaskBench and NESTFUL graphs, where tools convert into each other. Retrieval works on them anyway, but
`find_tools` then gives one tool per step, so nothing runs in parallel.

**Skills in the same graph** (`skills.py`). Agent skills are nodes too:

```
(:Skill {name, description, path})-[:REQUIRES {reason}]->(:Skill)
(:Skill)-[:USES {reason}]->(:Tool)          the tools a skill's job needs (read its input, save its output)
(:Tool)-[:GUIDED_BY {reason}]->(:Skill)     a skill that explains how to call the tool (shown, not followed)
```

The same builder reads each SKILL.md and writes the edges. When a store has skills, `find_tools` also returns them
(name, why needed, the SKILL.md path, loaded only when used) and `plan_code` names them at the top of the program.
`skills/demo-skills.rl` holds the 43 demo tools and 18 Apache-2.0 skills from
[anthropics/skills](https://github.com/anthropics/skills): `serve.py catalogs/servers.demo.json skills/demo-skills.rl`.
Benchmarks: [RESULTS.md](../RESULTS.md#skills-in-the-same-graph-skillspy-prereg-skills).

Input types that fit each other are linked too: `(:Type)-[:FITS]-(:Type)` when one input name's words contain the
other's head word and the JSON types agree (`path` ~ `repo_path`, `paths` ~ `path`; not `source` ~ `source_branch`,
and a vague name such as `names` fits nothing longer). `next` follows one `FITS` hop. 7 pairs on the demo graph, 37
among ToolLinkOS's 279 input names.

**More queries** (`contracts.py <cmd> <store>`, no API key):

| Command | What it answers | On `demo.rl` / ToolLinkOS (o5e) |
|---|---|---|
| `audit` | edges another two-hop path already implies; calls saved because branches of a plan share prerequisites (diamonds); tools that change the same state put in one parallel step | demo: 33 implied edges; 12 demo plans would make 75 calls if each branch ran its own prerequisites, sharing saves 31. ToolLinkOS: 9 of 200 dev plans ran `set_airplane_mode_status` and `set_wifi_status` in the same step, now fixed (below) |
| `risk [servers.json]` | which tools change state: MCP annotations (`readOnlyHint`, `destructiveHint`) from the live servers, else a name rule | demo: 18 of 43 change state, 6 destructive; the name rule agrees with the annotations on 29 of 29. ToolLinkOS: 152 of 573 by the name rule (its stores have no server property, so the graph type stops `risk` writing marks there) |
| `blast <tool>` | what depends on a tool, i.e. what breaks if it fails or is removed | `list_allowed_directories`: 15 tools; ToolLinkOS `get_wifi_status`: 516 |
| `hot [min]` | chains that recur in the call log (stored as `(:Chain)` by `mine`): candidates to fuse into one tool | from your call log |
| `author [log]` | hubs, tools nothing needs (with a log, also never called), tools with only optional prerequisites, cross-server edges | demo hubs: `list_allowed_directories` (15), `list_directory` (10), `search_files` (10) |

**The graph in the call loop** (serve.py):

- **Recovery hint.** When a tool fails, `call_tool` adds what the graph says it needs first, and which of those have
  not run in this session. On the real memory server, with an empty memory:
  ```
  Entity with name Ada not found
  Toolgraph: memory.add_observations failed. It needs first: memory.create_entities (Entities must exist before
  observations can be added; ...) [not called yet]; memory.read_graph (...) [optional] [not called yet]
  ```
- **Precondition gate.** A call whose required prerequisites have not run gets a warning; with `TOOLGRAPH_GATE=block`
  it is refused (`Toolgraph: not called. memory.add_observations needs first: memory.create_entities.`).
- **Plan check before `run_code`.** The program's `call(...)` order is read with `ast` and checked against the graph
  before it runs; the reply carries `plan_warnings`, e.g. `line 2: memory.add_observations is called before its
  prerequisite memory.create_entities (line 3)`. Toolgraph's own `plan_code` programs give none on the demo tasks.
- **Changes state.** After `contracts.py risk`, `find_tools` marks such tools `changes_state` and `plan_code` adds a
  comment above them.
- **Safe parallel steps.** Two tools that read the same state before changing it no longer share a step (the later
  one waits). This changed 9 of 200 ToolLinkOS dev plans and no demo plan; retrieval scores don't use steps.

**Runtime pre-flight** (off by default; `TOOLGRAPH_PREFLIGHT=on`). Before forwarding a call, the server runs the
tool's required prerequisites that are read-only (`contracts.py risk`, else a strict read-verb name rule), take no
required input and haven't run yet in the session, and returns their results with the tool's result (`run_code`:
`toolgraph_ran_first`). Tools that change state or need arguments are never run for the agent. After the main tool
of the last plan succeeds, the reply names plan steps that never ran. It showed no gain on dev, because almost no
missing no-argument tool had a required edge from what the agent called
([RESULTS.md](../RESULTS.md#runtime-pre-flight-prereg-runtime-pre-flight-dev-only-not-claimed)).

`find_tools` takes a few ms per task on the demo graph without a key, so plans are not precomputed.

**Ranking settings live in the store.** `find_tools` ranks with `toolgraph.rank_tools`, the function the retrieval
numbers are measured with, and reads its settings from a `(:Meta)` node: which edges to follow (`plain`, `tier3` =
edges with 3+ builder votes first, `required_tail` = only required edges after the first hop), how many hops, and
whether to fill the remaining slots with the next search hits and their prerequisites. The ToolLinkOS stores carry
the settings they were scored with, so `reproduce.py` prints the README table through this code. `demo.rl` uses
`required_tail`, 2 hops, no fill: on a 43-tool catalog an optional prerequisite should not bring its own optional
ones. That setting was chosen by looking at the demo tasks, not measured on a benchmark.

**Raw Cypher for the agent, through Relate's own MCP server.** `relate serve -d stores/demo.rl --mcp stdio --read-only`
gives an MCP host `read_cypher` and `get_schema` on the same store, next to Toolgraph's `find_tools`, so an agent can
ask any of the questions above itself. `eval/relate_mcp.py` checks it: over Relate's MCP server, the chain for `git_commit` matches
the embedded store's walk, the `SHORTEST` "why" query returns the same reason, and a `CREATE` is refused.

**What Relate does here**

- **Hybrid retrieval in one store.** A vector index (`tool_emb`) finds the main tool, then a variable-length
  traversal, a quantified path pattern, returns its prerequisites (demo.rl's rule: every edge after the first is required):
  ```cypher
  MATCH p = (t:Tool {name: $n})-[:DEPENDS_ON]->(:Tool)(()-[r:DEPENDS_ON WHERE r.required]->()){0,1}(d:Tool) WHERE d <> t
  RETURN d.name, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC
  ```
- **The graph improves itself (builder v4).** One query combines vector search and the graph to propose missing
  edges: "what do the tools most similar to this one depend on that it doesn't?" The LLM keeps the candidates that
  apply. This pass alone added +3.5 points on the test split.
  ```cypher
  MATCH (t:Tool {name: $n}) MATCH (s:Tool) SEARCH s IN (VECTOR INDEX tool_emb FOR t.emb LIMIT 11) SCORE AS sim
  WITH t, s WHERE s <> t MATCH (s)-[:DEPENDS_ON]->(p:Tool) WHERE p <> t AND NOT (t)-[:DEPENDS_ON]->(p)
  RETURN p.name, count(s) AS votes ORDER BY votes DESC LIMIT 8
  ```
- **Full-text index** (`tool_text`) for search without an API key. Both indexes are read through the Cypher 25
  `SEARCH` clause (the `db.index.*.queryNodes` procedures are deprecated in Relate; tests/test_steps.py checks that no
  statement `find_tools` runs gets a deprecation notice from `EXPLAIN`).
- **Run order** for `find_tools` comes from a topological sort of the `DEPENDS_ON` edges among the returned tools.
- **The same graph in two more places:** Relate's WebAssembly build runs it in the browser (`site/`), and
  `relate serve` hands the committed `demo.rl` to Neo4j Browser over Bolt, read-only. Both are described below.

## Experience memory: the graph learns from failed calls

The MCP server keeps a second Relate store next to the graph, `<store>.memory.rl` (git-ignored, so the committed graph
never changes in use). Every session is a run:

```
(:Run {id, seq, task, ok})-[:STEP {i, ok, error, hint}]->(:Tool)      hint: tools a failed call's error points to
(:Run)-[:REPLAYED]->(:Replay {verdict})-[:OF]->(t:Tool), (:Replay)-[:NEEDS]->(x:Tool)   a sandbox replay of "t needs x"
(dep:Tool)-[:LEARNED {support, contra, runs, valid_from, invalidated_at, verified, accepted}]->(pre:Tool)
(t:Tool)-[:ALTERNATIVE {support, runs}]->(s:Tool)
```

Everything learned is derived from the runs by Cypher and rewritten in the same transaction as the run: one query
(`memory.RELEARN`) returns every learned edge's support, contradictions, runs, start, end and replay verdict, two
`UNWIND` writes apply them, and one more query rebuilds the alternatives; the graph type keys `Tool.name`, `Run.id` and `Skill.name`.

**Evidence.** Within a run, tool T fails, other tools run, and T then succeeds: the tools that ran without error in
between share one unit of credit for "T needs X first" (one Cypher query over the runs' `STEP {i, ok}` edges,
inside `memory.RELEARN`). **Contradiction:** a later run where T succeeds although X had
not run. A learned edge is **promoted** once it has credit from 2 runs and more support than contradictions. Promoted
edges join the authored ones: `find_tools` adds the prerequisite (marked `"source": "learned"`, with the run ids as
provenance) and recomputes the steps; the precondition gate warns before the call; the recovery hint cites them
(`memory.create_entities (learned: memory.add_observations failed until memory.create_entities ran (runs ...))`).
Edges are never deleted: when contradictions catch up, the edge gets `invalidated_at` (a run number) and stays as
history; later evidence starts a new edge. `memory.py show <store.rl>` lists them.

On the real memory server, starting from a graph without `add_observations -> create_entities`: two sessions in which
`add_observations` failed ("Entity with name Ada not found") until `create_entities` ran, and the third session's
`find_tools("add an observation to Zed")` returns `create_entities` (learned) at step 1, `add_observations` at step 2.

The two pre-registered learning-curve trials are in [RESULTS.md](../RESULTS.md#experience-memory-trials-memory_evalpy-memory_eval2py).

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

**What fails here.** A tool whose calls since its last success hold failures with one error class (the message with
quoted names, paths and numbers blanked, `memory.error_class`) in at least 2 runs becomes a proposed fact in the memory
store: `(:FailsHere {tool, error, count, runs, since, last, instead, status: 'proposed'})`, where `instead` is the first
tool that ran without error after its last failure in each of those runs. It is re-derived on every recorded run (a
later success drops a proposal). `memory.py review <store>` lists them; `memory.py accept-fact <store> <tool> [instead]`
(or `toolgraph memory accept-fact ...`) writes it into the authored graph as a store fact on the fix edge tool ->
instead (`instead_for: ['*']`, `instead_why: "failed here N times in M runs (<when>): <error>"`), the shape the Neo4j
store facts use, so `find_tools` marks the tool "not a step", puts the other tool in its place and a failed call names
it. Only by that command, never automatically. `tests/test_fails_here.py` (in `check.sh`) runs it over stdio with a fake
server whose tool always errors.

**Successful chains become skills.** The memory also keeps what worked: `memory.py skills <store>` distils every chain
of calls that did a task in at least 2 runs into a skill candidate in the memory store. The rule (`memory.chains`): a
run's main tool is its last successful call that changes state (`Tool.mutates`, else the name rule), and the run
counts if that tool does not fail again later; its chain is the distinct tools that ran without error before it, in the
order of their first success, then the main tool. Identical chains (same main tool, same prerequisites in the same
order) in 2+ runs become one candidate. The failed calls before the main tool in those runs become anti-patterns, each
grounded in the runs and steps it came from:

```
(:Skill {name, description, steps, status: 'candidate'})-[:USES {i, reason}]->(:Tool)
(:Skill)-[:DISTILLED_FROM]->(:Run)
(:Skill)-[:AVOIDS]->(:AntiPattern {tool, before, error})-[:GROUNDED_IN {i}]->(:Run)
```

Each step's reason comes from the graph: an authored `DEPENDS_ON` from a later step, else a `LEARNED` edge, else "ran
before the main tool in every source run". The description is one LLM sentence, or a template without a key.
`memory.py export-skill <store> <name> <dir>` writes a SKILL.md (front matter, steps with reasons, a Don't section from
the anti-patterns, the source runs); `memory.py accept-skill <store> <name> [dir]` writes it into the authored graph
as a `Skill` with `USES` edges, the same shape `skills.py` builds, so `find_tools` returns it; accepted learned skills
are also returned when their chain has the request's main tool, with their Don't lines as `avoid` (the failed call
and its real error). Only by that command, never automatically. On
the real servers, 12 agent runs gave 4 candidates, e.g. `list_allowed_directories -> create_directory -> write_file`
with "Don't call `list_directory` before `create_directory`" (ENOENT); the SKILL.md files are in
[results/learned-skills/](../results/learned-skills/), the run in [RESULTS.md](../RESULTS.md#successful-chains-become-skills-skill_demopy-prereg-successful-chains-become-skills-descriptive).
The idea follows William Lyon's "From Agent Memory to Portable Skills" (skills distilled from tool calls in reasoning
memory, claims grounded in their source, failures as anti-patterns).

**Where the idea comes from.** jexp/relate-ideas asks for this in three places: *Agent Trace Warehouse* (runs stored as
a graph and queried), *Tools as Graphs* (call-sequence edges mined from traces, with failure rates on the edges) and
*Graph-native agent memory* (corrections invalidate edges instead of deleting them). The closest published work is
FRESH (arXiv 2609.28003), a graph of tasks, tools, errors, preconditions and repairs mined offline by an LLM from
trajectories (τ-bench, AppWorld); ToolAtlas (arXiv 2607.11126) builds MCP tool memory by probing, without
prerequisite or ordering edges. Toolgraph's memory is online (it learns inside the MCP server from the calls it
forwards, no LLM involved), the learned edges are typed prerequisites with the runs that support them, and everything
sits in an embedded store next to the MCP server.

## Parallel steps and code mode

**Steps.** Each tool `find_tools` returns has a `step`: its level in the dependency subgraph. Tools with the same
step don't depend on each other, so the agent can call them at the same time; the main tool is always the last
step. A `fix` edge (`get_wifi_status -> set_wifi_status`) doesn't order anything: the fix gets its check's step and
an `only_if` field ("get_wifi_status reports a problem"), so the chain never starts with "turn Wi-Fi on".
For "write a file" on `demo.rl`:

```
step 1  filesystem.list_allowed_directories
step 2  filesystem.create_directory, filesystem.get_file_info, filesystem.read_text_file   (in parallel)
step 3  filesystem.write_file                                                              (main)
```

**Code mode** (`TOOLGRAPH_CODE=on`; off by default since MCPMark's own harness, where 61 of 102 Toolgraph runs wrote one
blind script: RESULTS "MCPMark's own harness"). Agents that write code to orchestrate tools, instead of one round trip per call, can ask
`plan_code(task)` for the same subgraph as a Python program. It is generated from the graph, no LLM involved: one
block per step, a step's tools in a thread pool, the reason for each prerequisite as a comment, fixes as `if`
branches after their check, results in a dict `r`. Required inputs from each tool's schema are left as `ARG("name")`
for the agent to fill. The output for "write a file", shortened:

```python
r = {}  # tool name -> result text

# Step 1
# write_file may use list_allowed_directories (optional): path must resolve inside an allowed directory
r["filesystem.list_allowed_directories"] = call("filesystem.list_allowed_directories", {})

# Step 2, in parallel
with ThreadPoolExecutor() as ex:
    jobs = {
        # write_file may use create_directory (optional): parent directory must exist
        "filesystem.create_directory": ex.submit(call, "filesystem.create_directory", {"path": ARG("path")}),
        # write_file may use get_file_info (optional): checks whether a file would be overwritten
        "filesystem.get_file_info": ex.submit(call, "filesystem.get_file_info", {"path": ARG("path")}),
        # write_file may use read_text_file (optional): reads current content before overwriting
        "filesystem.read_text_file": ex.submit(call, "filesystem.read_text_file", {"path": ARG("path")}),
    }
r.update({name: job.result() for name, job in jobs.items()})

# Step 3 (main tool)
r["filesystem.write_file"] = call("filesystem.write_file", {"path": ARG("path"), "content": ARG("content")})
```

`run_code(code)` runs such a program in the server: `call()` goes to the real MCP servers through the same sessions
as `call_tool`, and the reply holds what the program printed plus a log of every call. With the paths filled in, a
`time.get_current_time` call added for the content, the step-2 `read_text_file` left out (the file is new) and one
at the end to read it back, the run printed
(call log shortened, times in seconds from the start):

```
printed:  Successfully wrote to /tmp/tg-sandbox/hello.txt
          written by run_code at 2026-12-03T13:06:56+03:00
calls:    0.00-1.62  time.get_current_time
          1.62-3.20  filesystem.list_allowed_directories
          3.20-3.20  filesystem.create_directory   {"path": "/tmp/tg-sandbox"}
          3.20-3.21  filesystem.get_file_info      {"path": "/tmp/tg-sandbox"}
          3.21-3.21  filesystem.write_file         {"path": "/tmp/tg-sandbox/hello.txt", ...}
          3.21-3.22  filesystem.read_text_file
```

A placeholder left in fails with its line: `line 20: ValueError: ARG("path") is a placeholder: put the value in the code`. The code runs in the
server process with the same reach as `call_tool` (any tool of the configured servers, and Python itself); it is not
a sandbox, the MCP host decides whether the agent may call `run_code`, and a run stops waiting after 60 seconds.
Each server has one stdio pipe, so calls to the same server take turns; calls to different servers run in parallel.

**Data flow (`feeds`).** Each chain tool `find_tools` returns gets `feeds` when an earlier step can supply one of
its required arguments: `[{arg, from_tool, from_field, how}]` (`contracts.feeds`, called from `serve.tool_entries`).
`how: "type"`: the argument's `(:Type)` (its name, lower-cased) or a `FITS` neighbour is `PRODUCES`d by an earlier
chain tool (`contracts.py enrich` wrote these edges once, from cached LLM answers in `cache/produces/`; demo.rl and
large.rl already hold them). `how: "name"`: no such edge, but the argument's words hold the earlier tool's noun
(`channel_id` and `slack_list_channels` share `channel`). Among several sources, a direct prerequisite wins, then the
nearest step. `from_field` is the argument's words left after the noun (`id`), else the argument; tools declare no
output schema, so it is a guess that `serve.field` resolves at run time. Keyless.

```bash
curl 'http://127.0.0.1:8000/api/feeds?store=large&task=reply%20to%20a%20slack%20thread'   # the chain with feeds
.venv/bin/python eval/feeds_eval.py   # the check on the recorded runs: 14 of 61 values found in the named tool's output
```

## Try it in the browser (Relate WebAssembly)

`site/` is one static page where Relate itself runs in the tab, compiled to WebAssembly. No Python, no install, no
key: serve the folder with any static file server and open it.

```bash
cd site && python3 -m http.server 8001     # open http://127.0.0.1:8001
```

![The in-browser page: Relate WASM found git_commit and its prerequisites, and shows the Cypher it ran](wasm-page.png)

- The page loads `site/graph.json` (the 43 tools and 79 dependencies of `demo.rl`, without the vectors) into an
  in-memory Relate database and creates the same full-text index, `tool_text`. Relate comes from the vendored
  `@relate/relate-wasm` 1.5.0 in `site/vendor/relate-wasm/` (Apache-2.0; the `.wasm` is 7.3 MB, 2.7 MB gzipped).
  Nothing is loaded from a CDN. The WASM build can't read `.rl` files, so `scripts/export_site.py` reads `demo.rl`
  (read-only) and writes the JSON.
- The graph on screen is read back out of Relate with Cypher, not drawn from the JSON.
- A task runs `find_tools` as three Cypher queries in Relate WASM, and the page shows each one with its parameters,
  row count and time: full-text search picks the main tool, the same two-hop `DEPENDS_ON` traversal as the MCP
  server returns its prerequisites, and a third query computes the steps (a tool's step is one more than its longest
  chain of prerequisites inside the result; `fix` edges order nothing):
  ```cypher
  MATCH (t:Tool) WHERE t.name IN $chain
  OPTIONAL MATCH p = (t)(()-[r:DEPENDS_ON WHERE NOT r.kind = 'fix']->(n:Tool WHERE n.name IN $chain)){1,9}
  WITH t, max(length(p)) AS longest
  OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(x:Tool) WHERE x.name IN $chain
  RETURN t.name AS tool, t.description AS description, coalesce(longest, 0) + 1 AS step,
         collect(CASE WHEN x IS NULL THEN NULL ELSE {tool: x.name, kind: d.kind, reason: d.reason} END) AS needs
  ```
- Search is full-text only (no embeddings or LLM in the browser), like the Python page without a key. On 24 demo
  tasks the page returns the same tools and steps as `serve.find_tools` without a key; the step query also matches
  the Python steps on 197 ToolLinkOS requests, 21 of them with `fix` steps (checked before the same-state rule
  below, which the page doesn't have; it changes no demo plan).
- A Cypher box runs your own queries on the same in-tab database.

After changing a store, rebuild the data with `.venv/bin/python scripts/export_site.py stores/demo.rl site/graph.json`. The page
uses relative paths only and has no build step.

## Open the graph in Neo4j Browser

Needs the [Relate CLI](https://relatedb.ai). Serve the committed store over Bolt, read-only:

```bash
relate serve -d stores/demo.rl --read-only --bolt 7687
```

At startup it prints `auth: generated token for user relate: <token>` and saves it as `relate:<token>` in
`stores/demo.rl.auth-token` next to the store (git-ignored, reused on restart). Open
[browser.neo4j.io](https://browser.neo4j.io) and connect with:

| Field | Value |
|---|---|
| Connection URL | `bolt://localhost:7687` |
| Database user | `relate` |
| Password | the token (the part after `relate:` in `stores/demo.rl.auth-token`) |

Relate accepts Bolt over WebSocket from browser.neo4j.io by default. In Chrome the site also needs the local network
access permission to reach localhost; allow it when asked (or in the site settings). Every write fails
(`--read-only`). Neo4j Browser's own background `CYPHER 5 SHOW PROCEDURES` calls fail, because Relate takes Cypher 25
only; that shows in the browser console, and queries run normally.

Queries to try:

```cypher
// 1. What write_file needs first, and why
MATCH (t:Tool {name: 'filesystem.write_file'})-[d:DEPENDS_ON]->(p:Tool)
RETURN p.name AS needs_first, d.kind AS kind, d.required AS required, d.reason AS reason

// 2. The longest prerequisite chains, from a tool nothing depends on to one that needs nothing
MATCH p = (a:Tool)(()-[:DEPENDS_ON]->()){1,6}(z:Tool)
WHERE NOT ()-[:DEPENDS_ON]->(a) AND NOT (z)-[:DEPENDS_ON]->()
RETURN [n IN nodes(p) | n.name] AS chain, length(p) AS hops ORDER BY hops DESC LIMIT 5

// 3. The tools most others depend on, directly or through up to 3 hops
MATCH (t:Tool)(()<-[:DEPENDS_ON]-()){1,3}(u:Tool)
RETURN t.name AS tool, count(DISTINCT u) AS needed_by ORDER BY needed_by DESC LIMIT 5

// 4. The chain for one task, as a graph: full-text search, then two hops of prerequisites
MATCH (node:Tool) SEARCH node IN (FULLTEXT INDEX tool_text FOR 'rename a file' LIMIT 1) SCORE AS score
MATCH p = (node)(()-[:DEPENDS_ON]->()){1,2}(:Tool) RETURN p
```

On `demo.rl`: (2) the longest chain has 5 hops, `git_merge -> git_checkout -> git_create_branch -> git_branch ->
git_log -> time.get_time_ago`; (3) puts `list_allowed_directories` first (15 tools need it); (4) draws `move_file`
and its 5 prerequisites. Query 4 in Neo4j Browser, connected to `relate serve` over Bolt:

![Neo4j Browser connected to relate serve over Bolt, showing query 4](neo4j-browser.png)

## Setup and run

Needs Python 3.11+; `tests/test_site.py` also needs Node 18+, and the demo MCP servers `npx` and `uvx`. No API key is
needed for the steps marked *no key*.

```bash
git clone https://github.com/yigitcankzl/toolgraph && cd toolgraph
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

**1. See the graph** (*no key*). The committed `demo.rl` holds 43 tools from 5 official MCP reference servers
(filesystem, git, memory, time, fetch) and the 79 dependencies the builder found between them (first pass by Claude
Opus 5.5 through the Claude Code CLI, `eval/opus_build.py index`; the rest of the pipeline as below). `demo-gptoss.rl` is the
same catalog built by gpt-oss-120b alone (62 dependencies).

```bash
.venv/bin/python app.py stores/demo.rl   # open http://127.0.0.1:8000
```

Type a task, or click an example (or open `http://127.0.0.1:8000/?task=commit%20my%20changes`). The chain is
drawn in run order, one column per step, the main tool on the right. Without a key, search uses Relate's full-text index; with a key, it uses the
vector index plus an LLM pick of the main tool.

**2. Reproduce the retrieval numbers** (*no key*). The embedding ranking ships in `data/rankings.json`, the LLM's
main-tool picks in `results/main-pick-*.json`; the graphs are the committed stores.

```bash
.venv/bin/python reproduce.py                            # the README table, through the MCP server's own ranking code
.venv/bin/python eval/ksweep.py test                          # complete@K for K = 5..30
.venv/bin/python eval/fair_eval.py                            # the benchmark paper's metrics (recall@10, mAP@10)
.venv/bin/python eval/vote_rank.py eval4 test                 # the vote-ordered four-graph store (o5v4): complete@10/15 per mode at 4 hops (the 5-hop row: reproduce.py)
.venv/bin/python eval/curve_eval.py                           # 10 / 20 / 40 labelled tools
.venv/bin/python eval/evalsplit.py test                       # earlier builders v1..v5, without the main-tool pick
```

**3. Explore a store with Cypher** (*no key*), using the [Relate CLI](https://relatedb.ai) or its HTTP API:

```bash
relate --load stores/demo.rl "MATCH (t:Tool {name:'git.git_commit'})-[d:DEPENDS_ON]->(p) RETURN p.name, d.kind, d.reason"
relate serve -d stores/demo.rl --read-only --http 7474 --auth none   # POST /db/neo4j/query/v2
```

To browse it as a graph, see [Open the graph in Neo4j Browser](#open-the-graph-in-neo4j-browser).

**4. Use it from an agent** (MCP). Add this to your MCP host (Claude Desktop, Claude Code, Cursor...) with
absolute paths. The demo servers run through `npx` and `uvx` and use `/tmp/tg-sandbox` as their sandbox
(`mkdir -p /tmp/tg-sandbox && git init /tmp/tg-sandbox`).

```json
{"mcpServers": {"toolgraph": {"command": "/path/to/toolgraph/.venv/bin/python",
  "args": ["/path/to/toolgraph/serve.py", "/path/to/toolgraph/catalogs/servers.demo.json", "/path/to/toolgraph/stores/demo.rl"]}}}
```

The agent calls `find_tools("commit my changes")` and gets `git_commit` with what it needs first (`git_add`,
`git_status`...). It then runs each tool through `call_tool`, which forwards the call to the real server.

**5. Build a graph for your own MCP servers** (needs a key). Put your servers in the usual `mcpServers` JSON, then:

```bash
cp .env.example .env                                     # provider, key, models
.venv/bin/python mcp_tools.py my-servers.json > my-catalog.json
.venv/bin/python toolgraph.py index my-catalog.json my.rl
.venv/bin/python app.py my.rl
```

**Teach it your conventions** (optional). Label a few tools by hand in a JSON file and pass it as a third argument.
The builder follows the labels as examples for every other tool, and labelled tools keep exactly the
prerequisites you wrote. On ToolLinkOS, 20 labelled tools took the held-out score from 46.3% to 59.7% with one builder model (61.8% with two).

```bash
.venv/bin/python toolgraph.py index catalogs/catalog.demo.json stores/demo-labelled.rl catalogs/labels.demo.json
```

`catalogs/labels.demo.json` labels 5 demo tools, e.g. `"filesystem.write_file": [{"tool": "filesystem.list_allowed_directories",
"reason": "The path must be inside an allowed directory"}]`. From those, the builder also linked `read_text_file` and
`read_media_file` to `list_allowed_directories`, and `create_entities` to `search_nodes`.

**Let 20 requests choose the retrieval mode** (optional). If your users' requests spell out several steps ("transcribe
this, translate it, then summarize"), per-action retrieval can beat the graph (see [the README](../README.md#results)).
Write about 20 real requests with the tools each one needs, `[{"user_query": "...", "golden_function_names": [...]}]`,
and run:

```bash
.venv/bin/python decompose.py choose my.rl my-labelled-requests.json
```

It scores the three modes (`graph`, `graph+actions`, `actions`) on those requests and stores the winner in the graph
(a `:Meta` node); `find_tools` then uses it. Stores without it use the graph mode.

**Provider and key.** Any OpenAI-compatible endpoint works (OpenAI, OpenRouter, Ollama...). Set
`OPENAI_API_BASE`, `OPENAI_API_KEY`, `LLM_MODEL` and `EMBED_MODEL` in `.env` (see [.env.example](../.env.example)). We
used open models on an OpenAI-compatible host: `gpt-oss-120b` builds the graph and picks the main tool, and
`qwen3-embedding-8b` embeds. The demo store's vectors come from `qwen3-embedding-8b`. If you use another
embedder, re-index first (step 5 with `catalog.demo.json`); otherwise search falls back to full text.

## Where the data lives

| Path | What |
|---|---|
| `stores/demo.rl` | Relate store: 43 real MCP tools, 79 dependencies (Opus 5.5 first pass), vector + full-text index, typed contracts |
| `stores/demo-gptoss.rl` | The same catalog built by gpt-oss-120b alone (62 dependencies); the demo graph until Dec 3 |
| `stores/toollinkos-v5.rl` | Relate store: final ToolLinkOS graph without labels (573 tools, 1797 dependencies) |
| `stores/toollinkos-f5e.rl` | Relate store: ToolLinkOS graph with 20 labelled examples, built by two models (1575 dependencies) |
| `stores/toollinkos-o5e.rl` | The same, with Claude Opus 5.5 as a third builder |
| `stores/toollinkos-o5v4.rl` | Four builder graphs merged, each edge with its votes; `find_tools` follows edges with 3+ votes first (tier3) |
| `stores/toollinkos-f*.rl` | The other few-shot graphs from RESULTS.md (f5 = gpt-oss only, f5q = qwen only, ...) |
| `stores/toollinkos.rl`, `-v2.rl`, `-v3.rl`, `-v4.rl` | Earlier builders, kept so every row in RESULTS.md reproduces |
| `stores/large.rl`, `catalogs/catalog.large.json`, `catalogs/servers.large.json` | 126 real tools from 15 official MCP servers, 133 dependencies (no labels); `eval/large_agent.py` runs the side-by-side |
| `stores/demo-labelled.rl`, `catalogs/labels.demo.json` | The demo graph built with 5 hand-labelled tools, and the labels |
| `catalogs/catalog.demo.json` | Tool definitions read from the 5 MCP servers (`mcp_tools.py`) |
| `site/graph.json` | `demo.rl` as JSON for the in-browser page: tools and dependencies, no vectors (`scripts/export_site.py`) |
| `data/tl_*.json` | ToolLinkOS dataset (MIT, Lumer et al. 2025) |
| `data/rankings.json` | Embedding ranking of all tools for every ToolLinkOS request |
| `results/` | Agent-test records (per request: tools loaded, tools called), saved main-tool picks |

## Files

| File | Role |
|---|---|
| `toolgraph.py` | Builder (LLM to edges, refine pass, check -> fix pass), Relate load, retrieval, `index` / `find` |
| `serve.py` | The Toolgraph MCP server: `find_tools`, `call_tool` (or any tool by its own name), `plan_code` and `run_code` with `TOOLGRAPH_CODE=on`; logs each call to `<store>.calls.jsonl`; serves `skills/toolgraph/SKILL.md` over MCP (SEP-2640) |
| `skills.py` | Skill graphs: SkillRet / SkillsBench evaluation, `combined` (`skills/demo-skills.rl`), `mcp-import` (skills served over MCP) |
| `tests/test_skills_mcp.py` | Skills over MCP end to end against `serve.py`: the extension, digests, `mcp-import`, skill drift and the gate (keyless, `check.sh`) |
| `memory.py`, `eval/memory_eval.py` | Experience memory (runs and learned prerequisites in `<store>.memory.rl`) and its learning-curve evaluation on the real demo servers |
| `demos/learn_demo.py` | The graph learning one edge back from two scripted sessions on the real git server (keyless, needs uvx, a new /tmp/tg-learn-* per run) |
| `eval/skill_demo.py` | Agent runs through `serve.py` on the real demo servers, distilled into skill candidates (`results/learned-skills/`) |
| `contracts.py` | Graph type, typed contracts (`Type`, `CONSUMES`, `PRODUCES`, `FITS`), `CALLED_AFTER` / `Chain` mining, risk marks, the `check` / `next` / `why` / `learned` / `audit` / `blast` / `hot` / `author` queries |
| `tests/test_steps.py` | Self-check for the step computation (`.venv/bin/python tests/test_steps.py`) |
| `eval/demo_agent.py` | Side-by-side agent runs on the real demo MCP servers (10 nearest tools / all tools / Toolgraph), scored on real state |
| `eval/tokens.py` | Context cost: tokens of all tool definitions vs what `find_tools` returns (no key) |
| `tests/test_site.py` | The in-browser page (Relate WASM, Node) returns the same tools and steps as `serve.find_tools` without a key, on 24 demo tasks |
| `mcp_tools.py` | Minimal MCP stdio client: lists and calls tools on real servers (`call`), lists and reads skills (SEP-2640) with digest checks |
| `app.py`, `frontend/`, `web/home/` | The page and the graph explorer (React + Vite in `frontend/`, built into `web/home/`): `/explorer` draws a store's tools by server, one tool's edges in and out with kind, reason, source and stale flag (`/api/tool`), a task's chain (`/api/find`), the shortest "why?" path (`/api/why`), each with the Cypher it ran |
| `site/` | Static page with Relate WASM in the browser: `index.html`, `find.js` (the find queries), vendored `@relate/relate-wasm` 1.5.0 and cytoscape.js |
| `scripts/export_site.py` | Writes `site/graph.json` from a store, opened read-only |
| `reproduce.py` | The README results table, from the committed stores, no key |
| `stores/demo.edges.txt`, `stores/large.edges.txt` | Every `DEPENDS_ON` edge as a line (`contracts.py edges`): the stores' readable diff, checked by `check.sh` |
| `eval/replay_coldopen.py` | The README's cold open replayed on the real sqlite server from the recorded calls, no key (`check.sh`) |
| `eval/relate_mcp.py` | Relate's own MCP server (`relate serve --mcp`) gives the same chain and "why" as the embedded store, refuses a write (needs the Relate CLI) |
| `eval/feeds_eval.py` | Does `find_tools`' `feeds` name the tool a value came from, on the recorded 126-tool runs (`check.sh`) |
| `data/git-tools.json`, `data/git-tools.changed.json` | The impact report's example: the git tools before and after a change |
| `eval/keyless_eval.py` | Keyless search on 80 blind-written requests; `pick` / `pick-vector`: with a key |
| `eval/large_agent.py` | The real-server agent runs on 126 and 1,003 tools; `score v2`, `score 1k`, `score 1k-host2` re-score the committed logs (`check.sh`) |
| `eval/` | Every evaluation and experiment script; run them from the repo root (`.venv/bin/python eval/<script>.py`) |
| `eval/evalsplit.py`, `eval/ksweep.py`, `eval/fair_eval.py`, `eval/pick_eval.py`, `eval/fewshot_eval.py`, `eval/curve_eval.py`, `eval/vote_rank.py`, `eval/opus_build.py`, `eval/fullcat.py`, `eval/agent_eval.py`, `split.py` | Evaluation |
| `experiments/` | Dev-split experiments that were rejected (kept for the record) |
| `eval/bench_adapters.py`, `eval/bench.py`, `decompose.py`, `eval/decomp_eval.py`, `eval/mode_eval.py`, `eval/bench_build.sh`, `eval/bench_eval.sh` | Generalization: other benchmarks in ToolLinkOS format (`data/bench/`), builds, evaluation, per-action decomposition |

## Skills over MCP and shell agents

**Serving a skill (SEP-2640).** `serve.py` declares `capabilities.extensions["io.modelcontextprotocol/skills"]` (and
`resources`), points to `skill://toolgraph/SKILL.md` in its `instructions`, and answers `skills/list`, `skills/get`,
`resources/list` and `resources/read` for every `skills/<path>/SKILL.md` in the repo (today one:
`skills/toolgraph/SKILL.md`, "call `find_tools` first, run the steps in order"). Each entry carries the frontmatter
as JSON and every file of the skill with `sha256:<hex>` and its size, computed from disk on each request, so an edit
is a new version at once. An unknown skill or file is error -32602; only listed files are readable.
`TOOLGRAPH_SKILLS=<dir>` serves `<dir>/<path>/SKILL.md` instead (the tests and the page's drift button use it).
`directoryRead` is not declared.

**Importing skills.** `skills.py mcp-import <servers.json> <store.rl>` starts each server, calls `skills/list`, then
`skills/get` and `resources/read` for each `SKILL.md`, and checks the bytes against the digest and size. Each skill
becomes `(:Skill {name: "skill.<server>.<path>", server, path: <SKILL.md uri>, frontmatter, digest, resources})`
(the server and uri together identify it, as the spec asks) and gets edges to the store's tools:

- with a key, the same LLM prompt as `skills/demo-skills.rl` (`USES`, `REQUIRES`, `GUIDED_BY`, each with a reason);
- without a key, `USES` to every tool the SKILL.md names (`server.tool`, or a bare name with an underscore or in
  backticks that only one server has), numbered `i` in the order it first names them, the naming line as the reason.

Re-importing replaces a skill's edges (clearing `stale`) and deletes skills a reached server no longer serves.
`find_tools` returns an imported skill like any other, with its `server` and `skill://` path.

**Skill drift.** `toolgraph.py drift <servers.json> <store.rl>` also runs `toolgraph.skill_drift`: for each imported
skill it compares the server's current `resources` set (from `skills/list`, or `skills/get` for a skill a partial
listing leaves out) with the one stored at import. A changed set or a skill `skills/get` no longer finds marks its
`USES` / `REQUIRES` / `GUIDED_BY` edges `stale` with `stale_since`; listed skills not yet imported are reported as new.
`contracts.py check --fail-stale` counts them with the tool edges, and `find_tools` tags a stale skill edge. A
catalog.json has no live skills, so only tools are compared then.

**Plans for shell agents.** `toolgraph.py plan "<task>" [store.rl] [--mcpfs[=/tmp/mcp]] [--main=server.tool]` prints
`find_tools`' chain in run order, one command per tool, each after the reasons it runs there; a step's tools don't
depend on each other, and a fix tool is commented out with the check it follows. Without `--mcpfs` the commands are
`mcp_tools.py call servers.<store>.json server.tool '{...}'`; with it, the tool's executable in an
[mcpfs](https://github.com/openai/mcpfs) mount of the same servers (`--server git ...`): `<mount>/<server>/tools/<tool>
--arg <value>`, and a skill imported over MCP is read from `<mount>/<server>/skills/<path>/SKILL.md`. Arguments
are placeholders (`<repo_path>`; `<files: JSON array>` for non-strings). A weak keyless match prints no plan and asks
which tool, as the page does.

```
$ .venv/bin/python toolgraph.py plan "commit my changes to git" --mcpfs
# step 1
/tmp/mcp/git/tools/git_status --repo_path '<repo_path>'
# step 2
# git.git_add needs git.git_status first (parameter): Lists the modified and untracked file paths that go into 'files'
/tmp/mcp/git/tools/git_add --repo_path '<repo_path>' --files '<files: JSON array>'
...
# step 4 (main tool)
# git.git_commit needs git.git_add first (precondition): changes must be staged before a commit
/tmp/mcp/git/tools/git_commit --repo_path '<repo_path>' --message '<message>'
```

## Edge provenance and schema drift

**Provenance.** Every `DEPENDS_ON` edge carries `source`, written when the edge is written:

| source | written by |
|---|---|
| `llm:<model>` | the first pass of `toolgraph.py index` / `build` (`infer_edges`), e.g. `llm:gpt-oss-120b` |
| `opus` | Claude Opus' first pass (`eval/opus_build.py`) |
| `refine` | the vector + graph refine pass (`refine`, also Opus' batched refine) |
| `fix` | the check -> fix pass (`fixes`) |
| `label` | a hand-labelled tool (`apply_labels`) |
| `learned` | `memory.py accept` (the runs stay in the reason) |
| `vote` | `eval/vote_rank.py` merged graphs (the votes stay on `votes`) |
| `unknown` | backfill only: an edge the replayed build doesn't reproduce exactly (none so far) |

`find_tools` needs entries carry `source`, `contracts.py why` prints the source of each edge on the path,
`contracts.py provenance <store>` counts edges by source. The graph type declares `source :: STRING`.

**Drift.** `index` stores `def_hash` on each tool (sha256 of name, description, input schema).
`toolgraph.py drift <catalog.json|servers.json> <store.rl> [--dry-run]` compares the current definitions with it:
edges from and to a changed or removed tool get `stale: true, stale_since: <date>`, new tools are listed.
`toolgraph.py reindex <catalog|servers> <store>` rebuilds the changed and new tools (node, vector, first pass,
refine, cross-server check; the LLM cache key holds the new definitions, so nothing stale is reused), replaces their
outgoing edges (which therefore lose `stale`), and deletes removed tools. `find_tools` adds `"stale": true` to a
need whose edge is stale; `contracts.py check` warns about stale edges, `--fail-stale` makes them fail the gate.
`tests/test_drift.py` checks changed / removed / new, dry run, the find_tools flag and the check on a tiny store.

**Impact report.** `toolgraph.py impact <store.rl> <old tools.json> <new tools.json>` (catalog files as
`mcp_tools.py` writes them, or servers.json files) is drift for the server author, before release and read-only: it
lists each changed tool (argument renamed, removed, added or now required; description changed; tool removed; a gone
argument and a new one of the same JSON type count as a rename), the `DEPENDS_ON` edges that would turn stale, the
required ones that break (into a removed tool, or one that lost or renamed an argument or gained a required one), the
`PRODUCES` data flow into a lost argument, what depends on each changed tool (`contracts.BLAST`) and the recorded
agent chains through them (`(:Chain)`, from `contracts.py mine`). Exit 1 when a required edge breaks, else 0.

```bash
.venv/bin/python toolgraph.py impact stores/demo.rl data/git-tools.json data/git-tools.changed.json; echo exit $?   # 1
.venv/bin/python toolgraph.py impact stores/demo.rl data/git-tools.json data/git-tools.json; echo exit $?           # 0
curl http://127.0.0.1:8000/api/impact    # the first report as JSON: changed, added, stale (with broken), lost_flow,
                                         # dependents, chains, exit
```

`data/git-tools.json` is the git server's 14 tools from `catalogs/catalog.demo.json`; `data/git-tools.changed.json` renames
`git_add`'s `files` to `paths` and removes `git_diff_staged`. `tests/test_drift.py` asserts the report and `check.sh` the
exit code.

### Backfill (backfill.py)

`eval/backfill.py source` replays each demo build from the LLM caches only (empty API key, Claude CLI stubbed, the cache
copied as symlinks so a miss can't write into it) through the same index code that now writes `source`, and gives
an edge the replay's source only if the replay has it with the same kind, required flag and reason. Every edge
matched; none is `unknown`:

| store | edges | sources |
|---|---|---|
| `demo.rl` (built as `demo-opus.rl`) | 79 | opus 75, refine 4 |
| `skills/demo-skills.rl` (copy of demo.rl + skills) | 79 | opus 75, refine 4 |
| `demo-gptoss.rl` (built as `demo.rl`) | 62 | llm:gpt-oss-120b 53, refine 9 |
| `demo-labelled.rl` | 52 | llm:gpt-oss-120b 39, refine 8, label 5 |
| `stores/toollinkos-o5v4.rl` | 1834 | vote 1834 (vote_rank.py wrote every edge, all carry votes) |

What could not be derived from the caches: the model name. The cache files hold answers, not the model; `gpt-oss-120b`
is toolgraph's default `LLM` (no `LLM_MODEL` in `.env`) and what docs/details.md says built these graphs. The
`refine` source doesn't name its model (gpt-oss-120b in all demo stores, by the same default).
The other ToolLinkOS stores (v1-v6, f*, o5, o5b, o5e, f5e, ...) are left without a source: their builds could be
replayed the same way, but each is a 573-tool rebuild per store and the unions (f5e, o5e) would need their parts
first; not cheap, so not done. `contracts.py provenance` shows them as `(not recorded)`. `large.rl` was backfilled the
same way (llm:gpt-oss-120b 117, refine 14, fix 2).

`eval/backfill.py def_hash`: all 43 tools of the four demo stores hold exactly the definitions of `catalog.demo.json`
(description, parameters, input schema), so each gets the catalog entry's hash; `drift catalog.demo.json <store>`
reports no change on any of them. Stores with a graph type got the current one.

### Checks

The backfills change no ranking: `reproduce.py` prints the same table, `tests/test_site.py` matched 24 of 24 (26 of 26 now, with two chosen-main cases), and
`plan_code` on the 24 test tasks is byte-identical before and after (`find_tools` differs only by the new
`needs[].source`).

### Drift demo (copy of demo.rl in /tmp)

`/tmp/drift-demo/catalog.json` is `catalog.demo.json` with `git_commit`'s parameter `message` renamed to `msg`
(input schema properties and required, parameters).

![The page on the drifted copy: git_commit's three edges are stale (red, tagged) after `toolgraph.py drift`](drift.png)

```
$ .venv/bin/python toolgraph.py drift /tmp/drift-demo/catalog.json /tmp/drift-demo/demo.rl --dry-run
/tmp/drift-demo/demo.rl vs /tmp/drift-demo/catalog.json: 43 tools indexed, 43 now
  changed since index: git.git_commit
  removed: -
  new, not indexed (run reindex): -
  indexed without a definition hash, not compared: -
  would mark 3 edges stale
    git.git_commit -> git.git_add
    git.git_commit -> git.git_diff_staged
    git.git_commit -> git.git_status

$ .venv/bin/python toolgraph.py drift /tmp/drift-demo/catalog.json /tmp/drift-demo/demo.rl
  ... (same report)
  marked 3 edges stale (since 2026-12-03)

$ find_tools "commit my changes to git" (keyless), the main tool's needs
{"main": "git.git_commit", "needs": [
  {"tool": "git.git_diff_staged", "kind": "state_read", "reason": "reads what will be committed", "source": "opus", "stale": true, "required": false},
  {"tool": "git.git_status", "kind": "precondition", "reason": "checks that staged changes exist", "source": "opus", "stale": true, "required": false},
  {"tool": "git.git_add", "kind": "precondition", "reason": "changes must be staged before a commit", "source": "opus", "stale": true, "required": true}]}

$ .venv/bin/python contracts.py check /tmp/drift-demo/demo.rl
/tmp/drift-demo/demo.rl: 0 cycles, 0 edges without a reason, 3 stale edges (a tool or skill changed since index)
  warning, stale: git.git_commit -> git.git_add (since 2026-12-03)
  warning, stale: git.git_commit -> git.git_diff_staged (since 2026-12-03)
  warning, stale: git.git_commit -> git.git_status (since 2026-12-03)
$ .venv/bin/python contracts.py check /tmp/drift-demo/demo.rl --fail-stale; echo exit $?
  ... (same, "stale:" instead of "warning, stale:")
exit 1

$ .venv/bin/python toolgraph.py reindex /tmp/drift-demo/catalog.json /tmp/drift-demo/demo.rl
1 cross-server edges, 1 dropped
/tmp/drift-demo/demo.rl: rebuilt git.git_commit, 3 edges; deleted no tools; 0 edges still stale

$ .venv/bin/python toolgraph.py drift /tmp/drift-demo/catalog.json /tmp/drift-demo/demo.rl --dry-run
  changed since index: -  ...  would mark 0 edges stale
$ .venv/bin/python contracts.py check /tmp/drift-demo/demo.rl --fail-stale; echo exit $?
/tmp/drift-demo/demo.rl: 0 cycles, 0 edges without a reason, 0 stale edges (a tool or skill changed since index)
exit 0

$ find_tools "commit my changes to git", the main tool's needs
{"main": "git.git_commit", "needs": [
  {"tool": "git.git_log", "kind": "state_read", "reason": "Reads the current commit history to know the existing state before creating a new commit", "source": "llm:gpt-oss-120b"},
  {"tool": "git.git_add", "kind": "precondition", "reason": "Stages file changes so the commit will contain modifications (optional if empty commits are allowed)", "source": "llm:gpt-oss-120b"},
  {"tool": "git.git_status", "kind": "precondition", "reason": "Ensures the path is a Git repository and the working tree is accessible", "source": "llm:gpt-oss-120b"}]}

$ .venv/bin/python contracts.py provenance /tmp/drift-demo/demo.rl
opus 72, refine 4, llm:gpt-oss-120b 3
```

The reindex ran gpt-oss-120b through the `.env` endpoint (1 embedding, first pass, refine, one cross-server check),
with `tg.CACHE` pointed at `/tmp/drift-demo/cache` so the shared cache got no files. The rebuilt edges come from
gpt-oss, not Opus (reindex uses toolgraph's own builder), and the provenance says so.

### Limits

- `toolgraph.py index` on a changed catalog rebuilds everything (so nothing is stale afterwards), but its LLM cache
  is keyed by tool name, so a changed tool gets its old cached answer. Use `reindex` after `drift`.
- `reindex` doesn't run the check -> fix pass or re-apply hand labels, and doesn't refresh the changed tool's
  `CONSUMES` / `PRODUCES` / `mutates` (run `contracts.py enrich` / `risk` again). Edges into a changed tool from
  unchanged tools stay stale (those tools were not asked again); it prints them.
