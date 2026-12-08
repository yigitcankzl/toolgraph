// How it works: three real steps, each a text column and a thin-lined box diagram (see frontend/DESIGN.md).
import { useRef } from "react";
import { useSeenOnce } from "../motion.jsx";
import "./HowItWorks.css";

const SERVERS = [
  ["git", "git_status", "git_add", "git_commit"],
  ["sqlite", "list_tables", "read_query", "write_query"],
  ["slack", "slack_list_channels", "slack_post_message"],
  ["github", "get_issue", "create_pull_request"],
  ["filesystem", "read_file", "write_file"],
];

// Real edges from large.rl (stores/large.edges.txt), reasons verbatim; drawn in run order: the step that runs first on the left.
const EDGES = [
  ["slack_list_channels", "slack_get_channel_history", true, "Provides channel IDs needed for the required 'channel_id' parameter"],
  ["git_add", "git_commit", true, "Changes must be staged before a commit can succeed"],
  ["list_tables", "write_query", false, "Read the list of existing tables to confirm the table referenced in the query"],
];

// find_tools' steps for the Graph Mug request with its main tool, sqlite.write_query, recomputed keyless from large.rl
// (/api/coldopen chain): the run's log keeps only the first 200 characters of the answer the agent got. Reasons verbatim
// from stores/large.edges.txt; then what the agent ran (results/coldopen).
const STEPS = [
  [1, "list_tables", "optional: Read the list of existing tables to confirm the table referenced in the query"],
  [1, "read_query", "Optionally fetch current rows to decide how to modify them"],
  [2, "write_query", "the tool that does the task"],
];
// optional steps that change state are not numbered: find_tools lists them as only if needed
const ONLY_IF = ["create_table", "only if needed, it changes state: The target table must exist before an INSERT/UPDATE/DELETE can succeed"];
// the walk find_tools runs from the main tool, as in toolgraph.py (shortened)
const WALK = `MATCH (t:Tool {name: $main})
OPTIONAL MATCH p = (t)(()-[:DEPENDS_ON]->()){1,4}(d:Tool)
RETURN d.name, [r IN relationships(p) | r.reason]`;

// each diagram's arrows draw once, in run order, the first time it is on screen; the boxes never wait
function useDraw() {
  const ref = useRef(null);
  return [ref, "dg-draw" + (useSeenOnce(ref) ? " dg-seen" : "")];
}

function ReadDiagram() {
  const [ref, draw] = useDraw();
  return (
    <div ref={ref} className={`dg dg-flow ${draw}`} role="img" aria-label="Your MCP servers, such as git, sqlite, slack, github and filesystem, are read once by Toolgraph.">
      <div className="dg-frame">
        <span className="dg-label">your MCP servers</span>
        {SERVERS.map(([server, ...tools]) => (
          <div className="dg-box dg-server" key={server}>
            <b>{server}</b>
            <span>{tools.join("  ")} …</span>
          </div>
        ))}
        <span className="dg-label dg-label-end">126 tools from 15 servers here</span>
      </div>
      <i className="dg-arrow" style={{ "--i": 0 }} />
      <div className="dg-box dg-violet dg-tg">
        <b>Toolgraph</b>
        <div className="dg-box dg-sunk">
          <span className="dg-faint">sqlite.write_query</span>
          <span>Execute an INSERT, UPDATE, or DELETE query on the SQLite database</span>
          <span className="dg-faint">query: string</span>
        </div>
      </div>
    </div>
  );
}

function MapDiagram() {
  const [ref, draw] = useDraw();
  return (
    <div ref={ref} className={`dg dg-frame dg-frame-violet ${draw}`} role="img" aria-label="Three steps from the map, each in run order with its reason: slack_list_channels before slack_get_channel_history, git_add before git_commit, both required; list_tables before write_query, optional.">
      <span className="dg-label">large.rl, one file in Neo4j Relate</span>
      {EDGES.map(([a, b, req, why], i) => (
        <div className="dg-edge" key={b}>
          <div className="dg-pair">
            <span className="dg-box">{a}</span>
            <i className={"dg-arrow" + (req ? "" : " dg-arrow-opt")} style={{ "--i": i }} />
            <span className="dg-box dg-violet">{b}</span>
          </div>
          <div className="dg-box dg-sunk dg-why"><span className="dg-faint">{req ? "required, because" : "optional, because"}</span>{why}</div>
        </div>
      ))}
    </div>
  );
}

