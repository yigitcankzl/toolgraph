# Edge provenance and schema drift (branch `provenance`)

## What it adds

**Provenance.** Every `DEPENDS_ON` edge carries `source`, written when the edge is written:

| source | written by |
|---|---|
| `llm:<model>` | the first pass of `toolgraph.py index` / `build` (`infer_edges`), e.g. `llm:gpt-oss-120b` |
| `opus` | Claude Opus' first pass (`opus_build.py`) |
| `refine` | the vector + graph refine pass (`refine`, also Opus' batched refine) |
| `fix` | the check -> fix pass (`fixes`) |
| `label` | a hand-labelled tool (`apply_labels`) |
| `learned` | `memory.py accept` (the runs stay in the reason) |
| `vote` | `vote_rank.py` merged graphs (the votes stay on `votes`) |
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
`test_drift.py` checks changed / removed / new, dry run, the find_tools flag and the check on a tiny store.

## Backfill (backfill.py)

`backfill.py source` replays each demo build from the LLM caches only (empty API key, Claude CLI stubbed, the cache
copied as symlinks so a miss can't write into it) through the same index code that now writes `source`, and gives
an edge the replay's source only if the replay has it with the same kind, required flag and reason. Every edge
matched; none is `unknown`:

| store | edges | sources |
|---|---|---|
| `demo.rl` (built as `demo-opus.rl`) | 79 | opus 75, refine 4 |
| `skills/demo-skills.rl` (copy of demo.rl + skills) | 79 | opus 75, refine 4 |
| `demo-gptoss.rl` (built as `demo.rl`) | 62 | llm:gpt-oss-120b 53, refine 9 |
| `demo-labelled.rl` | 52 | llm:gpt-oss-120b 39, refine 8, label 5 |
| `toollinkos-o5v4.rl` | 1834 | vote 1834 (vote_rank.py wrote every edge, all carry votes) |

What could not be derived from the caches: the model name. The cache files hold answers, not the model; `gpt-oss-120b`
is toolgraph's default `LLM` (no `LLM_MODEL` in `.env`) and what docs/details.md says built these graphs. The
`refine` source doesn't name its model (gpt-oss-120b in all demo stores, by the same default).
The other ToolLinkOS stores (v1-v6, f*, o5, o5b, o5e, f5e, ...) are left without a source: their builds could be
replayed the same way, but each is a 573-tool rebuild per store and the unions (f5e, o5e) would need their parts
first; not cheap, so not done. `contracts.py provenance` shows them as `(not recorded)`. `large.rl` (added on main
after this branch started) has neither `source` nor `def_hash`; `backfill.py` can cover it once merged (add it to
`STORES` with the name it was built under).

`backfill.py def_hash`: all 43 tools of the four demo stores hold exactly the definitions of `catalog.demo.json`
(description, parameters, input schema), so each gets the catalog entry's hash; `drift catalog.demo.json <store>`
reports no change on any of them. Stores with a graph type got the current one.

## Checks, before vs after

- `reproduce.py`: identical table (4.6/5.0, 46.3/59.2, 61.8/70.5, 63.7/77.6, 66.8/76.8, 76.2/98.1).
- `env -u OPENAI_API_KEY .venv/bin/python test_site.py`: 24 of 24; `test_steps.py`: ok; `serve.py` self-asserts pass;
  `test_drift.py`: ok.
- Snapshot of `serve.find_tools` and `serve.plan_code` on the 24 `test_site.TASKS`, `demo.rl` and `demo-gptoss.rl`,
  keyless, taken on main before any change and after the last commit: `plan_code` byte-identical; `find_tools`
  identical after removing `needs[].source` (demo.rl: opus 80, refine 3 entries; demo-gptoss.rl: llm:gpt-oss-120b
  50, refine 20). No `stale` key appears (no stale edges in committed stores).
- `site/graph.json` regenerated: identical except the new `source` per dependency; `site/find.js` loads it.

## Drift demo (copy of demo.rl in /tmp)

`/tmp/drift-demo/catalog.json` is `catalog.demo.json` with `git_commit`'s parameter `message` renamed to `msg`
(input schema properties and required, parameters).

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
  {"tool": "git.git_diff_staged", "kind": "state_read", "reason": "reads what will be committed", "source": "opus", "stale": true},
  {"tool": "git.git_status", "kind": "precondition", "reason": "checks that staged changes exist", "source": "opus", "stale": true},
  {"tool": "git.git_add", "kind": "precondition", "reason": "changes must be staged before a commit", "source": "opus", "stale": true}]}

