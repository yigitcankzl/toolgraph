// The frontier-client moment (Codex run 6, task email_index, rep 0): the same task in the unmodified Codex CLI, every
// server connected vs Toolgraph in front. Every line is quoted from the recorded logs (shortened with "…" only);
// numbers stay in the hero (Hero.jsx CODEX). To drop the Codex claim, delete this file and its two lines in App.jsx.
import "./Frontier.css";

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
    out: "\"indexes_added\":1" },
];

function Log({ title, rows, file }) {
  return (
    <div className="panel fr-panel">
      <div className="panel-head">{title}</div>
      <pre className="log fr-log">
        {rows.map((r) => (
          <span key={r.call} className="fr-row">
            <span className="fr-call">{r.call}</span>{"\n"}
            <span className={r.bad ? "fr-bad" : "fr-out"}>{r.out}</span>{"\n"}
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
          Same task, same model: gpt-5.6-sol in the unmodified Codex CLI, with Neo4j's own MCP servers among 537 tools.
          On Relate, <code>get_neo4j_schema</code> needs APOC and <code>write_neo4j_cypher</code> refuses <code>CREATE
          INDEX</code>. The graph measured that once and keeps it, so <code>find_tools</code> hands Codex the tool that
          works here, with the reason.
        </p>
        <p className="fr-task">“{TASK}”</p>
        <div className="fr-grid">
          <Log title="Every server connected to Codex (its own tool search)" rows={ALONE} file="run-email_index-all-rep0.jsonl" />
          <Log title="Toolgraph in front" rows={WITH} file="run-email_index-toolgraph-rep0.jsonl" />
        </div>
        <p className="fr-small">Both runs finished the task; excerpts, shortened with “…”. The Toolgraph run had one failed
          call of its own later, an <code>EXPLAIN</code> Relate does not parse.</p>
      </div>
    </section>
  );
}
