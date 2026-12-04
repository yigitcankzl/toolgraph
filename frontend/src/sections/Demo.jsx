import { useEffect, useMemo, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import { Fold, NARROW, useMedia } from "../layout.jsx";
import "./Demo.css";

// Recorded agent runs, replayed: search alone first, then the same agent with Toolgraph.
// Nothing here is invented; every line, block and table comes from /api/coldopen or /api/runs.

const STEPS = ["Search alone", "What went wrong", "With Toolgraph"];
// the first side's name: search alone, or (a run opened from the scoreboard) every tool in the prompt
const sideA = (s) => (s.flat.arm === "all" ? "All tools" : "Search alone");

const LABELS = {
  cold: "Add a product to the shop",
  sqlite_update: "Change a price",
  sqlite_count: "Count products into a file",
  sqlite_stock: "Add a stock column",
  memory_from_db: "Copy products into memory",
  git_edit_commit: "Edit a file and commit it",
  git_changed: "List a commit's changed files",
  fs_copy_nested: "Copy a file into new folders",
  time_to_file: "Save London's time to a file",
};

const GLOSS = {
  find_tools: "asks Toolgraph what has to run first",
  list_tables: "looks at which tables exist",
  describe_table: "reads a table's columns",
  read_query: "reads from the database",
  write_query: "changes the database",
  create_table: "makes a new table",
  append_insight: "saves a note",
  query: "runs SQL on Postgres",
  edit_file: "edits a file",
  write_file: "writes a file",
  write_text_file: "writes a file",
  read_file: "reads a file",
  read_text_file: "reads a file",
  get_file_info: "reads a file's details",
  copy_file: "copies a file",
  create_directory: "makes a folder",
  list_directory: "lists a folder",
  list_directory_with_sizes: "lists a folder",
  list_allowed_directories: "checks which folders it may use",
  search_files: "searches for files",
  git_show: "shows a file or commit",
  git_log: "reads the commit history",
  git_diff: "compares two commits",
  git_diff_unstaged: "shows unstaged changes",
  git_status: "checks what changed",
  git_add: "stages a change",
  git_commit: "commits",
  git_branch: "lists branches",
  git_checkout: "switches branch",
  push_files: "pushes files to GitHub",
  create_or_update_file: "edits a file on GitHub",
  search_nodes: "searches the knowledge graph",
  read_graph: "reads the knowledge graph",
  create_entities: "adds entities to the knowledge graph",
  get_current_time: "reads the current time",
};

const ERROR = /^(Error|Database error|unknown server|EISDIR|ENOENT)/;
const failed = (c) => c.error === true || c.error === "True" || ERROR.test(String(c.result ?? "").trim());
const plain = (s) => String(s ?? "").replace(/git repo \/tmp\/tg-large\/repo/g, "git repo").replace(/\/tmp\/tg-large\//g, "");
const tidy = (s) => plain(s).replace(/```\w*|\*\*|`/g, "").replace(/\s+/g, " ").trim();

function gloss(c) {
  if (/^(unknown server|Toolgraph: not called)/.test(String(c.result))) return "a tool that isn't there";
  return GLOSS[short(c.tool)] ?? short(c.tool).replace(/_/g, " ");
}

// One short line per call: the error if it failed, else its main argument, else its result.
function detail(c) {
  const r = String(c.result ?? "").trim();
  if (failed(c)) return { text: tidy(r) };
  if (c.tool === "find_tools") {
    // results are cut at 200 characters, so read the names that survived instead of parsing JSON
    const names = [...r.matchAll(/"name":\s*"([^"]+)"/g)].map((m) => short(m[1]));
    return names.length ? { label: "returns", text: names.join(", ") + (r.endsWith("]") ? "" : ", …") }
                        : { label: "returns", text: "nothing" };
  }
  const a = c.arguments || {};
  const arg = a.query ?? a.sql ?? a.command ?? (Array.isArray(a.cmd) ? a.cmd.at(-1) : undefined)
    ?? (a.source && `${a.source}, ${a.destination}`) ?? a.path ?? (a.files && [].concat(a.files).join(", ")) ?? a.message ?? a.timezone ?? a.table_name ?? a.revision;
  if (arg != null) return { text: tidy(arg) };
  return { text: tidy(Object.keys(a).length ? JSON.stringify(a) : r) };
}

function pair(entry, key) {
  const runs = entry.runs.filter((r) => r.scenario === key);
  const flat = runs.filter((r) => r.arm === "flat");
  const tg = runs.filter((r) => r.arm === "toolgraph");
  const pairs = flat.map((f) => [f, tg.find((t) => t.model === f.model && t.rep === f.rep)]).filter((p) => p[1]);
  const [f, t] = pairs.find(([a, b]) => a.done !== b.done) || pairs.find(([a]) => a.rep === 0) || pairs[0];
  const done = (rs) => rs.filter((r) => r.done).length;
  return {
    key, label: LABELS[key] ?? tidy(entry.tasks[key]), request: tidy(entry.tasks[key]), flat: f, tg: t,
    model: f.model, run: `run ${f.rep + 1} of ${Math.max(...flat.filter((r) => r.model === f.model).map((r) => r.rep)) + 1}`,
    tally: `Across all ${flat.length} recorded runs of this task: search alone ${done(flat)} done, Toolgraph ${done(tg)} done.`,
  };
}

function scenarios(cold, all) {
  const list = [];
  if (cold) {
    const { flat, toolgraph } = cold.runs;
    list.push({ key: "cold", label: LABELS.cold, request: flat.request, flat, tg: toolgraph, model: flat.model, graph: cold.graph,
                tally: "One recorded run of each, the opening example." });
  }
  const held = all?.find((e) => e.id === "held-out");
  if (held) Object.keys(held.tasks).forEach((k) => list.push(pair(held, k)));
  return list;
}

// Cold open: a call that touched a table the shop never had gets a note naming the shop's real table.
function offTable(s, c) {
  const fresh = newTables(s).find((t) => new RegExp(`\\b${t}\\b`).test(c.arguments?.query ?? ""));
  if (!fresh) return null;
  const real = Object.entries(s.tg["shop.db"]).find(([, rows]) => rows.some((r) => r.includes("Graph Mug")))?.[0];
  return real ? `but the shop's table is ${real}` : `on a new table, ${fresh}`;
}

// Cold open only: which tables the search-alone run created that the shop never had.
function newTables(s) {
  if (s.key !== "cold") return [];
  const before = Object.keys(s.tg["shop.db"]);
  return Object.keys(s.flat["shop.db"]).filter((t) => !before.includes(t) && !t.startsWith("sqlite_"));
}

export default function Demo() {
  const [list, setList] = useState(null);
  const [failedLoad, setFailedLoad] = useState(false);
  const [key, setKey] = useState("cold");
  const [t, setT] = useState(0); // opens unresolved: Play reveals what each agent did and what the database holds
  const [playing, setPlaying] = useState(false);
  const [mark, setMark] = useState(null); // the step last clicked, to scroll the log to it
  const narrow = useMedia(NARROW); // a phone: the two panels become two tabs
  const [pane, setPane] = useState("log");
  const logRef = useRef(null);
  const runsRef = useRef(null); // /api/runs, for runs the scoreboard opens

  useEffect(() => {
    Promise.allSettled([getJSON("/api/coldopen"), getJSON("/api/runs")]).then(([c, r]) => {
      runsRef.current = r.value;
      const l = scenarios(c.value, r.value);
      l.length ? setList(l) : setFailedLoad(true);
      if (l.length && l[0].key !== "cold") setKey(l[0].key);
    });
  }, []);

  const s = list?.find((x) => x.key === key);
  const nf = s?.flat.calls.length ?? 0;
  const nt = s?.tg.calls.length ?? 0;
  const end = nf + nt + 2;
  const now = Math.min(t, end);
  const step = now <= nf ? 0 : now === nf + 1 ? 1 : 2;
  const stepEnd = [nf, nf + 1, end];

  useEffect(() => {
    if (!playing) return;
    if (now >= end) { if (narrow) setPane("time"); return setPlaying(false); } // a phone: the end shows the outcome tab
    const ms = now === 0 ? 300 : now === nf ? 900 : now === nf + 1 ? 3400 : 650;
    const id = setTimeout(() => setT(now + 1), ms);
    return () => clearTimeout(id);
  }, [playing, now, end, nf, narrow]);

  // keep the newest line in view while playing; after a step click, show that step's lines
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    if (playing) { log.scrollTop = log.scrollHeight; return; }
    const at = mark ? log.querySelector(`[data-step="${mark}"]`) : null;
    // step 2: end on its verdict, so the failed lines above stay in view; step 3: start at its first line
    log.scrollTop = !at ? 0 : mark === 1 ? at.offsetTop + at.offsetHeight - log.clientHeight + 14 : at.offsetTop + 1;
  }, [now, playing, mark]);

  const play = () => { if (now >= end) setT(0); setPlaying(!playing || now >= end); };
  const restart = () => { setT(0); setPlaying(true); setMark(null); setPane("log"); };
  const choose = (k) => { setKey(k); restart(); };
  // a phone, the opening example: what went wrong is on the graph, in the timeline tab
  const jump = (i) => { setT(stepEnd[i]); setPlaying(false); setMark(i); if (narrow && i === 1 && s?.graph) setPane("time"); };

  // Scoreboard.jsx and Domains.jsx (detail.source names it): a cell's run, played next to its pair (Toolgraph's run of the same model and repeat, or for a
  // Toolgraph run, search alone's); a Toolgraph run starts where its own side begins.
  const selectRef = useRef(null);
  useEffect(() => {
    const open = ({ detail: d }) => {
      const entry = runsRef.current?.find((e) => e.id === d.set);
      const mine = entry?.runs.filter((r) => r.model === d.model) ?? [];
      const x = mine[d.line], p = d.pair == null ? null : mine[d.pair];
      if (!x || !p) return;
      const [a, b] = x.arm === "toolgraph" ? [p, x] : [x, p];
      const from = d.source ?? "the scoreboard";
      const item = { key: "sb", label: d.label, from, request: tidy(entry.tasks[x.scenario]), flat: a, tg: b, model: x.model,
                     run: `run ${d.rep + 1}`, tally: `Opened from ${from}, next to the same model's run ${d.rep + 1} ${x.arm === "toolgraph" ? "with search alone" : "with Toolgraph"}.` };
      setList((l) => [...l.filter((i) => i.key !== "sb"), item]);
      setKey("sb"); setMark(null); setPane("log");
      setT(x.arm === "toolgraph" ? a.calls.length + 2 : 0); setPlaying(true);
      selectRef.current?.focus({ preventScroll: true });
    };
    window.addEventListener("toolgraph:replay", open);
    return () => window.removeEventListener("toolgraph:replay", open);
  }, []);

  return (
    <section id="demo" className="section demo">
      <div className="wrap">
        <div className="demo-intro">
          <h2>The agent says “added”. Was it?</h2>
          <p className="lead">
            Same model, same request, real MCP servers, recorded and replayed: first with the 10 nearest tools from
            search, then with Toolgraph.
          </p>
        </div>

        <div className="demo-frame">
          {!s ? (
            <p className="demo-wait">{failedLoad ? "The recorded runs could not be loaded." : "Loading the recorded runs."}</p>
          ) : (
            <>
              <div className="demo-bar">
                <label className="demo-select">
                  <span className="sr-only">Scenario</span>
                  <select ref={selectRef} value={key} onChange={(e) => choose(e.target.value)}>
                    {list[0].key === "cold" && <option value="cold">{LABELS.cold}</option>}
                    <optgroup label="The 8 held-out tasks">
                      {list.filter((x) => x.key !== "cold" && x.key !== "sb").map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
                    </optgroup>
                    {list.some((x) => x.key === "sb") && (
                      <optgroup label={`From ${list.find((x) => x.key === "sb").from}`}><option value="sb">{list.find((x) => x.key === "sb").label}</option></optgroup>
                    )}
                  </select>
                </label>
                <ol className="demo-steps">
                  {STEPS.map((name, i) => (
                    <li key={name}>
                      <button type="button" onClick={() => jump(i)} aria-current={step === i ? "step" : undefined}
                              className={step === i ? "is-now" : step > i || now >= end ? "is-done" : ""}>
                        <span className="num">{i + 1}</span>{i === 0 ? sideA(s) : name}
                      </button>
                    </li>
                  ))}
                </ol>
                <div className="demo-ctl">
                  <button type="button" className="btn btn-primary" onClick={play}>
                    {playing ? <><PauseIcon />Pause</> : <><PlayIcon />Play</>}
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={restart}>Start over</button>
                </div>
              </div>
              <div className="demo-progress" aria-hidden="true"><span style={{ width: `${(now / end) * 100}%` }} /></div>

              <div className="demo-task">
                <p className="demo-request">“{s.request}”</p>
                <p className="demo-meta">
                  {s.tally} <span className="demo-model">Shown: <span className="mono">{s.model}</span>{s.run && `, ${s.run}`}</span>
                </p>
              </div>

              <div className="demo-caption"><p aria-live="polite">{caption(s, step, now >= end)}</p></div>

              {narrow && (
                <div className="demo-tabs" role="group" aria-label="Show">
                  {[["log", "What the agent did"], ["time", "Timeline and outcome"]].map(([k, name]) => (
                    <button key={k} type="button" aria-pressed={pane === k} onClick={() => setPane(k)}>{name}</button>
                  ))}
                </div>
              )}
              <div className="demo-body">
                <div className="panel demo-panel" hidden={narrow && pane !== "log"}>
                  <div className="panel-head">What the agent did</div>
                  <div className={`log demo-log${step === 1 ? " is-review" : ""}`} ref={logRef}>
                    <Lines s={s} now={now} nf={nf} end={end} />
                  </div>
                </div>
                <div className="panel demo-panel" hidden={narrow && pane !== "time"}>
                  <div className="panel-head">Timeline</div>
                  <div className="demo-time">
                    <Track name={sideA(s)} calls={s.flat.calls} shown={Math.min(now, nf)} odd={(c) => offTable(s, c)}
                           outcome={now > nf ? s.flat.done : null} review={step === 1} />
                    <Track name="Toolgraph" calls={s.tg.calls} shown={Math.max(0, Math.min(now - nf - 1, nt))}
                           outcome={now >= end ? s.tg.done : null} />
                    <p className="demo-legend">
                      <i className="ok" /> call worked <i className="bad" /> call failed
                      {newTables(s).length > 0 && now > nf && <><i className="odd" /> worked, on a made-up table</>}
                    </p>
                    {s.key === "cold" && <Shop s={s} now={now} nf={nf} end={end} />}
                    {s.graph && <MugGraph s={s} now={now} nf={nf} narrow={narrow} />}
                    <Reasons s={s} now={now} nf={nf} end={end} />
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
        <SaidDone />
      </div>
    </section>
  );
}

const BLOB = "https://github.com/yigitcankzl/toolgraph/blob/main/";
const SAID_DONE = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md#said-done-was-not-final-replies-of-the-recorded-real-server-runs-evalfalse_done_evalpy-prereg-said-done-was-not";
const cut = (s, n) => (s.length > n ? s.slice(0, s.lastIndexOf(" ", n)).replace(/[,.:;]$/, "") + " …" : s);

// /api/falsedone (eval/false_done_eval.py): runs the servers show not done, and whether the final reply said done.
// The line is the README's wording; the examples are the endpoint's, minus the cold open the replay above already shows.
function SaidDone() {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null); // /api/domains "verify": results/verify.json (eval/verify_agent.py), the opt-in verify step
  useEffect(() => { getJSON("/api/falsedone").then(setD).catch(() => {}); }, []);
  useEffect(() => { getJSON("/api/domains").then((x) => setV(x.verify)).catch(() => {}); }, []);
  const arm = (a) => d?.pooled.find((p) => p.arm === a);
  const flat = arm("flat"), tg = arm("toolgraph"), all = arm("all");
  if (!flat || !tg || !all) return null;
  const examples = d.examples.filter((e) => !e.key.startsWith("coldopen")).slice(0, 2);
  return (
    <div className="sd">
      <p className="sd-line">
        Given the 10 nearest tools, the agent told the user the task was done in <b>{flat.claims_done} of {flat.not_done}</b> runs
        the servers show were not done.
      </p>
      <p className="sd-sub">
        {flat.no_reply} of the {flat.not_done} ended with no reply. Runs the servers show not done: 10 nearest tools {flat.not_done} of {flat.runs}, Toolgraph {tg.not_done} of {tg.runs}, all tools in the prompt {all.not_done} of {all.runs}.{" "}
        <a href={SAID_DONE}>How the replies were judged</a>
      </p>
      {v && (
        <p className="sd-sub sd-verify">
          With the opt-in verify step (a <code>VERIFIED_BY</code> edge names the read that shows each change), agents
          with the 10 nearest tools said done when it was not in {v.flat.verify.claims_done} runs instead
          of {v.flat.base.claims_done}, and finished {v.flat.verify.done} instead of {v.flat.base.done} of {v.flat.verify.runs} on
          the first 8 tasks. With Toolgraph there was no gain (said done when not: {v.toolgraph.base.claims_done}, then{" "}
          {v.toolgraph.verify.claims_done}), so it is {v.default} by default. <a href={BLOB + v.link}>Verify before done</a>
        </p>
      )}
      <Fold bare className="sd-fold" summary={<span>Two of those replies, and what the servers showed</span>}>
      <ul className="sd-list">
        {examples.map((e) => (
          <li key={e.key}>
            <p className="sd-task">“{cut(tidy(e.task.replace(/(of|in) \/tmp\/tg-large\/repo\b/, "$1 the repo")), 120)}”</p>
            <p className="sd-said"><span>It replied</span>{cut(tidy(e.reply), 150)}</p>
            <p className="sd-real"><span>The servers showed</span>{tidy(e.check_false)}</p>
            <p className="sd-meta">
              <span className="mono">{e.model}</span>, 10 nearest tools, {e.calls.length} calls,{" "}
              {e.calls.filter((c) => c.failed).length} failed
            </p>
          </li>
        ))}
      </ul>
      </Fold>
    </div>
  );
}

function caption(s, step, finished) {
  const bad = (r) => r.calls.filter(failed).length;
  const who = s.flat.arm === "all" ? "the agent with every tool" : "search alone";
  if (step === 0) return s.flat.arm === "all" ? "Every tool of the catalog goes into the prompt. The agent calls them one by one."
    : "Embedding search hands the agent the 10 tools nearest to the request. It calls them one by one.";
  if (step === 1) {
    const fresh = newTables(s);
    const miss = skipped(s).map((e) => `${short(e.needs)} before ${short(e.tool)}`);
    if (fresh.length) return `No call failed, yet the mug went into a new table, ${fresh.join(", ")}. The shop's own table, items, is unchanged.`
      + (miss.length ? ` On the graph: it skipped ${miss.join(" and ")}, a step the store marks required.` : "");
    const k = bad(s.flat), n = s.flat.calls.length;
    if (s.flat.done) return k ? `${k} of ${n} calls failed, but ${who} still finished this one.` : `Nothing went wrong this time: ${who} finished the task.`;
    return k ? `${k} of ${n} calls failed, and the task was not done.` : "No call failed, but the agent stopped before the task was done.";
  }
  const k = bad(s.tg);
  const how = "The agent first asks Toolgraph what has to run first, then works through the steps in order.";
  if (!finished) return how;
  return `${how} ${k ? `${k} of ${s.tg.calls.length} calls failed. ` : ""}${s.tg.done ? "The task was done." : "This time the task was not done."}`;
}

function Lines({ s, now, nf, end }) {
  const flatShown = s.flat.calls.slice(0, Math.min(now, nf));
  const tgShown = s.tg.calls.slice(0, Math.max(0, Math.min(now - nf - 1, s.tg.calls.length)));
  return (
    <>
      <div className="log-head" data-step="0">{sideA(s)} <span>{s.flat.arm === "all" ? "every tool in the prompt" : "the 10 tools search found"}</span></div>
      {flatShown.map((c, i) => <Line key={i} n={i + 1} c={c} odd={now > nf ? offTable(s, c) : null} />)}
      {now > nf && <Verdict run={s.flat} step={1} />}
      {now > nf + 1 && <div className="log-head" data-step="2">With Toolgraph</div>}
      {tgShown.map((c, i) => <Line key={i} n={i + 1} c={c} />)}
      {now >= end && <Verdict run={s.tg} />}
      {now === 0 && <div className="log-idle">Press play to replay the run.</div>}
    </>
  );
}

function Line({ n, c, odd }) {
  const bad = failed(c);
  const d = detail(c);
  return (
    <div className={`log-line${bad ? " is-bad" : ""}${odd ? " is-odd" : ""}${c.tool === "find_tools" ? " is-ask" : ""}`}>
      <span className="log-n">{String(n).padStart(2, "0")}</span>
      <span className="log-what">
        <span className="log-tool">
          {c.tool.includes(".") && <span className="log-server">{c.tool.split(".")[0]}.</span>}{short(c.tool)}
        </span>
        <span className="log-gloss">{gloss(c)}{bad && <em> failed</em>}{odd && <em> {odd}</em>}</span>
      </span>
      <span className="log-detail" title={d.text}>{d.label && <span className="log-label">{d.label} </span>}{d.text}</span>
    </div>
  );
}

function Verdict({ run, step }) {
  const reply = tidy(run.reply);
  return (
    <div className="log-verdict" data-step={step}>
      {reply ? <blockquote><span>Its final reply</span>{reply}</blockquote> : <p className="log-quiet">No final reply.</p>}
      <p className={`log-outcome ${run.done ? "ok" : "bad"}`}>{run.done ? "Done" : "Not done"}, checked on the servers afterwards</p>
    </div>
  );
}

function Track({ name, calls, shown, outcome, review, odd = () => null }) {
  const bad = calls.filter(failed).length;
  const seen = calls.slice(0, shown).filter(failed).length;
  return (
    <div className={`track${review ? " is-review" : ""}${outcome != null ? " is-out" : ""}`}>
      <div className="track-name">
        {name}
        <span>{shown < calls.length ? `${shown} of ${calls.length}` : calls.length} calls{seen ? `, ${seen} failed` : ""}</span>
      </div>
      <div className="track-row">
        <ol className="track-blocks" aria-label={`${name}: ${calls.length} calls, ${bad} failed`}>
          {calls.map((c, i) => (
            <li key={i} title={`${i + 1}. ${short(c.tool)}${failed(c) ? " (failed)" : ""}`}
                className={i >= shown ? "wait" : failed(c) ? "bad" : odd(c) ? "ok odd" : "ok"} />
          ))}
        </ol>
        <span className={`badge${outcome == null ? " is-wait" : outcome ? " ok" : " bad"}`}>
          {outcome == null ? "Waiting" : outcome ? "Done" : "Not done"}
        </span>
      </div>
    </div>
  );
}

// Failed calls grouped by their error text, so the eye sees "10 of the same mistake" at once.
function Reasons({ s, now, nf, end }) {
  const group = (calls) => {
    const m = new Map();
    calls.filter(failed).forEach((c) => { const k = tidy(c.result).split(/, |\. |\n/)[0].slice(0, 64); m.set(k, (m.get(k) || 0) + 1); });
    return [...m].sort((a, b) => b[1] - a[1]);
  };
  const sides = [[sideA(s), group(s.flat.calls), now > nf], ["Toolgraph", group(s.tg.calls), now >= end]]
    .filter(([, g, ready]) => ready && g.length);
  if (!sides.length) return null;
  return (
    <div className="why">
      <h3 className="shop-title">Why calls failed</h3>
      {sides.map(([name, g]) => (
        <div key={name} className="why-side">
          <div className="shop-who">{name}</div>
          <ul>{g.map(([k, n]) => <li key={k}><span className="why-n">{n}</span><code>{k}</code></li>)}</ul>
        </div>
      ))}
    </div>
  );
}

function Shop({ s, now, nf, end }) {
  const fresh = newTables(s);
  const sides = [["Search alone", s.flat["shop.db"], now > nf], ["Toolgraph", s.tg["shop.db"], now >= end]];
  return (
    <div className="shop">
      <h3 className="shop-title">The shop database afterwards</h3>
      <div className="shop-sides">
        {sides.map(([name, db, ready]) => (
          <div key={name} className="shop-side">
            <div className="shop-who">{name}</div>
            {!ready ? <p className="log-quiet">Checked once the run ends.</p> :
              Object.entries(db).filter(([t, rows]) => rows.length && !t.startsWith("sqlite_")).map(([t, rows]) => {
                const mug = rows.some((r) => r.includes("Graph Mug"));
                const same = !mug && JSON.stringify(rows) === JSON.stringify(s.tg["shop.db"][t]?.filter((r) => !r.includes("Graph Mug")));
                return (
                  <table key={t} className="shop-table">
                    <caption><span className="mono">{t}</span>{fresh.includes(t) ? " new table" : same ? " unchanged, no mug" : ""}</caption>
                    <tbody>
                      {rows.map((r, i) => (
                        <tr key={i} className={r.includes("Graph Mug") ? (fresh.includes(t) ? "mug bad" : "mug") : ""}>
                          {r.map((v, j) => <td key={j}>{String(v)}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                );
              })}
          </div>
        ))}
      </div>
    </div>
  );
}

const PlayIcon = () => <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 1.5v9l8-4.5z" fill="currentColor" /></svg>;
const PauseIcon = () => <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 1.5h2.5v9H2.5zM7 1.5h2.5v9H7z" fill="currentColor" /></svg>;

// The opening example on the graph (/api/coldopen "graph"): the tools the two recorded runs called and the store's
// DEPENDS_ON edges between them, from stores/large.rl. Arrows point in run order (from the step that runs first).
// The required edge sqlite.create_table -> sqlite.list_tables (source "refine") was in large.rl before these runs were
// recorded (results/coldopen, 2026-12-04 03:53): it is in the store at 1ec5925 (2026-12-03 20:29) and 062d641, unchanged since.
const BEFORE = new Set(["sqlite.create_table>sqlite.list_tables"]);

// required edges search alone skipped: a call whose required step it had not called before
function skipped(s) {
  if (!s.graph) return [];
  const calls = s.flat.calls.map((c) => c.tool);
  return s.graph.edges.filter((e) => e.required && calls.some((t, i) => t === e.tool && !calls.slice(0, i).includes(e.needs)));
}

const LAYOUT = { wide: { w: 480, h: 200, x: 60, top: 48, bottom: 150 }, narrow: { w: 340, h: 204, x: 48, top: 48, bottom: 156 } };

// levels in run order: a tool sits one column right of the furthest tool it needs
function place(g, narrow) {
  const L = LAYOUT[narrow ? "narrow" : "wide"];
  const level = {};
  const lv = (t, seen = []) => level[t] ??= Math.max(0, ...g.edges.filter((e) => e.tool === t && !seen.includes(e.needs)).map((e) => lv(e.needs, [...seen, t]) + 1));
  g.tools.forEach((t) => lv(t));
  const last = Math.max(...Object.values(level));
  const pos = {};
  for (let k = 0; k <= last; k++) {
    const col = g.tools.filter((t) => level[t] === k);
    const x = L.x + (last ? (k * (L.w - 2 * L.x)) / last : 0);
    // two in a column: top and bottom; one: the top row in between (lines from the left pass under it), the middle at the end
    col.forEach((t, i) => { pos[t] = { x, y: col.length > 1 ? [L.top, L.bottom][i] ?? L.bottom : k === last ? (L.top + L.bottom) / 2 : L.top }; });
  }
  return [L, pos];
}

// a line from a to b, cut short of both dots, and its arrowhead at b
function line(a, b, r = 13) {
  const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy), ux = dx / d, uy = dy / d;
  const x1 = a.x + ux * r, y1 = a.y + uy * r, x2 = b.x - ux * r, y2 = b.y - uy * r;
  const h = 6, head = `M${x2 - ux * h - uy * h * .7},${y2 - uy * h + ux * h * .7}L${x2},${y2}L${x2 - ux * h + uy * h * .7},${y2 - uy * h - ux * h * .7}`;
  return { d: `M${x1},${y1}L${x2},${y2}`, head };
}

function MugGraph({ s, now, nf, narrow }) {
  const g = s.graph;
  const [L, pos] = useMemo(() => place(g, narrow), [g, narrow]);
  const flatAll = s.flat.calls.map((c) => c.tool).filter((t) => pos[t]);
  const tgAll = s.tg.calls.map((c) => c.tool).filter((t) => pos[t]);
  const flatShown = s.flat.calls.slice(0, Math.min(now, nf)).map((c) => c.tool).filter((t) => pos[t]);
  const tgCalls = s.tg.calls.slice(0, Math.max(0, now - nf - 1));
  const tgShown = tgCalls.map((c) => c.tool).filter((t) => pos[t]);
  const review = now > nf, route = now > nf + 1;
  const skip = review ? skipped(s) : [];
  const asked = tgCalls.some((c) => c.tool === "find_tools");
  const num = (list, t) => list.indexOf(t) + 1; // the run's step that first called t
  // an edge is on a run's path when the run called the tool after the step it needs
  const on = (list, e) => list.includes(e.tool) && list.includes(e.needs) && list.indexOf(e.needs) < list.indexOf(e.tool);
  const isSkip = (e) => skip.includes(e);
  const kind = (e) => (e.required ? "must run first" : "optional");
  const label = `The ${g.tools.length} sqlite tools the two recorded runs called, of the server's ${g.server_tools}, and the store's edges between them: `
    + g.edges.map((e) => `${short(e.tool)} needs ${short(e.needs)} (${e.required ? "required" : "optional"})`).join(", ") + ". "
    + `Search alone called ${flatAll.map(short).join(", then ")}`
    + (skipped(s).length ? `, skipping ${skipped(s).map((e) => `${short(e.needs)} before ${short(e.tool)}`).join(" and ")}` : "") + ". "
    + `Toolgraph called ${tgAll.map(short).join(", then ")}.`;
  const tsep = (p) => (p.y < (L.top + L.bottom) / 2 - 1 ? -18 : 26); // labels above the top row, below the rest
  return (
    <div className={`mg${route ? " is-route" : ""}`}>
      <h3 className="shop-title">The recorded calls on the graph</h3>
      <svg viewBox={`0 0 ${L.w} ${L.h}`} className={narrow ? "is-narrow" : ""} role="img" aria-label={label}>
        {g.edges.map((e) => {
          const l = line(pos[e.needs], pos[e.tool]);
          const tg = on(tgShown, e), fl = on(flatShown, e), bad = isSkip(e);
          return (
            <g key={e.tool + e.needs} className={`mg-edge${e.required ? " req" : " opt"}${tg ? " tg" : fl ? " fl" : ""}${bad ? " skip" : ""}`}>
              <title>{`${short(e.tool)} needs ${short(e.needs)}, ${kind(e)}: ${e.reason}`}</title>
              <path className="mg-line" d={l.d} />
              <path className="mg-head" d={l.head} />
              {tg && <path className="mg-flow" d={l.d} pathLength="1" style={{ "--k": tgShown.indexOf(e.needs) }} />}
            </g>
          );
        })}
        {g.tools.map((t) => {
          const p = pos[t], k = num(tgShown, t), f = num(flatShown, t);
          const missed = skip.some((e) => e.needs === t) && !k;
          return (
            <g key={t} className={`mg-node${k ? " tg" : f ? " fl" : ""}${missed ? " missed" : ""}${route && f && !k ? " past" : ""}`}>
              {missed && <circle className="mg-ring" cx={p.x} cy={p.y} r="14" />}
              <circle className="mg-dot" cx={p.x} cy={p.y} r="10" />
              {(k || f) ? <text className="mg-num" x={p.x} y={p.y + 3.5} textAnchor="middle">{k || f}</text> : null}
              <text className="mg-name" x={p.x} y={p.y + tsep(p)} textAnchor="middle">{short(t)}</text>
              {missed && <text className="mg-skip" x={p.x} y={p.y + 30} textAnchor="middle">skipped</text>}
            </g>
          );
        })}
      </svg>
      <p className="mg-legend">
        <span><i className="l-req" />must run first</span><span><i className="l-opt" />optional</span>
        <span><i className="d-fl" />{sideA(s).toLowerCase()}, in call order</span><span><i className="d-tg" />Toolgraph, in call order</span>
      </p>
      {skip.map((e) => (
        <p key={e.tool + e.needs} className="mg-note bad">
          {sideA(s)} called <code>{short(e.tool)}</code> without <code>{short(e.needs)}</code>. The store says it must
          run first: “{e.reason}”.{" "}
          <span>Edge source {e.source}{BEFORE.has(`${e.tool}>${e.needs}`) ? ", in stores/large.rl before this run was recorded" : ""}.</span>
        </p>
      ))}
      {asked && g.walk && (
        <>
          <p className="mg-note">
            Toolgraph’s first call, <code>find_tools</code>, walks the graph back from the main tool,{" "}
            <code>{short(g.walk.params.ns[0])}</code>, and gets{" "}
            {g.walk.answer[0]?.pre.map((t, i) => <span key={t}>{i ? ", " : ""}<code>{short(t)}</code></span>)} to run first.
            {tgShown.length > 0 && <> The agent ran {tgShown.map((t, i) => <span key={t}>{i ? ", then " : ""}<code>{short(t)}</code></span>)}.</>}
          </p>
          <Fold className="mg-fold" summary={<span>The Cypher it runs on Relate, {g.walk.rows} row in {g.walk.ms} ms</span>}>
            <pre className="log mg-cypher"><code>{g.walk.cypher}</code></pre>
            <p className="mg-meta">
              <span className="mono">$ns = {JSON.stringify(g.walk.params.ns)}</span>, returns{" "}
              <span className="mono">pre = {JSON.stringify(g.walk.answer[0]?.pre ?? [])}</span>. Re-run without a key on
              stores/large.rl for this page; the run's own find_tools answer is recorded cut at 200 characters.
            </p>
          </Fold>
        </>
      )}
    </div>
  );
}
