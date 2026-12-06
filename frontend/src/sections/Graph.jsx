import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { getJSON, short } from "../api.js";
import "./Graph.css";

// The tool graph from /api/graph, drawn as plain SVG with a static layout: every MCP server is a region, its tools
// sit inside it, and a thin line joins a tool to one it needs first (DEPENDS_ON). Nothing moves until a route is lit.
//
// Reuse in any section:
//   const graph = useGraph("large");
//   <ToolGraph graph={graph} lit={lightRoute(["sqlite.list_tables", "sqlite.read_query", "sqlite.write_query"])} />
// lit: { steps: [{name, step, main?, opt?, num?}], edges: [{from, to, reason?, required?}], flat: [names] }

const cache = new Map();
// a store's graph, fetched once per page; prefetchGraph asks for it ahead (the hero warms the 1,003-tool catalog on idle)
function cached(store) {
  if (!cache.has(store)) {
    const c = { p: getJSON(`/api/graph?store=${store}`) };
    c.p.then((g) => { c.data = g; }, () => cache.delete(store));
    cache.set(store, c);
  }
  return cache.get(store);
}
export const prefetchGraph = (store) => { cached(store); };
export function useGraph(store = "large") {
  const [graph, setGraph] = useState(() => cache.get(store)?.data || null);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (graph) return;
    let live = true;
    const c = cached(store);
    c.p.then((g) => { if (live) setGraph(g); }, (e) => { if (live) setError(e); });
    return () => { live = false; };
  }, [store, graph]);
  return error ? { error } : graph;
}

// A recorded run's calls, in order, as a lit route: one step per distinct tool, a line from each to the next.
export function lightRoute(names) {
  const seen = [];
  for (const n of names) if (!seen.includes(n)) seen.push(n);
  return { steps: seen.map((name, i) => ({ name, step: i + 1 })), edges: seen.slice(1).map((to, i) => ({ from: seen[i], to })), flat: [] };
}

// A /api/find answer as a lit route: the chain in run order, the needs-first edges inside it, and plain search's picks.
// The steps are numbered as find_tools numbers them, so the page shows the run order an agent gets over MCP; a step
// that runs only if a check reports a problem (only_if) is kept, unnumbered (opt).
export function litFromFind(data) {
  const tools = data?.tools || [];
  const chain = tools.filter((t) => t.step != null && t.kind !== "skill");
  const byName = new Map(chain.map((t) => [t.name, t]));
  const req = new Set(chain.filter((t) => !t.only_if).map((t) => t.name));
  const levels = [...new Set(chain.filter((t) => req.has(t.name)).map((t) => t.step))].sort((a, b) => a - b);
  const edges = [];
  for (const t of chain)
    for (const x of t.needs || [])
      if (byName.has(x.tool) && x.kind !== "fix") edges.push({ from: x.tool, to: t.name, reason: x.reason, kind: x.kind, required: !!x.required && req.has(t.name) && req.has(x.tool) });
  // must: reached from the main tool over required edges only; a numbered step reached over an optional edge
  // ("may use", as find_tools' text says) is not counted as required
  const must = new Set(chain.filter((t) => t.role === "main").map((t) => t.name));
  for (let grew = true; grew;) {
    grew = false;
    for (const t of chain) if (must.has(t.name))
      for (const x of t.needs || []) if (x.required && byName.has(x.tool) && req.has(x.tool) && !must.has(x.tool)) { must.add(x.tool); grew = true; }
  }
  const steps = chain.map((t) => ({ name: t.name, step: t.step, main: t.role === "main", opt: !req.has(t.name), may: req.has(t.name) && !must.has(t.name), num: req.has(t.name) ? levels.indexOf(t.step) + 1 : null }));
  return { steps, edges, flat: data?.flat || [] };
}

export const edgeKey = (e) => `${e.from}>${e.to}`;

// ---- layout: deterministic, computed once per width -------------------------------------------------------------

const LABEL_PX = 7.1; // Geist at 12px, average glyph width

