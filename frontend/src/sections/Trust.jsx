// Why you can trust the map: every step's reason and source, counted live from /api/provenance (see frontend/DESIGN.md).
import { useEffect, useState } from "react";
import { getJSON } from "../api.js";
import "./HowItWorks.css";
import "./Trust.css";

// Plain words for each DEPENDS_ON.source value (docs/details.md, "Edge provenance").
const SOURCE = { refine: "refined by a second pass", fix: "added by the check and fix pass", label: "hand-labelled",
  learned: "learned from agent runs", vote: "merged by builder vote", opus: "first pass by Claude Opus" };
const sourceText = (s) => (s.startsWith("llm:") ? `first pass by ${s.slice(4)}` : SOURCE[s] || s);
const pct = (x) => `${x.toFixed(1)}%`;

// One bar row: label, a thin bar, the value. Bars scale to max.
function Bars({ label, rows, max, unit = pct }) {
  return (
    <div className="tr-bars" role="img" aria-label={`${label}: ${rows.map((r) => `${r.name} ${unit(r.v)}`).join("; ")}.`}>
      {rows.map((r) => (
        <div className={`tr-bar ${r.tone || ""}`} key={r.name}>
          <span className="tr-bar-name">{r.name}{r.note && <span className="tr-faint"> {r.note}</span>}</span>
          <span className="tr-bar-track"><i style={{ width: `${(r.v / max) * 100}%` }} /></span>
          <span className="tr-bar-v">{unit(r.v)}</span>
        </div>
      ))}
    </div>
  );
}

function Provenance() {
  const [p, setP] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { getJSON("/api/provenance?store=large").then(setP).catch(() => setFailed(true)); }, []);

  const total = p ? p.sources.reduce((n, r) => n + r.edges, 0) : 0;
  const voted = p ? p.votes.reduce((n, r) => n + r.edges, 0) : 0;
  const e = p && p.edge;

  return (
    <div className="row tr-row">
      <div>
        <p>Each step in the map carries a one-line reason and its source: the model that wrote it first, the pass that
          refined or fixed it, a hand label, or the agent runs it was learned from. On the 573-tool benchmark four
          builder graphs vote on each step, and the walk takes the steps at least three of them agree on first.</p>
        <p className="tr-small">The <code>source</code> and <code>votes</code> properties of <code>DEPENDS_ON</code>, counted
          by <code>contracts.py provenance</code>. Every step is also one line in <code>stores/large.edges.txt</code>, so a change
          to the map is a diff someone reviews.</p>
      </div>
      <div className="tr-visual">
        {e && (
          <div className="dg-box dg-violet tr-edge">
            <span><code>{e.a}</code> <span className="tr-faint">needs first</span> <code>{e.b}</code></span>
            <span className="tr-reason">“{e.reason}”</span>
            <dl className="tr-props">
              <div><dt>kind</dt><dd>{e.kind}{e.required ? ", required" : ""}</dd></div>
              <div><dt>written by</dt><dd>{sourceText(e.source)} <code className="tr-faint">{e.source}</code></dd></div>
            </dl>
          </div>
        )}
        {p && (
          <>
            <div>
              <h4 className="tr-h4">Who wrote the {total} steps of the 126-tool map</h4>
              <Bars label={`Steps of large.rl by source, ${total} in all`} max={total} unit={(v) => String(v)}
                rows={p.sources.map((r, i) => ({ name: sourceText(r.source), v: r.edges, tone: i ? "tr-mute" : "" }))} />
            </div>
            <div>
              <h4 className="tr-h4">How many of four builders agree, {voted.toLocaleString("en-US")} steps on the 573-tool benchmark</h4>
              <Bars label="Steps of the four-graph store by builder votes" max={voted} unit={(v) => v.toLocaleString("en-US")}
                rows={p.votes.map((r) => ({ name: `${r.votes} of 4`, note: r.votes >= 3 ? "walked first" : "walked after",
                  v: r.edges, tone: r.votes >= 3 ? "" : "tr-mute" }))} />
              <p className="tr-small tr-under">Two Claude Opus 5.5 builds, gpt-oss-120b and qwen, 20 labelled tools; <code>{p.votes_store}</code>.</p>
            </div>
          </>
        )}
        {failed && <p className="tr-bad tr-small">Could not reach the Python server (app.py) for the provenance counts.</p>}
      </div>
    </div>
  );
}

export default function Trust() {
  return (
    <section id="trust" className="section tr" aria-labelledby="trust-title">
      <div className="wrap">
        <h2 id="trust-title" className="tr-intro">Every step says who wrote it</h2>
        <Provenance />
      </div>
    </section>
  );
}
