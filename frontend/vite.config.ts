// defineConfig from vitest/config: since Vitest 4 the triple-slash reference
// no longer adds `test` to Vite's config type, and the Docker build (a clean
// install, no local tsbuildinfo cache) fails on it.
import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

function resolveAppVersion(): string {
  const fromEnv = process.env.VITE_APP_VERSION?.trim();
  if (fromEnv) return fromEnv;
  const versionFile = path.resolve(__dirname, "../VERSION");
  if (fs.existsSync(versionFile)) {
    const v = fs.readFileSync(versionFile, "utf8").trim();
    if (v) return v;
  }
  const pkg = JSON.parse(fs.readFileSync(path.resolve(__dirname, "package.json"), "utf8"));
  return pkg.version || "0.0.0";
}

export default defineConfig({
  plugins: [react()],
  define: {
    __APP_VERSION__: JSON.stringify(resolveAppVersion()),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    host: true,
    port: 5173,
    // Match nginx's production same-origin contract while developing. The
    // SPA always calls /api on its current origin; without this proxy Vite's
    // history fallback returns index.html for API requests and every
    // dashboard query fails while appearing to be a backend outage.
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        ws: true,
      },
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    // scripts/*.test.mjs são testes do `node --test` (ver "test:scripts"), não do Vitest.
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
