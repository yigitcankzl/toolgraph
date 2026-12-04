import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev: npm run dev (proxies the API to app.py on 8000; the explorer is /explorer.html); build: writes ../web/home,
// which app.py serves at / (index.html) and /explorer (explorer.html)
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../web/home", emptyOutDir: true,
    rollupOptions: {
      input: { index: "index.html", explorer: "explorer.html" },
      // the code both pages load (React, the nav, the graph layout) is one chunk
      output: { chunkFileNames: "assets/shared-[hash].js",
                assetFileNames: (a) => (/\.css$/.test(a.names?.[0] || "") && !/^(index|explorer)\./.test(a.names[0]) ? "assets/shared-[hash][extname]" : "assets/[name]-[hash][extname]") },
    },
  },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
