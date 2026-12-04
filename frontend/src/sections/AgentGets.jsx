// What your agent gets: skills next to the tools, code mode, a check before risky tools (see frontend/DESIGN.md).
// All data is real keyless output of app.py (OPENAI_API_KEY unset), copied verbatim:
//   /api/find?store=skills&task=write a docx report of the git history
//   /api/code?store=main&task=commit my changes
//   /api/find?store=main&task=delete the entity Alice from memory
//   serve.checked_call on demo.rl for git.git_commit before git.git_add (TOOLGRAPH_GATE warn, then block)
import "./HowItWorks.css";
import "./AgentGets.css";

const SKILLS = [
  ["skill.docx", "data/skills/anthropic/docx/SKILL.md",
    "uses write_file: to create the .docx (or script that generates it) and save the final document"],
  ["skill.pdf", "data/skills/anthropic/pdf/SKILL.md",
    "skill.docx needs it: used to convert the generated .docx to PDF for visual verification"],
];
const DOCX_STEPS = [["list_allowed_directories"], ["create_directory", "get_file_info", "read_text_file"], ["write_file"]];

const PROGRAM = `# Toolgraph plan for: commit my changes
# One block per step of the dependency graph; the tools inside a step don't depend on each other.
# Before running: replace each ARG(...) with a value (earlier results are in r), and each problem(...)
# with a test on the check's result. call() returns the tool's text output.
from concurrent.futures import ThreadPoolExecutor

r = {}  # tool name -> result text

# Step 1
# git_add may use git_status (optional): Lists the modified and untracked file paths that go into 'files'
# git_diff_staged needs git_status: Validates that the given repo_path is a Git repository and can be accessed before diffing staged changes
# git_commit may use git_status (optional): checks that staged changes exist
r["git.git_status"] = call("git.git_status", {"repo_path": ARG("repo_path")})

# Step 2
# git_diff_staged may use git_add (optional): shows something only when changes are staged
# git_commit needs git_add: changes must be staged before a commit
# git_add changes state: check the arguments before running
r["git.git_add"] = call("git.git_add", {"repo_path": ARG("repo_path"), "files": ARG("files")})

# Step 3
# git_commit may use git_diff_staged (optional): reads what will be committed
r["git.git_diff_staged"] = call("git.git_diff_staged", {"repo_path": ARG("repo_path")})

# Step 4 (main tool)
# git_commit changes state: check the arguments before running
r["git.git_commit"] = call("git.git_commit", {"repo_path": ARG("repo_path"), "message": ARG("message")})

print(r["git.git_commit"])`;

const DELETE_STEPS = [
  ["search_nodes", "finds the exact entity names"],
  ["open_nodes", "reads the entity and its relations before an irreversible delete"],
  ["delete_entities", "deletes data"],
];
const CONFIRM = "picked by word search (no key) and it deletes or overwrites data: confirm with the user that this is "
  + "the tool before calling it; other_matches lists the next search hits";
const OTHER = ["delete_relations", "delete_observations", "read_graph", "create_entities"];

function SkillsDiagram() {
  return (
    <div className="dg dg-stack" role="img" aria-label="find_tools for 'Write a docx report of the git history' returns two how-to guides, the docx skill and the pdf skill it relies on, each with the reason, and the file tools in run order: list_allowed_directories, then create_directory, get_file_info and read_text_file together, then write_file.">
      <div className="dg-box">
        <span className="dg-faint">your agent</span>
        find_tools("Write a docx report of the git history")
      </div>
      <i className="dg-arrow dg-down" />
      <div className="dg-frame dg-frame-violet">
        <span className="dg-label">how-to guides to read</span>
        {SKILLS.map(([name, path, why]) => (
          <div className="dg-box dg-violet" key={name}>
            <b>{name}</b>
            <span className="dg-faint">{path}</span>
            <span className="ag-why">{why}</span>
          </div>
        ))}
        <span className="dg-label ag-gap">tools, in run order</span>
        <ol className="ag-steps">
          {DOCX_STEPS.map((tools, i) => (
            <li key={i}>{tools.map((t) => <span key={t}>{t}</span>)}</li>
          ))}
        </ol>
      </div>
    </div>
  );
}

function Program() {
  return (
    <div className="panel ag-panel">
      <div className="panel-head"><code>plan_code("commit my changes")</code></div>
      <pre className="log ag-code" tabIndex={0} aria-label="The Python program plan_code wrote for 'commit my changes'">
        {PROGRAM.split("\n").map((l, i) => <div key={i} className={l.startsWith("#") ? "ag-comment" : ""}>{l || " "}</div>)}
      </pre>
    </div>
  );
}

