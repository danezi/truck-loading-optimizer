import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

import { serviceWorker } from "./pwa/plugin.ts";

// Vite and Vitest share one configuration so tests see the same transforms as the app.
export default defineConfig({
  plugins: [react(), tailwindcss(), serviceWorker(import.meta.dirname)],
  server: {
    // In development the API runs on port 8000 (make dev-api); the app calls it under /api, as
    // behind the production web server.
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    include: [
      "src/**/*.test.{ts,tsx}",
      "eslint-rules/**/*.test.ts",
      "pwa/**/*.test.ts",
      "scripts/**/*.test.ts",
    ],
    environment: "jsdom",
    testTimeout: 20_000,
    // Without this, importing the token files as text (tokens.test.ts) gives an empty string.
    css: true,
    setupFiles: ["src/test/setup.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // main.tsx only mounts React into the page; it is covered by the Playwright smoke test.
      // schema.d.ts is generated types only.
      // Stories are checked with axe in a real browser (pnpm storybook:test).
      exclude: [
        "src/**/*.test.{ts,tsx}",
        "src/**/*.stories.tsx",
        "src/main.tsx",
        // The worker runs in the browser only; its rules are in policy.ts, tested here, and the
        // whole is tested offline by Playwright (e2e/offline.spec.ts).
        "src/pwa/service-worker.ts",
        "src/test/**",
        "src/**/*.d.ts",
      ],
      reporter: ["text", "lcov"],
      // CLAUDE.md section 7: at least 70 % outside the core Python packages.
      thresholds: { lines: 70, functions: 70, branches: 70, statements: 70 },
    },
  },
});
