import { defineConfig } from "vite";

// The Python server owns /api and /model; in dev, Vite proxies to it so the
// frontend can hot-reload without a separate origin and its CORS problems.
export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8420",
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
