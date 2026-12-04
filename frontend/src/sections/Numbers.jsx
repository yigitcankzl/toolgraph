import "./Numbers.css";

const FACTS = [
  { big: "45", unit: "of 48", text: "tasks done, against 19 of 48 with search alone." },
  { big: "46", unit: "of 48", text: "done on 1,003 tools, too many to give the agent at all." },
  { big: "1/5", unit: "the tokens", text: "for about the same result as loading every tool." },
];

export default function Numbers() {
  return (
    <section id="numbers" className="section numbers" aria-labelledby="numbers-title">
      <div className="wrap">
        <div className="numbers-head">
          <h2 id="numbers-title">Measured on real tools, with the bar set before the runs.</h2>
          <p>8 new tasks the graph had never seen, 126 real tools from 15 official MCP servers, two models, three runs each.</p>
        </div>
        <dl className="numbers-list">
          {FACTS.map((f) => (
            <div key={f.text}>
              <dt><span className="numbers-big">{f.big}</span> <span className="numbers-unit">{f.unit}</span></dt>
              <dd>{f.text}</dd>
            </div>
          ))}
        </dl>
        <a className="numbers-link" href="https://github.com/yigitcankzl/toolgraph/blob/main/RESULTS.md">How we measured</a>
      </div>
    </section>
  );
}