$ .venv/bin/python contracts.py check /tmp/drift-demo/demo.rl
/tmp/drift-demo/demo.rl: 0 cycles, 0 edges without a reason, 3 stale edges (a tool's definition changed since index)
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
/tmp/drift-demo/demo.rl: 0 cycles, 0 edges without a reason, 0 stale edges (a tool's definition changed since index)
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

## Limits

- `toolgraph.py index` on a changed catalog rebuilds everything (so nothing is stale afterwards), but its LLM cache
  is keyed by tool name, so a changed tool gets its old cached answer. Use `reindex` after `drift`.
- `reindex` doesn't run the check -> fix pass or re-apply hand labels, and doesn't refresh the changed tool's
  `CONSUMES` / `PRODUCES` / `mutates` (run `contracts.py enrich` / `risk` again). Edges into a changed tool from
  unchanged tools stay stale (those tools were not asked again); it prints them.

## Merge notes

- `toolgraph.py`: `fixes`, `refine`, `infer_edges` (new `only=` argument), `apply_labels` set `source`; `load` now
  calls the new `write_edges` (same CREATE plus `source`); `index` uses the new `catalog()` (also reads a
  servers.json) and sets `def_hash`; new `catalog`, `def_hash`, `TOUCHING`, `drift`, `reindex`; `drift` / `reindex`
  CLI commands; docstring lists index / drift / reindex.
- `serve.py`: `tool_entries` (needs entries get `source`, and `stale: true` only when stale).
- `contracts.py`: `GRAPH_TYPE` (Tool `def_hash`; DEPENDS_ON `source`, `stale`, `stale_since`), `WHY` (+ `sources`),
  new `PROVENANCE`, `STALE`, `check(stores, fail_stale=False)`, CLI `provenance` and `check ... --fail-stale`.
- `export_site.py`: `main` exports `d.source`; `site/find.js` `LOAD` keeps it; `site/graph.json` regenerated.
- `memory.py`: one line in `accept` (`source: 'learned'` in the CREATE). The skills-memory branch also edits
  memory.py; this is the only change here.
- `opus_build.py` (`first_pass`, `refine`), `transfer.py` (`edges_of` returns `source`), `vote_rank.py` (`build`
  sets `source = 'vote'`).
- New: `backfill.py`, `test_drift.py`. Stores changed (properties only, edges and tools the same): `demo.rl`,
  `demo-gptoss.rl`, `demo-labelled.rl`, `skills/demo-skills.rl`, `toollinkos-o5v4.rl`.
- README's model line would become
  `(:Tool {name, description, server, schema, def_hash, emb})-[:DEPENDS_ON {kind, required, reason, source, stale, votes}]->(:Tool)`.

## Proposed README text (for "Explainable and governable")

- **Every edge says where it came from.** `DEPENDS_ON` carries `source`: the builder model's first pass
  (`llm:gpt-oss-120b`, `opus`), the refine pass, a check -> fix pass, a hand label, a learned edge (with its runs) or
  a vote across builder graphs. `find_tools` returns it with each prerequisite, `contracts.py why` prints it on each
  step of the path, `contracts.py provenance` counts the graph by source (demo.rl: 75 from Opus, 4 from refine).
- **It notices when a tool changes.** Indexing stores a hash of each tool's definition. `toolgraph.py drift
  <catalog|servers.json> <store>` marks the edges of changed or removed tools `stale` (with the date) and lists new
  tools; `find_tools` flags a stale prerequisite, `contracts.py check` warns (or fails with `--fail-stale`), and
  `toolgraph.py reindex` rebuilds only the changed tools, which clears the flag on the edges it rewrites.