function RiskDiagram() {
  return (
    <div className="dg dg-stack" role="img" aria-label="find_tools for 'Delete the entity Alice from memory' returns search_nodes, open_nodes, then delete_entities, marked as deleting data. Because word search picked it, the answer asks the agent to confirm with the user and lists four other matches. Separately, calling git_commit before git_add gets a warning by default, and is refused with TOOLGRAPH_GATE=block.">
      <div className="dg-box">
        <span className="dg-faint">your agent</span>
        find_tools("Delete the entity Alice from memory")
      </div>
      <i className="dg-arrow dg-down" />
      <div className="dg-box dg-violet">
        <ol className="ag-steps ag-steps-why">
          {DELETE_STEPS.map(([tool, why], i) => (
            <li key={tool} className={i === DELETE_STEPS.length - 1 ? "ag-risk" : ""}><span>{tool}</span><em>{why}</em></li>
          ))}
        </ol>
      </div>
      <div className="dg-box dg-bad ag-confirm">
        <span className="dg-faint">confirm</span>
        <span className="ag-why">{CONFIRM}</span>
        <span className="dg-faint">other_matches</span>
        <span>{OTHER.join("  ")}</span>
      </div>
      <div className="dg-frame ag-gate">
        <span className="dg-label">call_tool("git.git_commit") before git_add has run</span>
        <div className="dg-box"><span className="dg-faint">by default</span>Toolgraph warning: git.git_commit needs git.git_add first, not called yet in this session.</div>
        <div className="dg-box"><span className="dg-faint">TOOLGRAPH_GATE=block</span>Toolgraph: not called. git.git_commit needs first: git.git_add.</div>
      </div>
    </div>
  );
}

export default function AgentGets() {
  return (
    <section id="agent-gets" className="section ag">
      <div className="wrap">
        <h2 className="hw-intro">What your agent gets</h2>

        <div className="row hw-step">
          <div>
            <h3 className="hw-title">How-to guides, next to the tools</h3>
            <p>Skills are how-to guides an agent reads before a job, like Anthropic's guides for Word and PDF files.
              Toolgraph keeps them in the same map as the tools, with the tools each guide uses and why. Ask for a Word
              report and one answer holds the guides to read and the tools to run, in order.</p>
            <p className="ag-small">The demo store holds 18 Anthropic skills next to 43 tools (<code>skills/demo-skills.rl</code>).
              Skills that MCP servers ship (Skills over MCP, SEP-2640) are imported with their reasons, and for mcpfs
              the chain comes out as shell commands (<code>toolgraph.py plan --mcpfs</code>). On SkillRet (6,006 skills,
              600 test queries), every skill a query needs is in the first 10 for 67.5% of queries, against 54.5% for
              embedding search.</p>
          </div>
          <SkillsDiagram />
        </div>

        <div className="row hw-step">
          <div>
            <h3 className="hw-title">Or a program, ready to run</h3>
            <p>Instead of a list, Toolgraph can write the steps as a short Python program in run order: one block per
              step, each call with the reason it is there. Tools that don't depend on each other run in parallel. Your
              agent fills in the arguments and runs the whole program on the real servers in one call.</p>
            <p className="ag-small"><code>plan_code</code> writes the program, <code>run_code</code> runs it. On 200
              benchmark requests with simulated tool results, agents in this code mode finished 67.0% (qwen3.6) and
              63.0% (gpt-oss) of the tool chains, against 5.5% and 5.0% with the 10 nearest tools from embedding
              search. The program is written before any result exists, so it passes earlier results on less often.</p>
          </div>
          <Program />
        </div>

        <div className="row hw-step">
          <div>
            <h3 className="hw-title">A check before anything that deletes</h3>
            <p>Tools that delete or overwrite data are marked, from the hints MCP servers attach to their tools. When
              such a tool was picked by plain word matching, the answer tells your agent to ask you first, and lists the
              next closest tools.</p>
            <p className="ag-small">In the demo store 18 of 43 tools change something and 6 delete or overwrite
              (MCP annotations, a name rule where a server gives none). An opt-in guard, <code>TOOLGRAPH_GATE=block</code>, refuses a call whose required
              steps haven't run; by default it only warns. Replayed on 365 recorded runs, its firing did not predict a
              failed task, so it stays off by default.</p>
          </div>
          <RiskDiagram />
        </div>
      </div>
    </section>
  );
}
