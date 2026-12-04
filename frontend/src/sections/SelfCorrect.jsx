// It keeps itself right: two live demos against app.py, /api/learn (streamed) and /api/drift (see frontend/DESIGN.md).
import { useEffect, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import "./HowItWorks.css";
import "./SelfCorrect.css";

const HIDDEN = ["__done__", "In Neo4j Browser:", "On the page:"];
const tone = (line) =>
  line.includes("FAILED") ? "bad" : line.includes("LEARNED") || line.includes("learned edge in find_tools: True") ? "ok" : "";

// How far the run has got, for the loop diagram: 1 a call failed, 2 a different call fixed it, 3 the step was learned.
function phase(lines) {
  const failed = lines.findIndex((l) => l.includes("FAILED"));
  if (lines.some((l) => l.includes("LEARNED"))) return 3;
  if (failed >= 0 && lines.slice(failed).some((l) => /\sok\s/.test(l))) return 2;
  return failed >= 0 ? 1 : 0;
}

function summary(lines) {
  for (const l of lines) {
    const m = l.match(/(\S+) -\[:LEARNED support ([\d.]+).*\]-> (\S+)/);
    if (m) return `Learned: ${short(m[1])} needs ${short(m[3])} first, from ${Number(m[2])} runs.`;
  }
  return "The run finished.";
}

function Learn() {
  const [lines, setLines] = useState([]);
  const [status, setStatus] = useState("idle"); // idle | running | done | failed
  const log = useRef(null);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [lines]);

  async function run() {
    setLines([]);
    setStatus("running");
    let all = [];
    try {
      const res = await fetch("/api/learn");
      if (!res.ok || !res.body) throw new Error(res.status);
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let rest = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const parts = (rest + dec.decode(value, { stream: true })).split("\n");
        rest = parts.pop();
        all = all.concat(parts);
        setLines(all);
      }
      all = all.concat(rest);
      setLines(all);
      setStatus(all.some((l) => l.startsWith("__done__ ok")) ? "done" : "failed");
    } catch {
      setStatus("failed");
    }
  }

  const p = phase(lines);
  const box = (i, cls) => `dg-box ${cls}${p < i ? " dg-dim" : ""}`;
  const shown = lines.filter((l) => !HIDDEN.some((h) => l.startsWith(h))).join("\n").trimEnd().split("\n");

  return (
    <div className="row sc-row">
      <div>
        <h3 className="hw-title">It learns from mistakes</h3>
        <p>A call fails, and a different call fixes it. When the memory store sees the same pattern across runs, it
          proposes the missing step, kept apart until someone accepts it.</p>
        <p className="sc-small">Live: one step is deleted from a copy of the map, then two scripted sessions run on the
          real git MCP server. About 10 seconds.</p>
        <button className="btn btn-primary" onClick={run} disabled={status === "running"}>
          {status === "running" ? "Running" : status === "idle" ? "Run it live" : "Run it again"}
        </button>
      </div>
      <div className="sc-visual">
        <div className="dg dg-frame" role="img" aria-label="Across runs, the memory store sees a call fail and a different call fix it, and adds the missing step, kept apart until someone accepts it.">
          <span className="dg-label">memory store, across runs</span>
          <div className="dg-flow sc-loop">
          <div className={box(1, "dg-bad")}><span className="dg-faint">run fails</span>git_checkout</div>
          <i className="dg-arrow" />
          <div className={box(2, "dg-ok")}><span className="dg-faint">fix works</span>git_create_branch<br />git_checkout</div>
          <i className="dg-arrow" />
          <div className={box(3, "dg-violet")}><span className="dg-faint">step learned</span>git_create_branch<span className="dg-faint">runs before</span>git_checkout</div>
          </div>
          <span className="dg-label dg-label-end">kept apart until someone accepts it</span>
        </div>
        {status !== "idle" && (
          <div className="panel sc-panel" aria-live="polite">
            <div className="panel-head"><code>learn_demo.py</code>, live</div>
            <pre className="log sc-log" ref={log}>
              {shown.map((l, i) => <div key={i} className={tone(l)}>{l || " "}</div>)}
              {status === "running" && <div className="sc-faint">running…</div>}
            </pre>
            {status === "done" && <div className="sc-foot sc-ok">{summary(lines)}</div>}
            {status === "failed" && (
              <div className="sc-foot sc-bad">The run did not finish. It needs uvx (from uv) on the machine running app.py,
                to start the real git MCP server.</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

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
        <h3 className="hw-title">It notices when a tool changes</h3>
        <p>Rename an argument of <code>git_add</code> in a copy of the git server's tool list. Every step built on the old
          version is flagged, and the check that guards the map exits 1 until the map is rebuilt.</p>
        <p className="sc-small">Server authors run the same check before a release: <code>toolgraph.py impact</code> also
          lists the required steps that break and the recorded runs that used them.</p>
        <button className="btn btn-ghost" onClick={run} disabled={status === "running"}>Change git_add upstream</button>
      </div>
      <div className="sc-visual">
        <div className="dg dg-stack" role="img" aria-label={stale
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
            {edges.map(([a, b]) => (
              <div className="dg-pair" key={a + b}>
                <span className={`dg-box${stale ? " dg-bad" : ""}`}>{a}</span>
                <i className="dg-arrow" />
                <span className={`dg-box${stale ? " dg-bad" : ""}`}>{b}</span>
              </div>
            ))}
          </div>
        </div>
        {stale && (
          <div className="panel sc-panel" aria-live="polite">
            <div className="panel-head sc-head">The check that guards the map<span className="sc-bad">exit {data.gate.exit}</span></div>
            <pre className="log sc-log">{data.gate.output}</pre>
          </div>
        )}
        {status === "failed" && <p className="sc-bad sc-small">Could not reach the Python server (app.py) for this demo.</p>}
      </div>
    </div>
  );
}

export default function SelfCorrect() {
  return (
    <section id="keeps-itself-right" className="section sc">
      <div className="wrap">
        <h2 className="hw-intro">It keeps itself right</h2>
        <Learn />
        <Drift />
      </div>
    </section>
  );
}
