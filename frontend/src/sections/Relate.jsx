// Built on Neo4j Relate: what Relate does for Toolgraph, plain words first, the feature second (see frontend/DESIGN.md).
import "./Relate.css";

const ITEMS = [
  ["Finds the main tool by meaning and by words, in one query",
    <>Cypher 25 <code>SEARCH</code> over a vector and a full-text index, filtered to the servers you run before the <code>LIMIT</code>.</>],
  ["Works out the run order inside the graph",
    <>Quantified path patterns walk back over the steps that must run first and rank them in the same query.</>],
  ["Answers “why does A need B?”",
    <>A <code>SHORTEST</code> path between the two tools, with the reason stored on each step.</>],
  ["Learns from agent runs",
    <>A separate memory store of runs; <code>COUNT {"{}"}</code> and <code>EXISTS {"{}"}</code> subqueries weigh each failure and fix.</>],
  ["Refuses broken maps",
    <>Graph types with <code>KEY</code> constraints: Relate rejects a step without a reason, or two tools with one name.</>],
  ["One file that ships with your tools",
    <>The embedded single-file store, also served over Bolt and MCP, and run in the browser via WebAssembly.</>],
];

// The walk from README.md "Search, then traverse", without its inline comments.
const WALK = `MATCH (c:Tool)
  SEARCH c IN (VECTOR INDEX tool_emb FOR $q LIMIT 20)
  SCORE AS score WHERE c.server IN $running

MATCH p = (t:Tool {name: $main})
  (()-[r:DEPENDS_ON WHERE r.votes >= 3]->()){1,5} (d:Tool)
WHERE d <> t
RETURN d.name, min(length(p)) AS hops, count(p) AS paths
ORDER BY hops, paths DESC`;

const KEYWORDS = /\b(MATCH|SEARCH|IN|VECTOR|INDEX|FOR|LIMIT|SCORE|AS|WHERE|RETURN|ORDER|BY|DESC)\b/;
const cypher = (src) => src.split(KEYWORDS).map((part, i) => (i % 2 ? <span key={i} className="rl-kw">{part}</span> : part));

export default function Relate() {
  return (
    <section id="relate" className="section rl">
      <div className="wrap">
        <h2>Built on Neo4j Relate</h2>
        <p className="lead rl-lead">The map is one Relate file that opens inside the Toolgraph process. Every answer the
          agent gets is a Cypher query over it.</p>
        <div className="rl-grid">
          {ITEMS.map(([plain, feature]) => (
            <div className="rl-cell" key={plain}>
              <h3>{plain}</h3>
              <p>{feature}</p>
            </div>
          ))}
        </div>
        <div className="row rl-walk">
          <div>
            <h3 className="rl-title">Search, then walk</h3>
            <p>One store holds both. The first match finds the main tool for the request; the second walks back over the
              steps that must run before it, nearest first, keeping steps most of the models that built the map agree on.</p>
            <a href="/explorer">Open the full explorer</a>
          </div>
          <div className="panel">
            <div className="panel-head"><code>toolgraph.walk</code>, Cypher 25</div>
            <pre className="log rl-code">{cypher(WALK)}</pre>
          </div>
        </div>
      </div>
    </section>
  );
}
