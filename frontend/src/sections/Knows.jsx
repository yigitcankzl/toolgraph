// What the agent knows at every call: the four layers under one story (tools in order, what's there, what happened
// last time, what worked), each with what Relate keeps and a line the agent gets. The lines are Toolgraph's own text:
// the guard's from tests/test_guards.py, the environment's from tests/test_env.py, the handoff from
// tests/test_handoff.py, the Bash line from plugin/hooks/bash_memory.py check (stand-in servers), the Codex line from the run-6 logs.
import { page } from "../api.js";
import "./Knows.css";

const ROWS = [
  ["Which tools, in what order",
    <><code>(:Tool)-[:DEPENDS_ON]-&gt;(:Tool)</code>, each with its reason; <code>FEEDS</code> (which result fills which
      argument) and <code>VERIFIED_BY</code> (the read that shows a write landed).</>,
    <><code>find_tools</code> returns the few tools a task needs, in run order. At the call the guards act on the edges:
      <span className="kn-line">Toolgraph ran sqlite.list_tables first (Read the list of existing tables to confirm the
        table referenced in the query): [{"{"}'name': 'items'{"}"}, {"{"}'name': 'orders'{"}"}]</span>
      <span className="kn-line">Toolgraph: not called: table 'products' is not in sqlite.list_tables's result (items,
        orders).</span></>, "#demo"],
  ["What's there",
    <><code>(:Table)-[:LISTED_BY]-&gt;(:Tool)</code> with its columns, <code>(:Dir)-[:CONTAINS]-&gt;(:File)</code>, in
      <code> &lt;store&gt;.env.rl</code>; a <code>CREATE TABLE</code> or a file write marks a listing stale.</>,
    <>The tables, columns and folders the agent saw, kept across sessions; a later session gets them without listing
      again:
      <span className="kn-line">sqlite tables (environment graph, seen …): items(cost, label, sku), orders</span></>,
    page("/explorer")],
  ["What happened last time",
    <><code>(:Session)-[:CHANGED]-&gt;(:Table)</code> or a folder or file, <code>-[:LEFT_OPEN]-&gt;(:Failure)</code>, built
      from the calls themselves, not an LLM summary.</>,
    <>The next session opens with one line:
      <span className="kn-line">Last session (…, task "Add three items to the shop database, make a sales report folder,
        then push"): inserted 3 rows into items; created reports/sales/; git.git_push failed: Error: remote rejected the
        push (non-fast-forward) (not resolved).</span></>, null],
  ["What worked, and what fails here",
    <><code>(:Skill)-[:USES]-&gt;(:Tool)</code> <code>DISTILLED_FROM</code> the runs, an <code>(:AntiPattern)</code> for
      the failed call, a <code>(:FailsHere)</code> fact you review, and per project <code>(:Command)-[:FIXED_BY]-&gt;(:Command)</code>.</>,
    <>Skills come first in <code>find_tools</code>; <code>run_workflow</code> replays an accepted one with no LLM per
      step. A measured fact keeps a tool out of the steps:
      <span className="kn-line">not a step: neo4j-cypher.get_neo4j_schema - … measured on Relate: get_neo4j_schema runs
        apoc.meta.schema and Relate has no APOC…</span>
      In Claude Code, before a Bash call:
      <span className="kn-line">Toolgraph: `npm test` failed here before (Cannot find module 'vitest'); `npm install`
        fixed it (once).</span></>, "#skills"],
];

export default function Knows() {
  return (
    <section id="knows" className="section pb" aria-labelledby="kn-title">
      <div className="wrap">
        <h2 id="kn-title" className="pb-intro">What your agent knows at every call</h2>
        <p className="pb-lead">
          Four things, kept in Neo4j Relate and joined on the tool's name: the tools and their order, what is there,
          what happened last time, and what worked. The MCP proxy acts on them in <code>call_tool</code>; in Claude Code
          the plugin puts them before every MCP and Bash call, even when the agent never asks.
        </p>
        <div className="pb-table" role="table" aria-label="What the agent knows at every call, how Relate keeps it, and what the agent gets">
          <div className="pb-row pb-head" role="row">
            <span role="columnheader">Your agent knows</span>
            <span role="columnheader">Kept in Relate as</span>
            <span role="columnheader">What it gets at the call</span>
          </div>
          {ROWS.map(([q, kept, gets, href]) => (
            <div className="pb-row" role="row" key={q}>
              <span role="cell" className="pb-q">{q}</span>
              <span role="cell" className="pb-alone kn-kept">{kept}</span>
              <span role="cell" className="pb-tg kn-gets">{gets}{href && <> <a href={href}>See it</a></>}</span>
            </div>
          ))}
        </div>
        <p className="kn-small">The quoted lines are Toolgraph's own text, from its tests on stand-in servers; the
          measured fact is from the Codex run's logs. The explorer shows the three layers in one graph.</p>
      </div>
    </section>
  );
}
