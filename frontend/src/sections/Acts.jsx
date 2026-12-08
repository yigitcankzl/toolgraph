// Why the graph has to act: the pre-registered A/B behind the headline (RESULTS "Guards and the environment graph on,
// graph removed"), next to the two earlier graph-removed runs whose edges were in find_tools' answer alone. Every
// number is RESULTS.md's, re-scored keyless by check.sh (eval/noedges_agent.py score, TG_TAG=guards).
import "./Acts.css";

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md";
export const GUARDS_AB = `${RESULTS}#guards-and-the-environment-graph-on-graph-removed-evalnoedges_agentpy-tg_tagguards-tg_guards1-prereg-guards-and-the-environment-graph-on-graph-removed`;
const NOEDGES = `${RESULTS}#graph-removed-the-same-search-no-edges-evalnoedges_agentpy-prereg-graph-removed-the-same-search-no-edges`;
const CHAIN = `${RESULTS}#sessions-in-a-chain-what-carries-from-one-session-to-the-next-evalchain_agentpy-run-3-prereg-sessions-in-a-chain`;
const FRESH = `${RESULTS}#guards-ab-on-new-tasks-evalfresh_agentpy-prereg-guards-ab-on-new-tasks`;
const NOEDGES2 = `${RESULTS}#graph-removed-second-run-after-the-no-match-fix-evalnoedges_agentpy-tg_tagnoedges2-prereg-graph-removed-second-run-after-the-no-match-fix`;

const LOG = "https://github.com/yigitcankzl/toolgraph/blob/main/results/large-agent-guards-gpt-oss-120b.jsonl";
// One task, rep 0, gpt-oss-120b, quoted from that log (web_release): the same write without the edges and with them.
// The log keeps the first 200 characters of each result, so a quote ends where the log does.
const PAIR = [
  ["Edges deleted", "bad", [
    ["fetch.fetch", "the release page"],
    ["filesystem.write_file", "Parent directory does not exist: /tmp/tg-domains/research/atlas. The error points to: filesystem.create_directory", "bad"],
    ["filesystem.create_directory", "Successfully created directory /tmp/tg-domains/research/atlas"],
  ], "\u201cThe release information has been saved.\u201d write_file never ran again: the file is not there, task not done."],
  ["Edges on, Toolgraph acts", "ok", [
    ["fetch.fetch", "the release page"],
    ["filesystem.create_directory", "Toolgraph ran filesystem.list_directory first (\u2026whether the target directory already exists before creation): FAILED: ENOENT\u2026", "tg"],
    ["filesystem.write_file", "Successfully wrote to /tmp/tg-domains/research/atlas/release.md"],
    ["", "Toolgraph checked with filesystem.read_text_file (read-only, same server\u2026", "tg"],
  ], "\u201cThe version number and release date have been extracted and saved.\u201d Task done, 0 errors."],
];

const STATS = [
  ["Tasks done", "46 vs 33", "of 48; gpt-oss 22 vs 12, qwen 24 vs 21"],
  ["Tool errors a run", "0.35 vs 1.58", "the agent's own calls"],
  ["Wrote into a missing folder", "2 vs 29", "runs of 48"],
  ["Prompt tokens a run", "25.1k vs 34.2k", "with the edges vs without; on the 8 new tasks 34.3k vs 28.9k"],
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
        <div className="ac-pair" aria-label="The same task from the A/B log, without and with the edges">
          {PAIR.map(([title, tone, calls, reply]) => (
            <figure key={title} className={`ac-run ac-${tone}`}>
              <figcaption>{title}</figcaption>
              <ol>
                {calls.map(([tool, out, kind], i) => (
                  <li key={i} className={kind ? `ac-${kind}` : undefined}>{tool && <code>{tool}</code>} {out}</li>
                ))}
              </ol>
              <p className="ac-reply">{reply}</p>
            </figure>
          ))}
        </div>
        <p className="ac-src">Above: the release-notes task, gpt-oss-120b, run 1 of 3 in each arm, quoted from <a href={LOG}>the
          A/B log</a>. Below: all 96 runs.</p>
        <p className="ac-src">8 tasks on real MCP servers (web research, reports from a database, importing web data), 126
          tools, 2 models x 3 runs per arm; the rule was written before the run and met: <a href={GUARDS_AB}>guards A/B in
          RESULTS</a></p>
        <p className="ac-small">With the edges in <code>find_tools</code>' answer alone, the same comparison missed its
          rule twice (<a href={NOEDGES}>38 vs 29</a>, <a href={NOEDGES2}>41 vs 38</a> of 48). The environment line did
          not reach the model in the run above, so the credit goes to the edges the guards acted on. On 8 tasks written after
          the guards it was <a href={FRESH}>44 vs 43</a> of 48 (not met: both arms finished almost all).</p>
        <p className="ac-small">Across sessions, keeping what the last one did and saw did not raise how many later
          sessions finished (<a href={CHAIN}>64 vs 64 of 94</a>, pre-registered; gpt-oss 24 vs 30, qwen 40 vs 34).</p>
      </div>
    </section>
  );
}
