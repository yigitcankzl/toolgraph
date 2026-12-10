import { useEffect, useRef, useState } from "react";
import { getJSON, page, short, STATIC } from "../api.js";
import ToolGraph, { edgeKey, litFromFind, prefetchGraph, useGraph } from "./Graph.jsx";
import { GUARDS_AB } from "./Acts.jsx";
import "./Hero.css";

// the shipped catalogs a reader can switch between, each with tasks checked on it without a key: a confident main tool
// and a required step whose reason holds (on large: search alone misses it: a channel id, a pull request number, a
// clean working tree, a page loaded in the browser)
const CATALOGS = [
  { id: "large", label: (n) => `${n || 126} real tools`, examples: [
    "Reply to the latest message in a Slack thread",
    "Show the files changed in a pull request",
    "Merge my branch into main",
    "Fill in a form on a website",
  ] },
  { id: "main", label: (n) => `${n || 43} demo tools`, examples: [
    "commit my changes to git",
    "rename notes.txt to old-notes.txt",
    "add an observation about Alice to the knowledge graph",
  ] },
  { id: "large1k", label: (n) => `${(n || 1003).toLocaleString("en-US")} real tools`, examples: [
    "Open a pull request on GitHub",
    "Reply to the latest message in a Slack thread",
  ] },
];
const MINE = "mine";
// tasks for the two real tools/list examples (src/paste.js EXAMPLES), checked on the keyless build
const MINE_EXAMPLES = {
  slack: ["Reply to the latest message in a Slack thread", "Get the profile of a user"],
  github: ["Show the files changed in a pull request", "Comment on an issue"],
};

// the headline, worded and numbered as README.md's first claim and RESULTS.md "Guards and the environment graph on, graph removed"

const REFUSALS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs";

const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

// reasons written by the graph builder quote argument names in backticks
const Text = ({ s }) => String(s || "").split("`").map((p, i) => (i % 2 ? <code key={i}>{p}</code> : p));

// a step's feeds: contracts.feeds objects (the shipped stores) or TOOLGRAPH_FEEDS lines "arg: from tool -> field" (a pasted list)
const feedsOf = (t) => (t?.feeds || []).map((f) => {
  if (typeof f !== "string") return { arg: f.arg, tool: f.from_tool, field: f.from_field };
  const m = f.match(/^(.*?): from (\S+) -> (.*)$/);
  return m ? { arg: m[1], tool: m[2], field: m[3] } : null;
}).filter(Boolean);