function clusterShape(ids, edges) {
  // a small force layout inside one server, seeded on a sunflower so it is the same on every load
  const n = ids.length, idx = new Map(ids.map((id, i) => [id, i]));
  const deg = ids.map(() => 0), links = [];
  for (const e of edges) {
    const a = idx.get(e.source), b = idx.get(e.target);
    if (a == null || b == null || a === b) continue;
    links.push([a, b]); deg[a]++; deg[b]++;
  }
  // hubs in the middle: the sunflower's inner seats go to the most connected tools
  const order = ids.map((_, i) => i).sort((a, b) => deg[b] - deg[a] || (ids[a] < ids[b] ? -1 : 1));
  const p = new Array(n);
  order.forEach((i, k) => {
    const r = 0.62 * Math.sqrt(k + 0.5), t = k * 2.39996;
    p[i] = [r * Math.cos(t), r * Math.sin(t)];
  });
  for (let it = 0; it < 160; it++) {
    const f = p.map(() => [0, 0]), cool = 0.08 * (1 - it / 160) + 0.01;
    for (let i = 0; i < n; i++)
      for (let j = i + 1; j < n; j++) {
        const dx = p[i][0] - p[j][0], dy = p[i][1] - p[j][1], d2 = dx * dx + dy * dy + 1e-4, d = Math.sqrt(d2);
        if (d > 2.2) continue;
        const k = 0.5 / d2;
        f[i][0] += (dx / d) * k; f[i][1] += (dy / d) * k; f[j][0] -= (dx / d) * k; f[j][1] -= (dy / d) * k;
      }
    for (const [a, b] of links) {
      const dx = p[b][0] - p[a][0], dy = p[b][1] - p[a][1], d = Math.sqrt(dx * dx + dy * dy) + 1e-4, k = (d - 1) * 0.3;
      f[a][0] += (dx / d) * k; f[a][1] += (dy / d) * k; f[b][0] -= (dx / d) * k; f[b][1] -= (dy / d) * k;
    }
    for (let i = 0; i < n; i++) {
      f[i][0] -= p[i][0] * 0.06; f[i][1] -= p[i][1] * 0.06;
      const m = Math.hypot(f[i][0], f[i][1]), s = m > 1 ? 1 / m : 1;
      p[i][0] += f[i][0] * s * cool * 4; p[i][1] += f[i][1] * s * cool * 4;
    }
  }
  for (let it = 0; it < 60; it++) // no two tools closer than 0.9 apart, so a lit pair never overlaps
    for (let i = 0; i < n; i++)
      for (let j = i + 1; j < n; j++) {
        const dx = p[i][0] - p[j][0], dy = p[i][1] - p[j][1], d = Math.hypot(dx, dy) || 1e-3;
        if (d >= 0.9) continue;
        const k = (0.9 - d) / 2 / d;
        p[i][0] += dx * k; p[i][1] += dy * k; p[j][0] -= dx * k; p[j][1] -= dy * k;
      }
  const cx = p.reduce((s, q) => s + q[0], 0) / n, cy = p.reduce((s, q) => s + q[1], 0) / n;
  const pts = p.map(([x, y]) => [x - cx, y - cy]);
  return { pts, r: Math.max(0.35, ...pts.map(([x, y]) => Math.hypot(x, y))) };
}

function pack(clusters, unit, aspect) {
  // largest first, each on the first free spot of a tight, widened spiral around the middle; the gap leaves room
  // for the server name above each region
  const placed = [];
  for (const c of clusters) {
    const R = Math.max(c.shape.r * unit + 12, (c.server.length * LABEL_PX) / 2 + 4);
    let x = 0, y = 0;
    if (placed.length)
      for (let t = 0; ; t += 0.05) {
        const r = t * 2.5;
        x = Math.cos(t) * r * aspect; y = Math.sin(t) * r;
        if (placed.every((q) => Math.hypot(q.x - x, q.y - y) >= q.R + R + 22)) break;
      }
    placed.push({ ...c, x, y, R });
  }
  const x0 = Math.min(...placed.map((q) => q.x - q.R)), x1 = Math.max(...placed.map((q) => q.x + q.R));
  const y0 = Math.min(...placed.map((q) => q.y - q.R - 18)), y1 = Math.max(...placed.map((q) => q.y + q.R));
  return { placed, x0, y0, w: x1 - x0, h: y1 - y0 };
}

