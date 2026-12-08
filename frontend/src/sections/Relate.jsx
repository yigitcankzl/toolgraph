// Built on Neo4j Relate: what Relate does for Toolgraph, plain words first, the feature second (see frontend/DESIGN.md).
import ARCH from "../../../docs/how-it-works.svg?url";
import "./Relate.css";

const ITEMS = [
  ["Finds the main tool by meaning, or by words without a key",
    <>Cypher 25 <code>SEARCH</code> over a vector index with a key, a full-text index without; the filter to the servers you run sits inside the <code>SEARCH</code>.</>],
  ["Works out the run order inside the graph",
    <>Quantified path patterns walk back over the steps that run first and rank them in the same query; <code>SHORTEST</code> answers “why does A need B?”.</>],
  ["Keeps what the agent saw, changed and was refused",
   <>An environment store next to the tool graph: <code>(:Table)-[:LISTED_BY]-&gt;(:Tool)</code>, <code>(:Dir)-[:CONTAINS]-&gt;(:File)</code>, <code>(:Session)-[:CHANGED {"{verified}"}]-&gt;()</code>, <code>(:Session)-[:REFUSED {"{why}"}]-&gt;(:Tool)</code>; a write sets <code>stale</code> on the listing it outdates.</>],
  ["Learns from runs, through review",
    <>A memory store of runs; <code>COUNT {"{}"}</code> and <code>EXISTS {"{}"}</code> subqueries weigh each failure and fix into learned edges, skills and “fails here” facts. None enters the tool graph until someone accepts it.</>],
  ["Refuses broken maps",
    <>Graph types with <code>KEY</code> constraints: Relate rejects a step without a reason, or two tools with one name.</>],
  ["One file per layer, shipped with your tools",
    <>Embedded single-file stores (<code>.rl</code>, <code>.env.rl</code>, <code>.memory.rl</code>), joined on the tool's name; also served over Bolt and MCP, and run in the browser via WebAssembly.</>],
];

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";

// The graph model, three layers joined on the tool's name (contracts.py, datagraph.py, memory.py GRAPH_TYPE)
const MODEL = `tools     (:Tool)-[:DEPENDS_ON {kind, required, reason, source, stale}]->(:Tool)
          (:Tool)-[:FEEDS {from_field, to_param}]->(:Tool)   (:Tool)-[:VERIFIED_BY]->(:Tool)
env       (:Table)-[:LISTED_BY]->(:Tool)   (:Table)-[:HAS_COLUMN]->(:Column)   (:Dir)-[:CONTAINS]->(:File)
          (:Session)-[:CHANGED {tool, kind, rows, verified_by, verified}]->(:Table|:Dir|:File|:Effect)   (:Session)-[:LEFT_OPEN]->(:Failure)
          (:Session)-[:REFUSED {at, why}]->(:Tool)
memory    (:Run)-[:STEP {i, ok, error}]->(:Tool)   (:Tool)-[:LEARNED {support, contra, runs}]->(:Tool)
          (:Skill)-[:USES {i}]->(:Tool)   (:Skill)-[:DISTILLED_FROM]->(:Run)   (:Skill)-[:AVOIDS]->(:AntiPattern)-[:GROUNDED_IN]->(:Run)
          (:FailsHere {tool, error, count, instead, status})`;

// The first two statements find_tools ran for the hero's Slack example on large.rl without a key (from /api/find),
// whitespace reformatted. With a key the first is the same SEARCH over VECTOR INDEX tool_emb.
const QUERY = `MATCH (node:Tool)
  SEARCH node IN (FULLTEXT INDEX tool_text FOR $q LIMIT $k)
  SCORE AS score WHERE $s IS NULL OR node.server IN $s
RETURN node.name AS n, node.description AS d, score ORDER BY score DESC

UNWIND $ns AS n MATCH (t:Tool {name: n})
CALL (t) {
  OPTIONAL MATCH p = (t)(()-[r:DEPENDS_ON]->()){1,4}(d:Tool)
  WHERE d <> t AND ($s IS NULL OR all(x IN nodes(p) WHERE x.server IN $s))
  WITH d, p, $tiered AND all(r IN relationships(p) WHERE r.votes >= 3) AS strong
  WITH d, min(CASE WHEN strong THEN length(p) END) AS sh,
       sum(CASE WHEN strong THEN 1 ELSE 0 END) AS sp,
       min(length(p)) AS h, count(p) AS c
  WITH d ORDER BY sh IS NULL, coalesce(sh, h),
       CASE WHEN sh IS NULL THEN c ELSE sp END DESC, d.name
  RETURN collect(d.name) AS pre }
RETURN t.name AS n, pre`;

// Recorded on a copy of demo.rl (Relate's answers), and contracts.py check on large.rl.
const REFUSED = [
  ["A step without a reason", "CREATE (a)-[:DEPENDS_ON {kind: 'precondition', required: true}]->(b)",
    "IntegrityError semantic error: ConstraintValidationFailed: `constraint_63c8a346` requires properties"],
  ["A second tool with the same name", "CREATE (:Tool {name: 'git.git_add', server: 'git', description: 'x'})",
    "IntegrityError semantic error: ConstraintValidationFailed: `constraint_429da409` uniqueness"],
];

// What the guards decided, as the environment graph keeps it: results/layers/large.env.rl (demos/layers_demo.py --record,
// scripted calls on the real sqlite and filesystem servers, no LLM). One row per line, as JSON: tests/test_acts.py
// checks each against the recording.
const ASK_REFUSED = "MATCH (s:Session)-[r:REFUSED]->(t:Tool) RETURN t.name, r.why";
const REFUSED_ROWS = [
  ["sqlite.write_query", "table 'products' is not in sqlite.list_tables's result (items, orders) …"],
];
const ASK_CHANGED = "MATCH (s:Session)-[c:CHANGED]->(x) RETURN c.tool, coalesce(x.name, x.path), c.verified_by, c.verified";
const CHANGED_ROWS = [
  ["sqlite.write_query", "items", null, null],
  ["sqlite.write_query", "orders", null, null],
  ["filesystem.create_directory", "exports", "filesystem.directory_tree", true],
  ["filesystem.write_file", "orders.csv", "filesystem.read_text_file", true],
  ["filesystem.create_directory", "backup", "filesystem.directory_tree", true],
  ["filesystem.write_file", "notes.txt", "filesystem.read_text_file", true],
];
const cell = (v) => (v === null ? <span className="rl-null">null</span> : v === true ? <span className="rl-ok">true</span> : String(v));

function Decisions() {
  return (
    <div className="rl-ask">
      <h3>Ask the graph what the guards did</h3>
      <p>The agent saying “done” is not the record. Five sessions of scripted calls on the real sqlite and filesystem
        servers (no model), the first one making the Graph Mug runs' mistake: an INSERT into a <code>products</code> table
        the shop doesn't have.</p>
      <div className="rl-ask-pair">
        <div className="panel">
          <div className="panel-head">What a guard refused, and why</div>
          <pre className="log rl-code">{cypher(ASK_REFUSED)}</pre>
          <div className="rl-scroll"><table className="rl-rows"><thead><tr><th>t.name</th><th>r.why</th></tr></thead><tbody>{REFUSED_ROWS.map((r) => <tr key={r[1]}>{r.map((v, i) => <td key={i}>{cell(v)}</td>)}</tr>)}</tbody></table></div>
        </div>
        <div className="panel">
          <div className="panel-head">What each session changed, and whether the read-back showed it</div>
          <pre className="log rl-code">{cypher(ASK_CHANGED)}</pre>
          <div className="rl-scroll"><table className="rl-rows"><thead><tr><th>c.tool</th><th>name or path</th><th>c.verified_by</th><th>c.verified</th></tr></thead><tbody>{CHANGED_ROWS.map((r) => <tr key={r[1]}>{r.map((v, i) => <td key={i}>{cell(v)}</td>)}</tr>)}</tbody></table></div>
        </div>
      </div>
      <p className="rl-ask-note"><code>null</code>: no read takes the write's arguments, so inserted rows are not read back
        yet; paths shortened to their last name, the reason to its first sentence. The next call wrote the mug into{" "}
        <code>items</code>. In the measured agent runs no refusal fired. The
        recording: <a href={`${BLOB}results/layers`}>results/layers</a>, with the queries in the README.</p>
    </div>
  );
}

const KEYWORDS = /\b(MATCH|OPTIONAL|SEARCH|IN|FULLTEXT|INDEX|FOR|LIMIT|SCORE|AS|WHERE|RETURN|ORDER|BY|DESC|UNWIND|CALL|WITH|CASE|WHEN|THEN|ELSE|END|AND|OR|IS|NULL|CREATE)\b/;
const cypher = (src) => src.split(KEYWORDS).map((part, i) => (i % 2 ? <span key={i} className="rl-kw">{part}</span> : part));

export default function Relate() {
  return (
    <section id="relate" className="section rl">
      <div className="wrap">
        <h2>How it works, on Neo4j Relate</h2>
        <p className="lead rl-lead">Toolgraph sits between your agent and your MCP servers. Three Relate stores open inside
          it: the tools, the environment and the memory. Every line the agent gets comes from Cypher over them, and every
          check at the call reads them.</p>
        <a href={ARCH} className="rl-arch-link" aria-label="Open the architecture diagram full size"><img className="rl-arch" src={ARCH} width="1200" height="660" loading="lazy"
             alt="Your agent calls find_tools and call_tool on Toolgraph, an MCP proxy whose guards act before and after each call on your unchanged MCP servers; Toolgraph reads and writes three Relate stores: the tools in order, what is there and what happened, and what worked." /></a>
        <div className="rl-grid">
          {ITEMS.map(([plain, feature]) => (
            <div className="rl-cell" key={plain}>
              <h3>{plain}</h3>
              <p>{feature}</p>
            </div>
          ))}
        </div>
        <Decisions />
        <details className="rl-fold">
        <summary>The graph model, the Cypher Relate ran, and what it refuses</summary>
        <pre className="log rl-model" aria-label="The graph model">{MODEL}</pre>
        <div className="rl-pair">
          <div className="panel">
            <div className="panel-head">Search, then walk: the first two statements for the Slack example (Try the tool graph), as Relate ran them</div>
            <pre className="log rl-code">{cypher(QUERY)}</pre>
          </div>
          <div className="rl-side">
            <p>The search finds the tool that does the task; the walk goes back up to four steps over <code>DEPENDS_ON</code>,
              nearest first. The graph stores each step from a tool to what it needs; this page draws arrows in run order.</p>
            <div className="panel">
              <div className="panel-head">What Relate answers</div>
              <div className="log rl-log">
                {REFUSED.map(([plain, q, err]) => (
                  <div className="rl-block" key={plain}>
                    <div className="rl-plain">{plain}</div>
                    <div>{cypher(q)}</div>
                    <div className="rl-bad">{err}</div>
                  </div>
                ))}
                <div className="rl-block">
                  <div className="rl-plain">The check on the 126-tool map</div>
                  <div><span className="rl-plain">$</span> contracts.py check stores/large.rl</div>
                  <div className="rl-ok">stores/large.rl: 0 cycles, 0 edges without a reason, 0 stale edges (a tool or skill changed since index)</div>
                </div>
              </div>
            </div>
          </div>
        </div>
        </details>
      </div>
    </section>
  );
}
