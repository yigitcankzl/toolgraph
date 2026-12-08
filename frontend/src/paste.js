// The hero's "Your tools": a pasted MCP tools/list built into a graph in this tab, keyless, on Relate WebAssembly
// (site/build.js), then asked with the same find_tools statements as the shipped catalogs (site/find.js). No server:
// the static build has Relate WebAssembly already (src/static.js); the server build loads it from app.py's /vendor/.
import { STATIC } from "./api.js";
import { apiFind, loadStore } from "../../site/find.js";
import { buildStore, loadBuilt, parseTools } from "../../site/build.js";

let make = null, last = null;
export async function newDb() {
  make ||= (async () => {
    if (STATIC) return (await import("./static.js")).newDb;
    const m = await import(/* @vite-ignore */ new URL("/vendor/relate-wasm/relate.js", location.href).href);
    await m.default();
    return () => new m.RelateDb();
  })();
  make.catch(() => { make = null; });
  return (await make)();
}

// each statement with its row count and time, as app.py's Recorder (params left out: the UNWIND lists are long)
function recorder(raw) {
  const ran = [];
  const ex = (q, params = {}) => {
    const t = performance.now(), rows = raw(q, params);
    ran.push({ cypher: q.trim(), rows: rows.length, ms: Math.round((performance.now() - t) * 100) / 100 });
    return rows;
  };
  return [ex, ran];
}

// {graph, stats, feeds, server, cypher, find(task, main)}; throws with a reader-facing message on bad input
export async function build(text, server) {
  const built = buildStore(parseTools(text), server);
  const db = await newDb();
  try { last?.free(); } catch { /* already freed */ }
  last = db;
  const raw = (q, params) => {
    const r = JSON.parse(db.execute(q, params ? JSON.stringify(params) : null));
    if (r.error) throw new Error(`Relate: ${JSON.stringify(r.error)}`);
    return r.rows;
  };
  const [ex, ran] = recorder(raw);
  const graph = loadBuilt(ex, built, loadStore);
  const stop = new Set(built.data.stop), settings = new Map();
  return {
    graph, stats: built.stats, feeds: built.feeds, server: built.data.tools[0].server, cypher: ran,
    find: (task, main = null) => { const [fx, fran] = recorder(raw); return { ...apiFind(fx, task, main, stop, settings, raw), cypher: fran }; },
  };
}

// the examples: real tools/list replies of two archived MCP reference servers (from catalogs/catalog.large.json)
export const EXAMPLES = {
  slack: () => import("../../data/tools-list.slack.json").then((m) => m.default),
  github: () => import("../../data/tools-list.github.json").then((m) => m.default),
};
