// The problem, as the questions an agent has, with what happened in recorded runs (README "What the graph knows").
import "./Problem.css";

const ROWS = [
  ["What must run before this tool?",
    <>In the Graph Mug run, search handed over <code>write_query</code> but not <code>list_tables</code>: the agent made a
      table of its own, inserted there and said it added the mug.</>,
    <>A <code>DEPENDS_ON</code> edge with its reason: list the tables, read the schema, then write to the real
      table.</>, "#demo"],
  ["Does this tool work on my database?",
    <>The Codex CLI called <code>get_neo4j_schema</code> on Relate, which has no APOC: 12 calls to tools measured
      failing there, in 7 of 16 runs.</>,
    <>Measured once and kept on the edge: “not a step: needs APOC, use <code>relate.get_schema</code>”. None in
      16 runs.</>, "#frontier-client"],
  ["What did the last failed run teach?",
    <>Nothing: each session starts over and can make the same failed call again.</>,
    <>A failed-then-fixed run becomes a skill, a <code>SKILL.md</code> served over MCP. Skills learned from one
      model's runs cut the other's failed calls per task: qwen 0.67 to 0.04.</>, "#skills"],
  ["A tool changed upstream. What broke?",
    <>No check: a renamed argument shows up when an agent's call fails.</>,
    <>The edges built on the old definition turn stale and <code>toolgraph impact</code> exits 1 in CI.</>,
    "#keeps-itself-right"],
];

export default function Problem() {
  return (
    <section id="problem" className="section pb" aria-labelledby="pb-title">
      <div className="wrap">
        <h2 id="pb-title" className="pb-intro">Search finds tools that look like the request, not the ones it needs first</h2>
        <p className="pb-lead">
          Connect git, GitHub, Slack, a database and a browser, and your agent has hundreds of tools. Putting them all
          in the prompt is slow and costly; Claude Code and the Codex CLI now hide them behind a search instead. But a
          search only matches words, and many tasks need a tool first that the request never mentions.
        </p>
        <div className="pb-table" role="table" aria-label="Your agent's questions, with search and with Toolgraph">
          <div className="pb-row pb-head" role="row">
            <span role="columnheader">Your agent's question</span>
            <span role="columnheader">With search alone</span>
            <span role="columnheader">With Toolgraph</span>
          </div>
          {ROWS.map(([q, alone, tg, href]) => (
            <div className="pb-row" role="row" key={q}>
              <span role="cell" className="pb-q">{q}</span>
              <span role="cell" className="pb-alone">{alone}</span>
              <span role="cell" className="pb-tg">{tg} <a href={href}>See it</a></span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
