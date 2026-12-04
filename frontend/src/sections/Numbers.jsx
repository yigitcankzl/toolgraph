import "./Numbers.css";

const RESULTS = "https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md";
const HELD_OUT = `${RESULTS}#large-real-catalog-held-out-tasks-large_agentpy-v3-prereg-large-real-catalog-held-out-tasks`;

// each figure as RESULTS.md states it, with its own condition
const FACTS = [
  { big: "45", unit: "of 48", href: HELD_OUT,
    text: "held-out tasks done with Toolgraph, against 19 of 48 with the 10 nearest tools from search." },
  { big: "1/5", unit: "the tokens", href: HELD_OUT,
    text: "of loading all 126 tools into the prompt: 17.9k against 87.8k a run. That arm finished 43 of 48, with 3 failed calls to Toolgraph's 20." },
  { big: "59%", unit: "vs 5%", href: `${RESULTS}#current-numbers`,
    text: "of 786 held-out requests on a 573-tool benchmark get every tool they need among the 15 returned, against embedding search. With 20 hand-labelled tools and three builder models: 80%." },
];

export default function Numbers() {
  return (
    <section id="numbers" className="section numbers" aria-labelledby="numbers-title">
      <div className="wrap">
        <div className="numbers-head">
          <h2 id="numbers-title">Measured on real tools, with the bar set before the runs.</h2>
          <p>8 tasks written after the graph was built, 126 real tools from 15 official MCP servers, two models, three
            runs each, checked on the servers afterwards.</p>
        </div>
        <dl className="numbers-list">
          {FACTS.map((f) => (
            <div key={f.big}>
              <dt><span className="numbers-big">{f.big}</span> <span className="numbers-unit">{f.unit}</span></dt>
              <dd>{f.text} <a href={f.href}>Details</a></dd>
            </div>
          ))}
        </dl>
        <p className="numbers-run">Every number reruns without a key: <code>reproduce.py</code> rebuilds the benchmark table
          from the committed graphs, and <code>./check.sh</code> re-scores the recorded runs from their logs (it needs <code>uvx</code>).</p>
      </div>
    </section>
  );
}
