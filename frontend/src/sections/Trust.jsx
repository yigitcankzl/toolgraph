// Why you can trust the map: provenance (/api/provenance), checks, the impact report (/api/impact), results on other
// benchmarks and latency (README / RESULTS), and the two keyless commands that rerun them (see frontend/DESIGN.md).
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
        <h3 className="hw-title">Every step says who wrote it</h3>
        <p>Each step in the map carries a one-line reason and its source: the model that wrote it first, the pass that
          refined or fixed it, a hand label, or the agent runs it was learned from. On the 573-tool benchmark four
          builder graphs vote on each step, and the walk takes the steps at least three of them agree on first.</p>
        <p className="tr-small">The <code>source</code> and <code>votes</code> properties of <code>DEPENDS_ON</code>, counted
          by <code>contracts.py provenance</code>. A learned step that later runs contradict gets <code>invalidated_at</code> and
          stays as history.</p>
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

// Recorded on a copy of demo.rl (Relate's answers), and contracts.py check on large.rl.
const REFUSED = [
  ["A step without a reason", "CREATE (a)-[:DEPENDS_ON {kind: 'precondition', required: true}]->(b)",
    "IntegrityError semantic error: ConstraintValidationFailed: `constraint_63c8a346` requires properties"],
  ["A second tool with the same name", "CREATE (:Tool {name: 'git.git_add', server: 'git', description: 'x'})",
    "IntegrityError semantic error: ConstraintValidationFailed: `constraint_429da409` uniqueness"],
];
// contracts.py edges on learn_demo.py's graph copy, diffed against demo.edges.txt (one run).
const DIFF = [
  ["-", "git.git_checkout -> git.git_create_branch  [precondition, opus]  The target branch must exist; creates it if it does not"],
  ["+", "git.git_checkout -> git.git_create_branch  [learned, required, learned]  learned: git.git_checkout failed until git.git_create_branch ran (runs 1353983-1796390621, 1354073-1796390622)"],
];

function Checked() {
  return (
    <div className="row tr-row">
      <div>
        <h3 className="hw-title">Checked like code</h3>
        <p>The map is a Relate file with a graph type, so Relate itself refuses a step without a reason, or two tools
          with one name. A check catches what a type can’t: loops, unknown kinds, the same step twice, steps built on a
          tool that changed. And every step is also one line of text in the repo, so a change to the map is a diff
          someone reviews.</p>
        <p className="tr-small">Graph types with <code>KEY</code> constraints; <code>contracts.py check</code>;
          {" "}<code>large.edges.txt</code>, which <code>check.sh</code> compares with the store.</p>
      </div>
      <div className="tr-visual">
        <div className="panel tr-panel">
          <div className="panel-head">What Relate answers</div>
          <div className="log tr-log">
            {REFUSED.map(([plain, q, err]) => (
              <div className="tr-block" key={plain}>
                <div className="tr-plain">{plain}</div>
                <div>{q}</div>
                <div className="tr-bad">{err}</div>
              </div>
            ))}
            <div className="tr-block">
              <div className="tr-plain">The check on the 126-tool map</div>
              <div><span className="tr-faint">$</span> contracts.py check large.rl</div>
              <div className="tr-ok">large.rl: 0 cycles, 0 edges without a reason, 0 stale edges (a tool or skill changed since index)</div>
            </div>
          </div>
        </div>
        <div className="panel tr-panel">
          <div className="panel-head">A learned step, as a reviewer sees it in <code>demo.edges.txt</code></div>
          <div className="log tr-log">
            {DIFF.map(([sign, line]) => <div key={sign} className={sign === "+" ? "tr-ok" : "tr-bad"}>{sign} {line}</div>)}
          </div>
        </div>
      </div>
    </div>
  );
}