export function layoutGraph(graph, width, aspect) {
  const tools = graph.nodes.filter((n) => !n.skill);
  const ids = new Set(tools.map((t) => t.id));
  const edges = graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  const groups = new Map();
  for (const t of tools) (groups.get(t.server) || groups.set(t.server, []).get(t.server)).push(t.id);
  const clusters = [...groups].map(([server, list]) => ({ server, ids: list.sort(), shape: clusterShape(list, edges) }))
    .sort((a, b) => b.ids.length - a.ids.length || (a.server < b.server ? -1 : 1));
  // pick the spacing between tools so the packed regions fill the width (labels keep their pixel size)
  let unit = 24, P = pack(clusters, unit, aspect);
  for (let i = 0; i < 6; i++) {
    unit *= Math.min(1.6, Math.max(0.6, width / P.w));
    unit = Math.min(unit, 40);
    P = pack(clusters, unit, aspect);
  }
  const s = Math.min(1, width / P.w), pad = 4;
  const ox = (width - P.w * s) / 2 - P.x0 * s, oy = pad - P.y0 * s;
  const pos = new Map(), regions = [];
  for (const c of P.placed) {
    const cx = c.x * s + ox, cy = c.y * s + oy;
    c.ids.forEach((id, i) => pos.set(id, { x: cx + c.shape.pts[i][0] * unit * s, y: cy + c.shape.pts[i][1] * unit * s, server: c.server }));
    regions.push({ server: c.server, x: cx, y: cy, r: c.shape.r * unit * s + 12, n: c.ids.length });
  }
  const rank = new Map(regions.map((r, i) => [r.server, i])); // largest server first: the intro grows from the middle out
  return { pos, regions, rank, edges, width, height: P.h * s + pad * 2, tools: tools.length, desc: new Map(tools.map((t) => [t.id, t.description])) };
}

// lit tools get a name label; each takes the free side (right, left, above, below) that collides least.
// Works on screen positions; returns offsets from the node, so labels ride along while the view moves.
function placeLabels(items, regions, width, segments = []) {
  const boxes = [...segments, ...regions.map((r) => {
    const w = r.server.length * 6.6;
    return [r.x - w / 2, r.y - r.r - 14, r.x + w / 2, r.y - r.r];
  }), ...items.map(({ p }) => [p.x - 11, p.y - 11, p.x + 11, p.y + 11])];
  const out = new Map();
  for (const { name, p, alt } of items) {
    const w = short(name).length * LABEL_PX, h = 15;
    const cands = [
      [14, 4, "start", [p.x + 12, p.y - h / 2, p.x + 14 + w, p.y + h / 2]],
      [-14, 4, "end", [p.x - 14 - w, p.y - h / 2, p.x - 12, p.y + h / 2]],
      [0, -15, "middle", [p.x - w / 2, p.y - 15 - h + 4, p.x + w / 2, p.y - 13]],
      [0, 24, "middle", [p.x - w / 2, p.y + 12, p.x + w / 2, p.y + 26]],
    ];
    let best = null, bestScore = Infinity;
    cands.forEach((c, k) => {
      const [a0, b0, a1, b1] = c[3];
      let score = k * 0.5 + (a0 < 0 || a1 > width ? 1000 : 0);
      for (const [x0, y0, x1, y1] of boxes) {
        const ox = Math.min(a1, x1) - Math.max(a0, x0), oy = Math.min(b1, y1) - Math.max(b0, y0);
        if (ox > 0 && oy > 0) score += ox * oy;
      }
      if (score < bestScore) { bestScore = score; best = c; }
    });
    if (alt && bestScore > 30) continue; // a quiet name that would sit on something else is left out
    boxes.push(best[3]);
    out.set(name, best);
  }
  return out;
}

