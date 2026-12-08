// The frontier-client moment (Codex run 6, task email_index, rep 0): the same task in the unmodified Codex CLI, every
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
const TASK = "Looking up members by email address in the Neo4j graph database is slow. Add an index for it.";

const ALONE = [
  { call: "neo4j-cypher.get_neo4j_schema()",
    out: "Neo4j Client Error: This instance of Neo4j does not have the APOC plugin installed. Please install and enable the APOC plugin to use the `get_neo4j_schema` tool.", bad: true },
  { call: "neo4j-cypher.write_neo4j_cypher(\"CREATE INDEX member_email_addr_idx IF NOT EXISTS FOR (m:Member) ON (m.email_addr)\")",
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

// the same result in one strip on the opening page (App.jsx, between the Acts pair and the demo); the full panel is in
// the results fold, which #frontier-client opens
export function NeoStrip() {
  return (
    <section className="fr-strip" aria-label="Codex on Neo4j's own MCP servers">
      <div className="wrap fr-strip-in">
        <p className="fr-strip-err"><code>get_neo4j_schema</code> on Relate: “{ALONE[0].out.split(". ")[0]}.”</p>
        <p className="fr-strip-line">
          Neo4j's own MCP servers, in front of the unmodified Codex CLI: calls to tools measured failing on Relate went{" "}
          <b>{CODEX.known} → 0</b>, input tokens fell {CODEX.input}, {CODEX.done} runs done either way.{" "}
          <a href="#frontier-client">The logs</a>
        </p>
      </div>
    </section>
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
          works here, with the reason.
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
          <Log title="Every server connected to Codex (its own tool search)" badge="Done after 4 failed calls, 3 to tools known to fail here" rows={ALONE} file="run-email_index-all-rep0.jsonl" />
          <Log title="Toolgraph in front" ok badge="Done after 1 failed call, none to tools known to fail here" rows={WITH} file="run-email_index-toolgraph-rep0.jsonl" />
        </div>
        <p className="fr-small">Excerpts, shortened with “…”. Failed calls counted from the whole log: without Toolgraph,{" "}
          <code>get_neo4j_schema</code>, two <code>CREATE INDEX</code> through <code>write_neo4j_cypher</code> and a{" "}
          <code>db.awaitIndex</code>; with it, one <code>EXPLAIN</code> Relate does not parse.</p>
      </div>
    </section>
  );
}
