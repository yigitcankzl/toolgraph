import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { short } from "../api.js";
import { layoutGraph } from "../sections/Graph.jsx";

// The whole store as SVG on the landing page's layout (Graph.jsx: one region per MCP server, its tools inside),
// with pan (drag), zoom (wheel, buttons) and names wherever they fit. Zoom spreads positions; dots and text keep their
// pixel size. Arrows point in run order: from the tool that runs first to the one that needs it.
//
// lit: { center?: name, steps: [{name, num?, main?, opt?, side?: "in" | "out"}], edges: [{from, to, required?, stale?}] }
//
// layers (layers.js layerGraph): the experience memory in rows above the tools, the environment in rows below, each
// node over the tools it links to; show: which of tools, env, memory are drawn.

const CHAR = 6.7; // Geist Mono at 11px, average glyph width
// the layer rows, in screen px at the whole-graph view: the first row's distance from the tools, between rows, the title
const GAP = 46, ROW = 40, TITLE = 30, PAD = 12;
const curve = (a, b) => `M${a.x} ${a.y}C${a.x} ${(a.y + b.y) / 2} ${b.x} ${(a.y + b.y) / 2} ${b.x} ${b.y}`;

function useSize(ref) {
  const [s, setS] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => { const r = el.getBoundingClientRect(); setS({ w: Math.round(r.width / 8) * 8, h: Math.round(r.height / 8) * 8 }); };
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    addEventListener("load", measure); // the stylesheet that gives the box its height can arrive late
    return () => { ro.disconnect(); removeEventListener("load", measure); };
  }, [ref]);
  return s;
}

const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

// a uniform grid of placed boxes: is a new box free?
function Grid(cell = 48) {
  const m = new Map(), keys = (b) => {
    const out = [];
    for (let x = Math.floor(b[0] / cell); x <= Math.floor(b[2] / cell); x++)
      for (let y = Math.floor(b[1] / cell); y <= Math.floor(b[3] / cell); y++) out.push(x + "," + y);
    return out;
  };
  return {
    free: (b) => keys(b).every((k) => (m.get(k) || []).every((o) => o[2] <= b[0] || o[0] >= b[2] || o[3] <= b[1] || o[1] >= b[3])),
    cost: (b) => { // overlapping area (a box in two cells counts twice: only used to rank)
      let c = 0;
      for (const k of keys(b)) for (const o of m.get(k) || []) c += Math.max(0, Math.min(b[2], o[2]) - Math.max(b[0], o[0])) * Math.max(0, Math.min(b[3], o[3]) - Math.max(b[1], o[1]));
      return c;
    },
    add: (b) => keys(b).forEach((k) => (m.get(k) || m.set(k, []).get(k)).push(b)),
  };
}

