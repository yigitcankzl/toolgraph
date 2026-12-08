import { useEffect, useRef, useState } from "react";
import ENV from "../../../site/large.env.json";
import "./Ask.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";

// Queries over the guards' recording: results/layers/large.env.rl (demos/layers_demo.py --record: scripted calls on the
// real sqlite and filesystem servers, no LLM), exported to site/large.env.json (scripts/export_env.py). Each preset's
// rows are what Relate returns for it, paths shortened to their last name: tests/test_acts.py runs every query on the
// store and compares, one JSON object per line.
export const PRESETS = [
  {"label": "Refused, then written", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)\nMATCH (s)-[c:CHANGED]->(x)\nWITH t, r, x, duration.between(datetime(replace(r.at, ' ', 'T')), datetime(replace(c.at, ' ', 'T'))) AS d\nRETURN t.name AS refused, split(r.why, '. ')[0] AS because, coalesce(x.name, x.path) AS then_wrote_into, d.milliseconds AS ms_later", "head": ["refused", "because", "then_wrote_into", "ms_later"], "rows": [["sqlite.write_query", "table 'products' is not in sqlite.list_tables's result (items, orders)", "items", 25]]},
  {"label": "What a guard refused, and why", "query": "MATCH (s:Session)-[r:REFUSED]->(t:Tool)\nRETURN s.task, t.name, r.why", "head": ["s.task", "t.name", "r.why"], "rows": [["Add a product called 'Graph Mug' that costs 12.5 to the shop database.", "sqlite.write_query", "table 'products' is not in sqlite.list_tables's result (items, orders). Write into one of those tables, or create the table first if the task asks for a new one."]]},
  {"label": "What each session changed, and whether the read-back showed it", "query": "MATCH (s:Session)-[c:CHANGED]->(x)\nRETURN c.tool, coalesce(x.name, x.path) AS target, c.verified_by, c.verified\nORDER BY c.at", "head": ["c.tool", "target", "c.verified_by", "c.verified"], "rows": [["sqlite.write_query", "items", null, null], ["sqlite.write_query", "orders", null, null], ["filesystem.create_directory", "exports", "filesystem.directory_tree", true], ["filesystem.write_file", "orders.csv", "filesystem.read_text_file", true], ["filesystem.create_directory", "backup", "filesystem.directory_tree", true], ["filesystem.write_file", "notes.txt", "filesystem.read_text_file", true]]}
];

const short = (v) => (typeof v === "string" && v.startsWith("/") ? v.replace(/\/+$/, "").split("/").pop() : v);
const cell = (v) => (v === null ? <span className="ask-null">null</span> : v === true ? <span className="ask-ok">true</span>
  : v === false ? <span className="ask-null">false</span> : typeof v === "object" ? JSON.stringify(v) : String(v));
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
      return r.rows;
    };
    const group = (xs, key) => xs.reduce((m, x) => m.set(key(x), [...(m.get(key(x)) || []), x]), new Map());
    for (const [labels, l] of group(ENV.nodes, (n) => n.labels.join(":")))
      ex(`UNWIND $l AS x CREATE (n:${labels}) SET n = x.p, n._eid = x.id`, { l });
    for (const [t, l] of group(ENV.rels, (r) => r.t))
      ex(`UNWIND $l AS e MATCH (a {_eid: e.a}), (b {_eid: e.b}) CREATE (a)-[r:${t}]->(b) SET r = e.p`, { l });
    ex("MATCH (n) REMOVE n._eid");
    return ex;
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
  const run = async (q = query) => {
    setBusy(true);
    let ex;
    try { ex = await openRecording(); } catch (e) { setRes({ error: `Relate WebAssembly did not load here: ${e.message}` }); setBusy(false); return; }
    try {
      const t = performance.now(), rows = ex(q), ms = performance.now() - t;
      setRes({ head: rows.length ? Object.keys(rows[0]) : [], rows: rows.map((r) => Object.values(r).map(short)), ms, query: q });
    } catch (e) { setRes({ error: `Relate: ${e.message}`, query: q }); }
    setBusy(false); setFlash((f) => f + 1);
    requestAnimationFrame(() => out.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  };
  // the hero's "Ask Relate" button: scroll here and run the first preset
  const runRef = useRef(run); runRef.current = run;
  useEffect(() => {
    const go = () => { setK(0); setQuery(PRESETS[0].query); setTimeout(() => runRef.current(PRESETS[0].query), 0); };
    addEventListener("tg-ask-run", go);
    return () => removeEventListener("tg-ask-run", go);
  }, []);
  const live = res && !res.error && res.query === query;
  const shown = live ? res : preset;
  const n = shown?.rows.length;
  return (
    <section id="ask" className="section ask" aria-labelledby="ask-title">
      <div className="wrap">
        <h2 id="ask-title">An INSERT into a table that isn't there, with the guard on. Ask Relate.</h2>
        <p className="ask-lead">The agent saying “done” is not the record: the graph is. Each refusal and read-back is a
          decision trace, what the guard stopped and why. Below, the guards' own recording
          (scripted calls on the real servers, no model), queried with Cypher in Relate in this tab. Its first session
          sends an INSERT into a <code>products</code> table the shop doesn't have; the guard refuses it once, and the
          script's next call writes the mug into <code>items</code>. (The recorded agent run above made that table
          first; a CREATE is not refused.)</p>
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
            <span>Edit the query or pick one above · Ctrl+Enter runs it · {ENV.nodes.length} nodes, {ENV.rels.length} relationships, your copy</span>
          </div>
          <div ref={out} key={flash} className={live ? "ask-out ask-live" : "ask-out"}>
            <p className="ask-status">{res?.error && res.query === query ? <span className="ask-err">{res.error}</span>
              : live ? <><b>Relate WebAssembly, in this tab: {n} {n === 1 ? "row" : "rows"} in {res.ms.toFixed(1)} ms</b>
                {preset ? (same(res.rows, preset.rows) ? " · the same rows as the recording" : " · not the recorded rows") : ""}</>
              : preset ? "The recorded answer. Press Run: Relate loads the recording in this tab and answers it itself."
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
        <p className="ask-note">Scripted calls on the real sqlite and filesystem servers, no model: four sessions, each a
          <code> Session</code> node (a fifth only read, and left none). In the measured agent runs no refusal fired; the
          refusal is shown in the tests and this recording. <code>null</code>: no read takes the write's arguments, so
          inserted rows are not read back yet. Paths are shortened to their last name. The
          recording: <a href={`${BLOB}results/layers`}>results/layers</a>; the README runs these same queries with the{" "}
          <code>relate</code> CLI.</p>
      </div>
    </section>
  );
}
