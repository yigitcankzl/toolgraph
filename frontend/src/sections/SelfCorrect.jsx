// It notices when a tool changes: a live demo against app.py /api/drift (see frontend/DESIGN.md). Learning from
// mistakes is SkillLoop.jsx (/api/skillloop).
import { useState } from "react";
import { getJSON, RUN_LOCALLY, short, STATIC } from "../api.js";
import "./HowItWorks.css";
import "./SelfCorrect.css";

const EDGES = [["git_add", "git_diff_unstaged"], ["git_add", "git_status"], ["git_commit", "git_add"], ["git_diff_staged", "git_add"]];

function Drift() {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("idle"); // idle | running | done | failed

  function run() {
    setStatus("running");
    getJSON("/api/drift").then((d) => { setData(d); setStatus("done"); }).catch(() => setStatus("failed"));
  }

  // stored as [tool, what it needs]; drawn in run order, the step that runs first on the left
  const edges = (data ? data.stale.map(([a, b]) => [short(a), short(b)]) : EDGES).map(([a, b]) => [b, a]);
  const stale = status === "done";

  return (
    <div className="row sc-row">
      <div>
        <p>Rename an argument of <code>git_add</code> in a copy of the git server's tool list. Every step built on the old
          version is flagged, and the check that guards the map exits 1 until the map is rebuilt.</p>
        <p className="sc-small">Server authors run the same check before a release: <code>toolgraph.py impact</code> also
          lists the required steps that break and the recorded runs that used them.</p>
        {STATIC && <p className="sc-small">A recorded run, saved when this static page was built. Run it locally to see it
          live: <code>{RUN_LOCALLY}</code>.</p>}
        <button className="btn btn-ghost" onClick={run} disabled={status === "running"}>{STATIC ? "Show the recorded run" : "Change git_add upstream"}</button>
      </div>
      <div className="sc-visual">
        <div className={`dg dg-stack${stale ? " sc-flip" : ""}`} role="img" aria-label={stale
          ? `git_add changed upstream; ${edges.length} steps built on it are flagged.`
          : "git_add and the four steps built on it."}>
          <div className={`dg-box ${stale ? "dg-bad" : "dg-violet"}`}>
            <span className="dg-faint">git server, tool definition</span>
            <span>git_add(repo_path, {stale ? <><s className="sc-faint">files</s> paths</> : "files"})</span>
            <span className="dg-faint">{stale ? data.change : "Adds file contents to the staging area"}</span>
          </div>
          <i className="dg-arrow dg-down" />
          <div className="dg-frame">
            <span className="dg-label">{stale ? `${edges.length} steps flagged in the map` : "steps in the map built on it"}</span>
            {edges.map(([a, b], i) => (
              <div className="dg-pair" key={a + b} style={{ "--i": i + 1 }}>
                <span className={`dg-box${stale ? " dg-bad" : ""}`}>{a}</span>
                <i className="dg-arrow" />
                <span className={`dg-box${stale ? " dg-bad" : ""}`}>{b}</span>
              </div>
            ))}
          </div>
        </div>
        {stale && (
          <div className="panel sc-panel" aria-live="polite">
            <div className="panel-head sc-head">The check that guards the map{STATIC ? ", recorded" : ""}<span className="sc-bad">exit {data.gate.exit}</span></div>
            <pre className="log sc-log">{data.gate.output}</pre>
          </div>
        )}
        {status === "failed" && <p className="sc-bad sc-small">{STATIC ? "Could not load the recorded run." : "Could not reach the Python server (app.py) for this demo."}</p>}
      </div>
    </div>
  );
}

export default function SelfCorrect() {
  return (
    <section id="keeps-itself-right" className="section sc">
      <div className="wrap">
        <h2 className="hw-intro">It notices when a tool changes</h2>
        <Drift />
      </div>
    </section>
  );
}
