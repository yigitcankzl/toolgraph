#!/bin/bash
# Keyless checks: the Results table, keyless search, the agent runs re-scored from their logs, the self-checks, the
# in-browser page against the server, the graph gate, the learned-edge demo (needs uvx) and the cold open on sqlite.
set -e  # no pipefail: grep -q closes the pipe early
trap 'echo "check: failed at check.sh line $LINENO"' ERR
cd "$(dirname "$0")"; P=.venv/bin/python; export OPENAI_API_KEY=
command -v uvx > /dev/null || { echo "check: needs uvx (from uv: https://docs.astral.sh/uv/) for the git and sqlite MCP servers"; exit 1; }
echo "check: 1/6 the Results table (reproduce.py) and keyless search"
$P reproduce.py > /tmp/tg-reproduce.txt
for n in "4.6%     5.0%" "46.3%    59.2%" "61.8%    70.5%" "63.0%    80.0%" "66.4%    80.0%" "76.2%    98.1%"; do grep -q "$n" /tmp/tg-reproduce.txt; done
$P eval/keyless_eval.py test | grep -q "D both           25/40"
$P eval/keyless_eval.py shown | grep -q "test (40): find_tools main tool 27, main tool or other_matches 34"  # 25 as measured (RESULTS), 27 since keyless_main (panel 12)
echo "check: 2/6 the recorded agent runs, re-scored from their logs, and the quick tests"
$P eval/large_agent.py score v2 | grep -E "^all models +(flat +25/48|toolgraph +48/48|all +48/48)" | wc -l | grep -qx 3
$P eval/large_agent.py score 1k | grep -qE "^all models +toolgraph +38/48"
$P eval/large_agent.py score 1k-host2 | grep -qE "^all models +toolgraph +44/48"
$P eval/large_agent.py score v3 | grep -E "^all models +(flat +19/48|toolgraph +45/48|all +43/48)" | wc -l | grep -qx 3
$P eval/large_agent.py score 1k-v3-host | grep -qE "^all models +toolgraph +46/48"
$P eval/large_agent.py score long | grep -E "^all models +(flat +0/10|toolgraph +2/12|all +3/12)" | wc -l | grep -qx 3
$P eval/large_agent.py score long-learned | grep -E "^all models +(toolgraph +3/18|toolgraph-learned +1/18)" | wc -l | grep -qx 2  # the long task after learning from the runs (RESULTS)
$P eval/long_learn.py score | grep -q "not met (learned 1, original 3, incomplete 0)"
$P eval/long_learn.py show | grep -q "judged: edges right 4, wrong 0; skills right 23, wrong 38 (harmful 8)"
$P eval/large_agent.py score long-learned2 | grep -E "^all models +(toolgraph +3/18|toolgraph-learned +5/18)" | wc -l | grep -qx 2  # learning from done runs only (RESULTS)
$P eval/long_learn.py score2 | grep -qF "claim rule (harmful skills 0: no, wrong skills fewer than 38: yes, learned >= large.rl, pooled and for each model: yes, <= 3 of 36 incomplete: yes): not met"
$P eval/long_learn.py score3 | grep -qF "claim rule (large-git.rl >= large.rl + 4, not fewer for either model, <= 3 of 36 incomplete): not met (large-git.rl 1, large.rl 1; gpt-oss-120b 0 vs 1, qwen3.6-35b-a3b 1 vs 0; incomplete 0)"  # long tasks, the git gap closed by hand (RESULTS)
$P eval/long_learn.py show2 | grep -q "judged: edges right 4, wrong 0; skills right 20, wrong 26 (harmful 1)"
$P tests/test_steps.py > /dev/null; $P eval/test_dataflow.py > /dev/null; $P tests/test_drift.py > /dev/null
$P toolgraph.py impact stores/demo.rl data/git-tools.json data/git-tools.changed.json > /dev/null && exit 1 || test $? -eq 1  # CI: a broken edge exits 1
$P eval/tokens.py | grep -qF "all 573 tool definitions 60554 tokens; the 15 tools returned for the 786 test requests 942 on average"  # README Use case
$P eval/feeds_eval.py | grep -q "all   n= 61  value in from_tool's output 14/61"
$P eval/audit_runs.py | grep -q "audit: ok"  # the gate and the scope replayed on the recorded runs (RESULTS)
$P eval/skill_transfer.py score | grep -E "claim \((gpt-oss-120b\): no, failed calls per task 0.50 -> 2.29, done 19 -> 23|qwen3.6-35b-a3b\): yes, failed calls per task 0.67 -> 0.04, done 24 -> 24|gpt-oss-120b, second run\): yes, failed calls per task 0.50 -> 0.00, done 20 -> 21)" | wc -l | grep -qx 3  # skill transfer re-scored from its logs (RESULTS)
$P eval/callpath_eval.py | grep -q "callpath: ok"  # each call's path through Toolgraph, replayed on the recorded runs (RESULTS)
$P eval/false_done_eval.py | grep -q "false-done: ok"  # not-done runs whose final reply said done, from the cached judge verdicts (RESULTS)
$P eval/domains_eval.py | grep -q "domains: ok"  # the recorded runs by domain and the benchmarks quoted from RESULTS (after the fact)
$P eval/domains_agent.py score new > /tmp/tg-domains-new.txt; grep -E "^all models (flat +6/44|toolgraph +47/48|all +36/48)" /tmp/tg-domains-new.txt | wc -l | grep -qx 3; grep -q "said done, was not flat 7 of 38  toolgraph 1 of 1  all 1 of 12" /tmp/tg-domains-new.txt  # new domains, re-scored from the logs and the cached judge (RESULTS)
$P eval/noedges_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 38, toolgraph-noedges 29; gpt-oss-120b 19 vs 9, qwen3.6-35b-a3b 19 vs 20; incomplete 0)"  # graph removed, the same search with no edges, re-scored from the logs (RESULTS)
TG_TAG=noedges2 $P eval/noedges_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 41, toolgraph-noedges 38; gpt-oss-120b 22 vs 15, qwen3.6-35b-a3b 19 vs 23; incomplete 0)"  # graph removed, second run after the no-match fix (RESULTS)
TG_TAG=guards $P eval/noedges_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): met (toolgraph 46, toolgraph-noedges 33; gpt-oss-120b 22 vs 12, qwen3.6-35b-a3b 24 vs 21; incomplete 0)"  # guards and the environment graph on, graph removed (RESULTS)
$P eval/domains_agent.py score catsize | grep -E "^ *(126  all models all +42/48|126  all models toolgraph +43/48|300  all models all +38/45|300  all models toolgraph +45/48|506  all models all +41/48|506  all models toolgraph +45/48| any  all models toolgraph-host +43/48)" | wc -l | grep -qx 7  # catalog size, re-scored from the logs (RESULTS)
$P eval/neo4j_agent.py | grep -q "neo4j: ok"  # Neo4j's MCP servers on Relate, re-scored from the logs and the cached judge (RESULTS)
$P eval/neo4j2_agent.py | grep -q "neo4j2: ok"  # Neo4j's MCP servers after the fix: 8 new tasks and the dev rerun, re-scored from the logs and the cached judge (RESULTS)
$P eval/neo4j3_agent.py | grep -q "neo4j3: ok"  # Neo4j's MCP servers, fix v2: 8 new tasks, re-scored from the logs and the cached judge (RESULTS)
$P eval/neo4j5_agent.py score | grep -qF "claims: incomplete 0 of 144 (ok); near all tools (toolgraph >= all - 4): met (37/48 vs 39/48); beats all tools (toolgraph > all): no; ahead of 10 nearest (toolgraph >= flat + 10): met (37 vs 12/48); prompt tokens per run toolgraph / all: 27.0k / 137.8k"  # Neo4j's servers, open models on the makerspace, re-scored from the logs and the cached judge (RESULTS)
$P eval/codex_agent506.py run6 score | grep -q "primary (done 8 >= 8 - 1): met; secondary 1 (failed calls/run 0.62 < 1.00): met; secondary 2 (uncached input/run 10,773 < 15,880): met"  # Codex run 6, re-scored from the committed rows (RESULTS)
$P eval/codex_agent506.py run6 score | grep -q "primary (done 16 >= 16 - 2): met; secondary 1 (failed calls/run 0.88 < 1.12): met; secondary 2 (uncached input/run 10,385 < 18,086): met"  # run 6 pooled with its second rep
$P eval/codex_agent506.py run6 score | grep -qF "calls to tools measured failing on Relate: all 12 in 7 of 16 runs; toolgraph 0 in 0 of 16 runs"  # the Codex 12 -> 0 (README, page)
$P hybrid.py | grep -q "hybrid: ok"  # auto mode: hints from required edges, the nearest-tool redirect, the token budget
$P eval/hybrid_agent.py | grep -q "hybrid-eval: ok"  # hybrid auto mode (all+graph vs all), re-scored from the logs and the cached judge (RESULTS)
$P eval/mcpmark_agent.py | grep -q "mcpmark: ok"  # MCPMark (external benchmark, its verify.py checks): the 306 runs re-scored from the logs and the cached judge (RESULTS)
$P eval/mcpmark_official.py score | grep -qF "claim rule (toolgraph 32 vs plain 40 of 102; helps if >= plain + 5, hurts if <= plain - 5; incomplete plain 0, toolgraph 0, at most 5 each): hurts"  # MCPMark's own harness, plain vs Toolgraph in front, re-scored from the run rows (RESULTS)
$P eval/mcpmark_official.py score2 | grep -qF "claim rule (toolgraph-v2 32 vs plain mean 34 of 102 (runs 40, 28); helps if >= mean + 5, still hurts if <= mean - 5, else matches; at most 5 incomplete per arm): matches"  # MCPMark's own harness re-run after the fix (RESULTS)
$P eval/mcpmark_official.py score-data | grep -qF "claim rule (toolgraph-data 54 vs toolgraph 57 of 60; helps if >= toolgraph + 4, hurts if <= toolgraph - 4; at most 3 incomplete per arm, most 0): no measured difference"  # PREREG "The data graph" (RESULTS)
$P eval/mcpmark_agent.py use-check | grep -q "mcpmark-use: ok"  # "Using the found tools": the 340 scored runs (easy both arms, standard new arm) and the 240 exploratory ablation runs re-scored from the logs, the claim line pinned (RESULTS)
$P eval/mcpmark_agent.py ledger-check | grep -q "mcpmark-ledger: ok"  # the effect ledger on MCPMark easy (19 tasks x 2 x 3, both arms) and standard, re-scored from the logs and the cached judge (RESULTS)
$P eval/mcpmark_agent.py grain-check | grep -q "grain-eval: ok"  # the grain guard on MCPMark easy postgres (10 tasks x 2 x 3, both arms) and standard postgres, re-scored from the logs, the claim line pinned (RESULTS "Grain guard")
$P eval/mcpmark_agent.py fsidx-check | grep -q "mcpmark-fsindex: ok"  # file contents in the graph on MCPMark easy filesystem (9 tasks x 2 x 3, both arms) and standard filesystem, re-scored from the logs (RESULTS)
$P eval/bfcl_agent.py | grep -q "bfcl: ok"  # BFCL multi-turn base (external benchmark, its simulators and checker): the 900 test runs and the 50 calibration runs re-scored from the logs' verdicts, the claim line pinned (RESULTS)
B=${BFCL_HOME:-../extbench/bfcl}; if [ -d "$B/g" ]; then BFCL_HOME=$B $P -I eval/bfcl_agent.py rescore | grep -q " 0 differ"; fi  # with the BFCL clone present: its unmodified checker again on every logged run
$P eval/scoreboard_eval.py | grep -q "scoreboard: ok"  # each run scored on outcome, order and honesty, re-scored from the logs (RESULTS)
echo "check: 3/6 self-tests (refine-checks, ecosystem, serve, memory, fails-here, guards, env, context note, skills, init, plan)"
$P toolgraph.py refine-checks --selftest | grep -q "refine-checks: ok"  # the check-step pass on a tiny store (PREREG "Check steps marked required")
$P eval/ecosystem.py > /tmp/tg-ecosystem.txt; grep -q "ecosystem: ok" /tmp/tg-ecosystem.txt  # what the 1,003 tools depend on: Cypher over large1k-checked.rl and large1k.rl, flagged edges left out, the hand checks (RESULTS)
grep -qF "refine-checks claim (>= 60% of not-needed demoted: no, at most 1 always: yes, precision >= 27.5%: no): not met" /tmp/tg-ecosystem.txt  # the pass scored on the fresh sample
$P serve.py 2>&1 | grep -q "serve: ok"; $P memory.py | grep -q "memory: ok"
$P tests/test_fails_here.py | grep -q "fails-here: ok"  # what fails on your setup: a tool failing the same way in 2 runs becomes a proposed fact; after accept-fact, find_tools marks it not a step (fake stdio server)
$P tests/test_guards.py | grep -q "guards: ok"  # call_tool guards (on by default; TOOLGRAPH_GUARDS=0 off): read-only prerequisites run first (Graph Mug: list_tables before write_query), a required state change not run refuses the call, an argument not in its source's result, a write into an unlisted table, the VERIFIED_BY read after a write (fake stdio servers)
$P tests/test_env.py | grep -q "env: ok"  # the environment graph: a second session gets the tables with no list_tables call, a CREATE TABLE makes them stale and they are re-read, a wrong table is caught in a fresh session (fake stdio sqlite)
$P tests/test_handoff.py | grep -q "handoff: ok"  # the session handoff: a new session's first find_tools says what the last one changed and left failing (rows inserted, a folder made, a failed push), a failure resolved in its session is not listed, a read-only session hides nothing, TOOLGRAPH_ENV=off (fake stdio servers)
$P tests/test_context_note.py | grep -q "context-note: ok"  # the context-window line: the first find_tools answer ends with the running servers' tools and schema tokens vs what the session loaded, matching a direct count; not repeated; toolgraph://session/context cumulative; TOOLGRAPH_CONTEXT_NOTE=off (fake stdio servers)
$P plugin/hooks/guard.py check | grep -q "guard check: ok"  # the Claude Code plugin hooks on a copied store: missing required steps, store-fact deny, skill anti-pattern context, SessionStart skills; bash_memory.py check: Bash fail -> fix -> FIXED_BY, the notes, noise, concurrency, latency
$P tests/test_skills_mcp.py | grep -q "skills-mcp: ok"
$P tests/test_workflow.py | grep -q "workflow: ok"  # run_workflow: a skill learned from 2 runs (create_directory -> write_file) run again with a new path param, missing params run nothing, a failed step stops it, the guards path (real filesystem server, npx)
$P tests/test_weak.py 2>/dev/null | grep -q "weak: ok"  # keyless answers: same-server rival flag, a write request's per-server choices, a weak answer unnumbered, optional state changes only_if_needed; the main pick by request words, "one of" across servers, run_by, no tool fits, "after creation" edges out of the steps
$P tests/test_expose.py 2>/dev/null | grep -q "expose: ok"  # TOOLGRAPH_EXPOSE / TOOLGRAPH_STATE over stdio (off by default; PREREG "Using the found tools")
$P tests/test_down.py | grep -q "down: ok"  # a server that failed in the session (unknown server, exited, never started) is left out of find_tools, said once
$P tests/test_refuse.py | grep -q "refuse: ok"  # a refused call names the same operation on another server (alternatives fix edges)
$P scripts/judges_refs.py | grep -q "judges-refs: ok"  # JUDGES.md's Relate table: every file:line is the line its anchor names
$P tests/test_direct.py | grep -q "direct: ok"  # a tools/call by a tool's own name ("execute_sql") reaches postgres-mcp.execute_sql over stdio; plan_code/run_code only with TOOLGRAPH_CODE=on
$P ledger.py | grep -q "ledger: ok"; $P tests/test_ledger.py 2>/dev/null | grep -q "ledger-mcp: ok"  # TOOLGRAPH_LEDGER: effects as graph data, the tally over stdio on the filesystem server (off by default; PREREG "The session's effect ledger")
$P grain.py | grep -q "grain: ok"; $P tests/test_grain.py 2>/dev/null | grep -q "grain-mcp: ok"  # TOOLGRAPH_GRAIN: data profile + grain notes, in process and over stdio (off by default; PREREG "Grain guard")
$P fsindex.py | grep -q "fsindex: ok"; $P tests/test_fsindex.py 2>/dev/null | grep -q "fsindex-mcp: ok"  # TOOLGRAPH_FSINDEX: file contents as graph data, grep_files and the coverage line, in process and over stdio (off by default; PREREG "File contents in the graph")
$P datagraph.py check | grep -q "datagraph: ok"; $P tests/test_datagraph.py 2>/dev/null | grep -q "datagraph-mcp: ok"  # TOOLGRAPH_DATA: profiled results, rows an UPDATE/DELETE changed, "did you mean", toolgraph data add; in process and over stdio (off by default; PREREG "The data graph")
$P init.py check | grep -q "init: ok"  # init on temp configs (Claude Desktop, VS Code): dry run, --write, --undo
$P toolgraph.py plan "commit my changes to git" stores/demo.rl --mcpfs | grep -o "/tools/[a-z_]*" | tr '\n' ' ' | grep -qx "/tools/git_status /tools/git_add /tools/git_diff_staged /tools/git_commit "
$P toolgraph.py plan "commit my changes to git" | grep -q "^.venv/bin/python mcp_tools.py call catalogs/servers.demo.json git.git_commit "
$P toolgraph.py plan "send an email to my boss" | grep -q "^# No tool in this catalog holds any of the request's words (boss, email, send)"  # was a weak "# No plan" (panel 12: no tool fits)
echo "check: 4/6 the page in the browser on Relate WASM; the static build covers every /api path"
$P tests/test_site.py > /dev/null  # site/find.js on Relate WASM: the old page, the static site's find (feeds included), why and tool on 4 stores, and the hero's pasted tools/list built keyless in the tab (site/build.js)
$P scripts/export_static.py check | grep -q "static: ok"  # every /api path the pages call is in the static build, the recorded skill loop finished
$P tests/test_layers.py | grep -q "layers: ok"  # the explorer's three layers (/api/layers, static api/layers.*): tools, environment and memory joined on the tool's name, the recorded session on large.rl, an empty layer says how to fill it
$P tests/test_acts.py | grep -q "acts: ok"  # the page's Acts graph quotes three edges of large.rl as stored (relationship, kind, reason); Ask Relate's presets return their rows on the recording
echo "check: 5/6 the stores: contracts, invariants, edges as committed, VERIFIED_BY"
$P contracts.py check stores/demo.rl > /dev/null; $P contracts.py check stores/large.rl > /dev/null
$P contracts.py check --invariants stores/demo.rl stores/large.rl stores/large1k.rl stores/large1k-checked.rl > /tmp/tg-invariants.txt || true  # exits 1: known violations (RESULTS)
for n in "stores/demo.rl: invariants required-acyclic 0, cross-server-dataflow 0, reason-and-source 0, one-known-kind 0, reason-direction 0, server-prefix 0" \
         "stores/large.rl: invariants required-acyclic 0, cross-server-dataflow 1, reason-and-source 0, one-known-kind 0, reason-direction 1, server-prefix 0" \
         "stores/large1k.rl: invariants required-acyclic 2, cross-server-dataflow 18, reason-and-source 0, one-known-kind 4, reason-direction 3, server-prefix 0" \
         "stores/large1k-checked.rl: invariants required-acyclic 2, cross-server-dataflow 18, reason-and-source 0, one-known-kind 4, reason-direction 3, server-prefix 0"; do
  grep -qxF "$n" /tmp/tg-invariants.txt; done  # pinned per store: a new violation fails
