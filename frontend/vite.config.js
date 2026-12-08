import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev: npm run dev (proxies the API to app.py on 8000; the explorer is /explorer.html); build: writes ../web/home,
// which app.py serves at / (index.html) and /explorer (explorer.html).
// build:static (--mode static, run by scripts/export_static.py): the no-server site in ../dist-static, relative paths so it
// works at any base URL (a GitHub Pages project path included); find, why and tool run on Relate WebAssembly
// (src/static.js, ../site/find.js), the rest is JSON scripts/export_static.py writes next to it.
// the server build never loads src/static.js (api.js imports it only in static mode): keep Relate WebAssembly out of it;
// there src/paste.js (the hero's "Your tools") loads it on first use from app.py's /vendor/ (site/vendor)
const noStatic = {
  name: "no-static", enforce: "pre",
  resolveId: (id) => (id === "./static.js" ? "\0no-static" : null),
  load: (id) => (id === "\0no-static" ? "export const get = () => { throw new Error('the static build only'); };" : null),
};

export default defineConfig(({ mode }) => ({
  plugins: [react(), mode !== "static" && noStatic],
  base: mode === "static" ? "./" : "/",
  build: {
    outDir: mode === "static" ? "../dist-static" : "../web/home", emptyOutDir: true,
    rollupOptions: {
      input: { index: "index.html", explorer: "explorer.html" },
      // the code both pages load (React, the nav, the graph layout) is one chunk
      output: { chunkFileNames: "assets/shared-[hash].js",
                assetFileNames: (a) => (/\.css$/.test(a.names?.[0] || "") && !/^(index|explorer)\./.test(a.names[0]) ? "assets/shared-[hash][extname]" : "assets/[name]-[hash][extname]") },
    },
  },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/vendor": "http://127.0.0.1:8000" }, fs: { allow: [".", "../site", "../data", "../docs"] } },
}));
