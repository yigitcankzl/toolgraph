// What the 1,003 real tools depend on: the hand check that found too many check steps marked required, the
// refine-checks pass that demoted them, then graph analytics in Cypher over the map after the pass (large1k-checked.rl),
// each fact with its query. Every number comes from /api/ecosystem (eval/ecosystem.py, results/ecosystem.json).
// See frontend/DESIGN.md.
import { useEffect, useState } from "react";
import { getJSON, page } from "../api.js";
import "./Ecosystem.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";
const n = (x) => Number(x).toLocaleString("en-US");
const pct = (x) => `${Math.round(x * 100)}%`;
const pct1 = (x) => `${(x * 100).toFixed(1)}%`;
const graph = (tool) => page(`/explorer?store=large1k${tool ? `&tool=${encodeURIComponent(tool)}` : ""}`);
const short = (name) => name.slice(name.indexOf(".") + 1);
const server = (name) => name.slice(0, name.indexOf("."));
const VERDICT = { always: "Always needed", sometimes: "Only sometimes", no: "Not needed" };

const KEYWORDS = /\b(MATCH|OPTIONAL|WHERE|WITH|RETURN|ORDER|BY|DESC|LIMIT|UNWIND|IN|AND|OR|NOT|AS|CASE|WHEN|THEN|ELSE|END|DISTINCT|COUNT|IS|NULL)\b/;
const cypher = (src) => src.split(KEYWORDS).map((part, i) => (i % 2 ? <span key={i} className="eco-kw">{part}</span> : part));

const FLAGGED = <><code>$flagged</code>: the edges <code>contracts.py check --invariants</code> flags, left out.</>;

function Fact({ id, big, unit, title, children, side, query, link, linkText = "See it in the graph", param = FLAGGED }) {
  return (
    <article className="eco-fact" aria-labelledby={`eco-${id}`}>
      <div className="eco-text">
        <p className="eco-big"><span className="eco-num">{big}</span>{unit && <span className="eco-unit"> {unit}</span>}</p>
        <h3 id={`eco-${id}`}>{title}</h3>
        {children}
        <div className="eco-foot">
          <a href={link}>{linkText}</a>
          <details className="eco-q">
            <summary>The Cypher</summary>
            <pre className="log">{cypher(query)}</pre>
            <p className="eco-param">{param}</p>
          </details>
        </div>
      </div>
      <div className="eco-side">{side}</div>
    </article>
  );
}

function Depth({ rows }) {
  const max = Math.max(...rows.map((r) => r.tools));
  return (
    <ul className="eco-bars" aria-label="Tools by how many steps in a row must run before them">
      {rows.map((r) => (
        <li key={r.steps} className={r.steps ? "" : "eco-none"}>
          <span className="eco-bar-label">{r.steps === 0 ? "None" : r.steps === 1 ? "1 step" : `${r.steps} in a row`}</span>
          <span className="eco-bar" aria-hidden="true"><span style={{ width: `${Math.max(0.6, (r.tools / max) * 100)}%` }} /></span>
          <span className="eco-bar-n">{n(r.tools)}</span>
        </li>
      ))}
    </ul>
  );
}

function Verdict({ v, note }) {
  return (
    <span className={`eco-v eco-v-${v}`}>
      <span className="eco-dot" aria-hidden="true" />{VERDICT[v]}{note ? <span className="eco-note">: {note}</span> : null}
    </span>
  );
}

