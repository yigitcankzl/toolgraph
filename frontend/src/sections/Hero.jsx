import { useEffect, useRef, useState } from "react";
import { getJSON, page, short, STATIC } from "../api.js";
import ToolGraph, { edgeKey, litFromFind, useGraph } from "./Graph.jsx";
import "./Hero.css";

const STORE = "large";
// each one checked on the 126-tool store without a key: a confident main tool, and search alone misses a required
// step whose reason holds (a channel id, a pull request number, a clean working tree, a page loaded in the browser)
const EXAMPLES = [
  "Reply to the latest message in a Slack thread",
  "Show the files changed in a pull request",
  "Merge my branch into main",
  "Fill in a form on a website",
];
const find = (t, main) => getJSON(`/api/find?store=${STORE}&task=${encodeURIComponent(t)}${main ? `&main=${encodeURIComponent(main)}` : ""}`);
const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

// reasons written by the graph builder quote argument names in backticks
const Text = ({ s }) => String(s || "").split("`").map((p, i) => (i % 2 ? <code key={i}>{p}</code> : p));

function Steps({ res, stage, active, setActive }) {
  const { lit } = res;
  const flat = new Set(lit.flat);
  const shown = lit.steps.filter((s) => s.step <= stage).sort((a, b) => a.opt - b.opt || a.step - b.step);
  const needed = lit.steps.filter((s) => !s.opt);
  const missed = needed.filter((s) => !flat.has(s.name));
  const done = stage >= Math.max(...lit.steps.map((s) => s.step));
  return (
    <div className="tgh-side" aria-live="polite">
      <p className="tgh-side-head">Steps for this task, in run order</p>
      <ol className="tgh-steps">
        {shown.map((s) => {
          const why = lit.edges.filter((e) => e.to === s.name && !s.opt && e.required);
          return (
            <li key={s.name} className={(s.main ? "main" : "") + (s.opt ? " opt" : "")}>
              {s.opt ? <span className="tgh-num opt" aria-hidden="true" /> : <span className="tgh-num" aria-hidden="true">{s.num}</span>}
              <div>
                <span className="sr-only">{s.opt ? "Optional: " : `Step ${s.num}: `}</span>
                <code className="tgh-tool">{short(s.name)}</code>
                {s.opt ? <span className="tgh-srv">optional</span> : <span className="tgh-srv">{s.name.split(".")[0]}</span>}
                {!s.opt && !flat.has(s.name) && <span className="tgh-miss">search alone misses it</span>}
                {why.length > 0 && (
                  <ul className="tgh-why">
                    {why.map((e) => (
                      <li key={edgeKey(e)} className={active === edgeKey(e) ? "active" : ""} title={e.reason}
                          onMouseEnter={() => setActive(edgeKey(e))} onMouseLeave={() => setActive(null)}>
                        after <code>{short(e.from)}</code>{e.reason && <>: <Text s={e.reason} /></>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {done && (
        <p className="tgh-verdict">
          {missed.length
            ? <>Search alone returns the 10 ringed tools and misses {missed.length} of the {needed.length} required steps.</>
            : <>Search alone returns all {needed.length} required steps among its 10 ringed tools, but not the order or the reasons.</>}
        </p>
      )}
    </div>
  );
}

// a weak word match, or no tool at all: no chain is drawn; the reader picks the tool, if any (by server when the
// answer groups its matches: word search could not tell the servers apart)
function Pick({ data, onPick }) {
  const main = data.tools.find((t) => t.role === "main");
  const groups = main?.by_server ? Object.entries(main.by_server) : null;
  const names = main ? [main.name, ...(main.other_matches || [])] : data.near || [];
  const chip = (n, label = n) => <button key={n} type="button" className="tgh-chip" onClick={() => onPick(n)}><code>{label}</code></button>;
  return (
    <div className="tgh-side" aria-live="polite">
      <p className="tgh-side-head">{main ? "No confident match." : "No tool in this catalog can do this task."}</p>
      <p className="tgh-note">{main ? "Without an API key the search matches words, and these words fit more than one tool. Which one does it, if any?"
                                    : "The nearest tools, if one of them fits:"}</p>
      {groups
        ? groups.map(([server, ns]) => (
            <div className="tgh-pick-group" key={server}>
              <span className="tgh-pick-srv">{server}</span>
              <div className="tgh-picks">{ns.map((n) => chip(n, short(n)))}</div>
            </div>
          ))
        : <div className="tgh-picks">{names.map((n) => chip(n))}</div>}
    </div>
  );
}

function Cypher({ qs }) {
  if (!qs?.length) return null;
  const ms = qs.reduce((s, q) => s + q.ms, 0);
  return (
    <details className="tgh-cypher">
      <summary>The Cypher that found it <span>{qs.length} statements, {ms.toFixed(1)} ms Relate query time</span></summary>
      <pre className="log">{qs.map((q, i) => `// ${i + 1}: ${q.rows} ${q.rows === 1 ? "row" : "rows"}, ${q.ms} ms\n${q.cypher.trim()}`).join("\n\n")}</pre>
    </details>
  );
}

function HeroGraph() {
  const graph = useGraph(STORE);
  const [task, setTask] = useState("");
  const [res, setRes] = useState(null);       // { task, data, lit }
  const [stage, setStage] = useState(Infinity);
  const [status, setStatus] = useState("idle");
  const [active, setActive] = useState(null);
  const timers = useRef([]), runId = useRef(0), played = useRef(false), fig = useRef(null), first = useRef(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {  // the first example's answer is asked at once, while the graph loads
    first.current = find(EXAMPLES[0]);
    first.current.catch(() => {});
  }, []);
  useEffect(() => {
    const top = fig.current.getBoundingClientRect().top;  // on screen at load (the usual case): no wait for the observer
    if (top >= 0 && top < window.innerHeight * 0.75) { setSeen(true); return; }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { threshold: 0.25 });
    io.observe(fig.current);
    return () => io.disconnect();
  }, []);

  const stop = () => { timers.current.forEach(clearTimeout); timers.current = []; };
  const later = (fn, ms) => timers.current.push(setTimeout(fn, ms));
  useEffect(() => stop, []);

  async function run(t, pending, main) {
    t = t.trim();
    if (!t) return;
    stop();
    const id = ++runId.current;
    setStatus("loading");
    let data;
    try {
      data = await (pending || find(t, main));
    } catch {
      if (id === runId.current) setStatus("error");
      return;
    }
    if (id !== runId.current) return;
    const lit = litFromFind(data);
    setRes({ task: t, data, lit });
    setActive(null);
    const top = data.tools.find((x) => x.role === "main");
    if (!top || (top.weak_match && !main)) { setStatus(top || data.near?.length ? "weak" : "none"); return; }
    setStatus("ok");
    const last = Math.max(...lit.steps.map((s) => s.step));
    if (reduced()) { setStage(Infinity); return; }
    // search's picks first, then the route one step at a time
    setStage(0);
    for (let k = 1; k <= last; k++) later(() => setStage(k), 500 + k * 550);
  }

  // the first screen moves once: type the first example, then light its route
  useEffect(() => {
    if (!graph || graph.error || !seen || played.current) return;
    played.current = true;
    const ex = EXAMPLES[0];
    const pending = first.current || find(ex); // asked at mount; the words appear meanwhile
    pending.catch(() => {});
    if (reduced()) { setTask(ex); run(ex, pending); return; }
    for (let i = 1; i <= ex.length; i++) later(() => setTask(ex.slice(0, i)), 300 + i * 22);
    later(() => run(ex, pending), 450 + ex.length * 22);
  }, [graph, seen]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (t) => { stop(); setTask(t); run(t); };
  const tools = graph && !graph.error ? graph.nodes.filter((n) => !n.skill) : [];
  const servers = new Set(tools.map((n) => n.server)).size;
  const edges = graph && !graph.error ? graph.edges.length : 0;
  const lit = status === "ok" ? res.lit : null;
  const summary = `The tool graph: ${tools.length} tools from ${servers} MCP servers, grouped by server, with ${edges} lines from a tool to one that runs after it.` +
    (lit ? ` Lit for "${res.task}": ${lit.steps.map((s) => (s.opt ? `optional, ${short(s.name)}` : `step ${s.num}, ${short(s.name)}`)).join("; ")}.` : "");

  return (
    <figure className="tgh panel" ref={fig}>
      <form className="tgh-form" role="search" onSubmit={(e) => { e.preventDefault(); pick(task); }}>
        <label className="sr-only" htmlFor="tgh-task">Describe a task</label>
        <input id="tgh-task" className="tgh-input" value={task} placeholder="Describe a task" autoComplete="off" maxLength={300}
               onChange={(e) => { stop(); setTask(e.target.value); }} />
        <button className="btn btn-primary" type="submit" disabled={status === "loading" || !task.trim()}>Find the steps</button>
      </form>
      <div className="tgh-chips" aria-label="Example tasks">
        {EXAMPLES.map((t) => (
          <button key={t} type="button" className={"tgh-chip" + (res?.task === t ? " on" : "")} onClick={() => pick(t)}>{t}</button>
        ))}
      </div>
      <div className="tgh-body">
        <div className="tgh-graph">
          <ToolGraph graph={graph} lit={lit} stage={stage} active={active} onActive={setActive} label={summary} className="tg-intro" />
          <ul className="tgh-legend" aria-hidden="true">
            <li><span className="k-step">1</span>required steps, in run order</li>
            <li><span className="k-opt" />optional</li>
            <li><span className="k-ring" />what search alone returns</li>
            <li><span className="k-line" />runs before the tool it points to</li>
          </ul>
        </div>
        {status === "ok" && <Steps res={res} stage={stage} active={active} setActive={setActive} />}
        {(status === "weak" || status === "none") && <Pick data={res.data} onPick={(n) => { stop(); run(res.task, null, n); }} />}
        {status === "error" && <div className="tgh-side"><p className="tgh-note">{STATIC ? "Relate WebAssembly could not load in this browser." : "The search needs the local server (app.py)."}</p></div>}
        {status === "loading" && <div className="tgh-side" aria-live="polite"><p className="tgh-note">Finding the steps in the graph</p></div>}
        {status === "idle" && (
          <div className="tgh-side">
            <p className="tgh-note">
              {tools.length || 126} real tools from {servers || 15} official MCP servers, kept as a graph in Neo4j Relate. A line joins a tool
              to one that runs after it.
            </p>
            {STATIC && <p className="tgh-note">Answered in this tab by Relate WebAssembly on the same graph, with word search as without an API key.</p>}
          </div>
        )}
      </div>
      <figcaption className="tgh-foot">
        {status === "ok" ? <Cypher qs={res.data.cypher} /> : <span />}
        <a href={page(status === "ok" ? `/explorer?scene=find&store=${STORE}&task=${encodeURIComponent(res.task)}` : "/explorer")}>
          {status === "ok" ? "Open in explorer" : "Open the explorer"}
        </a>
      </figcaption>
    </figure>
  );
}

export default function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-bg" aria-hidden="true" />
      <div className="wrap hero-inner">
        <h1 id="hero-title">Agents pick the right tool, then skip the steps it needs first.</h1>
        <p className="hero-sub">
          Toolgraph returns the steps a task needs, in run order, each with its reason, from a graph in Neo4j Relate.
          Your agent connects to one MCP server.
        </p>
        <HeroGraph />
      </div>
    </section>
  );
}
