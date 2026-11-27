/// <reference types="vitest" />
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Two independent bundles (research.md R13): the EPS app and the Simulated Provider
// Console, which must not share EPS auth/api code.
const apiTarget = process.env.VITE_PROXY_API_TARGET ?? "http://localhost:8000";
const mockTarget = process.env.VITE_PROXY_MOCK_TARGET ?? "http://localhost:8100";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: false },
      "/mock-api": {
        target: mockTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/mock-api/, ""),
      },
    },
  },
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, "index.html"),
        simulator: resolve(__dirname, "simulator.html"),
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
