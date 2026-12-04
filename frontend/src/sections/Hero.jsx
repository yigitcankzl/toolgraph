import "./Hero.css";

// The cold open from the recorded runs (same model, same request), drawn as two transit lines.
// Two layouts share one drawing: wide for desktop, tall for phones.
const STOPS = [
  ["list tables", "sqlite.list_tables"],
  ["read the items table", "sqlite.read_query"],
  ["write the row", "sqlite.write_query"],
];

const LAYOUTS = {
  wide: {
    box: "40 0 1000 270", req: [80, 90], reqLabel: [64, 46, "start"],
    main: "M80 90H960", stops: [[300, 90], [520, 90], [740, 90]], ok: [960, 90],
    label: (x, y) => [x, y + 38, "middle"], sub: (x, y) => [x, y + 58, "middle"],
    mainTag: [410, 94.5, "middle"],
    fail: "M80 90L180 190H960", failStop: [740, 190], bad: [960, 190], failTag: [410, 194.5, "middle"],
  },
  tall: {
    box: "0 0 340 420", req: [16, 70], reqLabel: [4, 30, "start"],
    main: "M16 70V370", stops: [[16, 145], [16, 220], [16, 295]], ok: [16, 370],
    label: (x, y) => [x + 20, y + 1, "start"], sub: (x, y) => [x + 20, y + 18, "start"],
    mainTag: [36, 104, "start"],
    fail: "M16 70H166L196 100V370", failStop: [196, 295], bad: [196, 370], failTag: [216, 168, "start"],
  },
};

function Text({ at, className, children }) {
  const [x, y, anchor] = at;
  return <text x={x} y={y} textAnchor={anchor} className={className}>{children}</text>;
}

function Route({ kind }) {
  const L = LAYOUTS[kind];
  const [rx, ry] = L.req;
  return (
    <svg className={`route route-${kind}`} viewBox={L.box} role="img"
         aria-label="Two routes for the request: add the Graph Mug to the shop. With Toolgraph the agent lists the tables, reads the items table, then writes the row, and the mug is added. With search alone it jumps straight to creating a new table, and the shop's items table is left unchanged.">
      {/* search alone: faint, dashed, wrong */}
      <g className="fail">
        <path d={L.fail} />
        <Text at={L.failTag} className="tag">search alone</Text>
        <circle className="stop-faint" cx={L.failStop[0]} cy={L.failStop[1]} r="6" />
        <Text at={L.label(...L.failStop)} className="label faint">create a new table</Text>
        <Text at={L.sub(...L.failStop)} className="tool">sqlite.create_table</Text>
        <g transform={`translate(${L.bad[0]} ${L.bad[1]})`}>
          <circle className="end-bad" r="12" />
          <path className="mark-bad" d="M-4.5-4.5l9 9m0-9l-9 9" />
        </g>
        <Text at={L.label(...L.bad)} className="label faint">items unchanged</Text>
      </g>

      {/* with Toolgraph: the violet line that draws itself */}
      <path className="line" d={L.main} pathLength="1" />
      <Text at={L.mainTag} className="tag tag-violet">with Toolgraph</Text>
      {STOPS.map(([label, tool], i) => {
        const [x, y] = L.stops[i];
        return (
          <g key={tool} className="stop" style={{ "--i": i + 1 }}>
            <circle cx={x} cy={y} r="6" />
            <Text at={L.label(x, y)} className="label">{label}</Text>
            <Text at={L.sub(x, y)} className="tool">{tool}</Text>
          </g>
        );
      })}
      <g className="stop" style={{ "--i": 4 }}>
        <g transform={`translate(${L.ok[0]} ${L.ok[1]})`}>
          <circle className="end-ok" r="12" />
          <path className="mark-ok" d="M-5 0l3.5 3.5L5.5-4" />
        </g>
        <Text at={L.label(...L.ok)} className="label">added to items</Text>
      </g>

      {/* the request both routes start from */}
      <circle className="req-ring" cx={rx} cy={ry} r="11" />
      <circle className="req-dot" cx={rx} cy={ry} r="4" />
      <Text at={L.reqLabel} className="req-label">Add the Graph Mug to the shop</Text>
    </svg>
  );
}

export default function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-bg" aria-hidden="true" />
      <div className="wrap hero-inner">
        <h1 id="hero-title">Agents pick the right tool, then skip the steps it needs first.</h1>
        <p className="hero-sub">
          Toolgraph keeps a map of what every tool needs first in Neo4j Relate, so the agent asks once and gets
          every step, in order, with the reason.
        </p>
        <div className="hero-actions">
          <a className="btn btn-primary" href="#demo">Watch an agent get it wrong</a>
          <a className="btn btn-ghost" href="#try-it">Try a task</a>
        </div>
        <figure className="hero-route">
          <Route kind="wide" />
          <Route kind="tall" />
          <figcaption>
            From a recorded run, same model both times. Searching alone, the agent made a new table, wrote the mug
            there and said it worked.
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
