# Toolgraph on a large real catalog (branch `catalog`)

Answer to "usefulness is not shown on real tools; on the 43-tool demo every arm finishes 18/18".

## Catalog: 126 real tools from 15 official MCP servers

Every tool definition comes from a live `tools/list` call (format of `mcp_tools.py`, 2026-12-03). Each entry in
`catalog.large.json` has a `source` field.

| server | tools | package | callable in the agent run |
|---|---:|---|---|
| filesystem | 16 | npm @modelcontextprotocol/server-filesystem | yes (/tmp/tg-large) |
| memory | 9 | npm @modelcontextprotocol/server-memory | yes |
| git | 14 | PyPI mcp-server-git | yes |
| time | 3 | PyPI mcp-server-time | yes |
| fetch | 1 | PyPI mcp-server-fetch | yes |
| sqlite | 6 | PyPI mcp-server-sqlite (archived; pinned mcp==1.6.0, pydantic==2.10.6) | yes |
| everything | 16 | npm @modelcontextprotocol/server-everything | yes |
| sequentialthinking | 1 | npm @modelcontextprotocol/server-sequential-thinking | yes |
| github | 26 | npm @modelcontextprotocol/server-github (archived) | no: listed without a token |
| gitlab | 9 | npm @modelcontextprotocol/server-gitlab (archived) | no: placeholder env, listing only |
| slack | 8 | npm @modelcontextprotocol/server-slack (archived) | no: placeholder env, listing only |
| brave-search | 2 | npm @modelcontextprotocol/server-brave-search (archived) | no: placeholder env, listing only |
| google-maps | 7 | npm @modelcontextprotocol/server-google-maps (archived) | no: placeholder env, listing only |
| puppeteer | 7 | npm @modelcontextprotocol/server-puppeteer (archived) | no: browser download skipped |
| postgres | 1 | npm @modelcontextprotocol/server-postgres (archived) | no: no database |

The listing-only servers were started with the placeholder value `listing-only-no-token`, used only for `tools/list`.
No credential was entered or created, and none of their tools was ever called. Third-party servers (Notion,
Playwright, Context7, ...) were left out: the run was limited to the official reference servers.

## Graph (`large.rl`, normal product path, no labels, no hand edits)

```
toolgraph.py index catalog.large.json large.rl   ->  126 tools, 134 dependencies
contracts.py enrich large.rl                     ->  142 types (18 FITS pairs), 303 CONSUMES, 55 PRODUCES from 70 parameter edges
contracts.py check large.rl                      ->  2 cycles, 0 edges without a reason
```

- Dependencies by server: filesystem 30, github 27, git 19, memory 14, google-maps 12, slack 10, sqlite 8,
  puppeteer 6, everything 3, gitlab 3, time 2.
- Cross-server edges: the builder proposed 17 and its cross-server check dropped 15. The 2 kept are
  `git.git_log -> filesystem.list_allowed_directories` (weak) and `github.create_or_update_file -> filesystem.read_text_file`
  (plausible, but optional).
- 2 cycles, which are really one: `google-maps.maps_directions <-> maps_reverse_geocode`. It is a builder error,
  reported here as the check found it and left unfixed.
- `large.rl` is 26 MB, over the 20 MB limit, so it is not committed. Rebuild it with the two commands above. The LLM
  calls are cached in the local `cache/`, which is not in the repo, and a rebuild without that cache makes new calls.

## Agent run

Setup is in PREREG.md, section "Large real catalog", which was written before the first run. Harness: `large_agent.py`.

144 runs (8 tasks x 3 arms x 2 models x 3 repeats), temperature 0. `done` is checked on the real state after each
run, and no run was rerun or dropped.

| arm | done | gpt-oss-120b | qwen3.6-35b-a3b | tool errors / run | turns | prompt tokens / run |
|---|---:|---:|---:|---:|---:|---:|
| flat (10 nearest) | **24/48** | 10/24 | 14/24 | 0.38 | 3.8 | 6,211 |
| all 126 tools | **48/48** | 24/24 | 24/24 | 0.27 | 4.4 | 69,461 |
| toolgraph | **45/48** | 22/24 | 23/24 | 0.88 | 7.3 | 12,819 |

Per task (both models, 6 runs each):

