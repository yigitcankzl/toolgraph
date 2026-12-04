// The graph writes its own skills: demos/skill_loop_demo.py, live, streamed by app.py /api/skillloop. Every line of the
// diagram and both panels come from that stream; the last line is "__done__ ok {json}" (SKILL.md, Cypher, rows) or
// "__done__ failed". Before a run the diagram is dim and empty.
import { useEffect, useRef, useState } from "react";
import { getJSON, RUN_LOCALLY, short, STATIC, streamUrl } from "../api.js";
import "./HowItWorks.css";
import "./SkillLoop.css";

const README = "https://github.com/yigitcankzl/toolgraph#the-graph-writes-its-own-skills";
const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";

const STAGES = [
  "An agent switches to a new branch",
  "A second agent does the same",
  "memory.distil writes a skill",
  "export-skill writes its SKILL.md",
  "accept-skill puts it in the graph",
  "serve.py lists it over MCP",
  "A new agent asks find_tools",
];

// A call line of the script: "  git.git_checkout       FAILED 'Error executing tool …'"; serve.py's own notes are cut off.
const CALL = /^\s+(\S+\.\S+)\s+(FAILED|ok)\s+(.*)$/;
const said = (s) => s.replace(/^['"]|['"]$/g, "").replace(/\s+Toolgraph( warning)?:.*$/, "").trim();

function parse(lines) {
  const st = { stage: 0, calls: { 1: [], 2: [], 9: [] } };
  let at = 0;
  for (const l of lines) {
    let m;
    if (/^run 1:/.test(l)) { st.stage = 1; at = 1; }
    else if (/^run 2:/.test(l)) { st.stage = 2; at = 2; }
    else if ((m = l.match(/^3\. memory\.distil: Skill (\S+) USES (.+?), DISTILLED_FROM runs (.+?), (\d+) anti-pattern/))) {
      st.stage = 3; at = 0;
      st.distil = { steps: m[2].split(" -> ").map(short), runs: m[3].split(", ").length, anti: Number(m[4]) };
    }
    else if (/^4\. memory\.py export-skill/.test(l)) st.stage = 4;
    else if ((m = l.match(/^6\. memory\.py accept-skill -> \(:Skill \{name: '([^']+)'\}\)/))) { st.stage = 5; st.accepted = m[1]; }
    else if (/^7\. serve\.py/.test(l)) { st.stage = 6; at = 7; }
    else if (at === 7 && (m = l.match(/^\s+(skill:\/\/\S+?SKILL\.md)/))) st.uri = m[1];
    else if (/^8\. A new agent/.test(l)) { st.stage = 7; at = 8; }
    else if (at === 8 && (m = l.match(/^\s+skill \S+: steps (.+)$/)) && !st.first) st.first = m[1].split(" -> ").map(short);
    else if (/^9\. It follows/.test(l)) at = 9;
    else if ((m = l.match(/^\s+failed calls: (\d+); the repository is on '([^']*)'/))) st.after = { failed: Number(m[1]), branch: m[2] };
    else if ((m = l.match(CALL)) && st.calls[at]) st.calls[at].push({ tool: short(m[1]), ok: m[2] === "ok", text: said(m[3]) });
  }
  return st;
}

export default function SkillLoop() {
  const [lines, setLines] = useState([]);
  const [status, setStatus] = useState("idle"); // idle | running | done | failed
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState(0); // stages lit so far: steps toward the stream, so a fast run still reads in order
  const runs = useRef(0);
  const [sk, setSk] = useState(null); // /api/domains "skills": eval/long_learn.py's judge on the accepted skills, before and after
  useEffect(() => { getJSON("/api/domains").then((x) => setSk(x.skills)).catch(() => {}); }, []);

  const st = parse(lines);
  useEffect(() => {
    if (shown >= st.stage) return;
    const fast = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const id = setTimeout(() => setShown(fast ? st.stage : shown + 1), fast ? 0 : 450);
    return () => clearTimeout(id);
  }, [shown, st.stage]);

  async function run() {
    const me = ++runs.current;
    setLines([]); setResult(null); setError(""); setShown(0); setStatus("running");
    let all = [];
    try {
      // a run takes under 10 s; if the stream goes quiet for a minute, stop and say so
      const stop = new AbortController();
      let quiet = setTimeout(() => stop.abort(), 60000);
      const res = await fetch(streamUrl("/api/skillloop"), { signal: stop.signal });
      if (!res.ok || !res.body) throw new Error(String(res.status));
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let rest = "";
      for (;;) {
        const { value, done } = await reader.read();
        clearTimeout(quiet);
        if (done) break;
        quiet = setTimeout(() => stop.abort(), 60000);
        const parts = (rest + dec.decode(value, { stream: true })).split("\n");
        rest = parts.pop();
        all = all.concat(parts);
        if (me === runs.current) setLines(all);
      }
      all = all.concat(rest);
      if (me !== runs.current) return;
      setLines(all);
      const end = all.find((l) => l.startsWith("__done__ "));
      if (end?.startsWith("__done__ ok ")) {
        setResult(JSON.parse(end.slice("__done__ ok ".length)));
        setStatus("done");
      } else {
        setError(all.find((l) => l.startsWith("Live run failed")) ||
                 "The run did not finish. It needs uvx (from uv) on the machine running app.py.");
        setStatus("failed");
      }
    } catch (e) {
      if (me !== runs.current) return;
      setError(e?.name === "AbortError" ? "The run stopped answering for a minute; the git server may have exited. Try again."
                                        : STATIC ? "Could not load the recorded run." : "Could not reach the Python server (app.py) for this demo.");
      setStatus("failed");
    }
  }

  const lit = (i) => shown > i;
  const ready = status === "done" && shown >= STAGES.length;
  const log = lines.filter((l) => l.trim() && !l.startsWith("__done__")).join("\n");

  return (
    <section id="skills" className="section sl" aria-labelledby="skills-title">
      <div className="wrap">
        <div className="sl-head">
          <h2 id="skills-title">The graph writes its own skills</h2>
          <p className="lead">Other agent memory remembers what the user said. Toolgraph remembers how to get things done.</p>
        </div>

        <div className="sl-grid">
          <div className="sl-left">
            <p>An agent's run fails, then recovers. Toolgraph's memory graph keeps the runs, distils the steps that worked
              into a skill, grounds its warning in the call that failed, and hands the skill to the next agent: first in
              <code> find_tools</code>, and as a <code>SKILL.md</code> over MCP.</p>
            {STATIC && <p className="sl-small sl-recorded">A recorded run: this static page has no server to run it on.
              Run it locally to see it live: <code>{RUN_LOCALLY}</code>, then press Run it live.</p>}
            <p className="sl-small">{STATIC ? "Recorded on the real git MCP server." : "Live on the real git MCP server."} The calls are scripted, no model and no key; the
              server, the memory graph and the skill are real. The script also runs <code>accept-skill</code>, the step a
              person takes. Under 10 seconds, needs <code>uvx</code>. <a href={README}>Details</a></p>
            <button className="btn btn-primary" onClick={run} disabled={status === "running"}>
              {STATIC ? (status === "running" ? "Playing" : status === "idle" ? "Play the recorded run" : "Play it again")
                : status === "running" ? "Running" : status === "idle" ? "Run it live" : "Run it again"}
            </button>
            {status === "failed" && <p className="sl-fail" role="status">{error}</p>}

            <ol className="sl-seq" aria-live="polite" aria-label="The skill loop, step by step">
              {STAGES.map((name, i) => (
                <li key={name} className={lit(i) ? "is-lit" : ""}>
                  <span className="sl-num" aria-hidden="true">{i + 1}</span>
                  <div className="sl-step">
                    <h3>{name}</h3>
                    {lit(i) && <Detail i={i} st={st} />}
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="sl-right">
            {!ready ? (
              <div className={`sl-wait${status !== "running" ? " is-idle" : ""}`}>
                {status === "running" ? (STATIC ? "Playing the recorded run." : "Running on the git server.") : "The SKILL.md it writes, and the Cypher query that traces it back to the failed call, appear here after a run."}
              </div>
            ) : (
              <>
                <div className="panel sl-panel">
                  <div className="panel-head"><code>SKILL.md</code>, written by <code>memory.py export-skill</code></div>
                  <pre className="log sl-md">{result.skill_md.trimEnd()}</pre>
                </div>
                <div className="panel sl-panel">
                  <div className="panel-head">Where it came from: one Cypher query on the memory graph</div>
                  <pre className="log sl-cypher">{result.cypher}</pre>
                  <Rows rows={result.rows} />
                </div>
                <details className="sl-log">
                  <summary>Full output of <code>demos/skill_loop_demo.py</code>{STATIC ? ", recorded" : ""}</summary>
                  <pre className="log">{log}</pre>
                </details>
              </>
            )}
            {sk && (
              <p className="sl-small sl-learned">
                Skills now come only from runs the host reports done, and a skill is refused when a step is not a tool or
                breaks a required order. Harmful skills in the long-task re-run: {sk.before.harmful} before, {sk.after.harmful} after
                {sk.rule_met ? "" : " (the rule set before the run asked for none, so it was missed on that one)"}.{" "}
                <a href={BLOB + sk.link}>Learning from done runs only</a>
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function Calls({ calls }) {
  return (
    <ul className="sl-calls">
      {calls.map((c, i) => <li key={i} className={c.ok ? "ok" : "bad"}>{c.tool}<span>{c.ok ? "ok" : "failed"}</span></li>)}
    </ul>
  );
}

function Detail({ i, st }) {
  const bad = (n) => st.calls[n].find((c) => !c.ok);
  if (i === 0) return <>
    <Calls calls={st.calls[1]} />
    {bad(1) && <p className="sl-err">{bad(1).text.replace(/^Error executing tool \w+: /, "").replace(/^(?!git)/, "git: ")}</p>}
  </>;
  if (i === 1) return <Calls calls={st.calls[2]} />;
  if (i === 2 && st.distil) return (
    <p><code>USES</code> {st.distil.steps.join(", then ")}; <code>DISTILLED_FROM</code> {st.distil.runs} runs;{" "}
      {st.distil.anti} <code>AntiPattern</code> <code>GROUNDED_IN</code> the failed call</p>
  );
  if (i === 3) return <p>A plain file any agent can read; its text is in the panel</p>;
  if (i === 4 && st.accepted) return <p><code>(:Skill {"{"}name: '{st.accepted}'{"}"})</code> in this run's copy of the graph</p>;
  if (i === 5 && st.uri) return <p><code>skills/list</code> returns <code>{st.uri}</code></p>;
  if (i === 6 && st.first) return <>
    <p>The skill comes first: {st.first.join(", then ")}. The agent follows it:</p>
    <Calls calls={st.calls[9]} />
    {st.after && <p className={st.after.failed ? "sl-err" : "sl-ok"}>
      {st.after.failed} failed calls; the repository is on {st.after.branch}</p>}
  </>;
  return null;
}

// The query's rows: the skill, each run it was distilled from, and the failed call with git's error.
function Rows({ rows }) {
  return (
    <div className="sl-rows">
      <div className="sl-row-skill"><span>skill</span><code>{rows[0]?.skill}</code></div>
      {rows.map((r) => (
        <div key={r.run} className="sl-row-run">
          <div><span>run</span><code>{r.run}</code> {r.task}</div>
          {r.failed_call
            ? <div className="sl-row-fail"><span>failed call</span><code>{r.failed_call}</code> at step {r.at_step}: {r.error}</div>
            : <div className="sl-row-none"><span>failed call</span>none</div>}
        </div>
      ))}
    </div>
  );
}
