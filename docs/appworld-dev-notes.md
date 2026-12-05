# AppWorld, stage 1: dev notes (not a result yet)

Go/no-go check before agent runs on AppWorld (github.com/StonyBrookNLP/appworld, Apache-2.0): 457 APIs over 9 apps
plus Supervisor and ApiDocs; every app API takes an `access_token` from that app's `login`, whose password comes from
`supervisor.show_account_passwords` and whose username is the supervisor's email (`supervisor.show_profile`); ids come
from search and list calls. Dev split only (57 tasks); no test task was opened. Script: `eval/appworld_eval.py`;
counts per task id: `results/appworld-stage1.json`.

**Data rule.** AppWorld's data is released encrypted; anything derived from it (API text, graph edges, transcripts) is
not redistributed in plain text. The catalog (`catalogs/catalog.appworld.json`), the store (`stores/appworld.rl`), the
builder cache and the per-task tool lists stay out of git; only counts and task ids are committed.

**Install** (own venv in `relate/extbench/appworld/`, outside the repo): `pip install appworld` (0.1.3.post1),
`appworld install`, `appworld download data`: 46 s, 414 MB (venv 221 MB, data 193 MB from a 34 MB bundle; the test
sources unpack to `~/.appworld`, 2 MB). The script reads the data as JSON and parses solutions with `ast`; nothing
from AppWorld is imported or run.

**Catalog and graph** (product path, builder gpt-oss-120b, no labels, no hand edges): the function-calling docs (the
agent's view) with `required` and the success response schema (as `output_schema`) from the standard docs, named
`app.api`. `toolgraph.py index`, `refine-checks`, `contracts.py enrich`, `gaps.py feeds`: 457 tools, **1,015
`DEPENDS_ON` edges** (365 required; 401 tools have an edge to their app's login), **1,926 FEEDS edges** (849 best
sources). `contracts.py check --invariants`: cross-server-dataflow 9, one-known-kind 9 (left as built);
`check --feeds`: 0 on all five FEEDS invariants. The builder gave **no app's `login` a prerequisite**: without FEEDS,
nothing in the graph leads to the password list or the profile.

**FEEDS, built on dev.** Four builds of `gaps.py feeds`, scored against the data flow in the 57 dev solutions (82
distinct `(source API, API, argument)` pairs, 428 with repeats; e.g. `supervisor.show_account_passwords ->
spotify.login.password`, `spotify.show_playlist_library -> spotify.show_playlist.playlist_id`):

| Build | a FEEDS edge from the solution's source | as the best source | occurrences explained |
|---|---|---|---|
| v1: DEPENDS_ON targets + tools with a result field named like the argument, 25 candidates | 55/82 | 44 | (not kept) |
| v3: per argument its 8 likeliest; tools that take this tool's result (a token) excluded | 58/82 | 45 | 312/428 |
| **v4 (kept)**: candidates ordered by fewest inputs first | 55/82 | 47 | **330/428** |

v2 (description words as a fallback match) lost the password source for two logins (the candidate cap) and was
replaced by v3. v4 fixed the usernames (from `supervisor.show_profile.email`, not `show_account_passwords.account_name`
or another app's profile) for all logins but phone's. Misses left: file paths built from directory listings, values
taken from another app's data (a contact's email for Venmo), and ids the solution read from a different list than the
best source (song ids from a playlist rather than from search).

**Hand check** (30 FEEDS edges into the dev tasks' required APIs, seeded sample): 17/30 correct overall; **rank 0 (the
best source): 15/15**; ranks 1-2: 2/15 (another app's login for a token, another user's profile for a username). So
find_tools shows only the best source per argument.

**Retrieval** (each dev task's instruction; required APIs as AppWorld computes them, `apis.<app>.<api>` in the compiled
solution, minus `supervisor.complete_task`, which every agent has; mean 6.6 per task). complete@k: every required API
in the first k; recall@20 averaged over tasks; 57 tasks:

| Arm | complete@10 | complete@20 | recall@20 |
|---|---|---|---|
| flat (embedding top-k) | 0 | 0 | 0.399 |
| toolgraph (find, graph mode) | 0 | 0 | 0.469 |
| **toolgraph + FEEDS** | **7** | **16** | **0.767** |
| per-action mode (decompose) | 0 | 0 | 0.550 |
| per-action mode + FEEDS | 0 | 0 | 0.550 (decompose does not use FEEDS) |
| flat, keyless (full-text) | 0 | 0 | 0.335 |
| toolgraph, keyless | 0 | 0 | 0.515 |
| toolgraph + FEEDS, keyless | 6 | 10 | 0.815 |

Every dev task needs the profile and the password list, so without FEEDS no arm is ever complete. With FEEDS, 16 of
57 tasks have every required API in the first 20 and recall rises by 0.30; the rest mostly need a second main action
(another app, or a list call next to the main write) that the 20 slots do not reach.

**What BFCL taught, applied here.** (1) Extra logins: AppWorld tasks start with no token and the dev evaluators
compare `changed_model_names()` sets that never include login, so a login is needed and an extra one does not fail a
check (unlike BFCL); find_tools still says to reuse a token. (2) State-changing required steps: FEEDS makes an edge
required only for a required argument's best source; 396 of 849 best sources are write-named, 382 of them logins, 9
`send_password_reset_code` (the reset code argument), 5 others. (3) An empty find_tools answer must reach the agent
as serve.py's no-match reply. (4) Turns without a call: AppWorld ends only on `supervisor.complete_task`; stage 2
fixes what a text-only turn does before any run.
