import { useEffect, useRef, useState } from "react";
import ENV from "../../../site/large.env.json";
import "./Ask.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";
const RUN = ENV.run;  // the run's log row: task, model, calls, done

// Queries over a real run's environment graph: the one PREREG "Refusals in real runs" fixed for this tab (gpt-oss-120b,
// db_price, rep 1; results/refusal-env/), with the tool graph's edges of the tools it names, exported to
// site/large.env.json with the run's log row (scripts/export_env.py). Each preset's rows are what Relate returns for it:
// tests/test_acts.py runs every query on what the tab loads and compares, one JSON object per line.
export const PRESETS = [
  {"label": "The refusal, and why", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)\nRETURN t.name AS refused, split(r.why, '. ')[0] AS because", "head": ["refused", "because"], "rows": [["sqlite.write_query", "table 'products' is not in sqlite.list_tables's result (items, notes, vendors, order_lines)"]]},
  {"label": "The refusal, and the tool-graph edge behind it", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)-[d:DEPENDS_ON]->(l:Tool)<-[:LISTED_BY]-(x:Table)\nRETURN t.name AS refused, l.name AS depends_on, d.reason AS the_edge_says, collect(x.name) AS listed", "head": ["refused", "depends_on", "the_edge_says", "listed"], "rows": [["sqlite.write_query", "sqlite.list_tables", "Read the list of existing tables to confirm the table referenced in the query", ["items", "notes", "vendors", "order_lines"]]]},
  {"label": "What the graph knows about the refused tool", "query": "MATCH (:Session)-[:REFUSED]->(t:Tool)-[e:DEPENDS_ON|VERIFIED_BY]->(x:Tool)\nRETURN type(e) AS edge, x.name AS tool, e.kind AS kind, e.reason AS reason\nORDER BY edge, tool", "head": ["edge", "tool", "kind", "reason"], "rows": [["DEPENDS_ON", "sqlite.create_table", "precondition", "The target table must exist before an INSERT/UPDATE/DELETE can succeed"], ["DEPENDS_ON", "sqlite.list_tables", "state_read", "Read the list of existing tables to confirm the table referenced in the query"], ["DEPENDS_ON", "sqlite.read_query", "state_read", "Optionally fetch current rows to decide how to modify them"], ["VERIFIED_BY", "sqlite.read_query", null, "read-only, same server: its name holds write_query's object (query); it takes the same query"]]},
  {"label": "The same, as a path", "query": "MATCH p = (:Session)-[:REFUSED]->(:Tool)-[:DEPENDS_ON]->(l:Tool)<-[:LISTED_BY]-(:Table {name: 'items'})\nRETURN p", "head": ["p"], "rows": null}
];

