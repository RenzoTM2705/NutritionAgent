import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "./",
  server: {
    // Solo para `pnpm dev:bridge`: la API llega por tools/dev/bridge.py.
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
  build: {
    outDir: "../app/web/dist",
    emptyOutDir: true,
    // Lottie y las animaciones del avatar van en el bundle (app de escritorio).
    chunkSizeWarningLimit: 1200,
  },
});