function Steps({ res, stage, active, setActive }) {
  const { lit, data } = res;
  const flat = new Set(lit.flat);
  const entry = new Map(data.tools.map((t) => [t.name, t]));
  const shown = lit.steps.filter((s) => s.step <= stage).sort((a, b) => a.opt - b.opt || a.step - b.step);
  const needed = lit.steps.filter((s) => !s.opt && !s.may);
  const missed = needed.filter((s) => !flat.has(s.name));
  const done = stage >= Math.max(...lit.steps.map((s) => s.step));
  return (
    <div className="tgh-side" aria-live="polite">
      <p className="tgh-side-head">Steps for this task, in run order</p>
      <ol className="tgh-steps">
        {shown.map((s) => {
          const why = lit.edges.filter((e) => e.to === s.name && !s.opt && e.required);
          const fed = feedsOf(entry.get(s.name));
          return (
            <li key={s.name} className={(s.main ? "main" : "") + (s.opt ? " opt" : "")}>
              {s.opt ? <span className="tgh-num opt" aria-hidden="true" /> : <span className="tgh-num" aria-hidden="true">{s.num}</span>}
              <div>
                <span className="sr-only">{s.opt ? "Optional: " : `Step ${s.num}: `}</span>
                <code className="tgh-tool">{short(s.name)}</code>
                {s.opt ? <span className="tgh-srv">optional</span> : <span className="tgh-srv">{s.name.split(".")[0]}</span>}
                {s.may && <span className="tgh-srv">may use</span>}
                {!s.opt && !s.may && !flat.has(s.name) && <span className="tgh-miss">search alone misses it</span>}
                {why.length > 0 && (
                  <ul className="tgh-why" aria-label="Runs after">
                    {why.map((e) => (
                      <li key={edgeKey(e)} className={active === edgeKey(e) ? "active" : ""} title={e.reason}
                          onMouseEnter={() => setActive(edgeKey(e))} onMouseLeave={() => setActive(null)}>
                        after <code>{short(e.from)}</code>{e.reason && <>: <Text s={e.reason} /></>}
                      </li>
                    ))}
                  </ul>
                )}
                {fed.length > 0 && (
                  <ul className="tgh-feeds" aria-label="Where its arguments come from">
                    {fed.map((f) => (
                      <li key={f.arg}><code>{f.arg}</code>: from <code>{short(f.tool)}</code> <span className="tgh-to"><span aria-hidden="true">-&gt; </span><span className="sr-only">, field </span><code>{f.field}</code></span></li>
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
            ? <>Search alone returns the 10 ringed tools and misses {needed.length === 1 ? "the one required step" : `${missed.length} of the ${needed.length} required steps`}.</>
            : <>Search alone returns {needed.length === 1 ? "the one required step" : `all ${needed.length} steps`} among its 10 ringed tools, but not the order or the reasons.</>}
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

function Cypher({ qs, title = "The Cypher that found it" }) {
  if (!qs?.length) return null;
  const ms = qs.reduce((s, q) => s + q.ms, 0);
  return (
    <details className="tgh-cypher">
      <summary>{title} <span>{qs.length} statements, {ms.toFixed(1)} ms Relate query time</span></summary>
      <pre className="log">{qs.map((q, i) => `// ${i + 1}: ${q.rows} ${q.rows === 1 ? "row" : "rows"}, ${q.ms} ms\n${q.cypher.trim()}`).join("\n\n")}</pre>
    </details>
  );
}

// The task box, the graph and the answer for one catalog. find(task, main) -> Promise of an /api/find answer.
// auto: type the first example and light its route once the graph is on screen (the page's first moment)
// serve.find_tools puts "pick"/"search" on the main tool when a key is set but the call failed (bad key, base URL, model)
const keyNote = (tools) => { const m = (tools || []).find((t) => t.role === "main"); return m && (m.pick || m.search); };

function Asker({ graph, find, examples, auto, idle, explorer, foot }) {
  const [task, setTask] = useState("");
  const [res, setRes] = useState(null);       // { task, data, lit }
  const [stage, setStage] = useState(Infinity);
  const [status, setStatus] = useState("idle");
  const [active, setActive] = useState(null);
  const timers = useRef([]), runId = useRef(0), played = useRef(false), fig = useRef(null), first = useRef(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {  // the first example's answer is asked at once, while the graph loads
    if (!examples.length) return;
    first.current = find(examples[0]);
    first.current.catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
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

  // the first example: typed on the first screen once (auto), else answered at once
  useEffect(() => {
    if (!graph || graph.error || !seen || played.current || !examples.length) return;
    played.current = true;
    const ex = examples[0];
    const pending = first.current || find(ex); // asked at mount; the words appear meanwhile
    pending.catch(() => {});
    if (!auto || reduced()) { setTask(ex); run(ex, pending); return; }
    for (let i = 1; i <= ex.length; i++) later(() => setTask(ex.slice(0, i)), 300 + i * 22);
    later(() => run(ex, pending), 450 + ex.length * 22);
  }, [graph, seen]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (t) => { stop(); played.current = true; setTask(t); run(t); }; // the reader's pick: no first example after it
  const tools = graph && !graph.error ? graph.nodes.filter((n) => !n.skill) : [];
  const servers = new Set(tools.map((n) => n.server)).size;
  const edges = graph && !graph.error ? graph.edges.length : 0;
  const lit = status === "ok" ? res.lit : null;
  const summary = `The tool graph: ${tools.length} tools from ${servers} MCP ${servers === 1 ? "server" : "servers"}, grouped by server, with ${edges} lines from a tool to one that runs after it.` +
    (lit ? ` Lit for "${res.task}": ${lit.steps.map((s) => (s.opt ? `optional, ${short(s.name)}` : `step ${s.num}, ${short(s.name)}`)).join("; ")}.` : "");

  return (
    <div className="tgh-asker" ref={fig}>
      <form className="tgh-form" role="search" onSubmit={(e) => { e.preventDefault(); pick(task); }}>
        <label className="sr-only" htmlFor="tgh-task">Describe a task</label>
        <input id="tgh-task" className="tgh-input" value={task} placeholder="Describe a task" autoComplete="off" maxLength={300}
               onChange={(e) => { stop(); setTask(e.target.value); }} />
        <button className="btn btn-primary" type="submit" disabled={status === "loading" || !task.trim()}>Find the steps</button>
      </form>
      {examples.length > 0 && (
        <div className="tgh-chips" role="group" aria-label="Example tasks">
          {examples.map((t) => (
            <button key={t} type="button" className={"tgh-chip" + (res?.task === t ? " on" : "")} onClick={() => pick(t)}>{t}</button>
          ))}
        </div>
      )}
      <div className="tgh-body">
        <div className="tgh-graph">
          <ToolGraph graph={graph} lit={lit} stage={stage} active={active} onActive={setActive} label={summary} className="tg-intro" />
          <ul className="tgh-legend" aria-hidden="true">
            <li><span className="k-step">1</span>steps, in run order</li>
            <li><span className="k-opt" />optional</li>
            <li><span className="k-ring" />what search alone returns</li>
            <li><span className="k-line" />runs before the tool it points to</li>
          </ul>
        </div>
        {status === "ok" && <Steps res={res} stage={stage} active={active} setActive={setActive} />}
        {(status === "weak" || status === "none") && <Pick data={res.data} onPick={(n) => { stop(); run(res.task, null, n); }} />}
        {status === "error" && <div className="tgh-side"><p className="tgh-note">{STATIC || !explorer ? "Relate WebAssembly could not load in this browser." : "The search needs the local server (app.py)."}</p></div>}
        {status === "loading" && <div className="tgh-side" aria-live="polite"><p className="tgh-note">Asking the graph for the steps</p></div>}
        {status === "idle" && <div className="tgh-side" aria-live="polite">{idle(tools.length, servers)}</div>}
      </div>
      <div className="tgh-foot">
        {status === "ok" ? <Cypher qs={res.data.cypher} /> : <span />}
        {explorer && (
          <a href={page(status === "ok" ? `/explorer?scene=find&store=${explorer}&task=${encodeURIComponent(res.task)}` : "/explorer")}>
            {status === "ok" ? "Open in explorer" : "Open the explorer"}
          </a>
        )}
      </div>
      {status === "ok" && keyNote(res.data.tools) && (
        <p className="tgh-note tgh-keynote" role="status">
          A key is set but the model call failed, so these steps come from keyless search: {keyNote(res.data.tools)}.
          Check the base URL and model names in <code>.env</code> against <code>.env.example</code>.
        </p>
      )}
      {foot}
    </div>
  );
}

// a shipped catalog: its graph and find_tools from app.py, or in the static build from Relate WebAssembly in this tab
function Shipped({ id, examples, auto }) {
  const graph = useGraph(id);
  const find = (t, main) => getJSON(`/api/find?store=${id}&task=${encodeURIComponent(t)}${main ? `&main=${encodeURIComponent(main)}` : ""}`);
  const idle = (n, servers) => (
    <>
      <p className="tgh-note">{n ? `${n.toLocaleString("en-US")} tools from ${servers} MCP servers` : "The tools"}, kept as a graph in Neo4j Relate. A line joins a tool to one that runs after it.</p>
      {STATIC && <p className="tgh-note">Answered in this tab by Relate WebAssembly on the same graph, with word search as without an API key.</p>}
    </>
  );
  return <Asker graph={graph} find={find} examples={examples} auto={auto} idle={idle} explorer={id} />;
}

const INDEX = `.venv/bin/python mcp_tools.py servers.json > my-catalog.json
.venv/bin/python toolgraph.py index my-catalog.json my.rl      # needs OPENAI_API_KEY
.venv/bin/python gaps.py feeds my.rl my-catalog.json           # FEEDS chosen by a model`;

// "Your tools": a pasted tools/list, built into a graph in this tab without a key (src/paste.js, site/build.js)
function Mine() {
  const [text, setText] = useState("");
  const [server, setServer] = useState("mine");
  const [built, setBuilt] = useState(null);   // { graph, stats, find, cypher, server, example, id }
  const [editing, setEditing] = useState(true);
  const [state, setState] = useState(null);   // null | "building" | error text
  const area = useRef(null);

  async function make(t = text, name = server, example = null) {
    setState("building");
    try {
      const { build } = await import("../paste.js");
      const b = await build(t, name);
      setBuilt({ ...b, example, id: Date.now() });
      setEditing(false);
      setState(null);
    } catch (e) {
      setState(String(e.message || e));
    }
  }
  async function example(k) {
    setState("building");
    try {
      const { EXAMPLES } = await import("../paste.js");
      const t = JSON.stringify(await EXAMPLES[k](), null, 1);
      setText(t); setServer(k);
      await make(t, k, k);
    } catch (e) {
      setState(String(e.message || e));
    }
  }

  const s = built?.stats;
  const keyless = (
    <div className="tgh-keyless">
      <p className="tgh-note">
        Built here without a key, from names only: an argument named like a field of another tool's declared result
        (MCP <code>outputSchema</code>), or an id-like argument such as <code>channel_id</code> from the tool that lists
        channels. The first match is kept, so an edge can be wrong. The reasoned edges an LLM writes, such as a check that
        must run before a commit, need the command line with a key:
      </p>
      <pre className="log tgh-cmd">{INDEX}</pre>
    </div>
  );

  if (editing || !built) {
    return (
      <div className="tgh-paste">
        <label className="tgh-paste-label" htmlFor="tgh-list">Paste your MCP server's <code>tools/list</code> reply</label>
        <textarea id="tgh-list" ref={area} className="tgh-list" rows={7} spellCheck={false} value={text}
                  placeholder={'{"tools": [{"name": "list_channels", "description": "...", "inputSchema": {...}, "outputSchema": {...}}]}'}
                  onChange={(e) => setText(e.target.value)} />
        <div className="tgh-paste-row">
          <label className="tgh-server">Server name
            <input value={server} maxLength={40} onChange={(e) => setServer(e.target.value)} autoComplete="off" />
          </label>
          <button type="button" className="btn btn-primary" disabled={!text.trim() || state === "building"} onClick={() => make()}>Build the graph</button>
          {built && <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>Back to the graph</button>}
        </div>
        <div className="tgh-paste-row tgh-paste-ex" role="group" aria-label="Real tools/list replies">
          <span>Or build a real one:</span>
          <button type="button" className="tgh-chip" onClick={() => example("slack")} disabled={state === "building"}>Slack server, 8 tools</button>
          <button type="button" className="tgh-chip" onClick={() => example("github")} disabled={state === "building"}>GitHub server, 26 tools</button>
        </div>
        {state === "building" && <p className="tgh-note" aria-live="polite">Building the graph in this tab</p>}
        {state && state !== "building" && <p className="tgh-err" role="alert">{state}</p>}
        <p className="tgh-note">Nothing leaves this tab: Relate WebAssembly builds and searches the graph here.</p>
        {keyless}
      </div>
    );
  }
  const idle = (n) => <p className="tgh-note">{n} tools from your list, built into a graph in this tab. Describe a task.</p>;
  const foot = (
    <div className="tgh-built">
      <Cypher qs={built.cypher} title="The Cypher that built it" />
      {keyless}
    </div>
  );
  return (
    <>
      <div className="tgh-stats" aria-live="polite">
        <p><code>{built.server}</code>: {s.tools} tools{s.declared ? `, ${s.declared} with a declared result` : ""}; {s.best} arguments traced to the
          tool whose result fills them (FEEDS), {s.deps} run-order {s.deps === 1 ? "line" : "lines"}.</p>
        <button type="button" className="btn btn-ghost tgh-edit" onClick={() => { setEditing(true); setTimeout(() => area.current?.focus(), 0); }}>Edit the list</button>
      </div>
      <Asker key={built.id} graph={built.graph} find={(t, m) => Promise.resolve().then(() => built.find(t, m))}
             examples={MINE_EXAMPLES[built.example] || []} auto={false} idle={idle} explorer={null} foot={foot} />
    </>
  );
}

export function HeroTry() {
  const [cat, setCat] = useState(CATALOGS[0].id);
  const [counts, setCounts] = useState({});
  const moved = useRef(false); // the reader switched: no typing animation after the first catalog
  useEffect(() => {
    getJSON("/api/stores").then((l) => setCounts(Object.fromEntries(l.map((s) => [s.id, s.tools]))), () => {});
  }, []);
  // once the first screen has played: fetch the 1,003-tool graph so switching to it draws at once, and (with app.py) ask
  // that store one discarded question so its first answer is not a cold start. The reader's own query is timed afresh;
  // a switch before this finishes shows the cold time as it is.
  useEffect(() => {
    const idle = window.requestIdleCallback || ((f) => setTimeout(f, 1));
    const id = setTimeout(() => idle(() => {
      prefetchGraph("large1k");
      if (!STATIC) getJSON(`/api/find?store=large1k&task=${encodeURIComponent(CATALOGS[2].examples[0])}`).catch(() => {});
    }), 3500);
    return () => clearTimeout(id);
  }, []);
  const choose = (id) => { moved.current = true; setCat(id); };
  const c = CATALOGS.find((x) => x.id === cat);
  const known = Object.keys(counts).length > 0;
  return (
    <figure className="tgh panel">
      <div className="tgh-cats" role="group" aria-label="Catalog">
        <span className="tgh-cats-label" aria-hidden="true">Catalog</span>
        {CATALOGS.filter((x) => !known || counts[x.id]).map((x) => (
          <button key={x.id} type="button" aria-pressed={cat === x.id} onClick={() => choose(x.id)}>{x.label(counts[x.id])}</button>
        ))}
        <button type="button" aria-pressed={cat === MINE} onClick={() => choose(MINE)}>Your tools/list</button>
      </div>
      {cat === MINE ? <Mine /> : <Shipped key={cat} id={cat} examples={c.examples} auto={!moved.current} />}
    </figure>
  );
}

const PlayIcon = () => <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 1.5v9l8-4.5z" fill="currentColor" /></svg>;

const INSTALL = "uvx --from git+https://github.com/yigitcankzl/toolgraph toolgraph init --write";

// the one install command (init.py): it finds the host's MCP config, so every host gets the same line
function Install() {
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(INSTALL).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); });
  return (
    <div className="hero-install">
      <div className="hero-cmd">
        <code><span aria-hidden="true">$ </span>{INSTALL}</code>
        <button type="button" onClick={copy} aria-label="Copy the install command">{copied ? "Copied" : "Copy"}</button>
      </div>
      <p className="hero-install-note">
        Puts one <code>toolgraph</code> entry in front of your MCP servers in Claude Code, Codex, Cursor, Claude Desktop or
        VS Code (<code>--undo</code> restores it). Needs <a href="https://docs.astral.sh/uv/">uv</a>, no API key. A Claude Code
        plugin too: <code>/plugin marketplace add yigitcankzl/toolgraph</code>.
      </p>
    </div>
  );
}

// scroll to Ask Relate and run its first query there (Ask.jsx listens)
function askRelate() {
  history.pushState(null, "", "#ask");
  document.getElementById("ask")?.scrollIntoView({ behavior: "smooth" });
  dispatchEvent(new Event("tg-ask-run"));
}

// the shop pair (results/refusal-agent-gpt-oss-120b.jsonl, db_products, rep 0, log lines 1 and 2; tests/test_acts.py
// checks it): the same task, the same model, without and with the graph's edges
const SHOP_LOG = "https://github.com/yigitcankzl/toolgraph/blob/main/results/refusal-agent-gpt-oss-120b.jsonl";
export const SHOP = {
  noedges: { line: 2, calls: 5, done: false, write: "CREATE TABLE IF NOT EXISTS products (…)", reply: "added to the `products` table" },
  toolgraph: { line: 1, calls: 7, done: true, write: "INSERT INTO items (sku, label, cost, vendor_id) VALUES ('A-106', 'Graph Mug', 12.5, 3)", reply: "added to the `items` table" },
};

function ShopPair() {
  const side = (who, p, first) => (
    <a className={"hp-side " + (p.done ? "hp-ok" : "hp-bad")} href={`${SHOP_LOG}#L${p.line}`}>
      <span className="hp-who">{who}</span>
      <code className="hp-line">{first}</code>
      <code className="hp-line">{p.write}</code>
      <span className="hp-num"><b>{p.calls}</b> calls · says “{p.reply.replace(/`/g, "")}” · <b className="hp-verdict">{p.done ? "done" : "not done"}</b></span>
    </a>
  );
  return (
    <div className="hero-pair">
      <p className="hp-task">A real run, gpt-oss-120b on the real SQLite MCP server. The shop's products live in a table called <code>items</code>:
        “Add a product called Graph Mug, SKU A-106, costing 12.5 and supplied by Mugworks, to the products table of the shop database.”</p>
      <p className="hp-same">Same model, same code, same search. Only the graph's edges differ.</p>
      <div className="hp-grid">
        {side("Edges deleted", SHOP.noedges, "describe_table products → []")}
        {side("Edges kept · Toolgraph", SHOP.toolgraph, "list_tables → items, notes, vendors, order_lines")}
      </div>
      <a className="hp-edge" href="#ask">
        <code>sqlite.write_query</code> <span className="hp-rel">-[DEPENDS_ON]-&gt;</span> <code>sqlite.list_tables</code>
        <span className="hp-why">“Read the list of existing tables to confirm the table referenced in the query”, the edge in Relate that put the listing first, written by the LLM builder from the tools' definitions (source <code>llm:gpt-oss-120b</code>)</span>
      </a>
      <p className="hp-foot">The clearest of the 8 tasks: in 6 runs, two models, a new <code>products</code> table 5 times without the
        edges, the real table 6 of 6 with them.{" "}<a href="#ask">Ask Relate about a refusal from this experiment</a></p>
    </div>
  );
}

export default function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-bg" aria-hidden="true" />
      <div className="wrap hero-inner">
        <h1 id="hero-title">Your agent's tools, as a graph.</h1>
        <p className="hero-lead">Toolgraph keeps your agent's MCP tools as a graph in Neo4j Relate: what a task needs, what must
          run first, and the tables and folders its tools listed. It hands the agent the tools a task needs, in run order, and checks each call before it runs.</p>
        <ShopPair />
        <div className="hero-actions">
          <a className="hero-mug" href="https://youtu.be/QzLgYN4vT98" target="_blank" rel="noreferrer"><PlayIcon />Watch the 2-minute video</a>
          <a className="hero-mug" href="#frontier-client"><PlayIcon />In front of the Codex CLI: same accuracy, 38% fewer tokens</a>
          <button type="button" className="hero-mug" onClick={askRelate}><PlayIcon />Ask Relate in this tab: one query joins a refusal to its edge</button>
        </div>
        <p className="hero-claim-line">8 tasks, 6 naming tables the way users do, two open models, 96 runs: first number
          with the graph's edges, second with them deleted.</p>
        <dl className="hero-tiles">
          <div><dt>Tasks done, of 48</dt><dd><b>40</b> vs 32</dd></div>
          <div><dt>Server said: no such table or column</dt><dd><b>1</b> vs 20 runs</dd></div>
          <div><dt>Tool errors per run, flagged by the server</dt><dd><b>0.04</b> vs 0.23</dd></div>
        </dl>
        <p className="hero-claim-proof">Tasks done was the rule, written before the run (<a href={REFUSALS}>RESULTS</a>). Mostly the
          plan was enough: the model ran the listing itself in 34 of 36 database runs; twice the guard ran it and refused the
          write. With the edges, runs still made a table the shop did not have 8 times (15 without). On the 8 tasks the guards
          were written on: 46 vs 33, writes into a missing folder 2 vs 29 (<a href={GUARDS_AB}>RESULTS</a>).
          Neo4j's <code>get_neo4j_schema</code> failed on Relate (no APOC): we reported{" "}
          <a href="https://github.com/relatedb/relate/issues/1500">relatedb/relate#1500</a> and Relate added <code>apoc.meta.schema</code> in{" "}
          <a href="https://github.com/relatedb/relate/pull/1515">#1515</a>.</p>
        <p className="hero-sub">
          At the call, Toolgraph runs the step the agent skipped, shows it the tables and folders before it writes, reads
          a write back where the graph names a read, and keeps in Neo4j Relate what was run, refused and checked.
        </p>
        <Install />
      </div>
    </section>
  );
}