// the view: a centre (layout px) and a zoom; zoom only spreads positions, dots and text keep their pixel size
const home = (L) => ({ cx: L.width / 2, cy: L.height / 2, z: 1 });
function fitView(L, names, bare) {
  const pts = names.map((n) => L.pos.get(n)).filter(Boolean);
  if (!pts.length) return home(L);
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const padX = bare ? 36 : Math.min(170, L.width * 0.3), padY = bare ? 40 : 60; // bare: no names beside the dots
  // in a dense catalog (1,003 tools) a server's tools sit a few px apart: zoom past the usual cap until the closest two
  // lit steps are ~36 px apart, so a step's marker never hides another's
  let near = Infinity;
  for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) near = Math.min(near, Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y));
  const cap = Math.min(80, Math.max(bare ? 5 : 3, 36 / Math.max(near, 0.1)));
  const z = Math.max(1, Math.min(cap, (L.width - 2 * padX) / Math.max(x1 - x0, 1), (L.height - 2 * padY) / Math.max(y1 - y0, 1)));
  const hw = L.width / 2 / z, hh = L.height / 2 / z;
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  return { cx: clamp((x0 + x1) / 2, hw, L.width - hw), cy: clamp((y0 + y1) / 2, hh, L.height - hh), z };
}
// a region's radius at zoom z: its tools spread with the zoom, the 12 px margin round them stays
const zoomR = (r, z) => (r.r - 12) * z + 12;
const project = (L, v) => (p) => ({ x: (p.x - v.cx) * v.z + L.width / 2, y: (p.y - v.cy) * v.z + L.height / 2 });

