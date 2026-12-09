import { useEffect, useMemo, useState } from "react";
import { getJSON, page, short, STATIC } from "../api.js";
import { Glyph, ThemeToggle } from "../sections/Nav.jsx";
import { litFromFind } from "../sections/Graph.jsx";
import Footer from "../sections/Footer.jsx";
import Canvas from "./Canvas.jsx";
import { LAYER_NAME, layerCounts, layerGraph, litFromLayer } from "./layers.js";
import "./Explorer.css";

const REPO = "https://github.com/yigitcankzl/toolgraph";
const LINKS = [["Edges kept vs deleted", page("/#acts")], ["Demo", page("/#demo")], ["Ask Relate", page("/#ask")], ["How it works", page("/#relate")], ["All results", page("/#more")], ["GitHub", REPO]];
const ORDER = ["large", "main", "skills", "large1k", "neo4j"];
const ALIAS = { demo: "main", "1k": "large1k" };
// requests a Neo4j user types first, each checked on neo4j3.rl keyless and with a key
const EXAMPLES = { neo4j: ["Create a uniqueness constraint on Person name", "Show me the constraints in my database",
  "Count the Person nodes in the Neo4j database", "Show me the schema of my Neo4j database"] };
const KIND = { parameter: "gives it a value", precondition: "must hold first", state_read: "reads the state it changes", fix: "runs when a check fails" };
const api = (path, store, args) => getJSON(`/api/${path}?store=${store}&` + new URLSearchParams(args).toString());
const NO_WASM = "Relate WebAssembly could not answer in this browser.";
const fmt = (n) => n.toLocaleString("en-US");

// reasons written by the graph builder quote argument names in backticks
const Text = ({ s }) => String(s || "").split("`").map((p, i) => (i % 2 ? <code key={i}>{p}</code> : p));

function Nav() {
  const [open, setOpen] = useState(false);
  return (
    <header className="nav">
      <div className="wrap ex-wrap nav-bar">
        <a className="nav-logo" href={page("/")} aria-label="Toolgraph, the overview page"><Glyph /><span>Toolgraph</span></a>
        <button className="nav-toggle" aria-expanded={open} aria-controls="nav-menu" onClick={() => setOpen(!open)}>{open ? "Close" : "Menu"}</button>
        <nav id="nav-menu" className={open ? "nav-menu open" : "nav-menu"} aria-label="Main">
          <ul>
            {LINKS.map(([label, href]) => <li key={href}><a href={href}>{label}</a></li>)}
            <li><a href={page("/explorer")} aria-current="page" className="ex-here">Explorer</a></li>
          </ul>
          <a className="btn btn-ghost nav-cta" href={`${REPO}#readme`}>Run it locally</a>
        </nav>
        <ThemeToggle />
      </div>
    </header>
  );
}

function useStoreGraph(store) {
  const [g, setG] = useState({});
  useEffect(() => {
    if (!store || g[store]) return;
    let live = true;
    getJSON(`/api/graph?store=${store}`).then((x) => live && setG((o) => ({ ...o, [store]: x })), (e) => live && setG((o) => ({ ...o, [store]: { error: e } })));
    return () => { live = false; };
  }, [store]); // eslint-disable-line react-hooks/exhaustive-deps
  return g[store] || null;
}

// the store's environment and experience memory (app.py /api/layers), next to its tool graph
function useStoreLayers(store) {
  const [g, setG] = useState({});
  useEffect(() => {
    if (!store || g[store]) return;
    let live = true;
    getJSON(`/api/layers?store=${store}`).then((x) => live && setG((o) => ({ ...o, [store]: x })), (e) => live && setG((o) => ({ ...o, [store]: { error: e } })));
    return () => { live = false; };
  }, [store]); // eslint-disable-line react-hooks/exhaustive-deps
  return g[store] || null;
}

const SHOW_ALL = { tools: true, env: true, memory: true };
const layerFile = (l) => (l?.file ? `${l.file}${l.recorded ? ", a recorded session (demos/layers_demo.py)" : ""}` : "");

function LayerToggles({ show, setShow, counts, data }) {
  return (
    <div className="ex-layers" role="group" aria-label="Layers">
      <span className="ex-layers-h">Layers</span>
      {["tools", "env", "memory"].map((k) => {
        const empty = k !== "tools" && data && !data.error && !counts[k];
        return (
          <button key={k} type="button" className={`ex-layer ${k}`} aria-pressed={show[k]} title={empty ? data[k].fill : undefined}
                  onClick={() => setShow({ ...show, [k]: !show[k] })}>
            <span className="k-swatch" aria-hidden="true" />{LAYER_NAME[k]}<span>{empty ? "empty" : counts[k] || ""}</span>
          </button>
        );
      })}
    </div>
  );
}

