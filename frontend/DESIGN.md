# Toolgraph site: design brief for every section

Reference: https://temporal.io (screenshots in /home/kizil/Desktop/hackathon/relate/ux-refs/temporal-full.png and
temporal_io*.png). Near-black page, thin large headlines (weight 300), one violet accent, an interactive
"watch it fail, then recover" demo, boxy diagrams with thin lines, thin-bordered panels. Calm, engineered, not flashy.

## Audience and job
Hackathon judges (Relate by Neo4j) and developers who have never heard of Toolgraph. In 10 seconds they must get:
"AI agents pick the right tool but skip the steps that have to run before it. Toolgraph is a map of those steps,
stored in Neo4j Relate; the agent asks once and gets every step in order, with the reason." Then: proof (real runs,
numbers), how it works (3 steps), built on Relate, it keeps itself right (learns, notices changes), what else the
agent gets, provenance. The hero is the "try it" box. Arrows on every diagram point in run order.

## Tokens
Use only the CSS variables in src/styles.css (colors, fonts, sizes, .btn, .panel, .panel-head, .log, .row, .wrap,
.section). Fonts: Geist (300 headlines, 400 body), Geist Mono only for real code: tool names, calls, Cypher, logs.

## Rules (the client rejected AI-looking pages)
- Plain words for the reader, not the system: "steps that must run first", not "prerequisite edges". Technical terms
  (Cypher, graph type, MCP) appear second, muted, for those who want them.
- Sentence case everywhere. No all-caps labels, no eyebrow labels above headings, no "→" appended to buttons or links,
  no " · " joined meta strings, no emoji, no exclamation marks.
- No identical rounded card grids with shadows, no gradient washes as decoration. Panels are flat (--raise, 1px --line).
- Numbered markers only where the content is a real sequence (the 3 steps of how it works, the demo stepper).
- Motion: only motion that shows order, flow or a tally, once: the hero graph's load (servers appear middle out), its
  route drawn step by step with a short dash running each required line in run order; the scoreboard filling run by
  run on first view as its totals count the passes drawn; How it works' arrows drawing tail to head on first view; the
  drift flag spreading from git_add to each step; plus click answers (play, expand, press). Helpers in src/motion.jsx
  (IntersectionObserver, no library); nothing waits more than ~1 s; reduced motion shows the final state at once.
  No fade-in-on-scroll per section, no hover bounce, no count-up for its own sake.
- Left-align body text; headings may center only in the hero and the demo intro.
- Accessible: buttons are <button>, visible focus, alt text on images/SVG (role="img" + aria-label), contrast >= 4.5.
- Responsive down to 375 px wide. On a phone (<= 760 px, src/layout.jsx NARROW) keep each section short without
  hiding its message or numbers: secondary detail folds (Fold: open on a wide screen, folded on a phone; `bare` leaves
  the wide layout untouched), the demo's log and timeline are two tabs (the end of a run opens the outcome), the
  scoreboard shows one arm at a time behind a switch that carries every arm's total.
- Every number must be one of the verified facts below. Never invent data; the demo plays recorded runs as they are.

## Verified facts (from README.md / RESULTS.md)
- 8 held-out tasks on 126 real MCP tools from 15 official servers, 2 models x 3 runs = 48 runs per arm, pre-registered:
  10 nearest tools (search) 19/48 done; Toolgraph 45/48 at 17.9k prompt tokens a run; all 126 tools in the prompt 43/48
  at 87.8k tokens a run (an addendum arm). So: about the same result as loading everything, at a fifth of the tokens.
- Same 8 tasks on 1,003 real tools (290k tokens of tool descriptions; loading them all is refused by the API):
  Toolgraph 46/48 (pre-registered, bar 40) only when searching the servers the host runs (66 tools, which would fit in
  the prompt); the pre-registered run without that filter got 38/48 (bar missed). Not shown on the page.
- On the held-out tasks the all-tools arm made fewer failed calls than Toolgraph (3 vs 20 in 48 runs; 5.5 vs 7.4 turns).
- Not claims: argument repair (no measured effect), "every call goes through it" (78 of 777 calls bypassed call_tool),
  the TaskBench / NESTFUL / SkillRet gains (per-action search, not the graph).
- First 8 tasks, 126 tools (second run): 10 nearest 25/48, all tools 48/48, Toolgraph 48/48.
- 573-tool benchmark (ToolLinkOS), 786 test requests: the 15 tools returned hold every tool the request needs: embedding
  search 5.0% -> Toolgraph 59% (no labels) to 80% (20 hand-labelled tools, three builder models).
- Cold open: "Add a product called 'Graph Mug' that costs 12.5 to the shop database." Same model (qwen3.6-35b-a3b).
  Without Toolgraph the agent creates a new table "products", inserts the mug there and replies it succeeded; the
  shop's real table "items" is unchanged. With Toolgraph: list tables, read the schema, insert into items with a SKU.
