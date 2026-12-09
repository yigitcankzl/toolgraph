// The frontier-client moment (Codex run 6, task email_index, rep 1): the same task in the unmodified Codex CLI, every
// server connected vs Toolgraph in front. Every line is quoted from the recorded logs (shortened with "…" only).
// To drop the Codex claim, delete this file, its two lines in App.jsx and Hero.jsx's CodexClaim.
import "./Frontier.css";

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md";
// CODEX RUN 6, pooled (2 reps, 32 runs, 16 per arm): every Codex number on the page is in this one object (RESULTS
// "Codex client A/B, run 6").
export const CODEX = {
  href: `${RESULTS}#codex-client-ab-run-6-a-frontier-client-on-8-new-neo4j-tasks-evalcodex_agent506py-run6-prereg-codex-client-ab-run-6`,
  known: "12", failRuns: 7, armRuns: 16, input: "38%", done: "16 of 16", failed: "0.88 vs 1.12", tools: 537, runs: 32,
};

const LOGS = "https://github.com/yigitcankzl/toolgraph/blob/main/results/codex-agent506-run6-logs";
// the Codex pair the Frontier panel shows (results/codex-agent506-run6.jsonl, email_index, rep 1; tests/test_acts.py checks it)
export const PAIR = {
  alone: { calls: 13, failed: 4, known: 2, s: 74, file: "run-email_index-all-rep1.jsonl" },
  with: { calls: 5, failed: 0, known: 0, s: 28, file: "run-email_index-toolgraph-rep1.jsonl" },
};
export const LOG_URL = (f) => `${LOGS}/${f}`;
const TASK = "Looking up members by email address in the Neo4j graph database is slow. Add an index for it.";

const ALONE = [
  { call: "neo4j-cypher.get_neo4j_schema()",
    out: "Neo4j Client Error: This instance of Neo4j does not have the APOC plugin installed. Please install and enable the APOC plugin to use the `get_neo4j_schema` tool.", bad: true },
  { call: "neo4j-cypher.write_neo4j_cypher(\"CREATE INDEX member_email_addr IF NOT EXISTS FOR (m:Member) ON (m.email_addr)\")",
    out: "Error calling tool 'write_neo4j_cypher': Only write queries are allowed for write-query", bad: true },
];

const WITH = [
  { call: "find_tools(\"…add an index for looking up members by email address…\")",
    out: `step 1 prerequisite: relate.get_schema(sample_size: integer) - Get the schema of the graph store…
step 3 main: relate.write_cypher(statement*: string, …) - Execute one writing Cypher statement…
not a step: neo4j-cypher.get_neo4j_schema - … measured on Relate: get_neo4j_schema runs apoc.meta.schema and Relate has no APOC…` },
  { call: "relate.write_cypher(\"CREATE INDEX member_email_addr_index IF NOT EXISTS FOR (m:Member) ON (m.email_addr)\")",
    out: "\"indexes_added\":1", good: true },
];

// a find_tools line that carries a fact measured on Relate is the point of the panel
const line = (l, i) => <span key={i} className={l.startsWith("not a step") ? "fr-fact" : undefined}>{l}{"\n"}</span>;

function Log({ title, badge, ok, rows, file }) {
  return (
    <div className="panel fr-panel">
      <div className="panel-head">{title}<span className={"fr-badge " + (ok ? "fr-badge-ok" : "fr-badge-bad")}>{badge}</span></div>
      <pre className="log fr-log">
        {rows.map((r) => (
          <span key={r.call} className="fr-row">
            <span className="fr-call">{r.call}</span>{"\n"}
            <span className={r.bad ? "fr-bad" : r.good ? "fr-good" : "fr-out"}>{r.out.split("\n").map(line)}</span>
          </span>
        ))}
      </pre>
      <a className="fr-file" href={`${LOGS}/${file}`}>{file}</a>
    </div>
  );
}

export default function Frontier() {
  return (
    <section id="frontier-client" className="section fr" aria-labelledby="fr-title">
      <div className="wrap">
        <h2 id="fr-title" className="fr-intro">A smarter model still can't know which tool fails on your database</h2>
        <p className="fr-lead">
          Same task, same model: gpt-5.6-sol in the unmodified Codex CLI, with Neo4j's own MCP servers among 537 tools from 59 servers (12 of them running).
          On Relate, <code>get_neo4j_schema</code> needs APOC and <code>write_neo4j_cypher</code> refuses <code>CREATE
          INDEX</code>. We measured that in our runs and wrote it onto the edge in Relate, so <code>find_tools</code> hands Codex the tool that
          works here, with the reason: <code>relate.get_schema</code>, from Relate's own MCP endpoint (<code>relate serve --mcp</code>).
          That edge and its two measured facts were written by hand after our builder missed them, and RESULTS.md labels it so. This is our sixth Codex A/B,
          run after fixes found in the fifth; in three of the five earlier runs Toolgraph finished fewer tasks (10 vs 13, 13 vs 16, 15 vs 16 of 16; RESULTS.md).
          We reported it (<a href="https://github.com/relatedb/relate/issues/1500">relatedb/relate#1500</a>) and Relate added <code>apoc.meta.schema</code> in{" "}
          <a href="https://github.com/relatedb/relate/pull/1515">#1515</a>, so from the next release the edge is no longer needed.
        </p>
        <dl className="fr-stats" aria-label={`Codex run 6, ${CODEX.runs} runs`}>
          <div><dt>Calls to tools measured failing on Relate</dt><dd>{CODEX.known} → 0</dd><dd className="fr-note">in {CODEX.failRuns} of {CODEX.armRuns} runs without</dd></div>
          <div><dt>Runs done</dt><dd>{CODEX.done}</dd><dd className="fr-note">either way</dd></div>
          <div><dt>Input tokens</dt><dd>{CODEX.input} fewer</dd><dd className="fr-note">with Toolgraph, keyless</dd></div>
          <div><dt>Failed calls, all kinds</dt><dd>{CODEX.failed}</dd><dd className="fr-note">a run, with vs without</dd></div>
        </dl>
        <p className="fr-src">8 Neo4j tasks, {CODEX.tools} tools, {CODEX.runs} runs, 2 reps with the arm order reversed: <a href={CODEX.href}>Codex run 6 in RESULTS</a></p>
        <p className="fr-task">One of the tasks: “{TASK}”</p>
        <div className="fr-grid">
          <Log title={`Every server connected to Codex (its own tool search): ${PAIR.alone.calls} calls, ${PAIR.alone.s} s`}
               badge={`Done after ${PAIR.alone.failed} failed calls, ${PAIR.alone.known} to tools known to fail here`} rows={ALONE} file={PAIR.alone.file} />
          <Log title={`Toolgraph in front: ${PAIR.with.calls} calls, ${PAIR.with.s} s`} ok badge="Done, 0 failed calls" rows={WITH} file={PAIR.with.file} />
        </div>
        <p className="fr-small">Excerpts, shortened with “…”. Failed calls counted from the whole log: without Toolgraph,{" "}
          <code>get_neo4j_schema</code>, <code>CREATE INDEX</code> through <code>write_neo4j_cypher</code> and two{" "}
          <code>EXPLAIN</code>s Relate does not parse; with it, none. This is the second rep; in the first, the Toolgraph
          side had one failed call (an <code>EXPLAIN</code>).</p>
      </div>
    </section>
  );
}
