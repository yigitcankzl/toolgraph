// What else your agent gets: skills next to the tools, code mode, a check before risky tools (see frontend/DESIGN.md).
// The snippets are real keyless output of app.py: /api/find?store=skills&task=write a docx report of the git history,
// /api/code?store=main&task=commit my changes, /api/find?store=main&task=delete the entity Alice from memory.
import "./AgentGets.css";

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md";

const CELLS = [
  {
    title: "How-to guides, next to the tools",
    text: <>Skills, such as Anthropic's guides for Word and PDF files, sit in the same map with the tools each guide uses
      and why. Ask for a Word report and one answer holds the guides to read and the tools to run, in order.</>,
    fact: <>The demo store holds 18 Anthropic skills next to 43 tools, in <code>skills/demo-skills.rl</code>.</>,
    code: `find_tools("Write a docx report of the git history")
  read  skill.docx, skill.pdf
  1  list_allowed_directories
  2  create_directory, get_file_info, read_text_file
  3  write_file`,
  },
  {
    title: "Or a program, ready to run",
    text: <><code>plan_code</code> writes the steps as a short Python program in run order, each call with its reason;
      <code> run_code</code> runs it on the real servers in one call.</>,
    fact: <>200 benchmark requests, simulated tool results: 67.0% and 63.0% of tool chains finished (two models), against
      5.5% and 5.0% with the 10 nearest tools. <a href={`${RESULTS}#agent-test-fifth-run-code-mode-on-graph-o5e-15-tools-thirteenth-test-look`}>Details</a></>,
    code: `# Step 2
# git_commit needs git_add: changes must be staged before a commit
r["git.git_add"] = call("git.git_add", {"repo_path": ARG("repo_path"), "files": ARG("files")})`,
  },
  {
    title: "A check before anything that deletes",
    text: <>Tools that delete or overwrite data are marked from the hints MCP servers attach. When word search picked
      one, the answer tells your agent to confirm with you first and lists the next closest tools.</>,
    fact: <><code>TOOLGRAPH_GATE=block</code> refuses a call whose required steps have not run; by default it warns.</>,
    code: `find_tools("Delete the entity Alice from memory")
  1  search_nodes
  2  open_nodes
  3  delete_entities   deletes data: confirm with the user`,
  },
];

export default function AgentGets() {
  return (
    <section id="agent-gets" className="section ag">
      <div className="wrap">
        <h2 className="ag-intro">What else your agent gets</h2>
        <div className="ag-grid">
          {CELLS.map((c) => (
            <div className="ag-cell" key={c.title}>
              <h3>{c.title}</h3>
              <p>{c.text}</p>
              <pre className="log ag-code">{c.code}</pre>
              <p className="ag-small">{c.fact}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
