// Why the graph has to act: the pre-registered A/B behind the headline (RESULTS "Guards and the environment graph on,
// graph removed"), next to the two earlier graph-removed runs whose edges were in find_tools' answer alone. Every
// number is RESULTS.md's, re-scored keyless by check.sh (eval/noedges_agent.py score, TG_TAG=guards).
import "./Acts.css";

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md";
export const GUARDS_AB = `${RESULTS}#guards-and-the-environment-graph-on-graph-removed-evalnoedges_agentpy-tg_tagguards-tg_guards1-prereg-guards-and-the-environment-graph-on-graph-removed`;
const NOEDGES = `${RESULTS}#graph-removed-the-same-search-no-edges-evalnoedges_agentpy-prereg-graph-removed-the-same-search-no-edges`;
const CHAIN = `${RESULTS}#sessions-in-a-chain-what-carries-from-one-session-to-the-next-evalchain_agentpy-run-3-prereg-sessions-in-a-chain`;
const NOEDGES2 = `${RESULTS}#graph-removed-second-run-after-the-no-match-fix-evalnoedges_agentpy-tg_tagnoedges2-prereg-graph-removed-second-run-after-the-no-match-fix`;

const STATS = [
  ["Tasks done", "46 vs 33", "of 48; gpt-oss 22 vs 12, qwen 24 vs 21"],
  ["Tool errors a run", "0.35 vs 1.58", "the agent's own calls"],
  ["Wrote into a missing folder", "2 vs 29", "runs of 48"],
  ["Prompt tokens a run", "25.1k vs 34.2k", "with the edges vs without"],
];

export default function Acts() {
  return (
    <section id="acts" className="section ac" aria-labelledby="ac-title">
      <div className="wrap">
        <h2 id="ac-title" className="ac-intro">Memory helps when it acts at the call</h2>
        <p className="ac-lead">
          Memory in the prompt leaves it to the model to use it. Toolgraph acts on it: before a call it runs the
          read-only step the graph says comes first, refuses a skipped required step or a write into a table the listing
          lacks, and reads back after a write. Below, the same code with every edge of the graph deleted: same search,
          same main-tool pick, same two open models.
        </p>
        <dl className="ac-stats" aria-label="Toolgraph with its edges vs the same code with every edge deleted, 96 runs">
          {STATS.map(([k, v, note]) => (
            <div key={k}><dt>{k}</dt><dd>{v}</dd><dd className="ac-note">{note}</dd></div>
          ))}
        </dl>
        <p className="ac-src">8 tasks on real MCP servers (web research, reports from a database, importing web data), 126
          tools, 2 models x 3 runs per arm; the rule was written before the run and met: <a href={GUARDS_AB}>guards A/B in
          RESULTS</a></p>
        <p className="ac-small">With the edges in <code>find_tools</code>' answer alone, the same comparison missed its
          rule twice (<a href={NOEDGES}>38 vs 29</a>, <a href={NOEDGES2}>41 vs 38</a> of 48). The environment line did
          not reach the model in the run above, so the credit goes to the edges the guards acted on.</p>
        <p className="ac-small">Across sessions, keeping what the last one did and saw cut repeated listings (81 vs 135) but
          did not raise how many later sessions finished (<a href={CHAIN}>64 vs 64 of 94</a>).</p>
      </div>
    </section>
  );
}
