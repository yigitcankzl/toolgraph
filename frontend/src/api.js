// The Python server (app.py) answers these; in dev, Vite proxies /api to it (port 8000).
// The static build (npm run build:static, scripts/export_static.py) has no server: static.js answers /api/find, /api/why and
// /api/tool with Relate WebAssembly in the tab and reads every other /api/... from the JSON exported at build time.
export const STATIC = import.meta.env.MODE === "static";
const BASE = import.meta.env.BASE_URL;

export const getJSON = (url) => (STATIC ? import("./static.js").then((m) => m.get(url))
  : fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); }));
export const short = (name) => String(name).split(".").pop();

// a recorded answer's file in the static build: /api/graph?store=large -> api/graph.store-large.json (scripts/export_static.py
// writes the same names)
export const recordedFile = (url, ext = "json") => {
  const u = new URL(url, "http://x");
  const params = [...u.searchParams].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([k, v]) => `.${k}-${v}`).join("");
  return `api/${u.pathname.replace(/^\/api\//, "")}${params}.${ext}`;
};
// a streamed answer (the skill loop): the server's stream, or in the static build the recorded one as a text file
export const streamUrl = (url) => (STATIC ? BASE + recordedFile(url, "txt") : url);

// a link to the other page or a section: the server's paths, or relative ones the static build works with at any base
export const page = (href) => {
  if (!STATIC) return href;
  if (href === "/") return BASE;
  if (href.startsWith("/#")) return BASE + href.slice(1);
  if (href.startsWith("/explorer")) return BASE + "explorer.html" + href.slice("/explorer".length);
  return href;
};

// how to see a recorded demo live (the static build's labels)
export const RUN_LOCALLY = ".venv/bin/python app.py";