// a path to its last name; inside a sentence (a session's handoff), the recording's scratch folder dropped
const short = (v) => (typeof v !== "string" ? v : v.startsWith("/") ? v.replace(/\/+$/, "").split("/").pop() : v.replace(/\/tmp\/tg-layers-[^/\s]+\//g, ""));
// a node, relationship or path from Relate drawn as chips, not JSON: (Label name) -[TYPE]-> (Label name)
const name = (n) => { const v = String(n.properties?.name ?? n.properties?.path?.split("/").pop() ?? n.properties?.task ?? `#${n.id}`); return v.length > 26 ? v.slice(0, 24) + "…" : v; };
const Node = ({ n }) => <span className="ask-node" title={props(n)}><i>{n.labels.join(":")}</i> {String(name(n))}</span>;
// in a path, the arrow points the way Relate stored the relationship (start_node -> end_node), not the way it was walked
const props = (x) => Object.entries(x.properties || {}).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join("\n");
const Rel = ({ r, from }) => {
  const back = from !== undefined && r.start_node !== from;
  return <span className={r.type === "REFUSED" ? "ask-rel ask-refused" : "ask-rel"} title={props(r)}>{back ? "<-" : "-"}[{r.type}]{back ? "-" : "->"}</span>;
};
const cell = (v) => (v === null ? <span className="ask-null">null</span> : v === true ? <span className="ask-ok">true</span>
  : v === false ? <span className="ask-null">false</span>
  : v?.kind === "node" ? <Node n={v} /> : v?.kind === "relationship" ? <Rel r={v} />
  : Array.isArray(v) && v.length && v.every((x) => x?.kind) ? <span className="ask-path">{v.map((x, i) => (x.kind === "node" ? <Node key={i} n={x} /> : <Rel key={i} r={x} from={v[i - 1]?.id} />))}</span>
  : typeof v === "object" ? JSON.stringify(v) : String(v));
const STATS = (s) => Object.entries(s || {}).filter(([, n]) => n).map(([k, n]) => `${k.replace(/_/g, " ")} ${n}`).join(", ");
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// one Relate WebAssembly database per tab, holding the run's graph: built on the first run, then reused
let opened = null;
function openRecording() {
  opened ||= (async () => {
    const { newDb } = await import("../paste.js");
    const db = await newDb();
    const ex = (q, params) => {
      const r = JSON.parse(db.execute(q, params ? JSON.stringify(params) : null));
      if (r.error) throw new Error(typeof r.error === "string" ? r.error : r.error.message || JSON.stringify(r.error));
      return r;
    };
    const group = (xs, key) => xs.reduce((m, x) => m.set(key(x), [...(m.get(key(x)) || []), x]), new Map());
    for (const [labels, l] of group(ENV.nodes, (n) => n.labels.join(":")))
      ex(`UNWIND $l AS x CREATE (n:${labels}) SET n = x.p, n._eid = x.id`, { l });
    for (const [t, l] of group(ENV.rels, (r) => r.t))
      ex(`UNWIND $l AS e MATCH (a {_eid: e.a}), (b {_eid: e.b}) CREATE (a)-[r:${t}]->(b) SET r = e.p`, { l });
    ex("MATCH (n) REMOVE n._eid");
    return ex;  // -> Relate's whole answer: columns, rows, stats
  })();
  opened.catch(() => { opened = null; });
  return opened;
}

export default function Ask() {
  const [k, setK] = useState(0), [query, setQuery] = useState(PRESETS[0].query);
  const [res, setRes] = useState(null), [busy, setBusy] = useState(false), [flash, setFlash] = useState(0);
  const out = useRef(null);
  const preset = PRESETS[k].query === query ? PRESETS[k] : null;
  const pick = (i) => { setK(i); setQuery(PRESETS[i].query); setRes(null); };
  const [size, setSize] = useState([ENV.nodes.length, ENV.rels.length]);
  const run = async (q = query, fromHero = false) => {
    setBusy(true);
    let ex;
    try { ex = await openRecording(); } catch (e) { setRes({ error: `Relate WebAssembly did not load here: ${e.message}` }); setBusy(false); return; }
    try {
      const t = performance.now(), r = ex(q), ms = performance.now() - t;
      setRes({ head: r.columns, rows: r.rows.map((row) => r.columns.map((c) => short(row[c]))), ms, stats: STATS(r.stats), query: q });
      setSize([ex("MATCH (n) RETURN count(n) AS n").rows[0].n, ex("MATCH ()-[r]->() RETURN count(r) AS r").rows[0].r]);
    } catch (e) { setRes({ error: `Relate: ${e.message}`, query: q }); }
    setBusy(false); setFlash((f) => f + 1);
    // from the hero on a wide screen, the heading stays in view with the answer; on a phone and from the box, the answer comes into view
    if (!fromHero || innerWidth < 700) requestAnimationFrame(() => out.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  };
  // the hero's "Ask Relate" button: scroll here and run the first preset
  const runRef = useRef(run); runRef.current = run;
  useEffect(() => {
    const go = () => { setK(0); setQuery(PRESETS[0].query); setTimeout(() => runRef.current(PRESETS[0].query, true), 0); };
    addEventListener("tg-ask-run", go);
    return () => removeEventListener("tg-ask-run", go);
  }, []);
  const live = res && !res.error && res.query === query;
  const shown = live ? res : preset?.rows ? preset : null;
  const n = shown?.rows.length;
  return (
    <section id="ask" className="section ask" aria-labelledby="ask-title">
      <div className="wrap">
        <h2 id="ask-title">A real model tried to write to a table that isn't there. The guard refused. Ask Relate why.</h2>
        <p className="ask-lead">Each refusal is a decision trace, kept in Relate. Asked “{RUN.task}”, {RUN.model} sent{" "}
          <code>{RUN.calls[1].input}</code>. The shop has no <code>products</code> table, so the guard refused before the
          call ran. Below, that run's graph and the tool-graph edges it acted on, in Relate, in this tab.</p>
        <div className="ask-box">
          <div className="ask-presets" role="tablist" aria-label="Queries">
            {PRESETS.map((p, i) => (
              <button key={p.label} type="button" role="tab" aria-selected={preset === p} className={preset === p ? "on" : ""} onClick={() => pick(i)}>{p.label}</button>
            ))}
          </div>
          <textarea className="ask-q" value={query} spellCheck="false" aria-label="Cypher query" rows={Math.max(3, query.split("\n").length)}
            onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) run(); }} />
          <div className="ask-run">
            <button type="button" className="btn btn-primary" onClick={() => run()} disabled={busy || !query.trim()}>{busy ? "Running…" : "Run on Relate, in this tab"}</button>
            <span>Edit the query or pick one above · Ctrl+Enter runs it · {size[0]} nodes, {size[1]} relationships, your copy</span>
          </div>
          <div ref={out} key={flash} className={live ? "ask-out ask-live" : "ask-out"}>
            <p className="ask-status">{res?.error && res.query === query ? <span className="ask-err">{res.error}</span>
              : live ? <><b>Relate WebAssembly, in this tab: {n} {n === 1 ? "row" : "rows"} in {res.ms.toFixed(1)} ms</b>
                {preset?.rows ? (same(res.rows, preset.rows) ? " · the same rows as recorded" : " · not the recorded rows") : ""}
                {res.stats ? ` · ${res.stats}` : ""}
                {n === 0 && !res.stats && size[0] === ENV.nodes.length && size[1] === ENV.rels.length ? <span className="ask-empty">This tab holds one run's graph (Session, Table, Tool; REFUSED, LISTED_BY)
                  and the tool graph's DEPENDS_ON and VERIFIED_BY edges among the tools it names. The whole tool graph is
                  in the explorer.</span> : null}</>
              : preset?.rows ? "The recorded answer. Press Run: Relate loads the run's graph in this tab and answers it itself."
              : "Press Run to ask Relate."}</p>
            {shown && shown.rows.length > 0 && (
              <div className="ask-scroll" tabIndex={0} aria-label="Result rows, scrolls sideways"><table className="ask-rows">
                <thead><tr>{shown.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                <tbody>{shown.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{cell(v)}</td>)}</tr>)}</tbody>
              </table></div>
            )}
            {shown && shown.rows.length > 0 && <p className="ask-hint">The table scrolls sideways.</p>}
          </div>
        </div>
        <div className="ask-next">
          <p>What the model did next, from the run's log: {RUN.done ? "done, by the check on the real database" : "not done"}.</p>
          <ol>{RUN.calls.map((c, i) => <li key={i} className={c.failed ? "ask-next-bad" : undefined}><code>{c.tool}</code> <span>{c.input}</span>{i === 1 ? " · refused" : ""}</li>)}</ol>
        </div>
        <p className="ask-note">One of 96 measured runs on 8 tasks, 6 of them naming tables the way users do (PREREG “Refusals in real
          runs”): with the edges, 40 of 48 done against 32 with them deleted; the guard refused twice, both runs done. Without the
          edges this task was done 6 of 6 too: SQLite's own “no such table” led the model to the same fix. This tab shows the run chosen for it before the run. The harness keeps listings and refusals in the graph, not the
          writes that followed, so those come from the log above. The tool-graph edges come from{" "}
          <code>stores/large.rl</code>. The graph: <a href={`${BLOB}${ENV.source}`}>{ENV.source.split("/").pop()}</a>; the
          log: <a href={`${BLOB}${RUN.log}`}>{RUN.log.split("/").pop()}</a>; <a href={`${BLOB}RESULTS.md#refusals-in-real-runs-evalrefusal_agentpy-prereg-refusals-in-real-runs`}>RESULTS</a>.
          A scripted recording with writes and read-backs is in <a href={`${BLOB}results/layers`}>results/layers</a>; the
          README queries it with the <code>relate</code> CLI.</p>
      </div>
    </section>
  );
}
