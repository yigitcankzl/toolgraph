import { useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import "./TryIt.css";

// both catalogs answer keyless (search matches words); every example was checked to find a confident main tool
const STORES = [
  { id: "large", label: "126 real tools", examples: ["get the elevation of the Eiffel Tower", "reply to the latest message in a slack thread",
    "review a github pull request", "show the files changed in a github pull request"] },
  { id: "main", label: "43 tools", examples: ["commit my changes to git", "merge a branch", "add an observation about Alice to the knowledge graph"] },
];

// reasons written by the graph builder quote argument names in backticks
const Text = ({ s }) => String(s || "").split("`").map((p, i) => (i % 2 ? <code key={i}>{p}</code> : p));

function Name({ name }) {
  const i = name.lastIndexOf(".");
  // long names break after an underscore, not mid-word
  const parts = name.slice(i + 1).split("_").flatMap((p, k, all) => (k < all.length - 1 ? [p + "_", <wbr key={k} />] : [p]));
  return <code className="ti-name">{i > 0 && <span className="ti-srv">{name.slice(0, i + 1)}</span>}<wbr />{parts}</code>;
}

// the chain in run order, and which of its tools the task cannot do without: those reached from the main tool
// over required edges ("fix" edges only matter after a failure)
function analyse(tools, flat) {
  const main = tools.find((t) => t.role === "main");
  const chain = tools.filter((t) => t.step != null);
  const steps = [...new Set(chain.map((t) => t.step))].sort((a, b) => a - b).map((s) => chain.filter((t) => t.step === s));
  const byName = new Map(chain.map((t) => [t.name, t]));
  const why = new Map(), queue = main ? [main.name] : [];
  const req = new Set(queue);
  while (queue.length) {
    const u = byName.get(queue.shift());
    for (const x of u.needs || []) {
      if (x.required === false || x.kind === "fix" || !byName.has(x.tool) || req.has(x.tool)) continue;
      req.add(x.tool); why.set(x.tool, { by: u.name, reason: x.reason }); queue.push(x.tool);
    }
  }
  const needed = chain.filter((t) => req.has(t.name) && !t.only_if);
  const missing = needed.filter((t) => !flat.includes(t.name));
  return { main, chain, steps, req, why, needed, missing };
}

function Need({ x }) {
  const tool = <code>{short(x.tool)}</code>;
  const stale = x.stale && <span className="ti-stale"> (may be out of date)</span>;
  if (x.kind === "fix") return <li className="soft">if it reports a problem, {tool} fixes it: <Text s={x.reason} />{stale}</li>;
  if (x.required === false) return <li className="soft">may use {tool} (optional): <Text s={x.reason} />{stale}</li>;
  return <li><span className="ti-verb">needs</span> {tool}<span className="ti-why">: <Text s={x.reason} /></span>{stale}</li>;
}

function Station({ t, a }) {
  const isMain = t === a.main, optional = !a.req.has(t.name);
  return (
    <div className={"ti-station" + (isMain ? " main" : "") + (optional ? " opt" : "")}>
      <div className="ti-title">
        <Name name={t.name} />
        {isMain && <span className="ti-note main">does the task</span>}
        {optional && <span className="ti-note">optional</span>}
        {t.only_if && <span className="ti-note">only if {t.only_if.join(", ")}</span>}
        {a.missing.includes(t) && <span className="ti-note miss">search alone misses this</span>}
      </div>
      {t.description && <p className="ti-desc" title={t.description}>{t.description}</p>}
      {(t.needs || []).length > 0 && <ul className="ti-needs">{t.needs.map((x) => <Need key={x.kind + x.tool} x={x} />)}</ul>}
    </div>
  );
}

function Route({ a }) {
  return (
    <ol className="ti-route" aria-label="Steps in run order">
      {a.steps.map((group, i) => {
        const last = group.includes(a.main), opt = group.every((t) => !a.req.has(t.name));
        return (
          <li key={i} className={"ti-stop" + (last ? " last" : "") + (opt ? " opt" : "") + (group.length > 1 ? " par" : "")}>
            <span className="ti-dot" aria-hidden="true">{i + 1}</span>
            <div>
              <span className="sr-only">Step {i + 1}. </span>
              <div className="ti-platforms" style={{ "--n": Math.min(group.length, 2) }}>{group.map((t) => <Station key={t.name} t={t} a={a} />)}</div>
              {group.length > 1 && <p className="ti-par">These {group.length} can run at the same time.</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function Compare({ a, flat }) {
  const inChain = new Set(a.chain.map((t) => t.name));
  return (
    <aside className="ti-compare panel" aria-label="Search alone compared with Toolgraph">
      <div className="panel-head ti-head">Search alone returns <span><span className="ti-tick">✓</span> one of the steps</span></div>
      <ul className="ti-flat">
        {flat.map((n) => (
          <li key={n} className={inChain.has(n) ? "hit" : ""}>
            <span className="ti-tick" aria-hidden="true">{inChain.has(n) ? "✓" : ""}</span>
            <code>{short(n)}</code>
            {inChain.has(n) && <span className="sr-only"> (one of the steps)</span>}
          </li>
        ))}
      </ul>
      <div className="ti-verdict">
        {a.missing.length ? (
          <>
            <p>Search alone leaves out <strong>{a.missing.length} of the {a.needed.length}</strong> tools this task needs:</p>
            <ul>
              {a.missing.map((t) => {
                const w = a.why.get(t.name);
                return <li key={t.name}><code>{short(t.name)}</code>{w && <> ({short(w.by)} needs it: <Text s={w.reason} />)</>}</li>;
              })}
            </ul>
          </>
        ) : (
          <p className="ok">Search alone finds them all; Toolgraph adds the order and the reasons.</p>
        )}
      </div>
    </aside>
  );
}

function Picks({ names, onPick }) {
  return <div className="ti-picks">{names.map((n) => <button key={n} type="button" className="ti-pick" onClick={() => onPick(n)}><code>{n}</code></button>)}</div>;
}

const KW = /\b(MATCH|OPTIONAL|WHERE|WITH|RETURN|ORDER BY|LIMIT|CALL|YIELD|UNWIND|SEARCH|CASE|WHEN|THEN|ELSE|END|AND|OR|NOT|IN|AS|DESC|EXISTS)\b/;
const Cy = ({ s }) => s.split(KW).map((p, i) => (i % 2 ? <b key={i}>{p}</b> : p));

function Cypher({ qs }) {
  if (!qs || !qs.length) return null;
  const ms = qs.reduce((s, q) => s + q.ms, 0);
  return (
    <details className="ti-cypher">
      <summary>The Cypher Relate ran <span>{qs.length} statements, {ms.toFixed(1)} ms</span></summary>
      {qs.map((q, i) => (
        <div key={i} className="ti-q">
          <div className="ti-qhead">{q.rows} {q.rows === 1 ? "row" : "rows"} in {q.ms} ms</div>
          <pre className="log"><Cy s={q.cypher.trim()} /></pre>
        </div>
      ))}
    </details>
  );
}

function Result({ res, onPick, store }) {
  const { data, task, main: chosen } = res;
  const tools = data.tools.filter((t) => t.kind !== "skill"), flat = data.flat || [];
  const a = analyse(tools, flat);
  const explorer = `/explorer?scene=find&store=${store}&task=${encodeURIComponent(task)}`;
  const foot = (
    <div className="ti-foot">
      <Cypher qs={data.cypher} />
      <a href={explorer}>Open in the explorer</a> <span className="ti-faint">to see these steps on the whole graph.</span>
    </div>
  );

  if (!a.main) return (
    <div className="ti-result">
      <div className="ti-msg">
        <p>No tool in this catalog can do this task.</p>
        {(data.near || []).length > 0 && <><p className="ti-faint">The nearest tools, if one of them fits:</p><Picks names={data.near} onPick={onPick} /></>}
      </div>
      {foot}
    </div>
  );

  if (a.main.weak_match) return (
    <div className="ti-result">
      <div className="ti-msg">
        <p><strong>No confident match:</strong> search matches words without a key. Which tool does it?</p>
        <Picks names={[a.main.name, ...(a.main.other_matches || [])]} onPick={onPick} />
        <p className="ti-faint">Or none of them: this catalog may have no tool for it. Picking one shows its steps.</p>
      </div>
      {foot}
    </div>
  );

  return (
    <div className="ti-result">
      <p className="ti-faint ti-chosen">Steps for “{task}”, in the order an agent should run them.
        {chosen && <> You picked <code>{short(chosen)}</code> as the tool that does it.</>}</p>
      {a.main.confirm && (
        <div className="ti-msg warn">
          <p><code>{short(a.main.name)}</code> deletes or overwrites data, and word search picked it. Is it the right tool?</p>
          <Picks names={[a.main.name, ...(a.main.other_matches || [])]} onPick={onPick} />
        </div>
      )}
      <div className="ti-grid">
        <Route a={a} />
        <Compare a={a} flat={flat} />
      </div>
      {foot}
    </div>
  );
}

export default function TryIt() {
  const [store, setStore] = useState("large");
  const [task, setTask] = useState("");
  const [res, setRes] = useState({ status: "idle" });
  const seq = useRef(0);
  const examples = STORES.find((s) => s.id === store).examples;

  async function run(text, main, st = store) {
    const q = text.trim();
    if (!q) return;
    const id = ++seq.current;
    setRes({ status: "loading", task: q, main });
    const url = `/api/find?store=${st}&task=${encodeURIComponent(q)}` + (main ? `&main=${encodeURIComponent(main)}` : "");
    try {
      const data = await getJSON(url);
      if (id === seq.current) setRes({ status: "done", task: q, main, data });
    } catch (e) {
      if (id === seq.current) setRes({ status: "error", task: q, main, error: e.message });
    }
  }

  const switchStore = (id) => { seq.current++; setStore(id); setRes({ status: "idle" }); };
  const example = (ex) => { setTask(ex); run(ex); };

  return (
    <section id="try-it" className="section ti">
      <div className="wrap">
        <h2>Try it with your own task</h2>
        <p className="lead">Type what you want an agent to do. Toolgraph returns every step in order, with the reason, and shows what
          search alone would have missed.</p>

        <div className="panel ti-console">
          <div className="ti-bar">
            <div className="ti-seg" role="group" aria-label="Tool catalog">
              {STORES.map((s) => (
                <button key={s.id} type="button" aria-pressed={store === s.id} onClick={() => store !== s.id && switchStore(s.id)}>{s.label}</button>
              ))}
            </div>
            <span className="ti-faint">No API key needed. Without one, search matches words.</span>
          </div>

          <form className="ti-form" onSubmit={(e) => { e.preventDefault(); run(task); }}>
            <label className="sr-only" htmlFor="ti-task">Task for the agent</label>
            <input id="ti-task" value={task} onChange={(e) => setTask(e.target.value)} placeholder="Describe a task, for example: review a github pull request"
              autoComplete="off" spellCheck="false" />
            <button className="btn btn-primary" disabled={!task.trim() || res.status === "loading"}>Find</button>
          </form>
          <div className="ti-examples">
            <span className="ti-faint">Examples</span>
            {examples.map((ex) => <button key={ex} type="button" className="ti-chip" onClick={() => example(ex)}>{ex}</button>)}
          </div>

          <div className="ti-out" aria-live="polite" aria-busy={res.status === "loading"}>
            {res.status === "idle" && (
              <div className="ti-empty">
                <span className="ti-ghost" aria-hidden="true"><i /><i /><i /></span>
                <p>Pick an example or type your own task. The steps show up here, in the order an agent should run them.</p>
              </div>
            )}
            {res.status === "loading" && (
              <div className="ti-empty loading">
                <span className="ti-ghost" aria-hidden="true"><i /><i /><i /></span>
                <p>Asking Relate for the steps of “{res.task}”…</p>
              </div>
            )}
            {res.status === "error" && (
              <div className="ti-msg bad">
                <p>Could not get an answer from the Toolgraph server. Is app.py running? Start it with{" "}
                  <code>.venv/bin/python app.py</code> (port 8000), then try again.</p>
                <p className="ti-faint"><code>{res.error}</code></p>
                <button type="button" className="btn btn-ghost" onClick={() => run(res.task, res.main)}>Try again</button>
              </div>
            )}
            {res.status === "done" && <Result res={res} store={store} onPick={(n) => run(res.task, n)} />}
          </div>
        </div>
      </div>
    </section>
  );
}