// The CLI's text, rebuilt line for line from /api/impact (toolgraph.impact prints the same fields).
function reportLines(r) {
  const out = [["changed:", ""]];
  for (const [n, c] of Object.entries(r.changed)) out.push([`  ${n}: ${c.join("; ")}`, "tr-text"]);
  const broken = r.stale.filter((e) => e.broken);
  out.push([`edges that turn stale: ${r.stale.length}, required and broken: ${broken.length}`, ""]);
  for (const e of r.stale)
    out.push([`  ${e.broken ? "BROKEN" : "stale "} ${e.a} -> ${e.b} [${e.kind}${e.required ? ", required" : ""}]: ${e.reason}`,
      e.broken ? "tr-bad" : "tr-dim"]);
  out.push(["data flow lost:" + (r.lost_flow.length ? "" : " none"), ""]);
  for (const f of r.lost_flow) out.push([`  ${f.from_tool} output -> ${f.tool} '${f.arg}'`, "tr-text"]);
  out.push(["what depends on them (contracts.py blast):", ""]);
  for (const [n, rs] of Object.entries(r.dependents))
    out.push([`  ${n}: ` + (rs.map((d) => `${d.tool} (${d.hops} hop${d.hops > 1 ? "s" : ""}${d.required ? ", required" : ""})`).join(", ") || "nothing"), "tr-text"]);
  out.push(["recorded agent chains through them:" + (r.chains.length ? "" : " none"), ""]);
  for (const c of r.chains) out.push([`  ${c.runs} runs: ${c.tools.join(" -> ")}`, "tr-text"]);
  out.push([broken.length ? `impact: ${broken.length} required edge(s) break` : "impact: no required edge breaks", broken.length ? "tr-bad" : "tr-ok"]);
  return out;
}

function Impact() {
  const [r, setR] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { getJSON("/api/impact").then(setR).catch(() => setFailed(true)); }, []);
  const broken = r ? r.stale.filter((e) => e.broken).length : 0;
  const top = r && r.chains[0];

  return (
    <div className="row tr-row">
      <div>
        <h3 className="hw-title">An impact report for MCP server authors</h3>
        <p>Before you release a change to your server, run it against the map. It lists the steps that would go stale,
          the required ones that break and the agent runs that went through them, and it exits 1, so your CI stops the
          release.</p>
        <p className="tr-small">The example renames <code>git_add</code>’s argument <code>files</code> to <code>paths</code>
          {" "}and removes <code>git_diff_staged</code>. Read-only, no key.</p>
        {r && (
          <dl className="tr-facts">
            <div><dt>{r.stale.length}</dt><dd>steps go stale</dd></div>
            <div><dt className="tr-bad">{broken}</dt><dd>required step breaks</dd></div>
            {top && <div><dt>{top.runs}</dt><dd>recorded runs used that chain</dd></div>}
          </dl>
        )}
      </div>
      <div className="tr-visual">
        {r && (
          <div className="panel tr-panel" aria-label="The impact report's output">
            <div className="panel-head tr-head"><code>toolgraph.py impact demo.rl data/git-tools.json data/git-tools.changed.json</code>
              <span className={r.exit ? "tr-bad" : "tr-ok"}>exit {r.exit}</span></div>
            <pre className="log tr-log tr-term">{reportLines(r).map(([t, c], i) => <div key={i} className={c}>{t}</div>)}</pre>
          </div>
        )}
        {failed && <p className="tr-bad tr-small">Could not reach the Python server (app.py) for the impact report.</p>}
      </div>
    </div>
  );
}

// README "Results" and RESULTS.md "Generalization" (complete@10, test split); README "Mode" for latency.
const TOOLLINKOS = [
  { name: "Embedding search", v: 5.0, tone: "tr-mute" },
  { name: "Toolgraph, no labels", v: 59.2 },
  { name: "Toolgraph, 20 hand-labelled tools", note: "two open builder models", v: 70.5 },
  { name: "Toolgraph, Claude Opus 5.5 as a third builder", v: 80.0 },
  { name: "Hand-made graph from the benchmark’s labels", note: "upper bound", v: 98.1, tone: "tr-ghost" },
];
const OTHER = [["ToolSandbox", 30, 40.0, 63.3], ["TaskBench dailylifeapis", 226, 78.8, 92.9], ["TaskBench huggingface", 252, 72.2, 84.5],
  ["TaskBench multimedia", 248, 69.8, 85.1], ["NESTFUL", 308, 43.8, 60.4]];
