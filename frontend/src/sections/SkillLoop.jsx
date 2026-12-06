// The graph writes its own skills: demos/skill_loop_demo.py, live, streamed by app.py /api/skillloop. Every node, line
// and caption of the diagram, the step list and the panels come from that stream; the last line is "__done__ ok {json}"
// (SKILL.md, Cypher, rows) or "__done__ failed". Before a run there is no diagram.
import { useEffect, useMemo, useRef, useState } from "react";
import { getJSON, RUN_LOCALLY, short, STATIC, streamUrl } from "../api.js";
import { Fold, NARROW, useMedia } from "../layout.jsx";
import { reducedMotion } from "../motion.jsx";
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

// The run as events in stream order: each one is a line the script printed. The diagram and the step list advance one
// event at a time (a recorded run arrives at once and still plays in order).
function parse(lines) {
  const st = { stage: 0, calls: { 1: [], 2: [], 9: [] }, runs: {}, found: [], events: [] };
  const ev = (k, x = {}) => st.events.push({ k, stage: st.stage, ...x });
  let at = 0;
  for (const l of lines) {
    let m;
    if ((m = l.match(/^run ([12]): (.*)$/))) {
      at = Number(m[1]); st.stage = at;
      st.runs[at] = { task: m[2], branch: (m[2].match(/named (\S+?)\.?$/) || [])[1] };
      ev("run", { n: at });
    }
    else if ((m = l.match(/^\s+outcome reported: done (true|false) \(on '([^']*)'\)/)) && st.runs[at]) {
      Object.assign(st.runs[at], { done: m[1] === "true", on: m[2] });
      ev("outcome", { n: at });
    }
    else if ((m = l.match(/^3\. memory\.distil: Skill (\S+) USES (.+?), DISTILLED_FROM runs (.+?), (\d+) anti-pattern/))) {
      st.stage = 3; at = 0;
      st.distil = { name: m[1], steps: m[2].split(" -> ").map(short), ids: m[3].split(", "), runs: m[3].split(", ").length, anti: Number(m[4]) };
      ev("skill"); ev("from");
    }
    else if (/^4\. memory\.py export-skill/.test(l)) { st.stage = 4; ev("export"); }
    // the provenance query's rows: the AntiPattern GROUNDED_IN {i} the run whose call at step i failed (i counts from 0;
    // the page numbers calls from 1, so it shows call i + 1)
    else if ((m = l.match(/^\s+-> run (\S+): (\S+) failed at step (\d+): (.*)$/))) {
      st.grounded = { run: m[1], tool: short(m[2]), at: Number(m[3]), error: said(m[4]) };
      ev("anti");
    }
    else if ((m = l.match(/^6\. memory\.py accept-skill -> \(:Skill \{name: '([^']+)'\}\)/))) { st.stage = 5; st.accepted = m[1]; ev("accept"); }
    else if (/^7\. serve\.py/.test(l)) { st.stage = 6; at = 7; ev("serve"); }
    else if (at === 7 && (m = l.match(/^\s+(skill:\/\/\S+?SKILL\.md)/))) st.uri = m[1];
    else if (/^8\. A new agent/.test(l)) { st.stage = 7; at = 8; ev("find"); }
    else if (at === 8 && (m = l.match(/^\s+skill (\S+): steps (.+)$/))) {
      st.found.push({ name: m[1], skill: true });
      if (!st.first) st.first = m[2].split(" -> ").map(short);
    }
    else if (at === 8 && (m = l.match(/^\s+step \d+ (\S+) \((\w+)\)/))) st.found.push({ name: short(m[1]), role: m[2] });
    else if (/^9\. It follows/.test(l)) at = 9;
    else if ((m = l.match(/^\s+failed calls: (\d+); the repository is on '([^']*)'/))) { st.after = { failed: Number(m[1]), branch: m[2] }; ev("after"); }
    else if ((m = l.match(CALL)) && st.calls[at]) {
      st.calls[at].push({ tool: short(m[1]), ok: m[2] === "ok", text: said(m[3]) });
      ev(at === 9 ? "follow" : "call", { n: at, i: st.calls[at].length - 1 });
    }
  }
  return st;
}

export default function SkillLoop() {
  const [lines, setLines] = useState([]);
  const [status, setStatus] = useState("idle"); // idle | running | done | failed
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [beat, setBeat] = useState(0); // events shown so far: steps toward the stream, so a fast run still reads in order
  const runs = useRef(0);
  const narrow = useMedia(NARROW);
  const [sk, setSk] = useState(null); // /api/domains "skills": eval/long_learn.py's judge on the accepted skills, before and after
  useEffect(() => { getJSON("/api/domains").then((x) => setSk(x.skills)).catch(() => setSk({ failed: true })); }, []);

  const st = useMemo(() => parse(lines), [lines]);
  const total = st.events.length;
  useEffect(() => {
    if (beat >= total) return;
    const fast = reducedMotion();
    const id = setTimeout(() => setBeat(fast ? total : beat + 1), fast ? 0 : 380);
    return () => clearTimeout(id);
  }, [beat, total]);
  const shown = beat ? st.events[beat - 1].stage : 0; // the step list follows the diagram
  const sofar = useMemo(() => upTo(st, beat), [st, beat]);

  async function run() {
    const me = ++runs.current;
    setLines([]); setResult(null); setError(""); setBeat(0); setStatus("running");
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
  const ready = status === "done" && beat >= total;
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

            <Fold bare className="sl-fold" summary={<span>The run step by step</span>}>
              <ol className="sl-seq" aria-label="The skill loop, step by step">
                {STAGES.map((name, i) => (
                  <li key={name} className={lit(i) ? "is-lit" : ""}>
                    <span className="sl-num" aria-hidden="true">{i + 1}</span>
                    <div className="sl-step">
                      <h3>{name}</h3>
                      {lit(i) && <Detail i={i} st={sofar} />}
                    </div>
                  </li>
                ))}
              </ol>
            </Fold>
          </div>

          <div className="sl-right">
            {status === "idle" || (status === "failed" && !total) ? (
              <div className="sl-wait is-idle">
                The run draws itself here on the memory graph: each call, the skill it writes, and the Cypher query that
                traces the skill back to the failed call.
              </div>
            ) : (
              <LoopGraph st={st} beat={beat} narrow={narrow} />
            )}
            {ready && (
              <>
                <div className="panel sl-panel">
                  <div className="panel-head">Where it came from: one Cypher query on the memory graph</div>
                  <pre className="log sl-cypher">{result.cypher}</pre>
                  <Rows rows={result.rows} />
                </div>
                <details className="sl-log">
                  <summary><code>SKILL.md</code>, written by <code>memory.py export-skill</code></summary>
                  <pre className="log sl-md">{result.skill_md.trimEnd()}</pre>
                </details>
                <details className="sl-log">
                  <summary>Full output of <code>demos/skill_loop_demo.py</code>{STATIC ? ", recorded" : ""}</summary>
                  <pre className="log">{log}</pre>
                </details>
              </>
            )}
            {sk?.failed && <p className="sl-small sl-learned">The check of the accepted skills could not be loaded.</p>}
            {sk && !sk.failed && (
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

// ---- the run on the memory graph ------------------------------------------------------------------------------------
// What memory.py stores for this loop: (:Run)-[:STEP {i, ok, error}]->(:Tool) for each call, then memory.distil's
// (:Skill)-[:USES {i}]->(:Tool), (:Skill)-[:DISTILLED_FROM]->(:Run), (:Skill)-[:AVOIDS]->(:AntiPattern)-[:GROUNDED_IN {i}]->(:Run).
// Nodes and lines appear with the stream line that makes them; the new agent (serve.py with memory off, on the graph copy
// the skill was accepted into) is drawn dashed, its calls run along the skill's USES lines.
const BOX = { run: [64, 34], skill: [52, 26], anti: [84, 26], agent: [78, 26] };
const LAYOUT = {
  wide: { w: 560, h: 292, r1: [56, 100], r2: [56, 205], t: [[262, 100], [262, 205]], s: [452, 152], a: [452, 40], n: [452, 262],
          df1: [250, -30], df2: [250, 335], gi: [250, -64] },
  narrow: { w: 344, h: 292, r1: [34, 100], r2: [34, 205], t: [[150, 100], [150, 205]], s: [266, 152], a: [266, 40], n: [266, 262],
            df1: [140, -30], df2: [140, 335], gi: [140, -64], small: true },
};

// distance from a node's centre to its edge along the unit vector (ux, uy): a circle, or a box
const reach = (n, ux, uy) => (n.r ? n.r + 2 : Math.min(n.w / 2 / (Math.abs(ux) || 1e-9), n.h / 2 / (Math.abs(uy) || 1e-9)) + 2);
const unit = (dx, dy) => { const d = Math.hypot(dx, dy) || 1; return [dx / d, dy / d]; };

// a quadratic line from node a to node b (bent sideways by bend, or through the control point c), cut at both nodes'
// edges, with its arrowhead at b and a point for its label or order marker
function edge(a, b, { bend = 0, c } = {}) {
  const [nx, ny] = unit(-(b.y - a.y), b.x - a.x);
  const cx = c ? c[0] : (a.x + b.x) / 2 + nx * bend, cy = c ? c[1] : (a.y + b.y) / 2 + ny * bend;
  const [ux, uy] = unit(cx - a.x, cy - a.y), [vx, vy] = unit(b.x - cx, b.y - cy);
  const s = [a.x + ux * reach(a, ux, uy), a.y + uy * reach(a, ux, uy)], e = [b.x - vx * reach(b, vx, vy), b.y - vy * reach(b, vx, vy)];
  const at = (t) => [(1 - t) ** 2 * s[0] + 2 * t * (1 - t) * cx + t * t * e[0], (1 - t) ** 2 * s[1] + 2 * t * (1 - t) * cy + t * t * e[1]];
  const h = 6, head = `M${e[0] - vx * h - vy * h * .7},${e[1] - vy * h + vx * h * .7}L${e[0]},${e[1]}L${e[0] - vx * h + vy * h * .7},${e[1] - vy * h - vx * h * .7}`;
  return { d: `M${s[0]},${s[1]}Q${cx},${cy} ${e[0]},${e[1]}`, head, at };
}

// what the diagram holds after the first `beat` events
function state(st, beat) {
  const g = { runs: [], calls: [], skill: false, from: false, anti: false, agent: false, follow: 0, last: st.events[beat - 1] };
  for (const e of st.events.slice(0, beat)) {
    if (e.k === "run") g.runs.push(e.n);
    if (e.k === "call") g.calls.push({ n: e.n, i: e.i, ...st.calls[e.n][e.i] });
    if (e.k === "outcome") g["done" + e.n] = true;
    if (e.k === "skill") g.skill = true;
    if (e.k === "from") g.from = true;
    if (e.k === "anti") g.anti = true;
    if (e.k === "find") g.agent = true;
    if (e.k === "follow") g.follow = e.i + 1;
    if (e.k === "after") g.after = true;
  }
  return g;
}

// the parse cut to the first `beat` events, for the step list
function upTo(st, beat) {
  const g = state(st, beat), n = (k) => g.calls.filter((c) => c.n === k).length;
  return { ...st, calls: { 1: st.calls[1].slice(0, n(1)), 2: st.calls[2].slice(0, n(2)), 9: st.calls[9].slice(0, g.follow) },
           after: g.after ? st.after : null };
}

const q = (s) => `“${s}”`;
const gitSaid = (t) => t.replace(/^Error executing tool \w+: /, "");

// one sentence for the newest event, from the line that made it
function caption(st, g) {
  const e = g.last;
  if (!e) return { text: STATIC ? "Playing the recorded run." : "Starting the git MCP server." };
  const r = st.runs[e.n];
  if (e.k === "run") return { text: <>Run {e.n}: {r.task}</> };
  if (e.k === "call") {
    const c = st.calls[e.n][e.i], before = st.calls[e.n].slice(0, e.i), nx = st.calls[e.n][e.i + 1]?.tool;
    if (!c.ok) return { bad: true, text: <><code>{c.tool}</code>{nx ? <> before <code>{nx}</code></> : ""} fails. git: {q(gitSaid(c.text))}</> };
    if (before.some((b) => !b.ok) && !before.some((b) => b.ok)) return { text: <>It recovers: <code>{c.tool}</code>, ok</> };
    return { text: <>{before.some((b) => b.tool === c.tool) ? "Then " : "Step " + (e.i + 1) + ": "}<code>{c.tool}</code>{before.some((b) => b.tool === c.tool) ? " again" : ""}, ok</> };
  }
  if (e.k === "outcome") return { text: <>The host reports run {e.n} {r.done ? "done" : "not done"}: the repository is on {r.on}.</> };
  if (e.k === "skill") return { text: <><code>memory.distil</code> writes a <code>Skill</code> that <code>USES</code> {st.distil.steps.map((t, i) => <span key={t}>{i ? ", then " : ""}<code>{t}</code></span>)}.</> };
  if (e.k === "from") return { text: <><code>DISTILLED_FROM</code> the {st.distil.runs} runs it came from.</> };
  if (e.k === "export") return { text: <><code>export-skill</code> writes its <code>SKILL.md</code>.</> };
  if (e.k === "anti") return { bad: true, text: <>Its <code>AntiPattern</code> is <code>GROUNDED_IN</code> run 1 at call {st.grounded.at + 1} (stored as <code>i: {st.grounded.at}</code>, counted from 0), the failed <code>{st.grounded.tool}</code> call: {q(gitSaid(st.grounded.error))}</> };
  if (e.k === "accept") return { text: <><code>accept-skill</code> puts it in this run's copy of the tool graph.</> };
  if (e.k === "serve") return { text: <><code>serve.py</code> lists it over MCP{st.uri ? <>: <code>{st.uri}</code></> : ""}.</> };
  if (e.k === "find") return { text: <>A new agent asks <code>find_tools</code>. The skill comes first{st.found.length > 1 ? <>, then {st.found.slice(1).map((f, i) => <span key={f.name}>{i ? ", " : ""}<code>{f.name}</code></span>)}</> : ""}.</> };
  if (e.k === "follow") { const c = st.calls[9][e.i]; return { bad: !c.ok, text: <>It follows the skill: <code>{c.tool}</code>, {c.ok ? "ok" : "failed"}</> }; }
  if (e.k === "after") return { ok: !st.after.failed, bad: !!st.after.failed, text: <>The skill came first in <code>find_tools</code> and the new agent followed it: {st.after.failed} failed calls, the repository is on {st.after.branch}.</> };
  return { text: "" };
}

function LoopGraph({ st, beat, narrow }) {
  const L = LAYOUT[narrow ? "narrow" : "wide"];
  const g = state(st, beat);
  const box = (k, [x, y]) => ({ x, y, w: BOX[k][0], h: BOX[k][1] });
  const R = { 1: box("run", L.r1), 2: box("run", L.r2) };
  // the tools in the order the runs first called them
  const tools = [...new Set([...st.calls[1], ...st.calls[2]].map((c) => c.tool))].slice(0, L.t.length);
  const T = Object.fromEntries(tools.map((t, i) => [t, { x: L.t[i][0], y: L.t[i][1], r: 10 }]));
  const S = box("skill", L.s), A = box("anti", L.a), N = box("agent", L.n);
  const shownTools = new Set(g.calls.map((c) => c.tool));
  const steps = st.distil?.steps.filter((t) => T[t]) || [];
  const followed = st.calls[9].slice(0, g.follow).map((c) => c.tool);
  const cap = caption(st, g);

  // STEP lines: two calls from one run to one tool bend apart
  const stepLines = g.calls.filter((c) => T[c.tool] && R[c.n]).map((c) => {
    const same = st.calls[c.n].filter((x) => x.tool === c.tool), k = same.indexOf(st.calls[c.n][c.i]);
    const bend = same.length > 1 ? (k ? 16 : -16) : 0;
    return { ...c, e: edge(R[c.n], T[c.tool], { bend }) };
  });
  const tail = (e) => e.at(.3);
  const label = describe(st, g);

  return (
    <div className="panel sl-graph">
      <div className="panel-head">The run on the memory graph{STATIC ? ", recorded" : ""}</div>
      <svg viewBox={`0 0 ${L.w} ${L.h}`} className={L.small ? "is-narrow" : ""} role="img" aria-label={label}>
        {/* STEP: each call, from its run to the tool, numbered in run order; the failed one red */}
        {stepLines.map((c) => (
          <g key={`s${c.n}-${c.i}`} className={`lg-edge step${c.ok ? "" : " bad"}${g.anti && !c.ok ? " grounded" : ""}`}>
            <path className="lg-line draw" d={c.e.d} pathLength="1" />
            <path className="lg-head" d={c.e.head} />
            <circle className="lg-mark" cx={tail(c.e)[0]} cy={tail(c.e)[1]} r="7.5" />
            <text className="lg-mark-n" x={tail(c.e)[0]} y={tail(c.e)[1] + 3.5} textAnchor="middle">{c.i + 1}</text>
          </g>
        ))}
        {g.skill && steps.map((t, i) => {
          const e = edge(S, T[t]), [mx, my] = e.at(.3);
          const on = followed.includes(t);
          return (
            <g key={`u${t}`} className={`lg-edge uses${on ? " followed" : ""}`}>
              <path className="lg-line draw" d={e.d} pathLength="1" />
              <path className="lg-head" d={e.head} />
              {on && <path className="lg-flow" d={e.d} pathLength="1" />}
              <circle className="lg-mark" cx={mx} cy={my} r="7.5" />
              <text className="lg-mark-n" x={mx} y={my + 3.5} textAnchor="middle">{i + 1}</text>
              {i === 0 && <text className="lg-rel" x={e.at(.72)[0]} y={e.at(.72)[1] - 8} textAnchor="middle">USES</text>}
            </g>
          );
        })}
        {g.from && [1, 2].filter((n) => g.runs.includes(n)).map((n) => {
          const e = edge(S, R[n], { c: n === 1 ? L.df1 : L.df2 }), [lx, ly] = e.at(.5);
          return (
            <g key={`f${n}`} className="lg-edge from">
              <path className="lg-line draw" d={e.d} pathLength="1" />
              <path className="lg-head" d={e.head} />
              <text className="lg-rel" x={lx} y={ly + (n === 1 ? -6 : 14)} textAnchor="middle">DISTILLED_FROM</text>
            </g>
          );
        })}
        {g.anti && (() => {
          const av = edge(S, A), gi = edge(A, R[1], { c: L.gi }), [gx, gy] = gi.at(.5), [ax, ay] = av.at(.5);
          return (
            <g className="lg-edge anti">
              <path className="lg-line draw" d={av.d} pathLength="1" />
              <path className="lg-head" d={av.head} />
              <text className="lg-rel" x={ax + 7} y={ay + 4}>AVOIDS</text>
              <path className="lg-line draw gi" d={gi.d} pathLength="1" />
              <path className="lg-head gi" d={gi.head} />
              <text className="lg-rel bad" x={gx} y={gy - 6} textAnchor="middle">GROUNDED_IN call {st.grounded.at + 1}</text>
            </g>
          );
        })()}
        {g.agent && (() => {
          const e = edge(N, S), [x, y] = e.at(.5);
          return (
            <g className="lg-edge agent">
              <path className="lg-line" d={e.d} />
              <path className="lg-head" d={e.head} />
              <text className="lg-rel" x={x + 7} y={y - 2}>find_tools</text>
              <text className="lg-rel" x={x + 7} y={y + 11}>1st of {st.found.length}</text>
            </g>
          );
        })()}

        {[1, 2].filter((n) => g.runs.includes(n)).map((n) => {
          const p = R[n], r = st.runs[n];
          return (
            <g key={`r${n}`} className="lg-node run">
              <rect x={p.x - p.w / 2} y={p.y - p.h / 2} width={p.w} height={p.h} rx="3" />
              <text className="lg-name" x={p.x} y={p.y - 3} textAnchor="middle">Run {n}</text>
              <text className={`lg-sub${g["done" + n] ? " ok" : ""}`} x={p.x} y={p.y + 10} textAnchor="middle">{g["done" + n] ? (r.done ? "done" : "not done") : r.branch}</text>
            </g>
          );
        })}
        {tools.filter((t) => shownTools.has(t)).map((t, i) => {
          const p = T[t], k = followed.indexOf(t) + 1, below = i % 2 === 1;
          return (
            <g key={t} className={`lg-node tool${k ? " followed" : ""}`}>
              <circle cx={p.x} cy={p.y} r={p.r} />
              {k ? <text className="lg-mark-n" x={p.x} y={p.y + 3.5} textAnchor="middle">{k}</text> : null}
              <text className="lg-tool" x={p.x} y={below ? p.y + 26 : p.y - 17} textAnchor="middle">{t}</text>
            </g>
          );
        })}
        {g.skill && (
          <g className="lg-node skill">
            <rect x={S.x - S.w / 2} y={S.y - S.h / 2} width={S.w} height={S.h} rx="3" />
            <text className="lg-name" x={S.x} y={S.y + 4} textAnchor="middle">Skill</text>
          </g>
        )}
        {g.anti && (
          <g className="lg-node anti">
            <rect x={A.x - A.w / 2} y={A.y - A.h / 2} width={A.w} height={A.h} rx="3" />
            <text className="lg-name" x={A.x} y={A.y + 4} textAnchor="middle">AntiPattern</text>
          </g>
        )}
        {g.agent && (
          <g className="lg-node agent">
            <rect x={N.x - N.w / 2} y={N.y - N.h / 2} width={N.w} height={N.h} rx="3" />
            <text className="lg-name" x={N.x} y={N.y + 4} textAnchor="middle">New agent</text>
          </g>
        )}
      </svg>
      <p className={`sl-caption${cap.bad ? " bad" : cap.ok ? " ok" : ""}`} aria-live="polite">{cap.text}</p>
      <p className="lg-legend">
        <span><i className="l-step" />a call, numbered in run order (<code>STEP</code>)</span>
        <span><i className="l-bad" />failed call</span>
        <span><i className="l-skill" />the skill's lines</span>
        <span><i className="l-agent" />the new agent, on the graph copy</span>
      </p>
    </div>
  );
}

// the diagram in words, for screen readers: what it holds so far
function describe(st, g) {
  const parts = [];
  for (const n of g.runs) {
    const calls = g.calls.filter((c) => c.n === n).map((c) => `${c.tool} ${c.ok ? "ok" : "failed"}`);
    parts.push(`Run ${n}${calls.length ? ` calls ${calls.join(", then ")}` : ""}${g["done" + n] ? `, reported ${st.runs[n].done ? "done" : "not done"}` : ""}.`);
  }
  if (g.skill) parts.push(`A Skill USES ${st.distil.steps.join(", then ")}.`);
  if (g.from) parts.push(`It is DISTILLED_FROM run 1 and run 2.`);
  if (g.anti) parts.push(`It AVOIDS an AntiPattern GROUNDED_IN run 1 at call ${st.grounded.at + 1}, the failed ${st.grounded.tool} call.`);
  if (g.agent) parts.push(`A new agent's find_tools returns the skill first of ${st.found.length}.`);
  if (g.follow) parts.push(`It calls ${st.calls[9].slice(0, g.follow).map((c) => `${c.tool} ${c.ok ? "ok" : "failed"}`).join(", then ")}.`);
  if (g.after) parts.push(`${st.after.failed} failed calls.`);
  return "The skill loop on the memory graph. " + (parts.join(" ") || "The run is starting.");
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
            ? <div className="sl-row-fail"><span>failed call</span><code>{r.failed_call}</code> at call {r.at_step + 1} (<code>at_step</code> {r.at_step}, counted from 0): {r.error}</div>
            : <div className="sl-row-none"><span>failed call</span>none</div>}
        </div>
      ))}
    </div>
  );
}