- Said done, was not (RESULTS, PREREG rule; README wording): "given the 10 nearest tools, the agent told the user the
  task was done in 17 of 67 runs the servers show were not done (16 of the 67 ended with no reply)". Runs not done:
  10 nearest 67 of 125, Toolgraph 5 of 144, all tools 5 of 96. Toolgraph's 3 and all tools' 5 "said done" are one
  task with a strict check (SKU-named entities): give the not-done counts only, the rest behind the RESULTS link.
- Skill loop (demos/skill_loop_demo.py, live): run 1 calls git_checkout before git_create_branch, fails with git's error,
  recovers; run 2 goes right; memory.distil makes a Skill (USES, DISTILLED_FROM both runs, an AntiPattern GROUNDED_IN
  the failed call); export-skill writes SKILL.md, accept-skill puts it in the graph copy, serve.py lists it over
  skills/list, and a new session's find_tools returns it first and follows it with 0 failed calls. Scripted calls, no
  model. No cross-model transfer claim.
- Learns: demos/learn_demo.py deletes one true edge (git_checkout needs git_create_branch) from a copy; two sessions on the
  real git MCP server fail and recover; the memory store promotes the edge; find_tools returns it tagged "learned".
- Changes (drift): git_add's argument "files" renamed to "paths" upstream: 4 edges marked stale, the check exits 1.
- Where it works (/api/domains, eval/domains_eval.py, after the fact): 26 recorded tasks in 9 kinds of work (pooled sets
  v2, v3, long, new). The headline is counted on the page from the per-domain verdicts: Toolgraph ahead of the 10
  nearest tools in 6 of 9, behind (lower done rate) in none. Each row's replay is a recorded pair (domains.json
  "replay", a fixed rule: search not done and Toolgraph done, the domain's top trap, fewest calls), played by Demo.jsx.
  New domains (web research, reports, importing; 8 tasks): all tools 36/48, Toolgraph 47/48, 10 nearest 6/44; gpt-oss
  23/24 both ways; 11 of the 12 all-tools misses are qwen calling sqlite.query, a tool the server doesn't have.
- CODEX RUN 6, pooled (2 reps, arm order reversed in rep 1, 32 runs, 16 per arm, 0 incomplete; Hero.jsx CODEX, delete
  with it): the unmodified Codex CLI 0.145 (gpt-5.6-sol; it defers MCP tools behind its own search, PREREG run 3), 8
  new Neo4j tasks, 537 tools from 59 servers: done 16/16 both arms; calls to the two tools the graph records as failing
  on Relate (get_neo4j_schema: no APOC; write_neo4j_cypher refusing CREATE CONSTRAINT / INDEX) 12, in 7 of 16 runs,
  with Toolgraph 0; failed calls 0.88 vs 1.12 a run; input 103,113 vs 165,118 a run (38% fewer); uncached input 10,385
  vs 18,086 (43% fewer); wall 35 s vs 38 s; output 1,016 vs 854 (19% more with Toolgraph). Say "same accuracy", never
  "beat"; runs 1-5 did not win. Frontier.jsx quotes the run-email_index-*-rep0 logs, no numbers.
- Catalog size (domains.json "catalog_size", RESULTS "Catalog size"): the 8 held-out tasks; all tools in the prompt 42/48
  at 85k tokens a run (126 tools), 38/45 at 322k (300), 41/48 at 650k (506); Toolgraph 43/48 at 18.4k, 45/48 at 23.6k,
  45/48 at 25.4k (26x fewer tokens at 506). The pre-registered bar (Toolgraph >= all + 6 at 506) was missed, 45 vs 41.
- Beyond the 126-tool sets (domains.json "beyond", counted from the logs and checked against RESULTS by
  eval/domains_eval.py): Neo4j's MCP servers, 157 tools, 2 models x 3. First run (8 tasks): 10 nearest 9/47 (1
  incomplete), all tools 39/48 at 184.5k, Toolgraph 10/48 at 50.4k. After the first fix (8 new tasks): 9/48, all 37/48
  at 189.7k, Toolgraph 18/48 at 27.8k. Fix v2 (general builder passes in gaps.py, three store settings, no new hand
  edges; 8 new tasks written after the fix): 9/48, all 33/48 at 183.4k, Toolgraph 36/48 at 30.8k (both pre-registered
  claims met; about 6x fewer tokens; the +3 is gpt-oss only, 15 vs 12, qwen 21 vs 21). Say: the first two runs lost
  to loading every tool; now Toolgraph matches it, the +3 from one model and within run-to-run noise (all tools
  re-run: 43 -> 45 held-out, 37 -> 36 on the first-fix tasks). Fix v2's server pick is an LLM call: say it needs a key.
