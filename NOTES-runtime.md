# runtime-fix branch: notes for the merge

What the branch adds (details: RESULTS.md "Large real catalog, second run", PREREG.md same section and its amendment):

- serve.py `tolerant` / `resolve` / `coerce`: call_tool resolves names (host prefixes such as `functions.`, `server.`,
  `mcp__...`, any case, a unique bare tool name). An empty, unknown or ambiguous name gets an error with close
  matches; call_tool never picks between two tools. Argument values sent as JSON text get the schema's type. A
  `server.tool` the store doesn't know, on a configured server, is forwarded as before.
- find_tools in per-action mode: only each action's main tool and its prerequisites get steps (role main /
  prerequisite). The search-hit fill stays a candidate without a step. Graph mode is unchanged.
- large.rl: (:Meta {mode: "graph+actions"}), chosen by `decompose.py choose large.rl requests.large.json`
  (complete@10 graph 18, graph+actions 21, actions 19 of 22).
- `large_agent.py v2` / `score v2`; `demo_agent.TOLERANT` (default False, so demo runs are unchanged).

Checks after the changes:
- test_site 24/24, test_steps, test_dataflow, test_drift and the memory and serve.py self-checks all pass.
- reproduce.py prints 4.6 / 46.3 / 61.8 / 63.7 / 66.8 / 76.2 at 10 tools, unchanged.

## Proposed README text

Replace the "On 126 real tools" bullet in Results with:

> - **On 126 real tools** from 15 official MCP servers (8 tasks, 2 models, 3 repeats, success checked on the real
>   state afterwards, pre-registered): with the 10 nearest tools the agent finishes 25 of 48 runs, often reporting
>   success on a wrong end state. With Toolgraph it finishes 48 of 48; with all 126 tools in the prompt, also 48 of
>   48. Toolgraph uses 5.3x fewer prompt tokens (14k vs 71k per run) and has fewer failed tool calls (0.19 vs 0.33 per
>   run), but takes more turns (6.0 vs 4.5).
>   This is the second run, after two product fixes. call_tool now accepts the names and argument types models
>   actually send, and 22 labelled requests switched this catalog to per-action retrieval. The first run got
>   45/48 at 0.88 errors per run. Part of the fix was chosen after seeing these tasks
>   ([RESULTS.md](RESULTS.md#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run)).

Replace the last Limitations bullet with:

> - On real catalogs that still fit in the prompt (43 and 126 tools), loading every tool finishes as many tasks as
>   Toolgraph. Toolgraph's advantage there is 3-8x fewer prompt tokens and fewer failed calls, and over search, more
>   finished tasks. A gain in finished tasks over everything-in-the-prompt would need a catalog too big to load. We
>   did not test one: every model on our endpoint has a context of at least 131k tokens. One prompt with all 126
>   definitions is 11-21k tokens, so the limit would only be reached at roughly 800-1,500 tools.

Optional, in "How it works", step 3 (Guard and learn), after the first sentence:

> call_tool also accepts the names and argument types models actually send: host prefixes, a bare tool name, a list
> sent as JSON text. It never guesses between two tools.

RESULTS.md "Current numbers": replace the "126 real tools" bullet with:

> - **126 real tools** (`large_agent.py`, real servers, pre-registered): second run after the call_tool and
>   per-action fixes: 10 nearest tools 25/48 done, Toolgraph 48/48 (0.19 tool errors per run, 13.6k prompt tokens),
>   all 126 tools 48/48 (0.33, 71.2k). First run: 24 / 45 / 48. [Details](#large-real-catalog-second-run-tolerant-call_tool-and-per-action-mode-large_agentpy-v2-prereg-large-real-catalog-second-run).

## Corrections and merge notes

- **Correction to the first run's text** (RESULTS.md, "Errors are higher with toolgraph"). The text says "Of the 31
  failed tool calls". `large_agent.py score` counts 42 for toolgraph: 11 malformed names, 20 argument validation
  errors (16 on memory tools, 4 `git_branch` calls without `branch_type`), and 11 other. These were left as they
  are on this branch, per the rule on old results; worth fixing at merge.
- **large.rl is a binary that changed** (the (:Meta) node). If another branch also rewrites large.rl, keep this
  branch's copy, or rerun `decompose.py choose large.rl requests.large.json`. Its LLM calls are cached in cache/.
- `toolgraph.find` and `decompose.find` take a new optional `mains` list; `serve.tool_entries` takes `mains`. No
  other caller changes. site/find.js covers graph mode only, which is unchanged.
- The aborted first attempt of the second run is kept outside the repo (/tmp/tg-large-v2-aborted) and not scored.
