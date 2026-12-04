// Where it works: the recorded real-server runs by domain, and the public benchmarks where the graph is what helps.
// Every number comes from /api/domains (eval/domains_eval.py, results/domains.json). See frontend/DESIGN.md.
import { useEffect, useState } from "react";
import { getJSON } from "../api.js";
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
const SEARCH = "Embedding search (10 nearest)"; // the flat arm: the 10 tools nearest the task
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const of = (c) => (c ? `${c.done} of ${c.runs}` : "-");
const share = (v) => (/^0\.\d+$/.test(v) ? `${Math.round(Number(v) * 100)}%` : v); // complete@10 0.633 -> 63%

function trapText(t) {
  if (!t) return "Search alone finished every run.";
  return `${cap(t.text)}${t.tools ? ` (${t.tools.join(", ")})` : ""}.`;
}

function trapMeta(t, flat) {
  if (!t) return null;
  const sd = flat.said_done;
  return `${t.runs} of ${t.failed} failed runs${sd && sd.claims_done ? `, said done in ${sd.claims_done}` : ""}`;
}

function Count({ c, label, strong }) {
  return (
    <td className={`dm-n${strong ? " dm-strong" : ""}`} data-label={label}>
      {of(c)}
      {c && c.incomplete > 0 && <span className="dm-inc">{c.incomplete} more incomplete</span>}
    </td>
  );
}

export default function Domains() {
  const [d, setD] = useState(null);
  useEffect(() => { getJSON("/api/domains").then(setD).catch(() => {}); }, []);
  if (!d) return null;
  const arms = d.arms;
  const lt = d.benchmarks.find((b) => b.benchmark === "ToolLinkOS");
  const others = d.benchmarks.filter((b) => !b.benchmark.startsWith("ToolLinkOS"));
  const left = d.benchmarks_excluded.map((b) => b.benchmark);

  return (
    <section id="domains" className="section domains" aria-labelledby="domains-title">
      <div className="wrap">
        <div className="dm-head">
          <h2 id="domains-title">Where it works</h2>
          <p>The same recorded runs, split by the servers each task needs. Counted after the fact, no new runs.{" "}
            <a href={BLOB + d.results}>How the split was made</a></p>
        </div>

        <table className="dm-table">
          <thead>
            <tr>
              <th scope="col">Kind of task</th>
              <th scope="col">What goes wrong with search alone</th>
              <th scope="col" className="dm-n">{SEARCH}</th>
              <th scope="col" className="dm-n">{arms.toolgraph}</th>
            </tr>
          </thead>
          <tbody>
            {d.domains.map((r) => {
              const tg = r.toolgraph_trap && r.toolgraph_trap.failed >= 3 ? r.toolgraph_trap : null;
              return (
                <tr key={r.domain}>
                  <th scope="row">
                    <span className="dm-name">{r.name}</span>
                    <span className={`dm-verdict dm-v-${r.verdict.replace(/\W+/g, "-")}`}>{VERDICT[r.verdict] || r.verdict}</span>
                  </th>
                  <td className="dm-trap">
                    {trapText(r.trap)}
                    {r.trap && <span className="dm-meta"> {trapMeta(r.trap, r.arms.flat)}</span>}
                    {tg && <span className="dm-meta">Toolgraph's own misses: {tg.text} ({tg.runs} of {tg.failed})</span>}
                  </td>
                  <Count c={r.arms.flat} label={SEARCH} />
                  <Count c={r.arms.toolgraph} label={arms.toolgraph} strong />
                </tr>
              );
            })}
          </tbody>
        </table>
        {d.all_tools && (
          <p className="dm-left">
            {d.all_tools.text}; see <a href="#numbers">Numbers</a> and <a href={BLOB + d.all_tools.link}>RESULTS</a>.
          </p>
        )}

        <div className="dm-bench">
          <h3>On public benchmarks, where the graph is what helps</h3>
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
        </div>
      </div>
    </section>
  );
}