export default function Canvas({ graph, lit, active, onActive, onPick, label, fitKey, layers, show, layerSel, onPickLayer, titles }) {
  const box = useRef(null), svg = useRef(null);
  const { w, h } = useSize(box);
  // the layer rows' screen px above and below the tools (memory: runs, then skills; environment: listings, then entries)
  const X = useMemo(() => {
    const on = (k) => show?.[k.startsWith("env") ? "env" : "memory"] && layers?.rows[k]?.length > 0;
    const mem = ["mem2", "mem1"].filter(on), env = ["env1", "env2"].filter(on);
    const px = (rows) => (rows.length ? GAP + (rows.length - 1) * ROW + TITLE + PAD : 0);
    return { mem, env, up: px(mem), down: px(env) };
  }, [layers, show]);
  // a store much larger than 126 tools is laid out wider than the screen (zoomed out to fit), so its tools keep room
  const L = useMemo(() => {
    if (!graph || graph.error || !w || !h) return null;
    const n = graph.nodes.filter((x) => !x.skill).length, gh = Math.max(200, h - X.up - X.down);
    return layoutGraph(graph, Math.round(w * Math.max(1, Math.sqrt(n / 126))), Math.min(2.4, Math.max(0.7, (w / gh) * 1.1)));
  }, [graph, w, h, X]);
  // the layer rows: memory above the tools (its tool-linked row nearest), the environment below; world y from screen px
  const LY = useMemo(() => {
    if (!L) return null;
    const { mem, env, up, down } = X;
    const z = Math.min(1, (h - 16 - up - down) / L.height, (w - 8) / L.width);
    const rows = new Map([...mem.map((k, i) => [k, -(GAP + (mem.length - 1 - i) * ROW) / z]), ...env.map((k, i) => [k, L.height + (GAP + i * ROW) / z])]);
    const bands = [...(mem.length ? [{ layer: "memory", y0: -(up - 4) / z, y1: -18 / z, ty: -(up - PAD - 10) / z }] : []),
                   ...(env.length ? [{ layer: "env", y0: L.height + 18 / z, y1: L.height + (down - 4) / z, ty: L.height + (down - PAD - 4) / z }] : [])];
    return { rows, bands, z, top: -up / z, bottom: L.height + down / z };
  }, [L, X, w, h]);
  const home = useMemo(() => (L ? { cx: L.width / 2, cy: (LY.top + LY.bottom) / 2, z: LY.z } : null), [L, LY]);
  const deg = useMemo(() => {
    const d = new Map();
    for (const e of L?.edges || []) { d.set(e.source, (d.get(e.source) || 0) + 1); d.set(e.target, (d.get(e.target) || 0) + 1); }
    return d;
  }, [L]);

  // the view the reader sees; a new answer moves it (animated unless reduced motion) to the tools it lights
  const [view, setView] = useState(null);
  const cur = useRef(null), raf = useRef(0);
  const goTo = (t, still) => {
    cancelAnimationFrame(raf.current);
    const from = cur.current;
    if (still || !from || reduced()) { cur.current = t; setView(t); return; }
    let t0;
    const tick = (now) => {
      t0 ??= now;
      const k = Math.min(1, (now - t0) / 550), e = k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2;
      const v = { cx: from.cx + (t.cx - from.cx) * e, cy: from.cy + (t.cy - from.cy) * e, z: from.z + (t.z - from.z) * e };
      cur.current = v; setView(v);
      if (k < 1) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
  };
  useEffect(() => () => cancelAnimationFrame(raf.current), []);

  const fit = (names) => {
    if (layerSel) return home; // a layer node: the whole graph, its links lit (zoom would spread the rows from the tools)
    const pts = names.map((n) => L.pos.get(n)).filter(Boolean);
    if (!pts.length) return home;
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const padX = Math.min(200, w * 0.24), padY = 90;
    let near = Infinity; // the closest two lit tools end up about 48 px apart (the 1,003-tool store packs them tight)
    for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) near = Math.min(near, Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) || Infinity);
    const z = Math.max(home.z, Math.min(Math.max(2.5, Math.min(30, 48 / near)), (w - 2 * padX) / Math.max(x1 - x0, 1), (h - 2 * padY) / Math.max(y1 - y0, 1)));
    return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, z };
  };
  const litNames = (lit?.steps || []).map((s) => s.name);
  // a new layout (store, size) starts on the whole graph or on what is lit; a new answer flies to it
  useEffect(() => { if (L) goTo(litNames.length ? fit(litNames) : home, true); }, [L, LY]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (L) goTo(litNames.length ? fit(litNames) : home); }, [fitKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const clampZ = (z) => Math.min(L.tools > 300 ? 30 : 8, Math.max(home.z * 0.7, z));
  const zoomAt = (sx, sy, f) => {
    const v = cur.current, z = clampZ(v.z * f);
    const wx = (sx - w / 2) / v.z + v.cx, wy = (sy - h / 2) / v.z + v.cy;
    goTo({ cx: wx - (sx - w / 2) / z, cy: wy - (sy - h / 2) / z, z }, true);
  };
  // wheel zoom needs a non-passive listener to keep the page from scrolling
  useEffect(() => {
    const el = svg.current;
    if (!el || !L) return;
    const on = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015)));
    };
    el.addEventListener("wheel", on, { passive: false });
    return () => el.removeEventListener("wheel", on);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  // drag pans; a press that does not move is a click on the tool under it
  const drag = useRef(null);
  const [tip, setTip] = useState(null);
  const down = (e) => {
    if (e.button !== 0) return;
    drag.current = { x: e.clientX, y: e.clientY, v: cur.current, moved: false, id: e.target.dataset?.id, lid: e.target.dataset?.lid };
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) { d.moved = true; svg.current.setPointerCapture?.(e.pointerId); setTip(null); }
    goTo({ cx: d.v.cx - dx / d.v.z, cy: d.v.cy - dy / d.v.z, z: d.v.z }, true);
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (d && !d.moved && d.id) onPick?.(d.id);
    if (d && !d.moved && d.lid) onPickLayer?.(d.lid);
  };

  // positions on screen, and the names that fit
  const P = view && L ? (p) => ({ x: (p.x - view.cx) * view.z + w / 2, y: (p.y - view.cy) * view.z + h / 2 }) : null;
  const at = useMemo(() => (P ? new Map([...L.pos].map(([id, p]) => [id, P(p)])) : new Map()), [L, view, w, h]); // eslint-disable-line react-hooks/exhaustive-deps
  const steps = useMemo(() => new Map((lit?.steps || []).map((s) => [s.name, s])), [lit]);
  const showTools = show?.tools !== false;
  // each layer row: its nodes over the tools they link to (or under the node they hang from), pushed apart so names fit
  const band = useMemo(() => {
    const pos = new Map();
    if (!P || !LY) return pos;
    const lo = Math.min(8, P({ x: 0, y: 0 }).x), hi = Math.max(w - 8, P({ x: L.width, y: 0 }).x);
    for (const k of ["mem1", "mem2", "env1", "env2"]) {
      if (!LY.rows.has(k)) continue;
      const y = P({ x: 0, y: LY.rows.get(k) }).y;
      const mean = (xs) => (xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : (lo + hi) / 2);
      const items = layers.rows[k].map((id) => {
        const n = layers.nodes.get(id);
        const ax = n.anchors.length ? mean(n.anchors.map((t) => at.get(t)?.x).filter((x) => x != null)) : mean((n.parents || []).map((p) => pos.get(p)?.x).filter((x) => x != null));
        return { id, x: ax, w: n.label.length * CHAR + 18 };
      }).sort((a, b) => a.x - b.x);
      for (let i = 0; i < items.length; i++) items[i].x = Math.max(items[i].x, i ? items[i - 1].x + (items[i - 1].w + items[i].w) / 2 : lo + items[i].w / 2);
      for (let i = items.length - 1; i >= 0; i--) items[i].x = Math.min(items[i].x, i < items.length - 1 ? items[i + 1].x - (items[i + 1].w + items[i].w) / 2 : hi - items[i].w / 2);
      for (let i = 0; i < items.length; i++) items[i].x = Math.max(items[i].x, i ? items[i - 1].x + (items[i - 1].w + items[i].w) / 2 : lo + items[i].w / 2);
      for (const it of items) pos.set(it.id, { x: it.x, y, w: it.w, row: k });
    }
    return pos;
  }, [at, LY, layers]); // eslint-disable-line react-hooks/exhaustive-deps
  const cross = (layers?.cross || []).filter((e) => showTools && band.has(e.from) && at.has(e.to));
  const anchors = useMemo(() => new Set(cross.map((e) => e.to)), [band, showTools]); // eslint-disable-line react-hooks/exhaustive-deps
  const { names, servers } = useMemo(() => {
    const names = new Map(), servers = new Map();
    if (!P) return { names, servers };
    const g = Grid(), inView = (p) => p.x > -20 && p.x < w + 20 && p.y > -20 && p.y < h + 20;
    for (const b of band.values()) g.add([b.x - b.w / 2, b.y - 8, b.x + b.w / 2, b.y + 22]);
    if (!showTools) return { names, servers };
    for (const p of at.values()) if (inView(p)) g.add([p.x - 5, p.y - 5, p.x + 5, p.y + 5]);
    for (const s of steps.values()) { const p = at.get(s.name); if (p) g.add([p.x - 11, p.y - 11, p.x + 11, p.y + 11]); }
    for (const e of lit?.edges || []) { // names stay off the lit lines
      const a = at.get(e.from), b = at.get(e.to);
      if (!a || !b) continue;
      const n = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 5);
      for (let i = 1; i < n; i++) { const x = a.x + ((b.x - a.x) * i) / n, y = a.y + ((b.y - a.y) * i) / n; g.add([x - 2, y - 2, x + 2, y + 2]); }
    }
    const place = (id, p, force) => {
      const t = short(id), tw = t.length * (force ? 7.3 : CHAR);
      // right, left, above, below, then the four corners; x, y: the text's anchor offset from the dot
      const r = force ? 11 : 8, box = (x, y, a) => [x, y, a, [a === "start" ? p.x + x - 1 : a === "end" ? p.x + x - tw - 1 : p.x + x - tw / 2 - 1, p.y + y - 11,
                                                             a === "start" ? p.x + x + tw + 1 : a === "end" ? p.x + x + 1 : p.x + x + tw / 2 + 1, p.y + y + 3]];
      const cands = [box(r, 4, "start"), box(-r, 4, "end"), box(0, -r - 2, "middle"), box(0, r + 11, "middle"),
                     box(r - 2, -r + 1, "start"), box(r - 2, r + 8, "start"), box(-r + 2, -r + 1, "end"), box(-r + 2, r + 8, "end")];
      let best = null, bestCost = Infinity;
      for (const c of cands) {
        const b = c[3];
        if (b[0] < 2 || b[2] > w - 2 || b[1] < 2 || b[3] > h - 2) continue;
        const cost = g.cost(b);
        if (cost === 0) { best = c; bestCost = 0; break; }
        if (cost < bestCost) { best = c; bestCost = cost; }
      }
      if (best && (bestCost === 0 || force)) { g.add(best[3]); names.set(id, best); }
      else if (force) { g.add(cands[0][3]); names.set(id, cands[0]); }
    };
    // what is lit first (always named), then the server names, then every other tool, best connected first
    const litOrder = [...steps.values()].sort((a, b) => (b.main || b.name === lit?.center) - (a.main || a.name === lit?.center));
    for (const s of litOrder) { const p = at.get(s.name); if (p && inView(p)) place(s.name, p, true); }
    if (!steps.size) for (const t of anchors) { const p = at.get(t); if (p && inView(p) && !names.has(t)) place(t, p, true); }
    for (const r of [...L.regions].sort((a, b) => b.n - a.n)) {
      const c = P(r), rr = r.r * view.z, tw = r.server.length * 6.6, y = c.y - rr - 5;
      const b = [c.x - tw / 2, y - 11, c.x + tw / 2, y + 2];
      if (b[0] > 2 && b[2] < w - 2 && b[1] > 2 && b[3] < h - 2 && g.free(b)) { g.add(b); servers.set(r.server, { x: c.x, y }); }
    }
    if (!steps.size || view.z >= 2) { // with something lit, the other names only once zoomed in
      const rest = [...at].filter(([id, p]) => inView(p) && !steps.has(id)).sort(([a], [b]) => (deg.get(b) || 0) - (deg.get(a) || 0) || (a < b ? -1 : 1));
      for (const [id, p] of rest) place(id, p, false);
    }
    return { names, servers };
  }, [at, steps, band, anchors]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!L || !view) return <div ref={box} className="exg"><p className="exg-err">{graph?.error ? "The graph needs the local server (app.py)." : "Reading the graph from Relate"}</p></div>;
  const on = steps.size > 0;
  const litEdges = showTools ? (lit?.edges || []).filter((e) => at.has(e.from) && at.has(e.to)) : [];
  // a picked layer node: its own lines stand out
  const near = new Set(layerSel ? [layerSel, ...(layers?.inner || []).filter((e) => e.from === layerSel || e.to === layerSel).flatMap((e) => [e.from, e.to])] : []);
  const inner = (layers?.inner || []).filter((e) => band.has(e.from) && band.has(e.to));
  const x0 = Math.min(6, P({ x: 0, y: 0 }).x - 10), x1 = Math.max(w - 6, P({ x: L.width, y: 0 }).x + 10);
  const anchorEdges = showTools && !on ? L.edges.filter((e) => anchors.has(e.source) && anchors.has(e.target)) : [];

  return (
    <div ref={box} className={"exg" + (on ? " exg-on" : "") + (view.z > home.z * 1.05 ? " exg-zoomed" : "") + (LY.bands.length ? " exg-layers" : "")}>
      <svg ref={svg} width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}
           onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => (drag.current = null)}
           onMouseLeave={() => setTip(null)}>
        <g className="exg-bands" aria-hidden="true">
          {LY.bands.map((b) => {
            const a = P({ x: 0, y: b.y0 }), c = P({ x: 0, y: b.y1 }), t = P({ x: 0, y: b.ty });
            return (
              <g key={b.layer} className={`exg-band ${b.layer}`}>
                <rect x={x0} y={a.y} width={x1 - x0} height={c.y - a.y} rx="4" />
                <text x={Math.max(x0, 0) + 10} y={t.y}>{titles?.[b.layer]}</text>
              </g>
            );
          })}
        </g>
        {showTools && <g aria-hidden="true">
          {L.regions.map((r) => { const c = P(r); return <circle key={r.server} className="exg-region" cx={c.x} cy={c.y} r={r.r * view.z} />; })}
          {[...servers].map(([s, p]) => <text key={s} className="exg-server" x={p.x} y={p.y} textAnchor="middle">{s}</text>)}
        </g>}
        {showTools && <g className="exg-edges" aria-hidden="true">
          {L.edges.map((e) => {
            const a = at.get(e.source), b = at.get(e.target);
            return <line key={e.source + ">" + e.target} className={e.stale ? "stale" : undefined} x1={a.x} y1={a.y} x2={b.x} y2={b.y} />;
          })}
          {anchorEdges.map((e) => { // DEPENDS_ON between tools the other layers link to
            const a = at.get(e.source), b = at.get(e.target);
            return <line key={"a" + e.source + ">" + e.target} className={"anchor" + (e.required === false ? " opt" : "")} x1={a.x} y1={a.y} x2={b.x} y2={b.y} />;
          })}
        </g>}
        <g className={"exg-cross" + (layerSel ? " picked" : "")} aria-hidden="true">
          {cross.map((e) => {
            const a = band.get(e.from), b = at.get(e.to);
            return <path key={e.from + ">" + e.to + e.rel} className={`${e.layer}${near.has(e.from) ? " near" : ""}`} d={curve({ x: a.x, y: a.y + (e.layer === "memory" ? 6 : -6) }, b)} />;
          })}
          {inner.map((e) => {
            const a = band.get(e.from), b = band.get(e.to);
            return <path key={e.from + ">" + e.to + e.rel} className={`inner ${e.layer}${near.has(e.from) && near.has(e.to) && (e.from === layerSel || e.to === layerSel) ? " near" : ""}`} d={curve(a, b)} />;
          })}
        </g>
        {showTools && <g className="exg-nodes" aria-hidden="true">
          {[...at].map(([id, p]) => <circle key={id} className="exg-node" cx={p.x} cy={p.y} r="3.5" />)}
          {[...anchors].map((id) => { const p = at.get(id); return <circle key={"r" + id} className="exg-anchor" cx={p.x} cy={p.y} r="6.5" />; })}
        </g>}
        <g className="exg-route" aria-hidden="true">
          {litEdges.map((e) => {
            const a = at.get(e.from), b = at.get(e.to), k = `${e.from}>${e.to}`;
            const d = Math.hypot(b.x - a.x, b.y - a.y) || 1, ux = (b.x - a.x) / d, uy = (b.y - a.y) / d;
            const ra = steps.get(e.from)?.num != null || e.from === lit.center ? 10 : 7, rb = steps.get(e.to)?.num != null || e.to === lit.center ? 11 : 8;
            const x1 = a.x + ux * ra, y1 = a.y + uy * ra, x2 = b.x - ux * rb, y2 = b.y - uy * rb;
            const cls = "exg-link" + (e.required === false ? " opt" : "") + (e.side === "out" ? " out" : "") + (e.stale ? " stale" : "") + (active === k ? " active" : "");
            return (
              <g key={k} className={cls} onMouseEnter={() => onActive?.(k)} onMouseLeave={() => onActive?.(null)}>
                <line className="exg-hit" x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
                <line className="exg-line" x1={x1} y1={y1} x2={x2} y2={y2} />
                <path className="exg-head" d={`M${x2 - ux * 6 - uy * 3.5} ${y2 - uy * 6 + ux * 3.5}L${x2} ${y2}L${x2 - ux * 6 + uy * 3.5} ${y2 - uy * 6 - ux * 3.5}`} />
              </g>
            );
          })}
          {[...steps.values()].map((s) => {
            const p = at.get(s.name);
            if (!p) return null;
            const center = s.main || s.name === lit.center;
            const cls = "exg-step" + (center ? " main" : "") + (s.opt ? " opt" : "") + (s.side === "out" ? " out" : "");
            return (
              <g key={s.name} className={cls}>
                <circle className="exg-dot" cx={p.x} cy={p.y} r={s.num != null ? (center ? 9 : 8) : center ? 7.5 : 5.5} />
                {s.num != null && <text className="exg-num" x={p.x} y={p.y + 3.5} textAnchor="middle">{s.num}</text>}
              </g>
            );
          })}
        </g>
        <g className={"exg-lnodes" + (layerSel ? " picked" : "")} aria-hidden="true">
          {[...band].map(([id, b]) => {
            const n = layers.nodes.get(id), k = n.kind;
            const cls = `exg-lnode ${n.layer} k-${k}${id === layerSel ? " sel" : near.has(id) ? " near" : ""}${n.data?.stale ? " stale" : ""}`;
            return (
              <g key={id} className={cls}>
                {k === "Skill" || k === "AntiPattern" ? <path d={`M${b.x} ${b.y - 7}L${b.x + 7} ${b.y}L${b.x} ${b.y + 7}L${b.x - 7} ${b.y}Z`} />
                  : k === "Run" ? <circle cx={b.x} cy={b.y} r="5" />
                    : k === "FailsHere" ? <path d={`M${b.x} ${b.y - 7}L${b.x + 7} ${b.y + 5}L${b.x - 7} ${b.y + 5}Z`} />
                      : <rect x={b.x - (k === "File" ? 4 : 6)} y={b.y - (k === "File" ? 4 : 6)} width={k === "File" ? 8 : 12} height={k === "File" ? 8 : 12} rx="1.5" />}
                <text x={b.x} y={b.y + 20} textAnchor="middle">{n.label}</text>
              </g>
            );
          })}
        </g>
        {showTools && <g aria-hidden="true">
          {[...names].map(([id, c]) => {
            const p = at.get(id), s = steps.get(id);
            const cls = "exg-name" + (s ? " lit" : "") + (s && (s.main || id === lit.center) ? " main" : "") + (s?.side === "out" || s?.opt ? " quiet" : "");
            return <text key={id} className={cls} x={p.x + c[0]} y={p.y + c[1]} textAnchor={c[2]}>{short(id)}</text>;
          })}
        </g>}
        <g className="exg-hits">
          {[...band].map(([id, b]) => (
            <rect key={id} data-lid={id} x={b.x - b.w / 2} y={b.y - 10} width={b.w} height={34}
                  onMouseEnter={() => !drag.current && setTip({ x: b.x, y: b.y + 14, lid: id })} onMouseLeave={() => setTip(null)} />
          ))}
        </g>
        {showTools && <g className="exg-hits">
          {[...at].map(([id, p]) => (
            <circle key={id} data-id={id} cx={p.x} cy={p.y} r={steps.has(id) ? 11 : 8}
                    onMouseEnter={() => !drag.current && setTip({ x: p.x, y: p.y, id })} onMouseLeave={() => setTip(null)} />
          ))}
        </g>}
      </svg>
      <div className="exg-zoom">
        <button type="button" aria-label="Zoom in" onClick={() => zoomAt(w / 2, h / 2, 1.5)}>+</button>
        <button type="button" aria-label="Zoom out" onClick={() => zoomAt(w / 2, h / 2, 1 / 1.5)}>&minus;</button>
        <button type="button" onClick={() => goTo(home)}>{LY.bands.length ? "All" : "All tools"}</button>
        {on && <button type="button" onClick={() => goTo(fit(litNames))}>Fit</button>}
      </div>
      {tip?.lid && layers.nodes.get(tip.lid) && (
        <div className="exg-tip" style={{ left: Math.min(Math.max(tip.x, 140), w - 140), top: tip.y + 14 > h - 90 ? undefined : tip.y + 14, bottom: tip.y + 14 > h - 90 ? h - tip.y + 14 : undefined }} aria-hidden="true">
          <code>{layers.nodes.get(tip.lid).title}</code>
          <span>{String(layers.nodes.get(tip.lid).tip).slice(0, 200)}</span>
          <em>Click for its links</em>
        </div>
      )}
      {tip && !tip.lid && (
        <div className="exg-tip" style={{ left: Math.min(Math.max(tip.x, 140), w - 140), top: tip.y + 14 > h - 90 ? undefined : tip.y + 14, bottom: tip.y + 14 > h - 90 ? h - tip.y + 14 : undefined }} aria-hidden="true">
          <code>{tip.id}</code>
          <span>{String(L.desc.get(tip.id) || "").split(/(?<=\.)\s/)[0].slice(0, 160)}</span>
          <em>Click for what it needs first</em>
        </div>
      )}
    </div>
  );
}
