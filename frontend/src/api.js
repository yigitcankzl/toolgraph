// The Python server (app.py) answers these; in dev, Vite proxies /api to it (port 8000).
export const getJSON = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });
export const short = (name) => String(name).split(".").pop();