| arm | sqlite_insert | memory_obs | memory_relation | git_branch | fs_nested | fs_move | time_to_db | git_to_file |
|---|---|---|---|---|---|---|---|---|
| flat | 0/6 | 0/6 | 6/6 | 3/6 | 6/6 | 6/6 | 3/6 | 0/6 |
| all | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| toolgraph | 6/6 | 5/6 | 6/6 | 5/6 | 6/6 | 6/6 | 5/6 | 6/6 |

Measured against the pre-registered expectation:

- **toolgraph vs flat:** toolgraph is ahead, 45/48 against 24/48. The gap sits on sqlite_insert, memory_obs,
  git_branch, time_to_db and git_to_file.
- **The expectation was wrong on `all`:** it did not merely come "close to toolgraph"; it beat it, 48/48 against
  45/48. On this catalog both models handle 126 tool definitions in one prompt, at 5.4x toolgraph's prompt tokens
  (69k against 13k per run; 88k for qwen).
- **Where the graph pays off:** fewer tokens. It does not finish more tasks than giving the model everything. The
  token gap grows with the catalog, and the context ceiling is the model's. This run does not test that ceiling.
- **Errors are higher with toolgraph:** 0.88 tool errors per run against 0.27 for all. Of the 31 failed tool calls,
  16 were argument validation errors on memory tools: mostly qwen passing a string where a list was expected. 11 were
  calls with a malformed name (`server.memory...` or an empty name). It also takes more turns: 7.3 against 4.4.

Why flat fails, and how quietly:

- 14 of its 24 failures have zero tool errors: the model reports success on a wrong end state.
- **sqlite_insert:** no schema tool is among the 10 nearest. Both models create a new table and insert into that,
  then report "successfully added".
- **memory_obs:** 9 of the 10 nearest tools are github pull-request tools, pulled in by "reviews pull requests";
  `memory.create_entities` is missing. gpt-oss stops at "Grace does not exist".
- **git_to_file:** no `filesystem.write_file` among the 10 nearest. The models try `gitlab`/`github` file tools
  (not running), or stop.

The three toolgraph failures:

- gpt-oss memory_obs: empty and malformed `call_tool` names (`server.memory.add_observations`), then `add_observations` on a missing entity; it never created Grace.
- gpt-oss git_branch: it reset and wandered.
- qwen time_to_db: it read the table but wrote no row with the date.

Restarts:

- The full run was started 4 times. Every restart threw away all results so far, as the pre-registration says.
- The three restarts were for these harness faults:
  1. A bare tool name crashed `call` (fixed in demo_agent.py: it now returns an error result).
  2. A 503 from the API outlasted tg.api's retries (fixed: the run is redone from a fresh reset after 120 s).
  3. qwen rebuilt the `notes` table with other columns, and the check crashed.
- For the third, the check now reads every column, and a dropped table counts as a failed task.
- The tasks were not changed.
- The discarded partial results are not used; the third attempt's are kept outside the repo.
- Raw runs: `results/large-agent-<model>.jsonl`. Table: `.venv/bin/python large_agent.py score`.

## Two example chains (find_tools on large.rl, verbatim edges)

**"Save the text 'hello graph' to /tmp/tg-large/reports/2026/q4/summary.md."** The parent directories don't exist.

```
step 1  filesystem.list_allowed_directories
step 2  filesystem.create_directory   needs list_allowed_directories (parameter: the allowed base directories)
step 3  filesystem.write_file         needs create_directory (precondition: "the parent directory of the target
                                      path exists before attempting to write the file")
```

**"Record in the memory knowledge graph that Ada mentors Grace."** Neither entity exists.

```
step 1  memory.create_entities, memory.open_nodes, memory.read_graph
step 2  memory.create_relations       needs create_entities (parameter: "relations need existing entity names;
                                      this tool creates the entities referenced by the 'from' and 'to' fields")
```

Where the chain falls short, as seen before the results:

- **git_branch:** add then commit is there, but `git_create_branch` and `git_checkout` are missing, because the main
  action is a commit and branching isn't one of its prerequisites.
- **time_to_db:** the chain holds only the sqlite steps. The time tool is "another part of the request", which the
  agent has to ask find_tools for again.
- **sqlite:** the chain has `list_tables` and `read_query` but not `describe_table`.