function LayersSummary({ data, counts, info }) {
  if (!data) return <p className="ex-note">Reading the layers from Relate</p>;
  if (data.error) return <p className="ex-note">{STATIC ? "The layers could not load." : "The layers need the local server (app.py)."}</p>;
  const row = (k, file, what) => (
    <li key={k} className={`ex-layer-row ${k}`}>
      <div className="ex-edge-top"><span className="k-swatch" aria-hidden="true" /><strong>{LAYER_NAME[k]}</strong>
        <span className="ex-srv">{counts[k] || "empty"}</span></div>
      <p className="ex-reason">{what}</p>
      {k !== "tools" && !counts[k] ? <p className="ex-reason ex-fill">How to fill it: <code>{data[k].fill}</code></p>
        : <p className="ex-meta"><span>from <code>{file}</code></span></p>}
    </li>
  );
  return (
    <section className="ex-block">
      <h3 className="ex-h">Three layers, one graph</h3>
      <p className="ex-small ex-lead">Joined on the tool's name: a Skill USES a tool, a Table is LISTED_BY the tool that listed it, and the tool DEPENDS_ON others in the store.</p>
      <ul className="ex-edges">
        {row("memory", layerFile(data.memory), "What runs taught: (:Skill)-[:USES]->(:Tool), DISTILLED_FROM the done runs, AVOIDS an (:AntiPattern) GROUNDED_IN the failed call; (:FailsHere).")}
        {row("tools", info?.file, "(:Tool)-[:DEPENDS_ON]->(:Tool), with FEEDS and VERIFIED_BY: what each tool needs first and why.")}
        {row("env", layerFile(data.env), "What the listing tools saw: (:Table)-[:LISTED_BY]->(:Tool) with its columns, (:Dir)-[:CONTAINS]->(:File), each with seen_at and stale.")}
      </ul>
      <Cypher qs={data.cypher} what="The Cypher that read the layers" />
    </section>
  );
}

function LayerPanel({ node, LG, graph, onPick, onPickLayer, data }) {
  if (!node) return <p className="ex-note">{data ? "No such node in this store's layers." : "Reading the layers from Relate"}</p>;
  const d = node.data, tool = (t) => <ToolLink name={t} onPick={onPick} />;
  const links = (dir) => [...LG.cross, ...LG.inner].filter((e) => (dir === "out" ? e.from : e.to) === node.id);
  const nodeLink = (id) => { const n = LG.nodes.get(id); return n ? <button type="button" className="ex-link" onClick={() => onPickLayer(id)}><code>{n.label}</code></button> : <code>{id}</code>; };
  const deps = graph && !graph.error ? graph.edges.filter((e) => !["USES", "REQUIRES", "GUIDED_BY"].includes(e.kind)) : [];
  const needers = (node.listers || []).flatMap((t) => deps.filter((e) => e.target === t).map((e) => ({ ...e, lister: t })));
  const file = layerFile(data?.[node.layer]);
  return (
    <div aria-live="polite">
      <h2 className="ex-title"><code>{node.label}</code></h2>
      <p className="ex-sub">(:{node.kind}) in the {LAYER_NAME[node.layer].toLowerCase()} layer, <code>{file}</code></p>
      {node.kind === "Skill" && <p className="ex-desc">{d.description}</p>}
      {node.kind === "Run" && <p className="ex-desc">Task: “{d.task}”. Run {d.seq}, {d.done ? "reported done by the host" : "not reported done"}.</p>}
      {node.kind === "AntiPattern" && <p className="ex-desc"><code>{d.tool}</code> failed{d.before?.length ? <> before <code>{d.before.map(short).join(", ")}</code> had run</> : ""}: {d.error}</p>}
      {node.kind === "FailsHere" && <p className="ex-desc"><code>{d.tool}</code> failed {d.count} times here ({d.status}): {d.error}{d.instead ? <>; ran ok after it: <code>{d.instead}</code></> : ""}</p>}
      {node.kind === "Table" && (
        <p className="ex-desc">On the <strong>{d.server}</strong> server, listed {d.seen_at}{d.described_at ? `, described ${d.described_at}` : ""}.
          {d.stale ? " Stale: a write changed the schema since; the next call that needs it lists again." : ""}{d.columns?.length ? <><br />Columns: <code>{d.columns.join(", ")}</code></> : ""}</p>
      )}
      {node.kind === "Dir" && <p className="ex-desc"><code>{d.path}</code>{d.seen_at ? `, listed ${d.seen_at}` : ""}{d.stale ? ", stale" : ""}</p>}
      {node.kind === "File" && <p className="ex-desc"><code>{d.path}</code></p>}
      <section className="ex-block">
        <h3 className="ex-h">Its relationships</h3>
        <ul className="ex-plain">
          {links("out").map((e) => <li key={e.to + e.rel}>-[:{e.rel}{e.i != null ? ` {i: ${e.i}}` : ""}]-&gt; {LG.nodes.has(e.to) ? nodeLink(e.to) : tool(e.to)}{!LG.nodes.has(e.to) && <span className="ex-srv"> a tool in the tool graph</span>}</li>)}
          {links("in").map((e) => <li key={e.from + e.rel}>&lt;-[:{e.rel}]- {nodeLink(e.from)}</li>)}
        </ul>
      </section>
      {needers.length > 0 && (
        <section className="ex-block">
          <h3 className="ex-h">Tools that need the listing first <span>{needers.length}</span></h3>
          <ul className="ex-plain">{needers.map((e) => <li key={e.source + e.lister}>{tool(e.source)} DEPENDS_ON <code>{short(e.lister)}</code> <span className="ex-srv">{e.required === false ? "optional" : "required"}{e.kind ? `, ${e.kind}` : ""}</span></li>)}</ul>
          <p className="ex-small">The environment graph keeps <code>{short(node.listers[0])}</code>'s answer: with <code>TOOLGRAPH_GUARDS=1</code> a later session gets it from here in place of the call while it is not stale.</p>
        </section>
      )}
    </div>
  );
}

