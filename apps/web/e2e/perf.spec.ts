import { expect, test } from "@playwright/test";

import { PLAN, serve, signIn } from "./server.ts";

/*
 * The signed-in plan screen, measured (NF-02, plan step P1.50, ADR-0049).
 *
 * Lighthouse scores a page it loads itself. The session lives only in memory (ADR-0038), so any page
 * Lighthouse loads is the sign-in page. This test measures the plan screen inside one page instead:
 * from the click on "Sign in" until the plan is on screen and the main thread is quiet. It applies
 * the thresholds behind a Lighthouse desktop score of 90:
 * - total blocking time ≤ 150 ms;
 * - layout shift ≤ 0.1;
 * - the plan visible within 1.2 s.
 *
 * WebGL is turned off. The 3D view then draws its plain drawing. Machines without a graphics card
 * (CI) would otherwise measure the software rasteriser, not the app; the 3D frame rate has a
 * benchmark of its own (P1.39).
 */

/** What the page measured after the click on "Sign in". */
interface Measures {
  /** Time until the plan's heading is on screen, in ms. */
  visibleMs: number;
  /** Sum of the parts of long tasks above 50 ms, in ms. */
  blockingMs: number;
  /** Layout shift not caused by the user. */
  shift: number;
}

test.use({ launchOptions: { args: ["--disable-3d-apis"] } });

test("[NF-02] the signed-in plan screen is fast and stable on a desktop", async ({ page }) => {
  await serve(page);
  await page.goto(`/plans/${PLAN.id}`);

  // Start the clock and the observers just before the click on "Sign in".
  await expect(page.getByLabel("Company number")).toBeVisible();
  await page.evaluate(() => {
    const store = window as unknown as {
      measures: { start: number; visible: number; blocking: number; shift: number };
    };
    store.measures = { start: 0, visible: 0, blocking: 0, shift: 0 };
    const m = store.measures;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (m.start > 0 && entry.startTime >= m.start) {
          m.blocking += Math.max(0, entry.duration - 50);
        }
      }
    }).observe({ type: "longtask" });
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & {
        value: number;
        hadRecentInput: boolean;
      })[]) {
        if (m.start > 0 && !entry.hadRecentInput) {
          m.shift += entry.value;
        }
      }
    }).observe({ type: "layout-shift" });
    new MutationObserver(() => {
      if (
        m.start > 0 &&
        m.visible === 0 &&
        document.querySelector("h1")?.textContent === "Tour 118"
      ) {
        m.visible = performance.now();
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
    document.addEventListener(
      "click",
      () => {
        m.start = performance.now();
      },
      { capture: true },
    );
  });
  await signIn(page);
  await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
  // Quiet: two seconds for late tasks (the drawing, the free spaces) to land in the count.
  await page.waitForTimeout(2_000);

  const measures = await page.evaluate((): Measures => {
    const m = (
      window as unknown as {
        measures: { start: number; visible: number; blocking: number; shift: number };
      }
    ).measures;
    return { visibleMs: m.visible - m.start, blockingMs: m.blocking, shift: m.shift };
  });
  test.info().annotations.push({ type: "measures", description: JSON.stringify(measures) });
  console.log(JSON.stringify(measures));
  expect(measures.blockingMs).toBeLessThanOrEqual(150);
  expect(measures.shift).toBeLessThanOrEqual(0.1);
  expect(measures.visibleMs).toBeGreaterThan(0);
  expect(measures.visibleMs).toBeLessThanOrEqual(1_200);
});
