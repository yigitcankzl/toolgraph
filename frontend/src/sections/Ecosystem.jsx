// What the 1,003 real tools depend on: graph analytics in Cypher over large1k.rl, each fact with its query and the hand
// check. Every number comes from /api/ecosystem (eval/ecosystem.py, results/ecosystem.json). See frontend/DESIGN.md.
import { useEffect, useState } from "react";
import { getJSON, page } from "../api.js";
import "./Ecosystem.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";
const n = (x) => Number(x).toLocaleString("en-US");
const pct = (x) => `${Math.round(x * 100)}%`;
const graph = (tool) => page(`/explorer?store=large1k${tool ? `&tool=${encodeURIComponent(tool)}` : ""}`);
const short = (name) => name.slice(name.indexOf(".") + 1);
const server = (name) => name.slice(0, name.indexOf("."));
const VERDICT = { always: "Always needed", sometimes: "Only sometimes", no: "Not needed" };

const KEYWORDS = /\b(MATCH|OPTIONAL|WHERE|WITH|RETURN|ORDER|BY|DESC|LIMIT|UNWIND|IN|AND|OR|NOT|AS|CASE|WHEN|THEN|ELSE|END|DISTINCT|COUNT|IS|NULL)\b/;
const cypher = (src) => src.split(KEYWORDS).map((part, i) => (i % 2 ? <span key={i} className="eco-kw">{part}</span> : part));

function Fact({ id, big, unit, title, children, side, query, link, linkText = "See it in the graph" }) {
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
            <p className="eco-param"><code>$flagged</code>: the edges <code>contracts.py check --invariants</code> flags, left out.</p>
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

export default function Ecosystem() {
  const [d, setD] = useState(null);
  useEffect(() => { getJSON("/api/ecosystem").then(setD).catch(() => {}); }, []);
  if (!d) return null;
  const nf = d.need_first, big = d.large, h = d.handcheck, q = d.cypher;
  const [first, ...tied] = d.longest.chains;
  const src = Object.fromEntries(d.sources.map((s) => [s.source, s.edges]));
  const llm = d.sources.filter((s) => s.source.startsWith("llm:"));
  const flaggedSteps = d.flagged.by_invariant["cross-server-dataflow"] || 0;
  const strip = ["always", "sometimes", "no"].flatMap((v) => h.sample.filter((x) => x.verdict === v));

  return (
    <section id="ecosystem" className="section eco" aria-labelledby="eco-title">
      <div className="wrap">
        <div className="eco-head">
          <h2 id="eco-title">What {n(d.tools)} real MCP tools depend on</h2>
          <div>
            <p>The {n(d.tools)}-tool graph from {n(d.servers)} servers, asked in Cypher. An LLM wrote its steps from each
              tool's description and schema ({llm.map((s) => `${n(s.edges)} edges from ${s.source.slice(4)}`).join(", ")},
              {" "}{n(src.refine || 0)} from a refine pass), so this describes the map the builder made, not the servers themselves.</p>
            <p>The {n(d.flagged.edges)} steps the graph's own checks flag are left out, and {h.n} random steps were checked
              by hand. <a href={BLOB + "eval/ecosystem.py"}>The script</a></p>
          </div>
        </div>

        <Fact id="first" big={n(nf.need_first)} unit={`of ${n(nf.tools)}`}
          title="tools have another tool that must run before them"
          query={q.need_first} link={graph()} linkText="See the whole graph"
          side={<Depth rows={nf.by_steps} />}>
          <p>By the builder's map that is {pct(nf.share)}: nearly half the tools come with a step to run first, often a
            chain of them. On the {n(big.need_first.tools)} tools of the official servers it is {n(big.need_first.need_first)} ({pct(big.need_first.share)}).
            The hand check below says how many of those steps hold.</p>
        </Fact>

        <Fact id="chain" big={first.run_order.length} unit="tools in a row"
          title="The longest run of steps, in run order"
          query={q.longest} link={graph(first.run_order.at(-1))}
          side={<Chain chain={first} />}>
          <p>Before <code>{short(first.run_order.at(-1))}</code> can run, an agent calls {first.steps.length} other tools
            of <code>{server(first.run_order[0])}</code>, one after another. Each step shows the builder's reason and the hand check.</p>
          {tied.map((c) => (
            <p key={c.run_order.at(-1)} className="eco-small">Tied at {c.run_order.length}: <code>{c.run_order.map(short).join(", ")}</code> ({server(c.run_order[0])}).
              On the official servers the longest run is {big.longest_tools} tools.</p>
          ))}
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
          <p>{h.sometimes} more are needed only sometimes (first use, no tab open yet, an id the user does not know),
            and {h.no} not at all. Many of the builder's steps are status or sign-in checks: {n(d.checks.checks)} of
            the {n(d.checks.steps)} required steps, by the words of their reason. {h.checks_no === h.checks ? `All ${h.checks}` : `${h.checks_no} of the ${h.checks}`} such
            checks in the sample were not needed: the call itself reports a stopped service or a missing login.</p>
          <p className="eco-small">A small sample and one judge, reading descriptions, not running the tools. Read it as:
            the builder asks for more steps than the servers need.</p>
        </Fact>
      </div>
    </section>
  );
}
