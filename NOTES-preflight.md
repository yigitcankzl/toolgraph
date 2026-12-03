# Runtime pre-flight (branch `preflight`)

Text for the README, kept here until the branch is merged.

## What it does

When the agent calls a tool through `call_tool` (or `call(...)` inside `run_code`), the server first runs that tool's
**required** prerequisites from the graph that are

- read-only: `t.mutates` is false (set by `contracts.py risk`), or, with no risk label, the name starts with a read
  verb and holds no write verb (stricter than `contracts.mutates_by_name`: `connect_wifi` is not run);
- free of required input: an empty `required` list in the MCP input schema (ToolLinkOS: an empty parameter list);
- not yet run without error in this session.

Their results come back with the tool's result, labelled `Toolgraph ran first (read-only prerequisites, no
arguments): <tool> -> <result>` (in `run_code`: a `toolgraph_ran_first` field). A mutating tool or a tool that needs
arguments is never run by the server; those stay warnings as before. One hop only: a prerequisite's own prerequisites
are not chased. `run_code`'s `plan_warnings` drop the warnings that the pre-flight makes moot.

Plan steps that never ran: after the main tool of the last `find_tools` answer runs without error, the reply names
that plan's prerequisite steps that never ran (`Toolgraph: plan steps that never ran: ...`; in `run_code`:
`plan_steps_not_run`). Conditional checks (`only_if`) are left out.

Off by default (see Results); `TOOLGRAPH_PREFLIGHT=on` turns both on. With it off the server behaves as on `main`.

## Results

Pre-registered in PREREG.md ("Runtime pre-flight"), dev only, graph o5e, 15 tools, 100 requests per arm. Metric
family "chain done, agent + runtime" (separate from the agent-only numbers).

| mode | model | chain done base -> pre-flight | main called base -> pre-flight | runtime ran in |
|---|---|---|---|---|
| tool calling | qwen3.6-35b-a3b | 0.74 -> 0.72 | 0.88 -> 0.87 | 28 requests |
| tool calling | gpt-oss-120b | 0.54 -> 0.53 | 0.65 -> 0.64 | 29 requests |
| code mode | qwen3.6-35b-a3b | 0.75 -> 0.78 | 0.91 -> 0.93 | 19 requests |
| code mode | gpt-oss-120b | 0.73 -> 0.73 | 0.88 -> 0.86 | 16 requests |

Not claimed in either mode, so the default is off. The reason is in the graph: in the failed requests, 134 of the
136 missing no-argument chain tools have no graph edge from any tool the agent called, so there is nothing for the
runtime to run. The feature is only as good as the required edges to no-argument read-only tools.

Demo servers (filesystem / memory / time, private `/tmp` sandbox, store `demo-gptoss.rl`): `read_file` got
`list_allowed_directories` run first; a second `read_file` ran nothing; `create_entities` (mutating) ran nothing;
`open_nodes` got `read_graph` run first and, after `find_tools`, "plan steps that never ran: memory.search_nodes";
`run_code` returned `toolgraph_ran_first`. On `demo.rl` (the store in the README) nothing runs, because its
no-argument read-only prerequisite edges are all optional.

## Merge notes

- `serve.py`: new functions `preflight_targets`, `preflight`, `ran_first_note`, `steps_not_run`,
  `preflight_covered`, `with_notes`, `after_run` (all placed before `CREATES`); in `main`: a `pdb` connection
  (`memory.Owned`, since `run_code` calls tools from its own thread), `plan` (last `find_tools` answer), and three
  changed branches (`find_tools`, `run_code`, `call_tool`). Self-checks added in `__main__`.
- `agent_eval.py`: `-preflight` arm flag, `PRE`, `sim_preflight`, `serve_note`; results lines of that arm carry a
  `preflight` list (tools the runtime ran); the arm sets `serve.PREFLIGHT = True`; `import memory`.
- `PREREG.md`: one new section at the end.