function Cypher({ qs, what = "The Cypher that ran" }) {
  if (!qs?.length) return null;
  const ms = qs.reduce((s, q) => s + q.ms, 0);
  return (
    <details className="ex-cypher">
      <summary>{what} <span>{qs.length} {qs.length === 1 ? "statement" : "statements"}, {ms.toFixed(1)} ms Relate query time</span></summary>
      <pre className="log">{qs.map((q, i) => `// ${i + 1}: ${q.rows} ${q.rows === 1 ? "row" : "rows"}, ${q.ms} ms` +
        (Object.keys(q.params || {}).length ? `, ${JSON.stringify(q.params)}` : "") + `\n${q.cypher.trim()}`).join("\n\n")}</pre>
    </details>
  );
}

const ToolLink = ({ name, onPick }) => (
  <button type="button" className="ex-link" onClick={() => onPick(name)}><code>{short(name)}</code></button>
);

function Edges({ title, rows, onPick, dir, center, active, setActive }) {
  if (!rows.length) return null;
  return (
    <section className="ex-block">
      <h3 className="ex-h">{title} <span>{rows.length}</span></h3>
      <ul className="ex-edges">
        {rows.map((r) => {
          const k = dir === "in" ? `${r.tool}>${center}` : `${center}>${r.tool}`;
          return (
            <li key={r.tool} className={active === k ? "active" : ""} onMouseEnter={() => setActive(k)} onMouseLeave={() => setActive(null)}>
              <div className="ex-edge-top">
                <ToolLink name={r.tool} onPick={onPick} />
                <span className="ex-srv">{r.tool.split(".")[0]}</span>
                <span className={"ex-req" + (r.required === false ? " opt" : "")}>{r.required === false ? "optional" : "required"}</span>
                {r.stale && <span className="ex-stale">stale</span>}
              </div>
              {r.reason && <p className="ex-reason"><Text s={r.reason} /></p>}
              <p className="ex-meta">
                <span title={KIND[r.kind] || ""}>{r.kind}{KIND[r.kind] ? `: ${KIND[r.kind]}` : ""}</span>
                <span>source <code>{r.source || "not recorded"}</code></span>
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ToolPanel({ data, onPick, active, setActive }) {
  if (!data) return <p className="ex-note" aria-live="polite">Reading the tool from Relate</p>;
  if (!data.tool) return <p className="ex-note">No tool by that name in this store.</p>;
  const t = data.tool;
  return (
    <div aria-live="polite">
      <h2 className="ex-title"><code>{short(t.name)}</code></h2>
      <p className="ex-sub">on the <strong>{t.server}</strong> server, <code>{t.name}</code></p>
      {t.description && <p className="ex-desc">{t.description}</p>}
      {!data.needs.length && !data.needed_by.length && <p className="ex-note">No line in this store joins it to another tool: it needs nothing first and nothing needs it.</p>}
      <Edges title="Needs first" rows={data.needs} dir="in" center={t.name} onPick={onPick} active={active} setActive={setActive} />
      <Edges title="Needed by" rows={data.needed_by} dir="out" center={t.name} onPick={onPick} active={active} setActive={setActive} />
      {data.skills.length > 0 && (
        <section className="ex-block">
          <h3 className="ex-h">Skills that use it <span>{data.skills.length}</span></h3>
          <ul className="ex-plain">{data.skills.map((s) => <li key={s.skill}><code>{s.skill}</code>{s.reason && <p className="ex-reason"><Text s={s.reason} /></p>}</li>)}</ul>
        </section>
      )}
      {data.guided_by.length > 0 && (
        <section className="ex-block">
          <h3 className="ex-h">Skills that guide its calls <span>{data.guided_by.length}</span></h3>
          <ul className="ex-plain">{data.guided_by.map((s) => <li key={s.skill}><code>{s.skill}</code>{s.reason && <p className="ex-reason"><Text s={s.reason} /></p>}</li>)}</ul>
        </section>
      )}
      <Cypher qs={data.cypher} />
    </div>
  );
}

function TaskPanel({ res, onPick, onMain, active, setActive }) {
  if (!res) return <p className="ex-note" aria-live="polite">Finding the steps in the graph</p>;
  if (res.error) return <p className="ex-note">{STATIC ? NO_WASM : "The search needs the local server (app.py)."}</p>;
  const { data, lit } = res;
  const main = data.tools.find((t) => t.role === "main");
  const skills = data.tools.filter((t) => t.kind === "skill");
  if (!main || (main.weak_match && !res.main)) {
    const names = main ? [main.name, ...(main.other_matches || [])] : data.near || [];
    return (
      <div aria-live="polite">
        <h2 className="ex-title">{main ? "No confident match" : "No tool here can do this task"}</h2>
        <p className="ex-note">{main ? "Few of the task's words match a tool. Which one does it, if any?" : "The nearest tools, if one of them fits:"}</p>
        <div className="ex-chips">{names.map((n) => <button key={n} type="button" className="ex-chip" onClick={() => onMain(n)}><code>{n}</code></button>)}</div>
        <Cypher qs={data.cypher} />
      </div>
    );
  }
  const byName = new Map(data.tools.map((t) => [t.name, t]));
  const steps = [...lit.steps].sort((a, b) => a.opt - b.opt || a.step - b.step);
  return (
    <div aria-live="polite">
      <h2 className="ex-title">Steps in run order</h2>
      <p className="ex-sub">for “{res.task}”</p>
      <ol className="ex-steps">
        {steps.map((s) => {
          const why = (byName.get(s.name)?.needs || []).filter((x) => lit.steps.some((o) => o.name === x.tool) && x.kind !== "fix");
          return (
            <li key={s.name} className={(s.main ? "main" : "") + (s.opt ? " opt" : "")}>
              {s.opt ? <span className="ex-num opt" aria-hidden="true" /> : <span className="ex-num" aria-hidden="true">{s.num}</span>}
              <div>
                <span className="ex-sr">{s.opt ? "Optional: " : `Step ${s.num}: `}</span>
                <ToolLink name={s.name} onPick={onPick} />
                <span className="ex-srv">{s.opt ? "optional" : s.main ? "the task's tool" : s.name.split(".")[0]}</span>
                {why.length > 0 && (
                  <ul className="ex-why">
                    {why.map((x) => {
                      const k = `${x.tool}>${s.name}`;
                      return (
                        <li key={x.tool} className={active === k ? "active" : ""} onMouseEnter={() => setActive(k)} onMouseLeave={() => setActive(null)}>
                          after <code>{short(x.tool)}</code>{x.required === false ? " (optional)" : ""}{x.reason && <>: <Text s={x.reason} /></>}
                          <span className="ex-src"> {x.source}{x.stale ? ", stale" : ""}</span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {skills.length > 0 && (
        <section className="ex-block">
          <h3 className="ex-h">Skills to read first <span>{skills.length}</span></h3>
          <ul className="ex-plain">{skills.map((s) => <li key={s.name}><code>{s.name}</code> <span className="ex-src">{s.path}</span></li>)}</ul>
        </section>
      )}
      <Cypher qs={data.cypher} what="The Cypher find_tools ran" />
    </div>
  );
}

function WhyPanel({ res, onPick, onAsk }) {
  if (!res) return <p className="ex-note" aria-live="polite">Asking Relate for the shortest path</p>;
  if (res.error) return <p className="ex-note">{STATIC ? NO_WASM : "The query needs the local server (app.py)."}</p>;
  const { a, b, data, back } = res;
  const path = data.path;
  return (
    <div aria-live="polite">
      <h2 className="ex-title">Why does <code>{short(a)}</code> need <code>{short(b)}</code>?</h2>
      {path ? (
        <>
          <p className="ex-sub">The shortest path, {path.chain.length - 1} {path.chain.length === 2 ? "line" : "lines"}, in run order:</p>
          <ol className="ex-steps">
            {[...path.chain].reverse().map((n, i, arr) => {
              const j = path.chain.length - 1 - i; // index in the stored chain: the line j-1 -> j says why chain[j-1] needs chain[j]
              return (
                <li key={n} className={i === arr.length - 1 ? "main" : ""}>
                  <span className="ex-num" aria-hidden="true">{i + 1}</span>
                  <div>
                    <ToolLink name={n} onPick={onPick} />
                    <span className="ex-srv">{n.split(".")[0]}</span>
                    {j > 0 && (
                      <ul className="ex-why"><li>before <code>{short(path.chain[j - 1])}</code>: <Text s={path.reasons[j - 1]} /><span className="ex-src"> {path.sources[j - 1] || "source not recorded"}</span></li></ul>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </>
      ) : (
        <>
          <p className="ex-note">No path: <code>{short(a)}</code> does not need <code>{short(b)}</code>, directly or through other tools.</p>
          {back?.path && (
            <p className="ex-note">The other way round, <code>{short(b)}</code> needs <code>{short(a)}</code>.{" "}
              <button type="button" className="ex-inline" onClick={() => onAsk(b, a)}>Show that path</button></p>
          )}
        </>
      )}
      <Cypher qs={data.cypher} />
    </div>
  );
}

function StorePanel({ graph, info, layers, counts }) {
  if (!graph || graph.error) return <p className="ex-note">{graph?.error ? (STATIC ? "The graph could not load." : "The graph needs the local server (app.py).") : "Reading the graph from Relate"}</p>;
  const tools = graph.nodes.filter((n) => !n.skill), skills = graph.nodes.filter((n) => n.skill);
  const deps = graph.edges.filter((e) => !["USES", "REQUIRES", "GUIDED_BY"].includes(e.kind));
  const count = (f) => [...deps.reduce((m, e) => m.set(f(e), (m.get(f(e)) || 0) + 1), new Map())].sort((a, b) => b[1] - a[1]);
  const servers = new Set(tools.map((t) => t.server)).size, stale = deps.filter((e) => e.stale).length, req = deps.filter((e) => e.required !== false).length;
  return (
    <div>
      <h2 className="ex-title">{fmt(tools.length)} tools from {servers} MCP servers</h2>
      <p className="ex-sub"><code>{info?.file}</code>, {STATIC ? "exported and loaded into Relate WebAssembly in this tab when you query it" : "opened read-only with Neo4j Relate"}</p>
      <p className="ex-desc">
        A line joins a tool to one it needs first: {fmt(deps.length)} lines, {fmt(req)} required and {fmt(deps.length - req)} optional
        {skills.length ? `, and ${skills.length} skills that use the tools` : ""}. Click a tool to see what it needs first and what needs it, with the reason for each line.
      </p>
      <section className="ex-block">
        <h3 className="ex-h">Lines by kind</h3>
        <dl className="ex-counts">{count((e) => e.kind).map(([k, n]) => <div key={k}><dt><code>{k}</code> {KIND[k] && <span>{KIND[k]}</span>}</dt><dd>{fmt(n)}</dd></div>)}</dl>
      </section>
      <section className="ex-block">
        <h3 className="ex-h">Lines by who wrote them</h3>
        <dl className="ex-counts">{count((e) => e.provenance || "not recorded").map(([k, n]) => <div key={k}><dt><code>{k}</code></dt><dd>{fmt(n)}</dd></div>)}</dl>
        <p className="ex-small">Marked stale (the tool changed upstream since the line was written): {stale}.</p>
      </section>
      <LayersSummary data={layers} counts={counts} info={info} />
    </div>
  );
}

// a full name, or a short one (git_commit) when exactly one server has it
const resolve = (names, x) => {
  const v = x.trim();
  if (!v || names.has(v)) return v || null;
  const hits = [...names].filter((n) => n.endsWith("." + v));
  return hits.length === 1 ? hits[0] : null;
};

function WhyForm({ names, a, setA, b, setB, onAsk }) {
  const ra = resolve(names, a), rb = resolve(names, b);
  const hint = (x, r) => x.trim() && !r && `“${x.trim()}” is not one tool here: pick one from the list (server.tool)`;
  return (
    <form className="ex-whyform" onSubmit={(e) => { e.preventDefault(); onAsk(ra, rb); }}>
      <p className="ex-h">Why does one tool need another?</p>
      <div className="ex-whyrow">
        <label><span>Why does</span><input list="ex-tools" value={a} onChange={(e) => setA(e.target.value)} placeholder="a tool" autoComplete="off" spellCheck="false" /></label>
        <label><span>need</span><input list="ex-tools" value={b} onChange={(e) => setB(e.target.value)} placeholder="another tool" autoComplete="off" spellCheck="false" /></label>
        <button className="btn btn-ghost" type="submit" disabled={!ra || !rb || ra === rb}>Show the path</button>
      </div>
      {(hint(a, ra) || hint(b, rb)) && <p className="ex-small">{hint(a, ra) || hint(b, rb)}</p>}
    </form>
  );
}

export default function Explorer({ params }) {
  const [stores, setStores] = useState(null);
  const want = ALIAS[params.get("store")] || params.get("store") || "large";
  const [store, setStore] = useState(want);
  const graph = useStoreGraph(stores ? store : null);
  const layersData = useStoreLayers(stores ? store : null);
  const LG = useMemo(() => layerGraph(layersData), [layersData]);
  const [show, setShow] = useState(() => {
    const p = params.get("layers");
    return p == null ? SHOW_ALL : { tools: p.split(",").includes("tools"), env: p.split(",").includes("env"), memory: p.split(",").includes("memory") };
  });
  const [sel, setSel] = useState(() =>
    params.get("node") ? { type: "layer", id: params.get("node") }
    : params.get("tool") ? { type: "tool", name: params.get("tool") }
      : params.get("task") ? { type: "task", task: params.get("task"), main: params.get("main") || null }
        : params.get("a") && params.get("b") ? { type: "why", a: params.get("a"), b: params.get("b") } : null);
  const [res, setRes] = useState(null);
  const [active, setActive] = useState(null);
  const [toolQ, setToolQ] = useState(""), [task, setTask] = useState(sel?.task || "");
  const [wa, setWa] = useState(sel?.a || ""), [wb, setWb] = useState(sel?.b || "");
  const [fitKey, setFitKey] = useState(0);

  useEffect(() => {
    getJSON("/api/stores").then((x) => {
      const s = ORDER.map((id) => x.find((y) => y.id === id)).filter(Boolean);
      setStores(s);
      if (!s.some((y) => y.id === store)) setStore(s[0]?.id || "main");
    }, () => setStores([]));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const names = useMemo(() => new Set(graph && !graph.error ? graph.nodes.filter((n) => !n.skill).map((n) => n.id) : []), [graph]);

  // run the selection against the store; the URL follows, so any view can be linked
  const key = JSON.stringify([store, sel]);
  const shown = Object.keys(SHOW_ALL).filter((k) => show[k]).join(",");
  useEffect(() => {
    const u = new URLSearchParams(location.search);
    if (shown === "tools,env,memory") u.delete("layers"); else u.set("layers", shown);
    history.replaceState(null, "", `${location.pathname}?${u}`);
  }, [shown]);
  useEffect(() => {
    const u = new URLSearchParams({ store });
    if (shown !== "tools,env,memory") u.set("layers", shown);
    if (sel?.type === "layer") u.set("node", sel.id);
    if (sel?.type === "tool") u.set("tool", sel.name);
    if (sel?.type === "task") { u.set("task", sel.task); if (sel.main) u.set("main", sel.main); }
    if (sel?.type === "why") { u.set("a", sel.a); u.set("b", sel.b); }
    history.replaceState(null, "", `${location.pathname}?${u}`);
    setRes(null); setActive(null);
    if (!sel || !stores) return;
    let live = true;
    const done = (r) => { if (live) { setRes(r); setFitKey((k) => k + 1); } };
    const fail = () => live && setRes({ error: true });
    if (sel.type === "layer") done({ layer: sel.id });
    if (sel.type === "tool") api("tool", store, { name: sel.name }).then(done, fail);
    if (sel.type === "task") api("find", store, { task: sel.task, ...(sel.main ? { main: sel.main } : {}) }).then((data) => done({ task: sel.task, main: sel.main, data, lit: litFromFind(data) }), fail);
    if (sel.type === "why") Promise.all([api("why", store, { a: sel.a, b: sel.b }), api("why", store, { a: sel.b, b: sel.a })])
      .then(([data, back]) => done({ a: sel.a, b: sel.b, data, back }), fail);
    return () => { live = false; };
  }, [key, !!stores]); // eslint-disable-line react-hooks/exhaustive-deps

  const pickTool = (name) => { setSel({ type: "tool", name }); setWa(name); setToolQ(""); };
  const ask = (a, b) => { setWa(a); setWb(b); setSel({ type: "why", a, b }); };
  const findTool = (q) => {
    q = q.trim().toLowerCase();
    if (!q) return;
    const all = [...names];
    const hit = all.find((n) => n.toLowerCase() === q) || all.find((n) => short(n).toLowerCase() === q) || all.find((n) => n.toLowerCase().includes(q));
    if (hit) pickTool(hit);
  };

  // what the graph lights: the tool and its neighbours, the task's chain, or the why path; arrows in run order
  const lit = useMemo(() => {
    if (!res || res.error) return null;
    if (sel?.type === "tool" && res.tool) {
      const c = res.tool.name;
      return {
        center: c,
        steps: [{ name: c, main: true }, ...res.needs.map((r) => ({ name: r.tool, side: "in" })), ...res.needed_by.filter((r) => !res.needs.some((x) => x.tool === r.tool)).map((r) => ({ name: r.tool, side: "out" }))],
        edges: [...res.needs.map((r) => ({ from: r.tool, to: c, required: r.required, stale: r.stale })),
                ...res.needed_by.map((r) => ({ from: c, to: r.tool, required: r.required, stale: r.stale, side: "out" }))],
      };
    }
    if (sel?.type === "task" && res.lit) {
      const main = res.data.tools.find((t) => t.role === "main");
      if (!main || (main.weak_match && !res.main)) return null;
      return { steps: res.lit.steps, edges: res.lit.edges };
    }
    if (sel?.type === "layer") return litFromLayer(LG.nodes.get(sel.id), LG, graph);
    if (sel?.type === "why" && res.data?.path) {
      const ch = [...res.data.path.chain].reverse();
      return { steps: ch.map((name, i) => ({ name, num: i + 1, main: i === ch.length - 1 })), edges: ch.slice(1).map((to, i) => ({ from: ch[i], to })) };
    }
    return null;
  }, [res, LG, graph]); // eslint-disable-line react-hooks/exhaustive-deps

  const info = stores?.find((s) => s.id === store);
  const tools = names.size, servers = graph && !graph.error ? new Set(graph.nodes.filter((n) => !n.skill).map((n) => n.server)).size : 0;
  const label = `The tool graph of ${info?.file || "the store"}: ${tools} tools from ${servers} MCP servers, grouped by server, a line from a tool to one it needs first.` +
    (lit ? ` Lit: ${lit.steps.map((s) => (s.num != null ? `${s.num}, ${short(s.name)}` : short(s.name))).join("; ")}.` : "");
  const counts = layerCounts(layersData, graph);
  const titles = { memory: `MEMORY  ${counts.memory}  ·  ${layersData?.memory?.file || ""}`, env: `ENVIRONMENT  ${counts.env}  ·  ${layersData?.env?.file || ""}` };
  const pickLayer = (id) => setSel({ type: "layer", id });
  const storeLabel = (s) => (s.skills ? `${fmt(s.tools)} tools, ${s.skills} skills` : `${fmt(s.tools)} tools`) + (s.note ? `, ${s.note}` : "");

  return (
    <>
      <Nav />
      <main className="ex">
        <div className="wrap ex-wrap">
          <header className="ex-head">
            <div>
              <h1>The tool graph</h1>
              <p>Every tool in the store, what it needs first and why, read from Neo4j Relate. Click a tool, describe a task, or ask why one tool needs another.</p>
            </div>
            {stores?.length > 1 && (
              <div className="ex-stores" role="group" aria-label="Store">
                {stores.map((s) => (
                  <button key={s.id} type="button" aria-pressed={s.id === store} onClick={() => { setStore(s.id); setSel(null); setTask(""); }}>
                    {storeLabel(s)}<span>{s.file}</span>
                  </button>
                ))}
              </div>
            )}
          </header>
          <div className="ex-grid">
            <div className="ex-main panel">
              <div className="ex-bar">
                <form className="ex-find" role="search" onSubmit={(e) => { e.preventDefault(); findTool(toolQ); }}>
                  <label className="ex-sr" htmlFor="ex-tool">Find a tool by name</label>
                  <input id="ex-tool" list="ex-tools" value={toolQ} placeholder="Find a tool by name" autoComplete="off" spellCheck="false"
                         onChange={(e) => { setToolQ(e.target.value); if (names.has(e.target.value)) pickTool(e.target.value); }} />
                  <button className="btn btn-ghost" type="submit" disabled={!toolQ.trim()}>Show</button>
                </form>
                <form className="ex-task" role="search" onSubmit={(e) => { e.preventDefault(); if (task.trim()) setSel({ type: "task", task: task.trim() }); }}>
                  <label className="ex-sr" htmlFor="ex-taskin">Describe a task</label>
                  <input id="ex-taskin" value={task} placeholder="Describe a task" autoComplete="off" maxLength={300} onChange={(e) => setTask(e.target.value)} />
                  <button className="btn btn-primary" type="submit" disabled={!task.trim()}>Find the steps</button>
                </form>
                {EXAMPLES[store] && (
                  <div className="ex-chips ex-examples" role="group" aria-label="Example tasks">
                    {EXAMPLES[store].map((x) => <button key={x} type="button" className="ex-chip" aria-pressed={sel?.task === x}
                      onClick={() => { setTask(x); setSel({ type: "task", task: x }); }}>{x}</button>)}
                  </div>
                )}
                <datalist id="ex-tools">{[...names].map((n) => <option key={n} value={n} />)}</datalist>
              </div>
              <LayerToggles show={show} setShow={setShow} counts={counts} data={layersData} />
              <Canvas graph={graph} lit={lit} active={active} onActive={setActive} onPick={pickTool} label={label} fitKey={`${store}|${fitKey}|${shown}`}
                      layers={LG} show={show} layerSel={sel?.type === "layer" ? sel.id : null} onPickLayer={pickLayer} titles={titles} />
              <ul className="ex-legend" aria-hidden="true">
                {sel?.type === "tool" && lit ? (
                  <>
                    <li><span className="k-dot main" />the tool</li>
                    <li><span className="k-line" />needs this first</li>
                    <li><span className="k-line out" />needs the tool</li>
                    <li><span className="k-line opt" />optional</li>
                  </>
                ) : lit ? (
                  <>
                    <li><span className="k-step">1</span>steps in run order</li>
                    <li><span className="k-line" />runs before the tool it points to</li>
                    {lit.steps.some((s) => s.opt) && <li><span className="k-dot opt" />optional</li>}
                  </>
                ) : (
                  <>
                    <li><span className="k-region" />an MCP server</li>
                    <li><span className="k-dot" />a tool</li>
                    <li><span className="k-line base" />one needs the other first</li>
                    {(show.memory && counts.memory) ? <li><span className="k-diamond" />a skill (memory), USES its tools</li> : null}
                    {(show.env && counts.env) ? <li><span className="k-square" />a table or folder (environment), LISTED_BY a tool</li> : null}
                    <li>Drag to move; scroll or use + and &minus; to zoom</li>
                  </>
                )}
              </ul>
            </div>
            <aside className="ex-side panel" aria-label="Details">
              {sel && (
                <button type="button" className="ex-back" onClick={() => { setSel(null); setFitKey((k) => k + 1); }}>Back to the store</button>
              )}
              {!sel && <StorePanel graph={graph} info={info} layers={layersData} counts={counts} />}
              {sel?.type === "layer" && <LayerPanel node={LG.nodes.get(sel.id)} LG={LG} graph={graph} onPick={pickTool} onPickLayer={pickLayer} data={layersData} />}
              {sel?.type === "tool" && <ToolPanel data={res?.error ? { tool: null } : res} onPick={pickTool} active={active} setActive={setActive} />}
              {sel?.type === "task" && <TaskPanel res={res} onPick={pickTool} onMain={(m) => setSel({ type: "task", task: sel.task, main: m })} active={active} setActive={setActive} />}
              {sel?.type === "why" && <WhyPanel res={res} onPick={pickTool} onAsk={ask} />}
              <WhyForm names={names} a={wa} setA={setWa} b={wb} setB={setWb} onAsk={ask} />
            </aside>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
