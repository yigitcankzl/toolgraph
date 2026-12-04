// Every call goes through it: one recorded tool call, stage by stage, from the agent through Toolgraph to the real
// MCP server and back, plus the measured counts. Everything comes from /api/callpath (eval/callpath_eval.py's replay of
// the recorded real-server runs); the notes are replayed with today's serve.py, the recorded runs had none.
import { useEffect, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import "./CallPath.css";

const TABS = { recovered: "A failed call, then the fix", name: "A name with an extra prefix", direct: "A call made around call_tool" };
const ORDER = ["recovered", "name", "direct"];
const SETS = { "first-run": "first run, 126 tools", "held-out": "held-out tasks, 126 tools", "first-8": "first 8 tasks, 126 tools", "1k": "held-out tasks, 1,003 tools", long: "long tasks" };
const CONFIG = `{"mcpServers": {
  "toolgraph": {
    "command": "/path/to/toolgraph/.venv/bin/python",
    "args": ["/path/to/toolgraph/serve.py",
             "/path/to/toolgraph/servers.demo.json",
             "/path/to/toolgraph/demo.rl"]}}}`;
const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const C = ({ children }) => <code>{children}</code>;
const list = (xs) => xs.map((x, i) => <span key={x}>{i > 0 && (i === xs.length - 1 ? " and " : ", ")}<C>{short(x)}</C></span>);
const args = (a) => (a && Object.keys(a).length ? JSON.stringify(a) : "");
const cut = (s, n = 150) => (s.length > n ? s.slice(0, n).replace(/\s+\S*$/, "") + " …" : s);
const json = (o) => JSON.stringify(o).replace(/,"/g, ', "').replace(/":/g, '": ');

// a long note, cut: its start and, when there is one, the part that names what the error points to
const short_ = (t) => (t.includes("The error points to:") ? cut(t, 150) + " " + t.slice(t.indexOf("The error points to:")) : cut(t, 240));

function Note({ text }) {  // long notes open on a click
  const [all, setAll] = useState(false);
  const long = text.length > 260;
  return (
    <span className="cp-note">
      {long && !all ? short_(text) : text}
      {long && <button type="button" className="cp-more" onClick={() => setAll(!all)}>{all ? "Show less" : "Show the whole note"}</button>}
    </span>
  );
}

function sent(e) {
  if (e.kind === "name") return `call_tool("${e.sent}")`;
  if (e.kind === "direct") return `${short(e.tool)}(${args(e.arguments)})`;
  return `call_tool("${e.tool}"${e.arguments ? `, ${args(e.arguments)}` : ""})`;
}

// what each stage did on this call, in plain words; real names and text in mono
function stages(e) {
  const tool = <C>{short(e.tool)}</C>;
  const missing = e.needs.filter((n) => n.required && !n.ran).map((n) => n.tool);
  const failed = e.kind === "name" ? e.next?.error : !e.record.ok;
  const note = e.kind === "name" ? e.next?.note : e.note;
  const rec = e.kind === "name" ? { tool: e.tool, ok: !e.next?.error, hint: e.next?.hint || [] } : e.record;
  return [
    ["Find the tools", e.find_calls_before
      ? <>The agent had asked <C>find_tools</C> {e.find_calls_before === 1 ? "once" : `${e.find_calls_before} times`} in this run before this call.</>
      : <>No <C>find_tools</C> call before this one.</>],
    ["Put them in order", e.needs.length
      ? <>Before {tool}, the graph lists {list(e.needs.map((n) => n.tool))}{e.needs.some((n) => !n.required) ? " (some optional)" : ""}.</>
      : <>The graph has nothing that must run before {tool}.</>],
    ["Repair the call", e.kind === "name"
      ? <>The name came with a host prefix. <C>{e.sent}</C> becomes <C>{e.tool}</C>.</>
      : e.kind === "direct"
        ? <>The agent called the tool by its own name, not through <C>call_tool</C>. It runs the same way; the log keeps the name after the repair.</>
        : <>The name was already right{e.arguments ? "" : "; this run did not log arguments"}.</>],
    ["Check what ran first", missing.length
      ? <>{list(missing)} had not run yet in this session, so a warning goes back with the answer.</>
      : <>Nothing required was missing.</>],
    ["Run it on the real server", <>Sent to the real <C>{e.tool.split(".")[0]}</C> MCP server, the official one.</>],
    ["Explain a failure", note
      ? <>{failed ? "The call failed. Toolgraph adds:" : "The call worked. Toolgraph adds:"} <Note key={note} text={note} /></>
      : <>The call worked: nothing to explain.</>],
    ["Record it", <>One step of this run goes into the memory store, where a fail-then-fix becomes a learned step: <span className="cp-note">{json(rec)}</span></>],
  ];
}

function Answer({ e }) {
  if (e.kind === "name") {
    return (
      <>
        <span className="cp-k">as sent, without the repair</span>
        <code className="cp-bad">{e.answer}</code>
        <span className="cp-k">with the repaired name (the model's own next call)</span>
        <code className={e.next.error ? "cp-bad" : "cp-ok"}>{e.next.answer}</code>
      </>
    );
  }
  return <code className={e.record.ok ? "cp-ok" : "cp-bad"}>{cut(e.answer)}</code>;
}

function Back({ e }) {
  if (e.kind === "recovered") {
    const then = e.then.slice(0, 4);
    return <>Next the agent called {list(then.map((t) => t.tool))}, each without an error{e.done ? ". Task finished." : "."}</>;
  }
  if (e.kind === "name") return <>The run never created the entity the note points to, and the task was not finished.</>;
  return <>The answer and the warning go back as the result of the call{e.done ? "." : ". This run did not finish its task."}</>;
}

function Stat({ n, of, children }) {
  return (
    <div className="cp-stat">
      <p className="cp-num">{n.toLocaleString("en-US")}<span> of {of.toLocaleString("en-US")}</span></p>
      <p>{children}</p>
    </div>
  );
}

export default function CallPath() {
  const [data, setData] = useState(null);
  const [tab, setTab] = useState("recovered");
  const [lit, setLit] = useState(99);
  const timer = useRef(null);
  useEffect(() => { getJSON("/api/callpath").then(setData).catch(() => setData({ error: true })); return () => clearInterval(timer.current); }, []);

  const pick = (k) => {
    setTab(k);
    clearInterval(timer.current);
    if (reduced()) return setLit(99);
    setLit(-1);
    timer.current = setInterval(() => setLit((s) => { if (s >= 8) clearInterval(timer.current); return s + 1; }), 260);
  };

  const ex = data?.examples ? Object.fromEntries(data.examples.map((e) => [e.kind, e])) : {};
  const e = ex[tab];
  const s = data?.summary;
  const rows = e ? stages(e) : [];
  const on = (i) => (i <= lit ? " on" : "");

  return (
    <section id="call-path" className="section cp" aria-labelledby="cp-title">
      <div className="wrap">
        <h2 id="cp-title">Every call goes through it</h2>
        <p className="lead">Your agent connects to one MCP server, Toolgraph. Each tool call passes through it on the way
          to the real server and back, and Toolgraph does seven small jobs on the way.</p>
        <p className="cp-tech">Over MCP: <code>find_tools</code> and <code>call_tool</code> (or <code>run_code</code>); serve.py
          forwards each call to the server's own process.</p>

        {data?.error && <p className="cp-tech">The recorded calls need the local server (app.py).</p>}
        {e && (
          <>
            <div className="cp-tabs" role="tablist" aria-label="Recorded calls">
              {ORDER.filter((k) => ex[k]).map((k) => (
                <button key={k} role="tab" type="button" aria-selected={tab === k} className={"cp-tab" + (tab === k ? " sel" : "")} onClick={() => pick(k)}>
                  {TABS[k]}
                </button>
              ))}
            </div>

            <figure className="cp-path" role="tabpanel" aria-label={`${TABS[tab]}: one recorded call from the agent through Toolgraph to the ${e.tool.split(".")[0]} server and back`}>
              <div className={"cp-box cp-agent" + on(0)}>
                <span className="cp-k">your agent sends</span>
                <code>{sent(e)}</code>
              </div>
              <i className={"cp-arrow" + on(0)} aria-hidden="true" />
              <ol className="cp-tg">
                <li className="cp-tg-head">Toolgraph</li>
                {rows.map(([name, what], i) => (
                  <li key={name} className={"cp-stage" + on(i + 1)}>
                    <span className="cp-stage-name">{name}</span>
                    <span className="cp-stage-what">{what}</span>
                  </li>
                ))}
              </ol>
              <i className={"cp-arrow" + on(5)} aria-hidden="true" />
              <div className={"cp-box cp-server" + on(5)}>
                <span className="cp-k"><code>{e.tool.split(".")[0]}</code> MCP server answers</span>
                <Answer e={e} />
              </div>
              <div className={"cp-back" + on(8)}>
                <i className="cp-arrow cp-left" aria-hidden="true" />
                <span><span className="cp-k">back to the agent</span> <Back e={e} /></span>
              </div>
            </figure>
            <p className="cp-cap">
              Recorded: {e.model}, {SETS[e.set] || e.set}, call {e.call} of the task "{e.task}". The notes are replayed with
              today's serve.py; the recorded run had none.
            </p>
          </>
        )}

        {s && (
          <div className="cp-stats">
            <Stat n={s.via_call_tool} of={s.toolgraph_calls}>tool calls in the recorded Toolgraph runs went through <code>call_tool</code>.
              The other {s.direct} called a tool by name; the test harness sent them the same way, a strict host would refuse them.</Stat>
            <Stat n={s.first_run_names_changed} of={s.first_run_names_changed + s.first_run_names_refused}>calls that failed on a
              malformed name in the first run now reach the right tool. The other {s.first_run_names_refused} name no tool and get a
              clear refusal. Since then, no call failed on a malformed name.</Stat>
            <Stat n={s.noted} of={s.failed}>failed calls get a note on what the tool needs first or what the error points to
              (replayed: the runs had no notes).</Stat>
            <Stat n={s.recovered} of={s.failed}>failed calls were followed, in the same run, by a success of the same tool.</Stat>
          </div>
        )}
        {s && (
          <p className="cp-tech">Not measured: argument repair. The logs keep arguments after the repair, and where agents worked
            without Toolgraph, {s.other_arms_args_changed} of {s.other_arms_args_calls.toLocaleString("en-US")} calls had an argument it
            would change. Source: <code>eval/callpath_eval.py</code>, <code>results/callpath.json</code>.</p>
        )}

        <div className="row cp-connect">
          <div>
            <h3>Connect it once</h3>
            <p>One entry in your agent's MCP config, in place of one entry per server (15 for the 126-tool catalog). At 1,003
              tools there is no other way in: their definitions come to 290k tokens, and the API refuses the prompt.</p>
          </div>
          <div className="panel">
            <div className="panel-head">MCP config, the only server entry</div>
            <pre className="log cp-config">{CONFIG}</pre>
          </div>
        </div>
      </div>
    </section>
  );
}
