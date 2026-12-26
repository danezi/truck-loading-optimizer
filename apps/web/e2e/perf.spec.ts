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
 * Layout shift follows the CLS definition: shifts within 500 ms of the click count as caused by the
 * user and are left out, so the swap from the sign-in form to the plan screen itself is not scored.
 * What is scored is the plan screen moving after it settled (late data, late fonts, the drawing).
 *
 * The test runs in a Playwright project of its own, after all other tests: the budgets are wall-clock
 * times, and a 3D test drawing with the processor next to it would decide the result.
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
      measures: {
        start: number;
        visible: number;
        blocking: number;
        shift: number;
        lastTask: number;
      };
    };
    store.measures = { start: 0, visible: 0, blocking: 0, shift: 0, lastTask: 0 };
    const m = store.measures;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        const end = entry.startTime + entry.duration;
        if (m.start > 0 && end > m.start) {
          // The task that handles the click starts before the clock; its part after it counts.
          m.blocking += Math.max(0, end - Math.max(entry.startTime, m.start) - 50);
          m.lastTask = Math.max(m.lastTask, end);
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
    let seen = false;
    new MutationObserver(() => {
      if (
        m.start > 0 &&
        !seen &&
        [...document.querySelectorAll("h1")].some((h) => h.textContent === "Tour 118")
      ) {
        seen = true;
        // In the DOM is not on screen: the frame after next has been styled, laid out and painted.
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            m.visible = performance.now();
          });
        });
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
  // Quiet: wait until no long task has ended for one second, so late work (the drawing, the free
  // spaces) lands in the count.
  await expect
    .poll(
      () =>
        page.evaluate(() => {
          const m = (window as unknown as { measures: { visible: number; lastTask: number } })
            .measures;
          return m.visible > 0 && performance.now() - Math.max(m.visible, m.lastTask) >= 1_000;
        }),
      { timeout: 15_000, intervals: [250] },
    )
    .toBe(true);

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
