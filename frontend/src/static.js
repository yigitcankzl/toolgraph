// The static build's /api: no server. find, why and tool run in this tab on Relate WebAssembly, on the store's export
// (stores/<id>.json, loaded on first use), with the statements serve.find_tools runs without an API key (site/find.js,
// checked against the Python server by tests/test_site.py). Every other /api/... is the JSON scripts/export_static.py saved from
// app.py when the site was built (api/<name>.<param>-<value>.json).
import init, { RelateDb } from "../../site/vendor/relate-wasm/relate.js";
import { apiFind, apiTool, apiWhy, loadStore } from "../../site/find.js";
import { recordedFile } from "./api.js";

const BASE = import.meta.env.BASE_URL;
const fetchJSON = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });

let wasm = null;
// an empty RelateDb in this tab (src/paste.js builds a pasted tools/list into one)
export async function newDb() {
  wasm = wasm || init();
  await wasm;
  return new RelateDb();
}
const stores = new Map(); // store id -> Promise<{ raw, stop, settings }>

function open(store) {
  if (!stores.has(store)) {
    const p = (async () => {
      wasm = wasm || init();
      const [, data] = await Promise.all([wasm, fetchJSON(`${BASE}stores/${store}.json`)]);
      const db = new RelateDb();
      const raw = (q, params) => {
        const r = JSON.parse(db.execute(q, params ? JSON.stringify(params) : null));
        if (r.error) throw new Error(`Relate: ${JSON.stringify(r.error)}`);
        return r.rows;
      };
      loadStore(raw, data);
      return { raw, stop: new Set(data.stop), settings: new Map() };
    })();
    p.catch(() => stores.delete(store));
    stores.set(store, p);
  }
  return stores.get(store);
}

// app.Recorder: each statement with its row count and time (here: Relate WebAssembly in this tab)
function recorder(raw) {
  const ran = [];
  const ex = (q, params = {}) => {
    const t = performance.now(), rows = raw(q, params);
    ran.push({ cypher: q.trim(), rows: rows.length, ms: Math.round((performance.now() - t) * 100) / 100, params });
    return rows;
  };
  return [ex, ran];
}

const LIVE = {
  find: (ex, q, s) => apiFind(ex, q.task || "", q.main || null, s.stop, s.settings, s.raw),
  why: (ex, q) => apiWhy(ex, q.a || "", q.b || ""),
  tool: (ex, q) => apiTool(ex, q.name || ""),
};

export async function get(url) {
  const u = new URL(url, "http://x"), name = u.pathname.replace(/^\/api\//, "");
  if (LIVE[name]) {
    const s = await open(u.searchParams.get("store") || "main");
    const [ex, ran] = recorder(s.raw);
    return { ...LIVE[name](ex, Object.fromEntries(u.searchParams), s), cypher: ran };
  }
  return fetchJSON(BASE + recordedFile(url));
}
