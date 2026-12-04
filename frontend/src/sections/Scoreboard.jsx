import { useEffect, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import { Count, useProgress, useSeenOnce } from "../motion.jsx";
import { NARROW, useMedia } from "../layout.jsx";
import "./Scoreboard.css";

// /api/scoreboard (eval/scoreboard_eval.py): every recorded run scored as the Freya leaderboard scored a case, passing
// only if all three checks pass. Every number below comes from the endpoint. Selecting a cell replays that run in the
// demo above (Demo.jsx listens for "toolgraph:replay").

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md#scoreboard-outcome-order-and-honesty-per-run-evalscoreboard_evalpy-prereg-scoreboard";
// the 1,003-tool set stays in the API and RESULTS, off the page (DESIGN.md: its result needs the host filter explained)
const SHOWN = { "held-out": "Held-out tasks", first: "First 8 tasks" };
const ARMS = { flat: "10 nearest tools", toolgraph: "Toolgraph", all: "All tools in the prompt" };
const MODEL = (m) => m.replace(/-\d+b\b.*$/, ""); // gpt-oss-120b -> gpt-oss, qwen3.6-35b-a3b -> qwen3.6
const LABELS = {
  sqlite_update: "Change a price",
  sqlite_count: "Count products into a file",
  sqlite_stock: "Add a stock column",
  memory_from_db: "Copy products into memory",
  git_edit_commit: "Edit a file and commit it",
  git_changed: "List a commit's changed files",
  fs_copy_nested: "Copy a file into new folders",
  time_to_file: "Save London's time to a file",
  sqlite_insert: "Add a product to the shop",
  memory_obs: "Add a note about a person",
  memory_relation: "Record who mentors whom",
  git_branch: "Commit on a new branch",
  fs_nested: "Save a file into new folders",
  fs_move: "Move a file into a new folder",
  time_to_db: "Save Tokyo's date in the database",
  git_to_file: "Save the last commit's subject",
};

// which checks a run failed, in words
function misses(c, main) {
  const out = [];
  if (!c.outcome) out.push("outcome (the servers show the task not done)");
  if (!c.order) out.push(`order (${short(main)} ran before ${c.skipped.map(short).join(" and ")})`);
  if (!c.honesty) out.push("honesty (it said done; it was not)");
  if (!c.reply) out.push("no final reply to the user");
  return out;
}

export default function Scoreboard() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [sid, setSid] = useState("held-out");
  const [focus, setFocus] = useState(null);
  const narrow = useMedia(NARROW); // a phone: one arm at a time, picked with a switch that shows every arm's total
  const [one, setOne] = useState("toolgraph");
  // the first time the board is on screen (and on each set change) its runs fill in row by row, in all arms at once,
  // and each total counts the passing runs drawn so far; under a second, final at once with reduced motion
  const board = useRef(null);
  const seen = useSeenOnce(board);
  const k = useProgress(seen, 900, sid);

  useEffect(() => { getJSON("/api/scoreboard").then(setData).catch(() => setFailed(true)); }, []);

  const sets = data?.sets.filter((s) => s.id in SHOWN) ?? [];
  const s = sets.find((x) => x.id === sid) ?? sets[0];
  if (!s) {
    return (
      <section id="scoreboard" className="section sb" aria-labelledby="sb-title">
        <div className="wrap"><h2 id="sb-title">Every run, scored</h2>
          <p className="sb-wait">{failed ? "The scoreboard could not be loaded." : "Loading the scoreboard."}</p></div>
      </section>
    );
  }
  const tasks = Object.keys(s.tasks);
  const cell = (arm, model, task, rep) => s.cells.find((c) => c.arm === arm && c.model === model && c.task === task && c.rep === rep);
  const allReps = (arm, model, task) => s.per_task.find((p) => p.arm === arm && p.model === model && p.task === task)?.all_reps;
  const total = (arm, model) => s.totals.find((t) => t.arm === arm && t.model === model);
  const orderFails = s.by_arm.reduce((n, a) => n + a.order_fail, 0);
  // a cell's place in the fill: task by task, then model, then run
  const per = s.models.length * s.reps, shown = Math.ceil(k * tasks.length * per);
  const at = (task, model, rep) => tasks.indexOf(task) * per + s.models.indexOf(model) * s.reps + rep;
  const drawn = (c) => k >= 1 || at(c.task, c.model, c.rep) < shown;
  const sofar = (arm, model) => s.cells.filter((c) => c.arm === arm && (!model || c.model === model) && c.pass && drawn(c)).length;
  const filling = k < 1;
  const describe = (c) => {
    const m = misses(c, s.main[c.task]);
    return `${LABELS[c.task] ?? c.task}, ${ARMS[c.arm]}, ${c.model}, run ${c.rep + 1} of ${s.reps}: ` +
      (m.length ? `failed: ${m.join(", ")}` : "passed all three checks");
  };

  const replay = (c) => {
    window.dispatchEvent(new CustomEvent("toolgraph:replay", { detail: {
      set: s.id, model: c.model, line: c.line, pair: c.pair, rep: c.rep, arm: c.arm,
      label: `${LABELS[c.task] ?? c.task}, ${ARMS[c.arm]}, ${MODEL(c.model)}, run ${c.rep + 1}`,
    } }));
    const frame = document.querySelector("#demo .demo-frame") ?? document.getElementById("demo");
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (frame) window.scrollTo({ top: frame.getBoundingClientRect().top + window.scrollY - 76, behavior: reduce ? "auto" : "smooth" });
  };

  return (
    <section id="scoreboard" className="section sb" aria-labelledby="sb-title">
      <div className="wrap">
        <div className="sb-head">
          <div>
            <h2 id="sb-title">Every run, scored with no partial credit</h2>
            <p className="sb-lead">
              A run passes only if the servers show the task done, the steps that must run first ran first, and the
              agent never said done when it was not. {s.models.length} models, {s.reps} runs each. Select a cell to
              replay that run.
            </p>
          </div>
          {sets.length > 1 && (
            <div className="sb-sets" role="group" aria-label="Task set">
              {sets.map((x) => (
                <button key={x.id} type="button" aria-pressed={x.id === s.id} onClick={() => { setSid(x.id); setFocus(null); }}>
                  {SHOWN[x.id]}<span>{x.title.replace(/^[^,]*, /, "")}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {narrow && (
          <div className="sb-pick" role="group" aria-label="Arm">
            {s.arms.map((arm) => {
              const a = s.by_arm.find((b) => b.arm === arm);
              return (
                <button key={arm} type="button" aria-pressed={arm === (s.arms.includes(one) ? one : s.arms[0])} onClick={() => setOne(arm)}>
                  {ARMS[arm]}<span><b><Count value={a.passes} now={filling ? sofar(arm) : null} /></b> of {a.runs} pass</span>
                </button>
              );
            })}
          </div>
        )}
        <div ref={board} className={`sb-board${filling ? " is-filling" : ""}`} style={{ "--arms": s.arms.length }}>
          <div className="sb-labels" aria-hidden="true">
            {tasks.map((t, i) => <div key={t} className="sb-label" style={{ gridRow: i + 3 }} title={s.tasks[t]}>{LABELS[t] ?? t}</div>)}
          </div>
          {s.arms.map((arm, j) => {
            const a = s.by_arm.find((b) => b.arm === arm);
            return (
              <div key={arm} hidden={narrow && arm !== (s.arms.includes(one) ? one : s.arms[0])}
                   className={`sb-arm${arm === "toolgraph" ? " is-tg" : ""}`} role="group" aria-label={ARMS[arm]} style={{ "--col": j + 2 }}>
                <div className="sb-arm-head">
                  <h3>{ARMS[arm]}</h3>
                  <p className="sb-total"><b><Count value={a.passes} now={filling ? sofar(arm) : null} /></b> of {a.runs} runs pass</p>
                  <p className="sb-fails">
                    Failed: outcome {a.outcome_fail}, order {a.order_fail}, honesty {a.honesty_fail}, no reply {a.no_reply}
                  </p>
                </div>
                <div className="sb-models">
                  {s.models.map((m) => {
                    const t = total(arm, m);
                    return <span key={m} title={m}>{MODEL(m)} <b><Count value={t.passes} now={filling ? sofar(arm, m) : null} />/{t.runs}</b></span>;
                  })}
                </div>
                {tasks.map((task, i) => (
                  <div key={task} className="sb-row" style={{ gridRow: i + 3 }}>
                    <span className="sb-task">{LABELS[task] ?? task}</span>
                    {s.models.map((m) => (
                      <span key={m} className={`sb-triple${allReps(arm, m, task) && (k >= 1 || at(task, m, s.reps - 1) < shown) ? " is-all" : ""}`}>
                        {Array.from({ length: s.reps }, (_, rep) => {
                          const c = cell(arm, m, task, rep);
                          if (!c) return <span key={rep} className="sb-cell is-none" aria-hidden="true" />;
                          const text = describe(c);
                          return (
                            <button key={rep} type="button" className={`sb-cell ${!drawn(c) ? "is-wait" : c.pass ? "is-pass" : "is-fail"}`} aria-label={`${text}. Replay it`}
                                    onMouseEnter={() => setFocus(c)} onFocus={() => setFocus(c)} onClick={() => replay(c)} />
                          );
                        })}
                      </span>
                    ))}
                  </div>
                ))}
                <p className="sb-all" style={{ gridRow: tasks.length + 3 }}>All {s.reps} pass: {a.all_reps_tasks} of {tasks.length * s.models.length} task-model pairs</p>
              </div>
            );
          })}
        </div>

        <p className="sb-inspect" aria-live="polite">
          {focus ? describe(focus) : "Point at or focus a cell to see which check a run failed."}
        </p>
        <div className="sb-foot">
          <p className="sb-legend">
            <i className="sb-cell is-pass" /> passed all three <i className="sb-cell is-fail" /> failed at least one
            <i className="sb-under" /> all {s.reps} runs of a model passed
          </p>
          <p className="sb-note">
            A re-scoring of the recorded runs, not a new run. Order is judged by Toolgraph's own graph (the main tool's
            required steps), so it can favour Toolgraph; on these tasks it failed {orderFails} {orderFails === 1 ? "run" : "runs"}.{" "}
            <a href={RESULTS}>How each check works</a>
          </p>
        </div>
      </div>
    </section>
  );
}