function useView(L, target) {
  const [view, setView] = useState(null);
  const cur = useRef(null);
  const key = target && `${target.cx.toFixed(1)},${target.cy.toFixed(1)},${target.z.toFixed(3)}`;
  useEffect(() => {
    if (!target) return;
    const from = cur.current;
    const still = !from || (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
    if (still) { cur.current = target; setView(target); return; }
    let raf, t0;
    const tick = (t) => {
      t0 ??= t;
      const k = Math.min(1, (t - t0) / 700), e = k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2;
      const v = { cx: from.cx + (target.cx - from.cx) * e, cy: from.cy + (target.cy - from.cy) * e, z: from.z + (target.z - from.z) * e };
      cur.current = v; setView(v);
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return view && L ? view : target;
}

function useWidth(ref) {
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width / 8) * 8));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

// stage: how far the route has been revealed. 0: plain search's picks only; k: steps 1..k; undefined: everything.
// Once a step is lit the view moves in on the route; a button goes back to all the tools.
export default function ToolGraph({ graph, lit, stage, active, onActive, label, className = "" }) {
  const box = useRef(null);
  const width = useWidth(box);
  const narrow = width && width < 560;
  const L = useMemo(() => (graph && !graph.error && width ? layoutGraph(graph, width, narrow ? 0.8 : 1.75) : null), [graph, width, narrow]);
  const [tip, setTip] = useState(null);
  const [wide, setWide] = useState(false); // the reader asked for the whole graph
  const routeKey = (lit?.steps || []).map((s) => s.name).join();
  useEffect(() => setWide(false), [routeKey]);

  const full = stage == null ? Infinity : stage;
  const shownSteps = (lit?.steps || []).filter((s) => s.step <= full && L?.pos.has(s.name));
  const shown = new Set(shownSteps.map((s) => s.name));
  const flat = new Set(lit?.flat || []);
  const litEdges = (lit?.edges || []).filter((e) => shown.has(e.from) && shown.has(e.to));
  const on = lit && (lit.steps?.length || lit.flat?.length);
  const canZoom = shownSteps.length > 0;
  const done = canZoom && shownSteps.length === (lit.steps || []).filter((s) => L?.pos.has(s.name)).length;
  const numOf = new Map(shownSteps.map((s) => [s.name, s.opt ? null : (s.num ?? s.step)]));

  const target = useMemo(() => (L ? (canZoom && !wide ? fitView(L, lit.steps.map((s) => s.name), narrow) : home(L)) : null),
    [L, canZoom, wide, routeKey, narrow]); // eslint-disable-line react-hooks/exhaustive-deps
  const view = useView(L, target);
  const labels = useMemo(() => {
    // names beside the dots: not on a phone (the list under the graph names the steps), not on the whole-graph view
    if (!L || !target || narrow || wide) return new Map();
    const P = project(L, target);
    const items = shownSteps.map((s) => ({ name: s.name, p: P(L.pos.get(s.name)) }));
    // close up, plain search's other picks get a quiet name too, so its choice can be read in the graph
    if (target.z >= 1.6)
      for (const id of flat)
        if (!shown.has(id) && L.pos.has(id)) {
          const p = P(L.pos.get(id));
          if (p.x > 0 && p.x < L.width && p.y > 0 && p.y < L.height) items.push({ name: id, p, alt: true });
        }
    const segments = [];
    for (const e of litEdges) {
      const a = P(L.pos.get(e.from)), b = P(L.pos.get(e.to)), n = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 6);
      for (let i = 1; i < n; i++) {
        const x = a.x + ((b.x - a.x) * i) / n, y = a.y + ((b.y - a.y) * i) / n;
        segments.push([x - 2, y - 2, x + 2, y + 2]);
      }
    }
    return placeLabels(items, L.regions.map((r) => ({ ...P(r), r: zoomR(r, target.z), server: r.server })), L.width, segments);
  }, [L, target, narrow, wide, shownSteps.map((s) => s.name).join(), [...flat].join()]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!L || !view) return (
    <div ref={box} className={`tg ${className}`}>
      {graph?.error ? <p className="tg-err">The tool graph needs the local server (app.py) to load.</p>
        : <p className="tg-wait" role="status">Loading the tool graph</p>}
    </div>
  );
  const P = project(L, view), at = new Map([...L.pos].map(([id, p]) => [id, P(p)]));
  const hoverNode = (id) => () => {
    const p = at.get(id);
    setTip({ x: p.x, y: p.y, title: id, body: L.desc.get(id) });
  };

  return (
    <div ref={box} className={`tg ${on ? "tg-on" : ""} ${narrow ? "tg-narrow" : ""} ${className}`}
         style={{ "--gap": `${Math.min(40, 800 / Math.max(1, L.regions.length)).toFixed(1)}ms` }}>
      <svg width={L.width} height={L.height} viewBox={`0 0 ${L.width} ${L.height}`} role="img" aria-label={label}
           onMouseLeave={() => { setTip(null); onActive?.(null); }}>
        <g className="tg-regions" aria-hidden="true">
          {L.regions.map((r, i) => {
            const c = P(r), rr = zoomR(r, view.z), hw = (r.server.length * 6.6) / 2, ty = c.y - rr - 5;
            const named = c.x - hw > 0 && c.x + hw < L.width && ty > 12 && ty < L.height; // a name cut by the edge is left out
            return (
              <g key={r.server} style={{ "--i": i }}>
                <circle className="tg-region" cx={c.x} cy={c.y} r={rr} />
                {named && <text className="tg-server" x={c.x} y={ty} textAnchor="middle">{r.server}</text>}
              </g>
            );
          })}
        </g>
        <g className="tg-edges" aria-hidden="true">
          {L.edges.map((e) => {
            const a = at.get(e.source), b = at.get(e.target);
            return <line key={e.source + ">" + e.target} x1={a.x} y1={a.y} x2={b.x} y2={b.y} />;
          })}
        </g>
        <g className="tg-nodes" aria-hidden="true">
          {[...at].map(([id, p]) => (
            <circle key={id} className={flat.has(id) && full >= 0 ? "tg-node tg-near" : "tg-node"} cx={p.x} cy={p.y} r="3" style={{ "--i": L.rank.get(L.pos.get(id).server) }}
                    onMouseEnter={hoverNode(id)} onMouseLeave={() => setTip(null)} />
          ))}
        </g>
        <g className="tg-flat" aria-hidden="true">
          {[...flat].filter((id) => at.has(id)).map((id) => {
            const p = at.get(id);
            const lb = !shown.has(id) && labels.get(id);
            return (
              <g key={id}>
                <circle className="tg-ring" cx={p.x} cy={p.y} r={shown.has(id) ? 12.5 : 8} />
                {lb && <text className="tg-alt" x={p.x + lb[0]} y={p.y + lb[1]} textAnchor={lb[2]}>{short(id)}</text>}
              </g>
            );
          })}
        </g>
        <g className="tg-route" aria-hidden="true">
          {litEdges.map((e) => {
            const a = at.get(e.from), b = at.get(e.to), k = edgeKey(e);
            const d = Math.hypot(b.x - a.x, b.y - a.y) || 1, ux = (b.x - a.x) / d, uy = (b.y - a.y) / d;
            const x1 = a.x + ux * 10, y1 = a.y + uy * 10, x2 = b.x - ux * 11, y2 = b.y - uy * 11;
            return (
              <g key={k} className={"tg-link" + (e.required === false ? " opt" : "") + (active === k ? " active" : "")}
                 onMouseEnter={() => { onActive?.(k); if (e.reason) setTip({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, title: `${short(e.from)} runs before ${short(e.to)}${e.required === false ? " (optional)" : ""}`, body: e.reason }); }}
                 onMouseLeave={() => { onActive?.(null); setTip(null); }}>
                <line className="tg-hit" x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
                <line className="tg-line" x1={x1} y1={y1} x2={x2} y2={y2} pathLength={e.required === false ? undefined : 1} />
                {done && e.required !== false && numOf.get(e.to) > 1 &&
                  <line className="tg-flow" x1={x1} y1={y1} x2={x2} y2={y2} pathLength={1} style={{ "--k": numOf.get(e.to) - 2 }} />}
                <path className="tg-head" d={`M${x2 - ux * 6 - uy * 3.5} ${y2 - uy * 6 + ux * 3.5}L${x2} ${y2}L${x2 - ux * 6 + uy * 3.5} ${y2 - uy * 6 - ux * 3.5}`} />
              </g>
            );
          })}
          {shownSteps.map((s) => {
            const p = at.get(s.name), lb = labels.get(s.name);
            return (
              <g key={s.name} className={"tg-step" + (s.main ? " main" : "") + (s.opt ? " opt" : "")} onMouseEnter={hoverNode(s.name)} onMouseLeave={() => setTip(null)}>
                <circle className="tg-dot" cx={p.x} cy={p.y} r={s.opt ? 5 : s.main ? 8.5 : 7.5} />
                {!s.opt && <text className="tg-num" x={p.x} y={p.y + 3.5} textAnchor="middle">{s.num ?? s.step}</text>}
                {lb && <text className="tg-name" x={p.x + lb[0]} y={p.y + lb[1]} textAnchor={lb[2]}>{short(s.name)}</text>}
              </g>
            );
          })}
        </g>
      </svg>
      {canZoom && (
        <button type="button" className="tg-zoom" onClick={() => setWide(!wide)}>{wide ? "Zoom to the steps" : `Show all ${L.tools} tools`}</button>
      )}
      {tip && (
        <div className="tg-tip" style={{ left: Math.min(Math.max(tip.x, 130), L.width - 130), top: tip.y + 16 }} aria-hidden="true">
          <code>{tip.title}</code>
          {tip.body && <span>{String(tip.body).split(/(?<=\.)\s/)[0].slice(0, 160)}</span>}
        </div>
      )}
    </div>
  );
}