const LATENCY = [{ name: "43 tools", v: 3.8 }, { name: "126 tools", v: 5.4 }, { name: "1,003 tools", v: 16.9 }];

function Benchmarks() {
  return (
    <div className="tr-bench">
      <div className="tr-bench-head">
        <h3 className="hw-title">It holds up on other benchmarks</h3>
        <p>The same builders and prompts, scored on requests held out from the work. Plain embedding search in grey,
          Toolgraph in violet.</p>
      </div>
      <div className="tr-bench-grid">
        <div>
          <h4 className="tr-h4">573 tools, 786 held-out requests: the 15 tools returned hold every tool the request needs</h4>
          <Bars label="ToolLinkOS, all needed tools among 15 returned" max={100} rows={TOOLLINKOS} />
          <p className="tr-small tr-under">ToolLinkOS. The labels are never shown to the builder; the test split was
            scored at 14 points during the work, each look logged in RESULTS.md.</p>
          <div className="tr-lat">
            <h4 className="tr-h4">The graph’s time per request, median</h4>
            <Bars label="Graph part of find_tools, in process, no key, median" max={16.9} rows={LATENCY} unit={(v) => `${v} ms`} />
            <p className="tr-small tr-under">The graph part of <code>find_tools</code>, in process, no key
              (<code>eval/latency.py</code>). With a key, the embedding and the model’s pick over the network take far longer.</p>
          </div>
        </div>
        <div>
          <h4 className="tr-h4">Five more benchmarks: every needed tool among the 10 returned</h4>
          <div className="tr-pairs">
            {OTHER.map(([name, n, emb, tg]) => (
              <div key={name}>
                <div className="tr-pair-name">{name} <span className="tr-faint">{n} requests</span></div>
                <Bars label={`${name}, ${n} test requests`} max={100}
                  rows={[{ name: "Embedding", v: emb, tone: "tr-mute" }, { name: "Toolgraph", v: tg }]} />
              </div>
            ))}
          </div>
          <p className="tr-small tr-under">Toolgraph runs the mode 20 labelled requests chose for each catalog; on
            TaskBench multimedia and NESTFUL that is one search per action, without the graph. First test look on them.</p>
        </div>
      </div>
    </div>
  );
}

function Reproduce() {
  return (
    <div className="row tr-row">
      <div>
        <h3 className="hw-title">Run every number yourself, no key</h3>
        <p>Two commands. The first rebuilds the 573-tool table from the committed graphs; the second reruns every
          check on this page and rescores the recorded agent runs from their logs.</p>
        <p className="tr-small"><code>check.sh</code> empties <code>OPENAI_API_KEY</code>; its learned-step demo needs
          {" "}<code>uvx</code>.</p>
      </div>
      <div className="panel">
        <div className="panel-head">In the repo</div>
        <pre className="log tr-log tr-code">
          <div className="tr-faint"># the 573-tool table, about 15 s</div>
          <div>.venv/bin/python reproduce.py</div>
          <div className="tr-faint tr-gap"># every check, keyless; ends with "check: ok"</div>
          <div>./check.sh</div>
        </pre>
      </div>
    </div>
  );
}

export default function Trust() {
  return (
    <section id="trust" className="section tr" aria-labelledby="trust-title">
      <div className="wrap">
        <h2 id="trust-title" className="tr-intro">Why you can trust the map</h2>
        <p className="lead tr-lead">Every step says who wrote it and why, the store refuses malformed ones, and every
          number on this page reruns on your machine without a key.</p>
        <Provenance />
        <Checked />
        <Impact />
        <Benchmarks />
        <Reproduce />
      </div>
    </section>
  );
}
