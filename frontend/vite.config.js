import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev: npm run dev (proxies the API to app.py on 8000); build: writes ../web/home, which app.py serves at /
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../web/home", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/explorer": "http://127.0.0.1:8000", "/cytoscape.min.js": "http://127.0.0.1:8000" } },
});
