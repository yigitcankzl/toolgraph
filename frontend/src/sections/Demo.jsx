import { useEffect, useMemo, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import { NARROW, useMedia } from "../layout.jsx";
import { reducedMotion } from "../motion.jsx";
import "./Demo.css";

// Recorded agent runs, replayed: search alone first, then the same agent with Toolgraph.
// Nothing here is invented; every line, block and table comes from /api/coldopen or /api/runs.

const STEPS = ["Search alone", "What went wrong", "With Toolgraph"];
const NAV = 72; // the sticky nav's height (60 px) and a gap: a scroll that brings something on screen stops below it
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
                tally: "Two recorded runs of each, the same outcome both times; the first of each shown. Recorded before the guards existed: the win here is find_tools handing over the steps from the graph." });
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
  const [t, setT] = useState(Infinity); // opens on the end frame (what each agent did, what the database holds); Play replays it
  const touched = useRef(false); // the reader played or picked a step: only then the stage scrolls itself into view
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
    // the opening example holds longer on its graph: the skipped edge's reason (step 2), find_tools' walk (its first call)
    const ms = now === 0 ? 300 : now === nf ? (s.graph ? 1000 : 900) : now === nf + 1 ? (s.graph ? 5200 : 3400)
      : s.graph ? (now === nf + 2 ? 3400 : now > nf ? 1200 : 900) : 650;
    const id = setTimeout(() => setT(now + 1), ms);
    return () => clearTimeout(id);
  }, [playing, now, end, nf, narrow, s]);

  // keep the newest line in view while playing; after a step click, show that step's lines
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    if (playing) { log.scrollTop = log.scrollHeight; return; }
    const at = mark ? log.querySelector(`[data-step="${mark}"]`) : null;
    // step 2: end on its verdict, so the failed lines above stay in view; step 3: start at its first line
    log.scrollTop = !at ? 0 : mark === 1 ? at.offsetTop + at.offsetHeight - log.clientHeight + 14 : at.offsetTop + 1;
  }, [now, playing, mark]);

  // from a held step (a step button), Play moves on at once: the reader has already read it
  const play = () => { touched.current = true; if (now >= end) setT(0); else if (!playing && mark != null) setT(now + 1); setPlaying(!playing || now >= end); };
  const restart = () => { touched.current = true; setT(0); setPlaying(true); setMark(null); setPane("log"); };
  const choose = (k) => { setKey(k); restart(); };
  const jump = (i) => { touched.current = true; setT(stepEnd[i]); setPlaying(false); setMark(i); };

  // the opening example: when what went wrong comes up, bring the whole graph on screen if part of it is off screen
  const stageRef = useRef(null);
  useEffect(() => {
    if (!stageRef.current || step === 0 || !touched.current) return;
    const id = setTimeout(() => { // once the step's lines are laid out
      const st = stageRef.current, behavior = reducedMotion() ? "auto" : "smooth";
      // a phone: the legend and the lane switch, then the shown lane's name, reason and graph; a wide screen: the whole strip
      const el = narrow ? (st?.querySelector(".mg-legend") || st?.querySelector(".stage-tabs")) || st : st, r = el?.getBoundingClientRect();
      const lane = narrow ? st?.querySelector(".lane:not([hidden])")?.getBoundingClientRect() : r;
      if (!r || (r.top >= NAV && (lane || r).bottom <= window.innerHeight)) return;
      if (narrow) window.scrollTo({ top: window.scrollY + r.top - NAV, behavior }); // the switch clears the sticky nav
      else el.scrollIntoView({ block: r.height > window.innerHeight - NAV ? "start" : "nearest", behavior });
    }, 250);
    return () => clearTimeout(id);
  }, [step, key]); // eslint-disable-line react-hooks/exhaustive-deps

  // the end of the opening example: the shop's tables under the lanes (search alone's wrong table, Toolgraph's row in the
  // shop's own) come on screen, with as much of the stage above them as fits under the nav: on a wide screen the whole
  // stage, legend to Toolgraph's row, when it fits (the end frame)
  const finished = now >= end && end > 0;
  useEffect(() => {
    if (!finished || !stageRef.current || !touched.current) return;
    const id = setTimeout(() => {
      const st = stageRef.current, out = st?.querySelector(".lane-tg .lane-db");
      if (!out) return;
      const whole = !narrow && out.getBoundingClientRect().bottom - st.getBoundingClientRect().top <= window.innerHeight - NAV - 24;
      const top = (narrow ? (st.querySelector(".mg-legend") || st.querySelector(".stage-tabs")) : whole ? st : st.querySelector(".lane-fl .lane-db")) || out;
      // scroll at least enough to show the outcome, at most so the top stays under the nav (the outcome wins if both can't fit)
      const lo = out.getBoundingClientRect().bottom - (window.innerHeight - 12), hi = top.getBoundingClientRect().top - NAV;
      const dy = whole ? hi : lo > hi ? lo : Math.min(Math.max(0, lo), hi);
      if (Math.abs(dy) > 2) window.scrollBy({ top: dy, behavior: reducedMotion() ? "auto" : "smooth" });
    }, 350);
    return () => clearTimeout(id);
  }, [finished, key]); // eslint-disable-line react-hooks/exhaustive-deps

  // Hero.jsx's "Watch an agent say it added a product" button: the opening example from the start (once the runs load)
  const wantPlay = useRef(false);
  useEffect(() => {
    const go = () => { wantPlay.current = true; setList((l) => l && [...l]); };
    window.addEventListener("toolgraph:play-cold", go);
    return () => window.removeEventListener("toolgraph:play-cold", go);
  }, []);
  useEffect(() => {
    if (!wantPlay.current || !list) return;
    wantPlay.current = false;
    if (list.some((x) => x.key === "cold")) setKey("cold");
    restart();
  }, [list]); // eslint-disable-line react-hooks/exhaustive-deps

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
      touched.current = true; setKey("sb"); setMark(null); setPane("log");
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
            search, then with Toolgraph. An earlier recording than the one at the top, with a different baseline
            (search alone, not the graph with its edges deleted) and before the guards existed.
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

              {s.graph && <Stage s={s} now={now} nf={nf} end={end} step={step} narrow={narrow} stageRef={stageRef} />}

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
  const [failed, setFailed] = useState(false);
  useEffect(() => { getJSON("/api/falsedone").then(setD).catch(() => setFailed(true)); }, []);
  useEffect(() => { getJSON("/api/domains").then((x) => setV(x.verify)).catch(() => setV({ failed: true })); }, []);
  const arm = (a) => d?.pooled.find((p) => p.arm === a);
  const flat = arm("flat"), tg = arm("toolgraph"), all = arm("all");
  if (failed) return <div className="sd"><p className="sd-sub sd-fail" role="status">The counts of runs that said done but were not could not be loaded.</p></div>;
  if (!flat || !tg || !all) return null;
  const examples = d.examples.filter((e) => !e.key.startsWith("coldopen")).slice(0, 2);
  return (
    <div className="sd">
      <p className="sd-line">
        Given the 10 nearest tools, the agent told the user the task was done in <b>{flat.claims_done} of {flat.not_done}</b> runs
        the servers show were not done.
      </p>
      <details className="sd-fold">
      <summary>How it was counted, the verify step, and two of those replies</summary>
      <p className="sd-sub">
        {flat.no_reply} of the {flat.not_done} ended with no reply. Runs the servers show not done: 10 nearest tools {flat.not_done} of {flat.runs}, Toolgraph {tg.not_done} of {tg.runs}, all tools in the prompt {all.not_done} of {all.runs}.{" "}
        <a href={SAID_DONE}>How the replies were judged</a>
      </p>
      {v?.failed && <p className="sd-sub sd-verify">The verify-step counts could not be loaded.</p>}
      {v && !v.failed && (
        <p className="sd-sub sd-verify">
          With the opt-in verify-before-done step (the agent is asked to run the <code>VERIFIED_BY</code> read itself before it
          says done; the guards' read-back after a write is separate and on), agents
          with the 10 nearest tools said done when it was not in {v.flat.verify.claims_done} runs instead
          of {v.flat.base.claims_done}, and finished {v.flat.verify.done} instead of {v.flat.base.done} of {v.flat.verify.runs} on
          the first 8 tasks. With Toolgraph there was no gain (said done when not: {v.toolgraph.base.claims_done}, then{" "}
          {v.toolgraph.verify.claims_done}), so that step is {v.default} by default. <a href={BLOB + v.link}>Verify before done</a>
        </p>
      )}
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
      </details>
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
  const fresh = newTables(s); // the end frame of a run that wrote into a table it made: the contrast first
  if (fresh.length && s.tg.done) return `${who[0].toUpperCase() + who.slice(1)} said it was done; no call failed, yet the row went `
    + `into a new table, ${fresh.join(", ")}. With Toolgraph the same model wrote into the table that was already there.`;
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
      {reply ? <blockquote><span>Its final reply</span>{reply}</blockquote> : <p className="log-quiet">{run.done ? "No final reply: it claimed nothing, and the work is on the server." : "No final reply."}</p>}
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


// Node places for the stage's graph: columns in run order (a tool one column right of the furthest tool it needs; a
// first step that is not needed until a later column moves up to the column before it), one tool in a column sits in
// the middle row, two at the top and the bottom.
const LAYOUT = {
  wide: { w: 720, h: 226, x0: 70, x1: 650, rows: [44, 116, 188], r: 13 },
  narrow: { w: 340, h: 252, x0: 34, x1: 306, rows: [52, 136, 214], r: 11 },
};

function place(g, narrow) {
  const L = LAYOUT[narrow ? "narrow" : "wide"];
  const needs = (t) => g.edges.filter((e) => e.tool === t).map((e) => e.needs);
  const users = (t) => g.edges.filter((e) => e.needs === t).map((e) => e.tool);
  const level = {};
  const lv = (t, seen = []) => level[t] ??= Math.max(0, ...needs(t).filter((n) => !seen.includes(n)).map((n) => lv(n, [...seen, t]) + 1));
  g.tools.forEach((t) => lv(t));
  g.tools.forEach((t) => { if (!needs(t).length && users(t).length) level[t] = Math.max(level[t], Math.min(...users(t).map((u) => level[u])) - 1); });
  const last = Math.max(1, ...Object.values(level));
  const pos = {};
  for (let k = 0; k <= last; k++) {
    const col = g.tools.filter((t) => level[t] === k);
    const x = L.x0 + (k * (L.x1 - L.x0)) / last;
    const ys = col.length === 1 ? [L.rows[1]] : col.map((_, i) => L.rows[0] + (i * (L.rows[2] - L.rows[0])) / (col.length - 1));
    col.forEach((t, i) => { pos[t] = { x, y: ys[i], col: k, top: ys[i] < L.rows[1] - 1, first: k === 0, last: k === last }; });
  }
  return [L, pos];
}

// a line from a to b, cut short of both dots, and its arrowhead at b
function line(a, b, r) {
  const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy), ux = dx / d, uy = dy / d;
  const x1 = a.x + ux * r, y1 = a.y + uy * r, x2 = b.x - ux * r, y2 = b.y - uy * r;
  const h = 7, head = `M${x2 - ux * h - uy * h * .7},${y2 - uy * h + ux * h * .7}L${x2},${y2}L${x2 - ux * h + uy * h * .7},${y2 - uy * h - ux * h * .7}`;
  return { d: `M${x1},${y1}L${x2},${y2}`, back: `M${x2},${y2}L${x1},${y1}`, head };
}

// find_tools' walk on the payload's edges: from the main tool along DEPENDS_ON (tool -> the step it needs), 1 to 4 deep,
// as the statement's {1,4} pattern; an edge's hop is how deep its far end is. (The store's kind "fix" edges among these
// tools are left out of the payload; on this graph they lead to no tool the walk does not already reach.)
function walk(g) {
  const main = g.walk?.params?.ns?.[0];
  if (!main) return { main: null, hop: new Map(), deepest: 0 };
  const depth = { [main]: 0 }, hop = new Map();
  for (let d = 0; d < 4; d++) {
    g.edges.filter((e) => depth[e.tool] === d && !hop.has(e)).forEach((e) => { hop.set(e, d + 1); depth[e.needs] ??= d + 1; });
  }
  return { main, hop, deepest: Math.max(0, ...hop.values()) };
}

// the statement's path pattern, quoted as it is (the whole statement folds below the stage)
const pattern = (cypher) => cypher?.match(/OPTIONAL MATCH p = \S+/)?.[0];
const names = (list) => list.map((t, i) => <span key={t + i}>{i ? (i === list.length - 1 ? " and " : ", ") : ""}<code>{short(t)}</code></span>);
// a run's calls with the numbers its lane draws on the nodes (the call's place in the log: find_tools is Toolgraph's 1)
const Num = ({ n, kind }) => <i className={`lane-num is-${kind}`} aria-hidden="true">{n}</i>;
const numbered = (list, calls, kind) => list.map((t, i) => {
  const n = calls.findIndex((c) => c.tool === t) + 1;
  return <span key={t + i}>{i ? ", then " : ""}<Num n={n} kind={kind} /><code>{short(t)}</code></span>;
});

// The opening example's graph as the demo's stage, between the caption and the panels: one lane per run on the same
// graph, so the two runs' call numbers never share a node. Search alone's calls are grey and numbered; the step that must
// run first it skipped is the only red, with the store's reason on the edge. Toolgraph's lane first draws find_tools'
// walk back from the main tool (its first call), then its calls in violet, numbered as in the log. A phone shows one lane
// at a time, the one the replay is on, behind a switch.
function Stage({ s, now, nf, end, step, narrow, stageRef }) {
  const g = s.graph;
  const [L, pos] = useMemo(() => place(g, narrow), [g, narrow]);
  const w = useMemo(() => walk(g), [g]);
  const [pick, setPick] = useState(null); // a phone: the lane the reader chose, else the one the replay is on
  useEffect(() => { if (now === 0) setPick(null); }, [now]);
  const review = now > nf, asked = now > nf + 1, finished = now >= end;
  const flatN = Math.min(now, nf), tgN = Math.max(0, Math.min(now - nf - 1, s.tg.calls.length));
  const skip = review ? skipped(s) : [];
  const lane = pick ?? (step === 2 ? "tg" : "flat");
  const tgFirst = s.tg.calls[0]?.tool === "find_tools";
  const answer = g.walk?.answer?.[0]?.pre ?? [];
  const tgCalled = s.tg.calls.slice(0, tgN).map((c) => c.tool).filter((t) => pos[t]);
  const flatCalled = s.flat.calls.slice(0, flatN).map((c) => c.tool).filter((t) => pos[t]);
  const uncalled = answer.filter((t) => pos[t] && !s.tg.calls.some((c) => c.tool === t)); // returned by find_tools, never called
  const sr = (who, list) => `${who} on the graph of the ${g.tools.length} sqlite tools the two runs called (of the server's ${g.server_tools}) and the store's edges between them: `
    + g.edges.map((e) => `${short(e.tool)} needs ${short(e.needs)} (${e.required ? "must run first" : "optional"})`).join(", ") + ". "
    + `Its calls: ${list.map(short).join(", then ")}.`;
  const reply = tidy(s.flat.reply);
  return (
    <div className={`stage${asked ? " is-tg" : ""}${finished ? " is-end" : ""}`} ref={stageRef}>
      <div className="stage-head">
        <h3 className="stage-title">The two runs on the graph</h3>
        <p className="stage-sub">
          <span className="stage-sub-long">The {g.tools.length} sqlite tools the runs called (the server has {g.server_tools}) and the store’s edges between
          them; arrows</span><span className="stage-sub-short">Arrows</span> point from the step that runs first.
        </p>
        <p className="mg-legend">
          <span><i className="l-req" />must run first</span>
          <span><i className="l-opt" />optional</span>
          <span><i className="d-fl">1</i>{sideA(s).toLowerCase()}’s calls</span>
          <span><i className="d-tg">2</i>Toolgraph’s calls</span>
          <span><i className="l-ran" />Toolgraph’s route</span>
          <span><i className="l-walk" />find_tools’ walk, optional edges too</span>
          <span><i className="r-got" />returned by find_tools</span>
          <span><i className="l-skip" />must run first, skipped</span>
        </p>
      </div>
      {narrow && (
        <div className="demo-tabs stage-tabs" role="group" aria-label="Show the graph of">
          {[["flat", sideA(s)], ["tg", "Toolgraph"]].map(([k, name]) => (
            <button key={k} type="button" aria-pressed={lane === k} onClick={() => setPick(k)}>{name}</button>
          ))}
        </div>
      )}

      <div className={`lane lane-fl${step === 2 && !finished ? " is-past" : ""}`} hidden={narrow && lane !== "flat"}>
        <div className="lane-name">{sideA(s)}<Outcome done={review ? s.flat.done : null} /></div>
        {narrow && skip.map((e) => (
          <p key={e.tool + e.needs} className="lane-why lane-why-top">
            <b>Skipped, must run first.</b> The store says <code>{short(e.needs)}</code> runs before <code>{short(e.tool)}</code>: “{e.reason}”
          </p>
        ))}
        <div className="lane-text">
          {flatN === 0 ? <p className="lane-quiet">Press play to replay the run.</p>
            : <p>Called {numbered(flatCalled, s.flat.calls, "fl")}.</p>}
          {review && reply && <p className="lane-reply"><span>It replied</span>“{cut(reply, 96)}”</p>}
          {skip.map((e) => (
            <p key={e.tool + e.needs} className="lane-src">
              Edge source {e.source}{BEFORE.has(`${e.tool}>${e.needs}`) ? ", in stores/large.rl before this run was recorded" : ""}.
            </p>
          ))}
        </div>
        <Lane L={L} pos={pos} g={g} narrow={narrow} label={sr(sideA(s), flatCalled)}
              calls={s.flat.calls.slice(0, flatN)} kind="fl" skip={skip} />
        {review && <LaneDb s={s} sides={[[null, s.flat["shop.db"]]]} />}
      </div>

      <div className={`lane lane-tg${asked ? " is-on" : ""}`} hidden={narrow && lane !== "tg"}>
        <div className="lane-name">Toolgraph<Outcome done={finished ? s.tg.done : null} /></div>
        <div className="lane-text">
          {!asked ? <p className="lane-quiet">Its run plays in step 3.</p> : (
            <>
              {tgFirst && w.main && (
                <p>
                  <Num n={1} kind="tg" />Call 1, <code>find_tools</code>, walks the edges back from <code>{short(w.main)}</code>,
                  optional ones too, and gets {names(answer)} (ringed) to run first.
                </p>
              )}
              {g.walk && pattern(g.walk.cypher) && (
                <p className="lane-cypher"><code>{pattern(g.walk.cypher)}</code><span>{g.walk.rows} row in {g.walk.ms} ms on Relate</span></p>
              )}
              {tgCalled.length > 0 && (
                <p>
                  Then it called {numbered(tgCalled, s.tg.calls, "tg")}.
                  {finished && uncalled.length > 0 && <> It did not call {names(uncalled)} (dimmed).</>}
                </p>
              )}
            </>
          )}
        </div>
        <Lane L={L} pos={pos} g={g} narrow={narrow} label={sr("Toolgraph", tgCalled)}
              calls={s.tg.calls.slice(0, tgN)} kind="tg" walked={asked && tgFirst ? w : null} answer={answer} ended={finished} />
        {finished && <LaneDb s={s} sides={narrow ? [["Toolgraph", s.tg["shop.db"]], [sideA(s), s.flat["shop.db"]]] : [[null, s.tg["shop.db"]]]} />}
      </div>

      {asked && g.walk && (
        <details className="mg-fold">
          <summary>The whole statement <code>find_tools</code> runs on Relate</summary>
          <pre className="log mg-cypher"><code>{g.walk.cypher}</code></pre>
          <p className="mg-meta">
            <span className="mono">$ns = {JSON.stringify(g.walk.params.ns)}</span>, returns{" "}
            <span className="mono">pre = {JSON.stringify(answer)}</span>, {g.walk.rows} row in {g.walk.ms} ms. Re-run without
            a key on stores/large.rl for this page; the run’s own find_tools answer is recorded cut at 200 characters.
          </p>
        </details>
      )}
    </div>
  );
}

// Under a lane, once its run has ended: the shop's tables cut to what answers "was it added?", the row that holds the
// Graph Mug (red in a table the shop never had, green in the shop's own) and the shop's table when the mug is not in it.
// A phone shows one lane at a time, so Toolgraph's lane also carries search alone's result.
function LaneDb({ s, sides }) {
  const fresh = newTables(s);
  const isMug = (r) => r.includes("Graph Mug");
  const real = Object.entries(s.tg["shop.db"]).find(([, rows]) => rows.some(isMug))?.[0];
  return (
    <div className="lane-db">
      <p className="lane-db-head">The shop database afterwards</p>
      {sides.map(([who, db]) => {
        const mug = Object.entries(db).filter(([t, rows]) => !t.startsWith("sqlite_") && rows.some(isMug));
        return (
          <div key={who || "run"} className="lane-db-side">
            {who && <span className="lane-db-who">{who}</span>}
            {mug.map(([t, rows]) => {
              const bad = fresh.includes(t);
              return (
                <table key={t} className={`lane-db-t${bad ? " bad" : ""}`}>
                  <caption><span className="mono">{t}</span>{bad ? ", a new table" : t === real ? ", the shop’s table" : ""}</caption>
                  <tbody><tr>{rows.find(isMug).map((v, j) => <td key={j}>{String(v)}</td>)}</tr></tbody>
                </table>
              );
            })}
            {real && !mug.some(([t]) => t === real) && (
              <p className="lane-db-note"><span className="mono">{real}</span>, the shop’s table:{" "}
                {JSON.stringify(db[real]) === JSON.stringify(s.tg["shop.db"][real].filter((r) => !isMug(r))) ? "unchanged, no Graph Mug" : "no Graph Mug"}</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

const Outcome = ({ done }) => (
  <span className={`lane-out${done == null ? " is-wait" : done ? " ok" : " bad"}`}>{done == null ? "" : done ? "Done" : "Not done"}</span>
);

// one run's lane: the same nodes and edges, that run's calls numbered as in the log (a run's call number of a tool is
// its first call of it), the route edges it ran along, and in Toolgraph's lane find_tools' walk before the calls
function Lane({ L, pos, g, narrow, label, calls, kind, skip = [], walked = null, answer = [], ended = false }) {
  const list = calls.map((c) => c.tool);
  const num = (t) => list.indexOf(t) + 1;
  const on = (e) => list.includes(e.tool) && list.includes(e.needs) && list.indexOf(e.needs) < list.indexOf(e.tool);
  const r = L.r;
  const hopDelay = (h) => `${0.25 + (h - 1) * 0.9}s`;
  const ringDelay = walked ? `${0.25 + walked.deepest * 0.9}s` : "0s";
  const anchor = (p) => (!narrow ? "middle" : p.first ? "start" : p.last ? "end" : "middle");
  const lx = (p) => (anchor(p) === "start" ? p.x - r : anchor(p) === "end" ? p.x + r : p.x);
  const callout = !narrow && skip[0];
  const idle = (t) => ended && walked && !list.includes(t); // the run ended without calling it: dimmed
  return (
    <div className="lane-graph">
      <svg viewBox={`0 0 ${L.w} ${L.h}`} role="img" aria-label={label} className={`mg mg-${kind}${narrow ? " is-narrow" : ""}`}>
        {g.edges.map((e) => {
          const l = line(pos[e.needs], pos[e.tool], r + 4);
          const ran = on(e), bad = skip.includes(e), h = walked?.hop.get(e);
          return (
            <g key={e.tool + e.needs} className={`mg-edge${e.required ? " req" : " opt"}${ran ? ` ran ${kind}` : ""}${bad ? " skip" : ""}${h ? " walked" : ""}${idle(e.tool) || idle(e.needs) ? " idle" : ""}`}>
              <title>{`${short(e.tool)} needs ${short(e.needs)}, ${e.required ? "must run first" : "optional"}: ${e.reason}`}</title>
              <path className="mg-line" d={l.d} />
              <path className="mg-head" d={l.head} />
              {h && <path className="mg-walk" d={l.d} style={{ animationDelay: hopDelay(h) }} />}
              {h && <path className="mg-walk-dash" d={l.back} pathLength="1" style={{ animationDelay: hopDelay(h) }} />}
              {ran && kind === "tg" && <path className="mg-flow" d={l.d} pathLength="1" />}
            </g>
          );
        })}
        {g.tools.map((t) => {
          const p = pos[t], k = num(t);
          const missed = skip.some((e) => e.needs === t) && !k;
          const got = walked && answer.includes(t);
          const start = walked && walked.main === t;
          const below = p.y + r + (narrow ? 17 : 21);
          return (
            <g key={t} className={`mg-node${k ? ` called ${kind}` : ""}${missed ? " missed" : ""}${start ? " start" : ""}${idle(t) ? " idle" : ""}`}>
              {missed && <circle className="mg-ring" cx={p.x} cy={p.y} r={r + 5} />}
              {got && <circle className="mg-got" cx={p.x} cy={p.y} r={r + 5} style={{ animationDelay: ringDelay }} />}
              <circle className="mg-dot" cx={p.x} cy={p.y} r={r} />
              {k ? <text className="mg-num" x={p.x} y={p.y + (narrow ? 4 : 4.5)} textAnchor="middle">{k}</text> : null}
              <text className="mg-name" x={lx(p)} y={p.top ? p.y - r - (narrow ? 9 : 11) : below} textAnchor={anchor(p)}>{short(t)}</text>
              {missed && <text className="mg-skip" x={lx(p)} y={below + (narrow ? 15 : 18)} textAnchor={anchor(p)}>skipped</text>}
            </g>
          );
        })}
        {callout && (() => {
          const a = pos[callout.needs], b = pos[callout.tool];
          // above the red edge, over its first half: the space the layout leaves over a first step; the text sits on the edge
          const wdt = a.x + (b.x - a.x) * 0.5 - 8, hgt = a.y + ((b.y - a.y) * wdt) / (b.x - a.x) - ((b.y - a.y) * a.x) / (b.x - a.x) - 6;
          return (
            <foreignObject x="0" y="0" width={wdt} height={hgt} className="mg-call">
              <div xmlns="http://www.w3.org/1999/xhtml"><p><b>Skipped, must run first</b>“{callout.reason}”</p></div>
            </foreignObject>
          );
        })()}
      </svg>
    </div>
  );
}
