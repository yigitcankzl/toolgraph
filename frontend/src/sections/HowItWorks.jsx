// How it works: three real steps, each a text column and a thin-lined box diagram (see frontend/DESIGN.md).
import "./HowItWorks.css";

const SERVERS = [
  ["git", "git_status", "git_add", "git_commit"],
  ["sqlite", "list_tables", "read_query", "write_query"],
  ["slack", "slack_list_channels", "slack_post_message"],
  ["github", "get_issue", "create_pull_request"],
  ["filesystem", "read_file", "write_file"],
];

// Real edges from large.rl (large.edges.txt / contracts.py why), reasons verbatim.
const EDGES = [
  ["write_query", "list_tables", "Read the list of existing tables to confirm the table referenced in the query"],
  ["git_commit", "git_add", "changes must be staged before a commit"],
  ["slack_get_channel_history", "slack_list_channels", "Provides channel IDs needed for the required 'channel_id' parameter"],
];

const STEPS = [
  ["list_tables", "which tables exist: items, notes"],
  ["read_query", "the table's real column names: sku, label, cost"],
  ["write_query", "the main tool runs last, into items"],
];

function ReadDiagram() {
  return (
    <div className="dg dg-flow" role="img" aria-label="Your MCP servers, such as git, sqlite, slack, github and filesystem, with up to 1,003 tools, are read once by Toolgraph.">
      <div className="dg-frame">
        <span className="dg-label">your MCP servers</span>
        {SERVERS.map(([server, ...tools]) => (
          <div className="dg-box dg-server" key={server}>
            <b>{server}</b>
            <span>{tools.join("  ")} …</span>
          </div>
        ))}
        <span className="dg-label dg-label-end">up to 1,003 tools</span>
      </div>
      <i className="dg-arrow" />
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
  return (
    <div className="dg dg-frame dg-frame-violet" role="img" aria-label="Three tools and what each needs first, with the reason, stored in one Neo4j Relate file.">
      <span className="dg-label">large.rl, one file in Neo4j Relate</span>
      {EDGES.map(([a, b, why]) => (
        <div className="dg-edge" key={a}>
          <div className="dg-pair">
            <span className="dg-box dg-violet">{a}</span>
            <i className="dg-arrow" />
            <span className="dg-box">{b}</span>
          </div>
          <div className="dg-box dg-sunk dg-why"><span className="dg-faint">needs first, because</span>{why}</div>
        </div>
      ))}
    </div>
  );
}

function CallDiagram() {
  return (
    <div className="dg dg-stack" role="img" aria-label="The agent calls find_tools once and gets three steps in order: list_tables, read_query, write_query. The row lands in the items table.">
      <div className="dg-box">
        <span className="dg-faint">your agent</span>
        find_tools("Add the Graph Mug to the shop")
      </div>
      <i className="dg-arrow dg-down" />
      <div className="dg-box dg-violet dg-steps">
        <span className="dg-faint">Toolgraph returns, in run order</span>
        <ol>
          {STEPS.map(([tool, why]) => (
            <li key={tool}><code>{tool}</code><span>{why}</span></li>
          ))}
        </ol>
      </div>
      <i className="dg-arrow dg-down" />
      <div className="dg-box dg-ok">
        <span className="dg-faint">shop.db, items</span>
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
            <p>Toolgraph reads the description of every tool on your MCP servers: git, sqlite, slack, github, filesystem
              and the rest, up to 1,003 real tools.</p>
          </div>
          <ReadDiagram />
        </div>

        <div className="row hw-step">
          <div>
            <span className="hw-num">2</span>
            <h3 className="hw-title">Write down what has to run first, and why</h3>
            <p>For each tool, an LLM notes which tools must run before it and the reason. Writing a row needs the
              table's real column names, so reading the table comes first.</p>
            <p>The map is a graph stored in Neo4j Relate: one file you can read, review and commit with your code.</p>
          </div>
          <MapDiagram />
        </div>

        <div className="row hw-step">
          <div>
            <span className="hw-num">3</span>
            <h3 className="hw-title">One call, every step in order</h3>
            <p>Your agent asks once, in plain words, and gets every step it needs in the order they have to run, each
              with its reason. It no longer guesses a table name or skips the lookup.</p>
          </div>
          <CallDiagram />
        </div>
      </div>
    </section>
  );
}