function Chain({ chain }) {
  const names = chain.run_order;
  return (
    <ol className="eco-chain" aria-label={`Run order: ${names.map(short).join(", then ")}`}>
      {names.map((name, i) => {
        const step = i ? chain.steps[i - 1] : null; // why this tool needs the one before it
        return (
          <li key={name} className={i === names.length - 1 ? "eco-main" : ""}>
            <span className="eco-step" aria-hidden="true">{i + 1}</span>
            <div>
              <code className="eco-tool">{short(name)}</code>
              {step && (
                <p className="eco-why">
                  {step.reason}
                  <Verdict v={step.verdict} note={step.note} />
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function Demoted({ f }) {
  const rows = [["no", f.no], ["sometimes", f.sometimes], ["always", f.always]];
  return (
    <div className="eco-hand">
      <p className="eco-side-cap">A fresh sample of {f.n} required steps, judged by hand before the pass ran</p>
      <ul className="eco-bars eco-fixbars" aria-label="Steps the pass demoted, by hand verdict">
        {rows.map(([v, total]) => (
          <li key={v}>
            <span className="eco-bar-label"><Verdict v={v} /></span>
            <span className="eco-bar" aria-hidden="true"><span style={{ width: `${Math.max(0.6, (f.demoted[v] / total) * 100)}%` }} /></span>
            <span className="eco-bar-n">{f.demoted[v]} of {total}</span>
          </li>
        ))}
      </ul>
      <p className="eco-side-cap">Demoted, of each verdict. Always needed, of the steps still required:</p>
      <ul className="eco-bars eco-fixbars" aria-label="Precision before and after the pass">
        {[["Before", f.precision_before], ["After", f.precision_after]].map(([k, x]) => (
          <li key={k}>
            <span className="eco-bar-label">{k}</span>
            <span className="eco-bar" aria-hidden="true"><span style={{ width: `${x * 100}%` }} /></span>
            <span className="eco-bar-n">{pct1(x)}</span>
          </li>
        ))}
      </ul>
      <details className="eco-q eco-list">
        <summary>The {f.n} steps</summary>
        <ul>
          {f.sample.map((x) => {
            const cut = f.demoted_steps.some((y) => y.tool === x.tool && y.needs === x.needs);
            return (
              <li key={x.tool + x.needs}>
                <code>{x.tool}</code> needs <code>{short(x.needs)}</code>{cut ? <strong className="eco-cut"> demoted</strong> : null}
                <Verdict v={x.verdict} note={x.note} />
              </li>
            );
          })}
        </ul>
      </details>
    </div>
  );
}

export default function Ecosystem() {
  const [d, setD] = useState(null);
  useEffect(() => { getJSON("/api/ecosystem").then(setD).catch(() => {}); }, []);
  if (!d) return null;
  const nf = d.need_first, big = d.large, h = d.handcheck, q = d.cypher, fx = d.fix, pre = d.before;
  const f = fx.fresh, g = fx.design;
  const [first, ...tied] = d.longest.chains;
  const cutChains = pre.longest.filter((c) => !d.longest.chains.some((x) => x.run_order.join() === c.join()));
  const leftTop = pre.blast.filter((b) => !d.blast.some((x) => x.tool === b.tool));
  const flaggedSteps = d.flagged.by_invariant["cross-server-dataflow"] || 0;
  const strip = ["always", "sometimes", "no"].flatMap((v) => h.sample.filter((x) => x.verdict === v));

  return (
    <section id="ecosystem" className="section eco" aria-labelledby="eco-title">
      <div className="wrap">
        <div className="eco-head">
          <h2 id="eco-title">What {n(d.tools)} real MCP tools depend on</h2>
          <div>
            <p>The {n(d.tools)}-tool graph from {n(d.servers)} servers, asked in Cypher. An LLM wrote its {n(d.edges)} steps
              from each tool's description and schema, so this describes the map the builder made, not the servers themselves.</p>
            <p>A hand check found the map asks for too many steps first, most often status and sign-in checks. A pass now
              makes {n(fx.demoted)} of them optional, and the facts below are on the map after it, with the numbers before.
              The {n(d.flagged.edges)} steps the graph's own checks flag are left out; the graph links open the map as built.
              {" "}<a href={BLOB + "eval/ecosystem.py"}>The script</a></p>
          </div>
        </div>

        <Fact id="hand" big={h.always} unit={`of ${h.n}`}
          title="random steps checked by hand were always needed"
          query={q.checks} link={BLOB + "data/ecosystem-handcheck.json"} linkText="Every verdict"
          side={
            <div className="eco-hand">
              <div className="eco-strip" role="img" aria-label={`${h.always} always needed, ${h.sometimes} only sometimes, ${h.no} not needed`}>
                {strip.map((x) => <span key={x.tool + x.needs} className={`eco-cell eco-v-${x.verdict}`} title={`${x.tool} needs ${x.needs}: ${VERDICT[x.verdict]}`} />)}
              </div>
              <ul className="eco-legend">
                <li><Verdict v="always" /> {h.always}</li>
                <li><Verdict v="sometimes" /> {h.sometimes}</li>
                <li><Verdict v="no" /> {h.no}</li>
              </ul>
              <details className="eco-q eco-list">
                <summary>The {h.n} steps</summary>
                <ul>
                  {h.sample.map((x) => (
                    <li key={x.tool + x.needs}>
                      <code>{x.tool}</code> needs <code>{short(x.needs)}</code>
                      <Verdict v={x.verdict} note={x.note} />
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          }>
          <p>On the map as built, {h.sometimes} more were needed only sometimes (first use, no tab open yet, an id the user
            does not know), and {h.no} not at all. Many of the builder's required steps were status or sign-in checks:
            {" "}{n(pre.checks.checks)} of {n(pre.checks.steps)}, by the words of their reason. {h.checks_no === h.checks ? `All ${h.checks}` : `${h.checks_no} of the ${h.checks}`} such
            checks in the sample were not needed: the call itself reports a stopped service or a missing login.</p>
          <p className="eco-small">A small sample and one judge, reading descriptions, not running the tools. Read it as:
            the builder asks for more steps than the servers need.</p>
        </Fact>
        <Fact id="fix" big={n(fx.demoted)} unit="steps"
          title="made optional: required checks and sign-ins that pass the tool nothing"
          query={fx.cypher} link={BLOB + "data/checks-handcheck.json"} linkText="Every verdict"
          param={<>Kept: rows whose prerequisite's name has one of the words {fx.words.map((w, i) => <span key={w}>{i ? ", " : ""}<code>{w}</code></span>)}.</>}
          side={<Demoted f={f} />}>
          <p><code>toolgraph.py refine-checks</code> makes a required step optional when the tool it points to is a status,
            health, identity or sign-in tool by the words of its name, and its output fills none of the tool's inputs.
            Nothing is deleted; steps that pass a value are never touched. It demoted {n(fx.demoted)} of the {n(fx.required_before)} required
            steps.</p>
          <p>On {f.n} fresh steps judged before it ran, it demoted {f.demoted.no} of the {f.no} not needed and none of
            the {f.always} always needed; always-needed steps went from {pct1(f.precision_before)} to {pct1(f.precision_after)} of
            the required ones. The bar set beforehand was {Math.ceil(0.6 * f.no)} of {f.no} and 27.5%: <strong>{f.met ? "met" : "not met"}</strong>.
            {" "}The rest of the excess is not a check by name: a status check inside a tool called <code>project</code>,
            validations, steps that are not needed at all.</p>
          <p className="eco-small">On the first sample, the one the rule was written from, it demoted {g.demoted.no} of {g.no} not
            needed and {g.demoted.always} of {g.always} always needed. On the official servers it would demote {fx.large_would_demote.length} ({fx.large_would_demote.map((e) => short(e[1])).filter((x, i, a) => a.indexOf(x) === i).join(", ")});
            that store is left as measured.</p>
        </Fact>

        <Fact id="first" big={n(nf.need_first)} unit={`of ${n(nf.tools)}`}
          title="tools have another tool that must run before them"
          query={q.need_first} link={graph()} linkText="See the whole graph"
          side={<Depth rows={nf.by_steps} />}>
          <p>That is {pct(nf.share)} after the pass; before it, {n(pre.need_first.need_first)} ({pct(pre.need_first.share)}).
            More than a third of the tools still come with a step to run first, often a chain of them. On
            the {n(big.need_first.tools)} tools of the official servers it is {n(big.need_first.need_first)} ({pct(big.need_first.share)}).</p>
        </Fact>

        <Fact id="chain" big={first.run_order.length} unit="tools in a row"
          title="The longest run of steps, in run order"
          query={q.longest} link={graph(first.run_order.at(-1))}
          side={<Chain chain={first} />}>
          <p>Before <code>{short(first.run_order.at(-1))}</code> can run, an agent calls {first.steps.length} other tools
            of <code>{server(first.run_order[0])}</code>, one after another. Each step shows the builder's reason and the hand check.</p>
          {tied.map((c) => (
            <p key={c.run_order.at(-1)} className="eco-small">Tied at {c.run_order.length}: <code>{c.run_order.map(short).join(", ")}</code> ({server(c.run_order[0])}).</p>
          ))}
          <p className="eco-small">{cutChains.map((c) => <span key={c.at(-1)}>Before the pass, <code>{c.map(short).join(", ")}</code> ({server(c[0])}) tied with it; it began with a health check and a sign-in. </span>)}
            On the official servers the longest run is {big.longest_tools} tools.</p>
        </Fact>

        <Fact id="blast" big={n(d.blast[0].tools)} unit="tools"
          title={<>depend on <code>{d.blast[0].tool}</code>, the biggest blast radius</>}
          query={q.blast} link={graph(d.blast[0].tool)}
          side={
            <ol className="eco-rank">
              {d.blast.map((b) => (
                <li key={b.tool}>
                  <span className="eco-rank-n">{n(b.tools)}</span>
                  <div>
                    <code>{b.tool}</code>
                    {b.hand.map((x) => (
                      <span className="eco-handline" key={x.tool}>Sampled step from <code>{short(x.tool)}</code>: <Verdict v={x.verdict} /></span>
                    ))}
                  </div>
                </li>
              ))}
            </ol>
          }>
          <p>If it changed, every one of them has a required chain leading to it (what <code>toolgraph.py impact</code> flags).
            {" "}{n(d.blast[1].tools)} of them go through <code>{short(d.blast[1].tool)}</code>, which the hand check found needed only
            when more than one tab is open. On the official
            servers the biggest is <code>{big.blast.tool}</code>, {n(big.blast.tools)}.</p>
          {leftTop.length ? <p className="eco-small">Before the pass the top five also held {leftTop.map((b, i) => <span key={b.tool}>{i ? (i === leftTop.length - 1 ? " and " : ", ") : ""}<code>{short(b.tool)}</code> ({n(b.tools)})</span>)}: a sign-in callback, a sign-in and a health check.</p> : null}
        </Fact>

        <Fact id="islands" big={n(d.islands.islands)} unit={`of ${n(d.islands.servers)}`}
          title="servers stand alone: none of their tools needs another server's tool"
          query={q.bridges} link={graph(d.bridges[0].tool)}
          side={
            <table className="eco-table">
              <caption>The tools other servers use most, and what they pass on</caption>
              <thead><tr><th scope="col">Tool</th><th scope="col" className="eco-r">Used by</th><th scope="col">Fills</th></tr></thead>
              <tbody>
                {d.bridges.map((b) => (
                  <tr key={b.tool}>
                    <th scope="row"><code>{b.tool}</code></th>
                    <td className="eco-r">{b.edges} tools, {b.servers} servers</td>
                    <td className="eco-fills">{b.fills.map((f, i) => <span key={f}>{i ? ", " : ""}<code>{f}</code></span>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          }>
          <p>The {n(d.islands.cross_edges)} steps between servers carry data: coordinates, a time, a file's text, a URL.
            {flaggedSteps ? ` ${flaggedSteps} more are left out: the checks flag them as validating a path, a file or a branch on another server.` : ""}{" "}
            On the official servers {n(big.islands.islands)} of {n(big.islands.servers)} stand alone.</p>
        </Fact>

      </div>
    </section>
  );
}
