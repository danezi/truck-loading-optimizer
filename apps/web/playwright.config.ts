import { defineConfig, devices } from "@playwright/test";

const PORT = 4173;

/**
 * End-to-end tests run against the production build served by `vite preview`, so they exercise
 * what users get rather than the dev server.
 */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${String(PORT)}`,
    trace: "retain-on-failure",
    // The production build registers a service worker (ADR-0046). Blocked here, so that a cached
    // file never hides a change and every request reaches the routes of e2e/server.ts;
    // e2e/offline.spec.ts allows it.
    serviceWorkers: "block",
  },
  // One picture per name: they are made on Linux only (e2e/visual.spec.ts).
  snapshotPathTemplate: "{testDir}/snapshots/{arg}{ext}",
  // Machines without a graphics card (CI) draw the 3D view with the processor.
  timeout: 90_000,
  expect: { timeout: 15_000, toHaveScreenshot: { maxDiffPixelRatio: 0.002 } },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] }, testIgnore: /perf\.spec\.ts/ },
    // Wall-clock budgets (e2e/perf.spec.ts): run alone, once every other test has finished.
    {
      name: "perf",
      use: { ...devices["Desktop Chrome"] },
      testMatch: /perf\.spec\.ts/,
      dependencies: ["chromium"],
    },
  ],
  webServer: {
    command: `pnpm build && pnpm preview --host 127.0.0.1 --port ${String(PORT)} --strictPort`,
    url: `http://127.0.0.1:${String(PORT)}`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