$P tests/test_invariants.py | grep -q "invariants: ok"  # mutation test: each bad edge in a temp copy is caught by its invariant
$P contracts.py edges stores/demo.rl | diff -q - stores/demo.edges.txt; $P contracts.py edges stores/large.rl | diff -q - stores/large.edges.txt
$P verify.py 2>&1 | grep -q "verify: ok"; $P verify.py check stores/demo.rl stores/large.rl stores/large1k.rl > /dev/null  # VERIFIED_BY: rule self-check, edge invariants
for s in demo large large1k; do $P verify.py edges stores/$s.rl | diff -q - stores/$s.verified.txt; done  # the VERIFIED_BY edges as committed
$P eval/verify_agent.py score | grep -q "verify-eval: ok"  # the verify-step runs re-scored from their logs and cached verdicts (RESULTS)
echo "check: 6/6 the live demos on real MCP servers (learned edge, skill loop, agent framework, cold open)"
L=$(mktemp -d); $P demos/learn_demo.py "$L" > /dev/null; rm -rf "$L"  # on failure it prints one "Live run failed" line
L=$(mktemp -d); $P demos/skill_loop_demo.py "$L" | grep -q '"failed_calls_after": 0'; rm -rf "$L"  # a run fails once, the graph writes a skill, the next agent follows it
uv run -q --script examples/openai_agents_agent.py --check 2>/dev/null | grep -q "example --check: ok"  # an agent framework (OpenAI Agents SDK) starts serve.py over stdio through its own MCP client and lists its tools, no LLM (README "Use it from an agent framework")
$P eval/chain_agent.py selftest | grep -q "chain selftest: ok"  # sessions in a chain (no LLM): scripted calls on the real servers pass each session's check, wrong ones hit its trap, carry keeps the environment graph and the memory across sessions and fresh starts empty
$P eval/fresh_agent.py selftest | grep -q "fresh selftest: ok"  # the new-task guards A/B (no LLM): reset fails every check, a scripted end state passes each, the traps fire
$P eval/refusal_agent.py selftest | grep -q "refusal selftest: ok"  # refusals in real runs (no LLM): reset fails every check, a scripted end state passes each, a new table fails it
$P eval/fresh_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 44, toolgraph-noedges 43; gpt-oss-120b 21 vs 21, qwen3.6-35b-a3b 23 vs 22; incomplete 0)"  # the guards A/B on new tasks, re-scored from its logs (RESULTS)
$P eval/refusal_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): met (toolgraph 40, toolgraph-noedges 32; gpt-oss-120b 19 vs 16, qwen3.6-35b-a3b 21 vs 16; incomplete 0)"  # refusals in real runs, re-scored from its logs and kept graphs (RESULTS)
TG_FRESH=1k $P eval/fresh_agent.py score | grep -qF "claim rule (toolgraph >= toolgraph-noedges + 6, not fewer for either model, <= 5 of 96 incomplete): not met (toolgraph 26, toolgraph-noedges 32; gpt-oss-120b 10 vs 16, qwen3.6-35b-a3b 16 vs 16; incomplete 0)"  # the guards A/B on 1,003 tools, re-scored from its logs (RESULTS)
$P eval/chain_agent.py score | grep -qF "proposed rule (carry later-session done >= fresh + 6, not fewer for either model, <= 5 of 48 chains incomplete): not met (carry 64, fresh 64 of 94; gpt-oss-120b 24 vs 30, qwen3.6-35b-a3b 40 vs 34; incomplete 1)"  # sessions in a chain, re-scored from its logs (RESULTS)
$P eval/replay_coldopen.py | grep -q "coldopen: ok"
echo "check: ok"
