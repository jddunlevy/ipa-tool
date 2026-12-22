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
  // FastAPI serves the learner shell at /learn, so the console's rail links
  // there. Vite would only answer /learn.html, which would make that link dead
  // in dev alone - rewrite it so both servers honour the same path.
  plugins: [{
    name: "learn-path",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        if (req.url === "/learn" || req.url === "/learn/") req.url = "/learn.html";
        next();
      });
    },
  }],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // Two entries, not one: the learner shell is a separate page so it cannot
    // accidentally pull the console's tabs into its bundle.
    rollupOptions: {
      input: {
        main: "index.html",
        learn: "learn.html",
      },
    },
  },
});
