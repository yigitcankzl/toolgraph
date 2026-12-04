import { useEffect, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import ToolGraph, { edgeKey, litFromFind, useGraph } from "./Graph.jsx";
import "./Hero.css";

const STORE = "large";
// each one checked on the keyless 126-tool store: a confident main tool and a chain of at least two steps
const EXAMPLES = [
  "Reply to the latest message in a Slack thread",
  "Commit my changes to git",
  "Get the elevation of the Eiffel Tower",
  "Comment on a GitHub issue",
];
const find = (t) => getJSON(`/api/find?store=${STORE}&task=${encodeURIComponent(t)}`);
const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

// reasons written by the graph builder quote argument names in backticks
const Text = ({ s }) => String(s || "").split("`").map((p, i) => (i % 2 ? <code key={i}>{p}</code> : p));

function Steps({ res, stage, active, setActive }) {
  const { lit } = res;
  const flat = new Set(lit.flat);
  const shown = lit.steps.filter((s) => s.step <= stage);
  const missed = lit.steps.filter((s) => !flat.has(s.name));
  const done = stage >= Math.max(...lit.steps.map((s) => s.step));
  return (
    <div className="tgh-side" aria-live="polite">
      <p className="tgh-side-head">Steps for this task, in run order</p>
      <ol className="tgh-steps">
        {shown.map((s) => {
          const why = lit.edges.filter((e) => e.to === s.name);
          return (
            <li key={s.name} className={s.main ? "main" : ""}>
              <span className="tgh-num" aria-hidden="true">{s.step}</span>
              <div>
                <span className="sr-only">Step {s.step}: </span>
                <code className="tgh-tool">{short(s.name)}</code>
                <span className="tgh-srv">{s.name.split(".")[0]}</span>
                {!flat.has(s.name) && <span className="tgh-miss">search alone misses it</span>}
                {why.length > 0 && (
                  <ul className="tgh-why">
                    {why.map((e) => (
                      <li key={edgeKey(e)} className={(active === edgeKey(e) ? "active " : "") + (e.required === false ? "opt" : "")} title={e.reason}
                          onMouseEnter={() => setActive(edgeKey(e))} onMouseLeave={() => setActive(null)}>
                        {e.required === false
                          ? <>can use <code>{short(e.from)}</code> first</>
                          : <>needs <code>{short(e.from)}</code>{e.reason && <>: <Text s={e.reason} /></>}</>}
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
            ? <>Search alone returns the 10 ringed tools and misses {missed.length} of these {lit.steps.length} steps.</>
            : <>Search alone returns {lit.steps.length === 2 ? "both steps" : `all ${lit.steps.length} steps`} among its 10 ringed tools, but not the order or the reasons.</>}
        </p>
      )}
    </div>
  );
}

function Cypher({ qs }) {
  if (!qs?.length) return null;
  const ms = qs.reduce((s, q) => s + q.ms, 0);
  return (
    <details className="tgh-cypher">
      <summary>The Cypher that found it <span>{qs.length} statements on Relate, {ms.toFixed(1)} ms</span></summary>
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
  const timers = useRef([]), runId = useRef(0), played = useRef(false), fig = useRef(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { threshold: 0.25 });
    io.observe(fig.current);
    return () => io.disconnect();
  }, []);

  const stop = () => { timers.current.forEach(clearTimeout); timers.current = []; };
  const later = (fn, ms) => timers.current.push(setTimeout(fn, ms));
  useEffect(() => stop, []);

  async function run(t, pending) {
    t = t.trim();
    if (!t) return;
    stop();
    const id = ++runId.current;
    setStatus("loading");
    let data;
    try {
      data = await (pending || find(t));
    } catch {
      if (id === runId.current) setStatus("error");
      return;
    }
    if (id !== runId.current) return;
    const lit = litFromFind(data);
    setRes({ task: t, data, lit });
    setActive(null);
    if (!lit.steps.length) { setStatus("none"); return; }
    setStatus("ok");
    const last = Math.max(...lit.steps.map((s) => s.step));
    if (reduced()) { setStage(Infinity); return; }
    // search's picks first, then the route one step at a time
    setStage(0);
    for (let k = 1; k <= last; k++) later(() => setStage(k), 700 + k * 700);
  }

  // the first screen moves once: type the first example, then light its route
  useEffect(() => {
    if (!graph || graph.error || !seen || played.current) return;
    played.current = true;
    const ex = EXAMPLES[0];
    const pending = find(ex); // asked while the words appear
    pending.catch(() => {});
    if (reduced()) { setTask(ex); run(ex, pending); return; }
    for (let i = 1; i <= ex.length; i++) later(() => setTask(ex.slice(0, i)), 600 + i * 28);
    later(() => run(ex, pending), 800 + ex.length * 28);
  }, [graph, seen]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (t) => { stop(); setTask(t); run(t); };
  const tools = graph && !graph.error ? graph.nodes.filter((n) => !n.skill) : [];
  const servers = new Set(tools.map((n) => n.server)).size;
  const edges = graph && !graph.error ? graph.edges.length : 0;
  const lit = status === "ok" ? res.lit : null;
  const summary = `The tool graph: ${tools.length} tools from ${servers} MCP servers, grouped by server, with ${edges} lines from a tool to one it needs first.` +
    (lit ? ` Lit for "${res.task}": ${lit.steps.map((s) => `step ${s.step}, ${short(s.name)}`).join("; ")}.` : "");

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
          <ToolGraph graph={graph} lit={lit} stage={stage} active={active} onActive={setActive} label={summary} />
          <ul className="tgh-legend" aria-hidden="true">
            <li><span className="k-step">1</span>Toolgraph's steps, in order</li>
            <li><span className="k-ring" />what search alone returns</li>
            <li><span className="k-line" />needed first by the tool it points to</li>
            <li><span className="k-line opt" />optional</li>
          </ul>
        </div>
        {status === "ok" && <Steps res={res} stage={stage} active={active} setActive={setActive} />}
        {status === "none" && (
          <div className="tgh-side" aria-live="polite">
            <p className="tgh-side-head">No tool matched those words.</p>
            {res?.data?.near?.length > 0 && <p className="tgh-note">Closest: {res.data.near.map((n, i) => <span key={n}>{i > 0 && ", "}<code>{short(n)}</code></span>)}. Without a model key the search matches words, not meaning; try one of the examples.</p>}
          </div>
        )}
        {status === "error" && <div className="tgh-side"><p className="tgh-note">The search needs the local server (app.py).</p></div>}
        {status === "loading" && <div className="tgh-side" aria-live="polite"><p className="tgh-note">Finding the steps in the graph</p></div>}
        {status === "idle" && (
          <div className="tgh-side">
            <p className="tgh-note">
              {tools.length || 126} real tools from {servers || 15} official MCP servers, kept as a graph in Neo4j Relate. A line joins a tool
              to one it needs first.
            </p>
          </div>
        )}
      </div>
      <figcaption className="tgh-foot">
        {status === "ok" ? <Cypher qs={res.data.cypher} /> : <span />}
        <a href={status === "ok" ? `/explorer?scene=find&store=${STORE}&task=${encodeURIComponent(res.task)}` : "/explorer"}>
          {status === "ok" ? "Open this in the explorer" : "Open the full explorer"}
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
        <h1 id="hero-title">One MCP server between your agent and every tool.</h1>
        <p className="hero-sub">
          Every call runs through it: it finds the tools a task needs, runs them in the right order, fixes the calls
          models get wrong, and learns from every run. Stored as a graph in Neo4j Relate.
        </p>
        <div className="hero-actions">
          <a className="btn btn-primary" href="#demo">Watch an agent get it wrong</a>
          <a className="btn btn-ghost" href="#try-it">Try a task</a>
        </div>
        <HeroGraph />
      </div>
    </section>
  );
}
