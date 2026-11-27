import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Two pages: public/index.html is the static landing page (built by the taste skill and served as-is),
// app.html is the React app (admin console, candidate workspace, evaluator dashboard).
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: { input: { app: "app.html" } },
    chunkSizeWarningLimit: 4000,
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  preview: { port: 4173, proxy: { "/api": { target: "http://127.0.0.1:8000" } } },
});
