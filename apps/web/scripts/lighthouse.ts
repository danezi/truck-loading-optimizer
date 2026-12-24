/**
 * Lighthouse CI on the production build (CLAUDE.md §8c, ER-04, NF-02, ADR-0047): `pnpm lighthouse`
 * after `pnpm build`.
 *
 * Two passes through `scripts/serve-dist.ts`:
 *
 * - `lighthouserc.json`, desktop profile, median of five runs per page: performance ≥ 90,
 *   accessibility ≥ 95, best practices ≥ 95, or the build fails.
 * - `lighthouserc.mobile.json`, phone profile (slow processor and network), median of three runs
 *   per page: the same 90 / 95 / 95 (P1.50, ADR-0049).
 *
 * The signed-in plan screen cannot be loaded by Lighthouse (the session lives in memory,
 * ADR-0038): `e2e/perf.spec.ts` measures it inside the page instead.
 *
 * Lighthouse runs the Chromium that Playwright installed, so CI needs no second browser. Reports
 * stay on disk in `.lighthouseci/` (never the public temporary storage of Lighthouse CI).
 */
import { spawnSync } from "node:child_process";

import { chromium } from "@playwright/test";

// GitHub's Ubuntu runners forbid the sandbox's user namespaces; Playwright turns it off there too.
// It only ever opens the local build.
const flags = process.env.CI ? "--headless=new --no-sandbox" : "--headless=new";

for (const config of ["lighthouserc.json", "lighthouserc.mobile.json"]) {
  const result = spawnSync(
    "pnpm",
    ["exec", "lhci", "autorun", `--config=${config}`, `--collect.settings.chromeFlags=${flags}`],
    {
      stdio: "inherit",
      shell: process.platform === "win32",
      env: { ...process.env, CHROME_PATH: chromium.executablePath() },
    },
  );
  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}