- MCPMark (outside benchmark: its authors' tasks and verify.py checks, Apache-2.0, commit cd45b7f; 51 standard
  filesystem and postgres tasks, 133-tool catalog, 2 models x 1): verify.py passes 10 nearest 29/101, Toolgraph
  36/101, all tools 36/101 (both pre-registered claims met); mean prompt tokens 708k / 639k / 815k (Toolgraph 22% under
  all, long runs; say it is the mean); 3 incomplete, one per arm; 66 of 101 Toolgraph runs also called tools directly (tolerant harness);
  18 of 51 tasks no arm passed. Say: matches all tools, 7 ahead of search; one repetition, a small margin.
- Hybrid auto mode (TOOLGRAPH_MODE=auto, off by default; not on the page): all tools re-run 45/48 vs all tools plus the
  graph 48/48 on the held-out tasks, 36 vs 36 on Neo4j's first-fix tasks (first run 37); bar (+4) missed by one run; the gain came from
  call_tool redirects of tool names that don't exist, not the hints.
- Verify before done (domains.json "verify" from results/verify.json, RESULTS "Verify before done"): with the opt-in
  verify step (VERIFIED_BY edges), 10 nearest tools on the first 8 tasks: said done when not 12 -> 4, done 24 -> 32 of
  47; Toolgraph on the held-out tasks 0 -> 1, done 45 -> 43, so TOOLGRAPH_VERIFY is off by default.
- Skills from done runs only (domains.json "skills", eval/long_learn.py's judge, RESULTS "Long tasks, learning from done
  runs only"): skills distilled only from runs the host reports done, refused when a step is not a tool or breaks a
  required order; harmful accepted skills 8 -> 1 (61 -> 46 accepted, 3 refused); the pre-registered rule (0 harmful)
  was missed on that one.
- Not on the page: what the 1,003 tools depend on (eval/ecosystem.py, /api/ecosystem). The hand check found only about a
  quarter of the 1,003-tool map's required edges always needed (precision 22.5% -> 25.7% after the check-step pass), so
  it stays in RESULTS, README and the explorer.

## API (app.py, Python; in dev Vite proxies /api to http://127.0.0.1:8000, which is running)
- GET /api/coldopen -> {runs: {flat, toolgraph}: {model, arm, request, calls: [{tool, error, result, arguments}], reply,
  done, "shop.db": {table: [[row values]]}}, chain: [{name, step}]}
- GET /api/runs -> [{id: "held-out" | "first" | "1k", title, tasks: {scenario_key: task text}, runs: [{model, arm:
  "flat" | "toolgraph" | "all", scenario, rep, done, turns, errors, prompt_tokens, calls: [...], reply}]}].
  calls[].result is cut at 200 characters in the logs. A call is failed if error is true/"True" or its result starts
  with an error text (Error, Database error, unknown server, EISDIR, ENOENT).
- GET /api/find?store=large|main&task=... -> {tools: [{name, role: "main"|"prerequisite"|"candidate", step,
  description, needs: [{tool, kind, reason, source, required, stale?}], weak_match?, other_matches?, confirm?}],
  flat: [names: what plain search returns, top 10], near, cypher: [{cypher, rows, ms, params}]}.
  store=large: 126 real tools; store=main: 43 demo tools. Keyless: search matches words.
- GET /api/why?store=&a=&b= -> {query, path: {chain: [names], reasons: [..], sources: [..]}}
- GET /api/domains -> {domains: [{domain, name, verdict, tasks, arms: {flat, toolgraph, all}: {done, runs, incomplete},
  trap, toolgraph_trap, replay: {set, model, line, pair, rep}}], all_tools: {text, new}, catalog_size, verify, skills,
  beyond: [{key, title, tasks, tools, arms: {flat, toolgraph, all}: {done, runs, incomplete, tokens, models}, link,
  direct? (MCPMark)}], benchmarks, benchmarks_excluded, results}.
- GET /api/falsedone -> {pooled: [{arm, runs, not_done, claims_done, no_reply, ...}], examples: [{key, model, task,
  reply, calls: [{tool, failed}], check_false}], ...}. GET /api/skillloop -> streamed lines of demos/skill_loop_demo.py, last
  line "__done__ ok {skill, skill_md, cypher, rows, find_tools, failed_calls_after, ...}" or "__done__ failed".
- GET /api/learn -> streamed text, one line at a time, last line "__done__ ok" or "__done__ failed" (takes ~10 s,
  needs uvx). GET /api/drift -> {change, changed, stale: [[a, b]], gate: {exit, output}}.
- GET /api/tool?store=&name= -> {tool: {name, server, description}, needs, needed_by: [{tool, kind, required, reason, source,
  stale}], skills: [{skill, description, reason}], guided_by: [{skill, reason}], cypher}. /api/why also returns cypher.
- The explorer (frontend/explorer.html, src/explorer/) is at /explorer: the whole graph of a store (large, main, skills,
  large1k), ?tool=, ?task= (&main=), ?a=&b=. Link to it for depth.

## Files
Each section owns src/sections/<Name>.jsx and, if needed, src/sections/<Name>.css (import it from the .jsx).
Don't edit another section's files, App.jsx, styles.css or this file; if you need a shared token, use what exists or
define it locally in your section's CSS.
