// Where it works: the recorded real-server runs by kind of work, catalog size against loading every tool, Neo4j's
// servers and MCPMark against loading every tool, and the public benchmarks where the graph is what helps. Every number comes from /api/domains (eval/domains_eval.py,
// results/domains.json); the headline is counted from its per-domain verdicts. See frontend/DESIGN.md.
import { useEffect, useState } from "react";
import { getJSON } from "../api.js";
import { Fold } from "../layout.jsx";
import "./Domains.css";

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";

// The verdicts of data/domains-map.json's fixed rule, in plain words
const VERDICT = {
  "Toolgraph ahead": "Toolgraph ahead of search",
  "search alone is enough": "Search alone already finishes",
  "not solved": "No arm finishes most runs",
  mixed: "No clear difference",
  "too few runs": "Too few runs to say",
};
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const rate = (c) => (c && c.runs ? c.done / c.runs : 0);
const share = (v) => (/^0\.\d+$/.test(v) ? `${Math.round(Number(v) * 100)}%` : v); // complete@10 0.633 -> 63%
const MODEL = (m) => m.replace(/-\d+b\b.*$/, ""); // gpt-oss-120b -> gpt-oss, qwen3.6-35b-a3b -> qwen3.6
const num = (n) => (n === 0 ? "none" : String(n));
const kinds = (n) => ["no", "one", "two", "three", "four", "five"][n] ?? String(n);
const tokens = (t) => (t >= 50000 ? `${Math.round(t / 1000)}k` : `${(t / 1000).toFixed(1)}k`);

function trapText(t) {
  if (!t) return "Search alone finished every run.";
  return `${cap(t.text)}${t.tools ? ` (${t.tools.join(", ")})` : ""}.`;
}

function trapMeta(r) {
  const t = r.trap, sd = r.arms.flat.said_done, inc = r.arms.flat.incomplete;
  const out = [];
  if (t) out.push(`${t.runs} of ${t.failed} failed runs${sd && sd.claims_done ? `, said done in ${sd.claims_done}` : ""}`);
  if (inc) out.push(`${inc} search runs incomplete`);
  return out.join("; ");
}

// two thin bars on one scale (runs done of runs recorded): search alone, then Toolgraph
function Bars({ r }) {
  const f = r.arms.flat, t = r.arms.toolgraph;
  const bar = (name, c, cls) => (
    <div className={`dm-bar ${cls}`}>
      <span className="dm-bar-k">{name}</span>
      <span className="dm-track"><i style={{ width: `${rate(c) * 100}%` }} /></span>
      <span className="dm-bar-n"><b>{c.done}</b> of {c.runs}</span>
    </div>
  );
  return (
    <div className="dm-bars" role="img" aria-label={`Runs done: search alone ${f.done} of ${f.runs}, Toolgraph ${t.done} of ${t.runs}`}>
      {bar("Search", f, "is-flat")}
      {bar("Toolgraph", t, "is-tg")}
    </div>
  );
}

// a domain's recorded pair, replayed in the demo above (Demo.jsx listens for "toolgraph:replay", as for the scoreboard)
function replay(r) {
  const p = r.replay;
  window.dispatchEvent(new CustomEvent("toolgraph:replay", { detail: {
    set: p.set, model: p.model, line: p.line, pair: p.pair, rep: p.rep, arm: "flat", source: "where it works",
    label: `${r.name}, ${MODEL(p.model)}, run ${p.rep + 1}`,
  } }));
  const frame = document.querySelector("#demo .demo-frame") ?? document.getElementById("demo");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (frame) window.scrollTo({ top: frame.getBoundingClientRect().top + window.scrollY - 76, behavior: reduce ? "auto" : "smooth" });
}