function CallDiagram() {
  const [ref, draw] = useDraw();
  return (
    <div ref={ref} className={`dg dg-stack ${draw}`} role="img" aria-label="The agent calls find_tools once. Its steps for write_query, recomputed from large.rl: step 1 list_tables and read_query, step 2 write_query, the prerequisites optional; create_table only if needed, since it changes state. It ran list_tables, read_query and write_query, and the row landed in the items table.">
      <div className="dg-box">
        <span className="dg-faint">your agent, in the Graph Mug run</span>
        find_tools("Add a product called 'Graph Mug' that costs 12.5 to the shop database.")
      </div>
      <i className="dg-arrow dg-down" style={{ "--i": 0 }} />
      <div className="dg-box dg-violet dg-steps">
        <span className="dg-faint">Toolgraph's steps for write_query, in run order, recomputed from large.rl</span>
        <ol>
          {STEPS.map(([n, tool, why]) => (
            <li key={tool} value={n}><code>{tool}</code><span>{why}</span></li>
          ))}
        </ol>
        <span className="dg-faint"><code>{ONLY_IF[0]}</code> {ONLY_IF[1]}</span>
      </div>
      <i className="dg-arrow dg-down" style={{ "--i": 2 }} />
      <div className="dg-box dg-ok">
        <span className="dg-faint">the agent ran list_tables, read_query, write_query; shop.db, items</span>
        ('GRAPH-MUG-001', 'Graph Mug', 12.5)
      </div>
    </div>
  );
}

export default function HowItWorks() {
  return (
    <section id="how-it-works" className="section hw">
      <div className="wrap">
        <h2 className="hw-intro">How it works</h2>

        <div className="row hw-step">
          <div>
            <span className="hw-num">1</span>
            <h3 className="hw-title">Read every tool once</h3>
            <p>Toolgraph reads the name, description and arguments of every tool on your MCP servers.</p>
          </div>
          <ReadDiagram />
        </div>

        <div className="row hw-step">
          <div>
            <span className="hw-num">2</span>
            <h3 className="hw-title">Write down what runs first, and why</h3>
            <p>For each tool, an LLM notes which tools run before it, the reason, and whether the step is required. The
              map is a graph in Neo4j Relate: one file you review and commit with your code. A failure measured on a setup
              is kept on an edge too (two measured on Relate ship in the Neo4j stores), and so is a "fails here" fact
              you accept from the runs.</p>
            <p className="hw-small"><code>(:Tool)-[:DEPENDS_ON {"{"}kind, required, reason, source{"}"}]-&gt;(:Tool)</code>, and
              the walk that answers a task, one Cypher query on Relate:</p>
            <pre className="log hw-config">{WALK}</pre>
          </div>
          <MapDiagram />
        </div>

        <div className="row hw-step">
          <div>
            <span className="hw-num">3</span>
            <h3 className="hw-title">One call for the steps, the graph at every call</h3>
            <p>Your agent asks once, in plain words, and gets the steps in run order, each with its reason. Then{" "}
              <code>call_tool</code> acts on the same edges: it runs a read-only step first, refuses a skipped required
              step or an INSERT into a table the listing lacks (once each), and reads a write back where the graph names a
              read.</p>
            <p className="hw-small"><code>call_tool</code> forwards each call to the real server and records it: what the
              listing tools returned, what the session changed and left failing, and the runs that become{" "}
              <a href="#skills">skills</a>. The first answer also says what stayed out of the context, e.g. on 8
              servers: <code>66 tools (~11k tokens of schemas) stay out of your context; this session loaded 2 meta tools
              (~335) and 1 find_tools answer with 15 tools (~3.9k)</code> (characters / 4, a rough figure; a long session
              can load more than the schemas would).</p>
          </div>
          <CallDiagram />
        </div>
      </div>
    </section>
  );
}
