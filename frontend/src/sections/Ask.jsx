import { useEffect, useRef, useState } from "react";
import ENV from "../../../site/large.env.json";
import "./Ask.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";

// Queries over the guards' recording: results/layers/large.env.rl (demos/layers_demo.py --record: scripted calls on the
// real sqlite and filesystem servers, no LLM), exported to site/large.env.json (scripts/export_env.py). Each preset's
// rows are what Relate returns for it, paths shortened to their last name: tests/test_acts.py runs every query on the
// store and compares, one JSON object per line.
export const PRESETS = [
  {"label": "Refused, then written", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)\nMATCH (s)-[c:CHANGED]->(x:Table)-[:LISTED_BY]->(l:Tool)\nWHERE c.at > r.at\nRETURN t.name AS refused, x.name AS then_wrote_into, l.name AS listed_by, split(r.why, '. ')[0] AS because", "head": ["refused", "then_wrote_into", "listed_by", "because"], "rows": [["sqlite.write_query", "items", "sqlite.list_tables", "table 'products' is not in sqlite.list_tables's result (items, orders)"]]},
  {"label": "The refusal, and the tool-graph edge behind it", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)-[d:DEPENDS_ON]->(l:Tool)<-[:LISTED_BY]-(x:Table)\nRETURN t.name AS refused, l.name AS depends_on, d.reason AS the_edge_says, collect(x.name) AS listed", "head": ["refused", "depends_on", "the_edge_says", "listed"], "rows": [["sqlite.write_query", "sqlite.list_tables", "Read the list of existing tables to confirm the table referenced in the query", ["items", "orders"]]]},
  {"label": "Each write, and the read the graph names for it", "query": "MATCH (s:Session)-[c:CHANGED]->(x)\nOPTIONAL MATCH (:Tool {name: c.tool})-[:VERIFIED_BY]->(v:Tool)\nRETURN c.tool, coalesce(x.name, x.path) AS target, v.name AS graph_names_read, c.verified_by AS read_back_by, c.verified\nORDER BY c.at", "head": ["c.tool", "target", "graph_names_read", "read_back_by", "c.verified"], "rows": [["sqlite.write_query", "items", "sqlite.read_query", null, null], ["sqlite.write_query", "orders", "sqlite.read_query", null, null], ["filesystem.create_directory", "exports", "filesystem.directory_tree", "filesystem.directory_tree", true], ["filesystem.write_file", "orders.csv", "filesystem.read_text_file", "filesystem.read_text_file", true], ["filesystem.create_directory", "backup", "filesystem.directory_tree", "filesystem.directory_tree", true], ["filesystem.write_file", "notes.txt", "filesystem.read_text_file", "filesystem.read_text_file", true]]},
  {"label": "The same, as paths", "query": "MATCH p = (s:Session)-[:REFUSED]->(:Tool)-[:DEPENDS_ON]->(l:Tool)\nMATCH q = (s)-[:CHANGED]->(:Table)-[:LISTED_BY]->(l)\nRETURN p, q", "head": ["p", "q"], "rows": null}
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

// one Relate WebAssembly database per tab, holding the recording: built on the first run, then reused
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
        <h2 id="ask-title">An INSERT into a table that isn't there, with the guard on. Ask Relate.</h2>
        <p className="ask-lead">The agent saying “done” is not the record: the graph is. Each refusal and read-back is a
          decision trace. Below, the guards' own recording (scripted calls, no model) and the tool-graph edges they acted on,
          in Relate, in this tab: an INSERT into a <code>products</code> table the shop doesn't have is refused, and the next call writes into <code>items</code>.</p>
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
                {preset?.rows ? (same(res.rows, preset.rows) ? " · the same rows as the recording" : " · not the recorded rows") : ""}
                {res.stats ? ` · ${res.stats}` : ""}
                {n === 0 && !res.stats && size[0] === ENV.nodes.length && size[1] === ENV.rels.length ? <span className="ask-empty">This tab holds the guards' recording (Session, Table, Column, Dir, File;
                  CHANGED, REFUSED, LISTED_BY, HAS_COLUMN, CONTAINS, DESCRIBED_BY) and the tool graph's DEPENDS_ON and
                  VERIFIED_BY edges among the tools it names. The whole tool graph is in the explorer.</span> : null}</>
              : preset?.rows ? "The recorded answer. Press Run: Relate loads the recording in this tab and answers it itself."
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
        <p className="ask-note">This recording has its own small shop (items, orders), not the demo's; the recorded agent
          run above made its <code>products</code> table first, and a CREATE is not refused. Scripted calls on the real
          sqlite and filesystem servers, no model: four sessions, each a
          <code> Session</code> node (a fifth only read, and left none). In the measured agent runs no refusal fired; the
          refusal is shown in the tests and this recording. A refused call sent again goes through once, and its
          REFUSED edge gets <code>retried_at</code>. <code>null</code>: the read the graph names for a sqlite write
          (<code>read_query</code>) does not take the write's arguments, so inserted rows are not read back yet. The tool-graph
          edges come from <code>stores/large.rl</code>. Paths are shortened to their last name. The
          recording: <a href={`${BLOB}results/layers`}>results/layers</a>; the README runs the recording-only queries with the{" "}
          <code>relate</code> CLI.</p>
      </div>
    </section>
  );
}