// the all-tools arm in one muted line: the earlier domains as RESULTS says it, the new ones counted
function AllTools({ a }) {
  const n = a.new, all = n.arms.all, tg = n.arms.toolgraph, m = n.all_misses;
  const same = Object.keys(all.models).filter((k) => all.models[k].done === tg.models[k].done && all.models[k].runs === tg.models[k].runs);
  return (
    <p className="dm-left dm-all">
      {a.text}. On the {kinds(n.domains.length)} new kinds ({n.domains.map((x) => x.toLowerCase()).join(", ")}) all tools
      finished {all.done} of {all.runs}, Toolgraph {tg.done} of {tg.runs}
      {same.map((k) => `; ${MODEL(k)} ${all.models[k].done} of ${all.models[k].runs} both ways`).join("")}.{" "}
      {m.called_sqlite_query > 0 && <>{m.called_sqlite_query} of the {m.runs} all-tools misses were {m.models.map(MODEL).join(" and ")} calling{" "}
        <code>sqlite.query</code>, a tool the server doesn't have.{" "}</>}
      <a href={BLOB + n.link}>New domains in RESULTS</a>
    </p>
  );
}

// catalog size: done and prompt tokens a run, all tools in the prompt against Toolgraph, bars on one token scale
function CatalogSize({ c }) {
  const max = Math.max(...c.sizes.map((z) => z.all.tokens));
  const big = c.sizes.at(-1);
  const cell = (x, cls) => (
    <td className={cls}>
      <span className="dm-cs-done"><b>{x.done}</b> of {x.runs}{x.incomplete ? <span className="dm-inc"> ({x.incomplete} incomplete)</span> : null}</span>
      <span className="dm-cs-tok">{tokens(x.tokens)} tokens</span>
      <span className="dm-track" aria-hidden="true"><i style={{ width: `${Math.max(0.6, (x.tokens / max) * 100)}%` }} /></span>
    </td>
  );
  const tg = c.sizes.map((z) => z.toolgraph.tokens);
  return (
    <div className="dm-cs">
      <h3>Against loading every tool, as the catalog grows</h3>
      <p className="dm-cs-msg">
        Loading every tool did not fail as the catalog grew; it got {Math.round(c.cost_ratio)}x more expensive than
        Toolgraph at {big.tools} tools. Toolgraph stayed at {tokens(Math.min(...tg))} to {tokens(Math.max(...tg))} prompt
        tokens a run.
      </p>
      <table className="dm-cs-table">
        <caption className="sr-only">Runs done and prompt tokens a run, by the number of tools in the catalog</caption>
        <thead>
          <tr><th scope="col">Tools</th><th scope="col">All tools in the prompt</th><th scope="col">Toolgraph</th></tr>
        </thead>
        <tbody>
          {c.sizes.map((z) => (
            <tr key={z.tools}>
              <th scope="row">{z.tools}</th>
              {cell(z.all, "is-all")}
              {cell(z.toolgraph, "is-tg")}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="dm-left">
        The bar set before the run, Toolgraph at least {c.bar.need} runs ahead at {big.tools} tools, was missed:{" "}
        {big.toolgraph.done} against {big.all.done}. The 8 held-out tasks, two models, three runs each; every size
        is this test's own run, so the {c.sizes[0].tools}-tool row is not the held-out headline run.{" "}
        <a href={BLOB + c.link}>Catalog size in RESULTS</a>
      </p>
    </div>
  );
}

// beyond the 126-tool sets: Neo4j's MCP servers (three runs) and MCPMark, all tools against Toolgraph, from the logs
function Beyond({ rows }) {
  const by = Object.fromEntries(rows.map((r) => [r.key, r]));
  const v2 = by.neo4j3, mm = by.mcpmark;
  const lost = rows.filter((r) => r.key.startsWith("neo4j") && r !== v2 && r.arms.toolgraph.done < r.arms.all.done).length;
  const ms = Object.keys(v2.arms.all.models);
  const diff = ms.filter((m) => v2.arms.toolgraph.models[m].done !== v2.arms.all.models[m].done);
  const same = ms.filter((m) => !diff.includes(m));
  const f = (x) => (
    <>
      <b>{x.done}</b> of {x.runs}
      <span className="dm-meta">{tokens(x.tokens)} tokens{x.incomplete ? `, ${x.incomplete} incomplete` : ""}</span>
    </>
  );
  return (
    <div className="dm-bx">
      <h3>Against loading every tool, on Neo4j's servers and an outside benchmark</h3>
      <p className="dm-cs-msg">
        On Neo4j's own MCP servers the first {kinds(lost)} runs lost to loading every tool. After a second fix to how the
        graph is built, on 8 new tasks Toolgraph finished {v2.arms.toolgraph.done} of {v2.arms.toolgraph.runs} against{" "}
        {v2.arms.all.done}, at {Math.round(v2.arms.all.tokens / v2.arms.toolgraph.tokens)}x fewer prompt tokens, with
        a model picking the server (it needs a key)
        {diff.length === 1 && <>; the edge is one model's
          ({MODEL(diff[0])} {v2.arms.toolgraph.models[diff[0]].done} against {v2.arms.all.models[diff[0]].done}
          {same.map((m) => `, ${MODEL(m)} ${v2.arms.all.models[m].done} both ways`).join("")})</>}.
        On MCPMark, whose tasks and checks others wrote, Toolgraph passed {mm.arms.toolgraph.done === mm.arms.all.done ? "as many runs as" : `${mm.arms.toolgraph.done} runs against ${mm.arms.all.done} for`} loading
        every tool and {mm.arms.toolgraph.done - mm.arms.flat.done} more than search, at{" "}
        {Math.round((1 - mm.arms.toolgraph.tokens / mm.arms.all.tokens) * 100)}% fewer prompt tokens on average (the
        mean of the runs): one run per task and model, a small margin.
      </p>
      <Fold bare className="dm-bx-fold" summary={<span>Each run set, done and prompt tokens a run</span>}>
      <table className="dm-table dm-table-bx">
        <thead>
          <tr>
            <th scope="col">Tasks</th>
            <th scope="col" className="dm-n">10 nearest tools</th>
            <th scope="col" className="dm-n">All tools in the prompt</th>
            <th scope="col" className="dm-n">Toolgraph</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row">
                <span className="dm-name"><a href={BLOB + r.link}>{r.title}</a></span>
                <span className="dm-meta">{r.tasks}, {r.tools} tools</span>
              </th>
              <td className="dm-n" data-label="10 nearest tools">{f(r.arms.flat)}</td>
              <td className="dm-n" data-label="All tools in the prompt">{f(r.arms.all)}</td>
              <td className="dm-n dm-strong" data-label="Toolgraph">{f(r.arms.toolgraph)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </Fold>
      <p className="dm-left">
        Two models; three runs a task on Neo4j's servers, one on MCPMark, passing only when MCPMark's own check does. On
        MCPMark the model also called tools directly, not through Toolgraph, in {mm.direct.runs} of {mm.direct.of} runs;
        this harness ran them, a strict host would refuse them.
      </p>
    </div>
  );
}

// where Toolgraph falls short, as README's "Where it falls short" (numbers checked against RESULTS.md); AppWorld and BFCL
// are not in /api/domains, so their counts are RESULTS' bold lines, quoted; Neo4j's first runs are counted from the logs
const APPWORLD = "RESULTS.md#appworld-stage-2-457-apis-multi-app-tasks-appworlds-own-agent-setup-and-evaluator-evalappworld_agentpy-prereg-appworld-stage-2";
const BFCL = "RESULTS.md#bfcl-multi-turn-base-an-external-benchmark-its-simulators-its-checker-evalbfcl_agentpy-prereg-bfcl-multi-turn-base-an-external-benchmark-its-simulators-and-its-checker";

function Short({ beyond }) {
  const lost = (beyond || []).filter((r) => r.key.startsWith("neo4j") && r.arms.toolgraph.done < r.arms.all.done);
  const and = (xs) => xs.join(" and ");
  return (
    <p className="dm-short">
      Where it falls short: <a href={BLOB + APPWORLD}>AppWorld end to end</a>, 57 of 120 tasks against 70 for AppWorld's
      own predictor setup; <a href={BLOB + BFCL}>BFCL multi-turn</a>, 66 of 300 against 136 for the 10
      nearest tools (183 for every tool){lost.length > 0 && <>; and the first {kinds(lost.length)} runs on <a href={BLOB + lost[0].link}>Neo4j's servers</a>,{" "}
        {and(lost.map((r) => r.arms.toolgraph.done))} of {lost[0].arms.toolgraph.runs} against{" "}
        {and(lost.map((r) => r.arms.all.done))} with every tool in the prompt</>}.
    </p>
  );
}

export default function Domains() {
  const [d, setD] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { getJSON("/api/domains").then(setD).catch(() => setFailed(true)); }, []);
  if (failed) {
    return (
      <section id="domains" className="section domains" aria-labelledby="domains-title">
        <div className="wrap">
          <h2 id="domains-title">Where it works</h2>
          <p className="dm-fail" role="status">The results by kind of work could not be loaded.</p>
        </div>
      </section>
    );
  }
  if (!d) return null;
  const rows = d.domains.filter((r) => r.arms.flat && r.arms.toolgraph);
  const ahead = rows.filter((r) => r.verdict === "Toolgraph ahead").length;
  const behind = rows.filter((r) => rate(r.arms.toolgraph) < rate(r.arms.flat)).length;
  const tasks = rows.reduce((n, r) => n + r.tasks.length, 0);
  const lt = d.benchmarks.find((b) => b.benchmark === "ToolLinkOS");
  const others = d.benchmarks.filter((b) => !b.benchmark.startsWith("ToolLinkOS"));
  const left = d.benchmarks_excluded.map((b) => b.benchmark);

  return (
    <section id="domains" className="section domains" aria-labelledby="domains-title">
      <div className="wrap">
        <div className="dm-head">
          <h2 id="domains-title">Ahead of search in {ahead} of {rows.length} kinds of work, behind in {num(behind)}</h2>
          <div>
            <p>{tasks} tasks on real MCP servers, split by the servers each task needs; two models, three runs each, checked
              on the servers afterwards. Counted after the fact, no new runs. <a href={BLOB + d.results}>How the split was made</a></p>
            <Short beyond={d.beyond} />
          </div>
        </div>

        <ul className="dm-rows" aria-label="Kinds of work">
          <li className="dm-row dm-row-head" aria-hidden="true">
            <span>Kind of work</span><span>Runs done</span><span>What goes wrong with search alone</span><span />
          </li>
          {rows.map((r) => {
            const tg = r.toolgraph_trap && r.toolgraph_trap.failed >= 3 ? r.toolgraph_trap : null;
            const meta = trapMeta(r);
            return (
              <li key={r.domain} className="dm-row">
                <div className="dm-kind">
                  <span className="dm-name">{r.name}</span>
                  <span className={`dm-verdict dm-v-${r.verdict.replace(/\W+/g, "-")}`}>{VERDICT[r.verdict] || r.verdict}</span>
                </div>
                <Bars r={r} />
                <p className="dm-trap">
                  {trapText(r.trap)}
                  {meta && <span className="dm-meta"> {meta}.</span>}
                  {tg && <span className="dm-meta"> Toolgraph's own misses: {tg.text} ({tg.runs} of {tg.failed}).</span>}
                </p>
                {r.replay && (
                  <button type="button" className="dm-play" onClick={() => replay(r)}
                          aria-label={`Replay a ${r.name.toLowerCase()} run in the demo: search alone, then Toolgraph`}>
                    <svg width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 1.5v9l8-4.5z" fill="currentColor" /></svg>
                    Replay
                  </button>
                )}
              </li>
            );
          })}
        </ul>
        {d.all_tools?.new && <AllTools a={d.all_tools} />}

        {d.catalog_size && <CatalogSize c={d.catalog_size} />}

        {d.beyond?.length > 0 && <Beyond rows={d.beyond} />}

        <Fold className="dm-bench" summary={<h3>On public benchmarks, where the graph is what helps</h3>}>
          <table className="dm-table dm-table-b">
            <thead>
              <tr>
                <th scope="col">Benchmark</th>
                <th scope="col">What the request leaves out</th>
                <th scope="col" className="dm-n">Embedding search</th>
                <th scope="col" className="dm-n">Toolgraph</th>
              </tr>
            </thead>
            <tbody>
              {[lt, ...others].filter(Boolean).map((b) => (
                <tr key={b.benchmark}>
                  <th scope="row">
                    <span className="dm-name">{b.domain}</span>
                    <span className="dm-verdict"><a href={BLOB + b.link}>{b.benchmark}</a></span>
                  </th>
                  <td className="dm-trap">
                    {cap(b.trap)}.
                    <span className="dm-meta">
                      {cap(b.plain)}
                      {b.toolgraph_best ? `; ${b.toolgraph_best} ${b.best_note}` : ""}
                      {b.small ? `, ${b.small}` : ""}.
                    </span>
                  </td>
                  <td className="dm-n" data-label="Embedding search">{share(b.embedding)}</td>
                  <td className="dm-n dm-strong" data-label="Toolgraph">{share(b.toolgraph)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="dm-left">
            Left out: {left.join(", ")}. There the gain came from splitting the request into its actions, not from the
            graph, or the graph made results worse. <a href={BLOB + d.results}>Why each was left out</a>
          </p>
        </Fold>
      </div>
    </section>
  );
}
