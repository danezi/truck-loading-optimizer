import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { open, pictureReady, PLAN, serve } from "./server.ts";

// The reference tablet of the loading bay (ADR-0044): 1180 x 820 CSS pixels, touch, landscape.
const TABLET = { width: 1180, height: 820 };
const COUNT = (PLAN as unknown as { plan: { placements: unknown[] } }).plan.placements.length;

for (const theme of ["light", "dark"] as const) {
  test.describe(`dock mode (${theme})`, () => {
    test.use({ colorScheme: theme, hasTouch: true, viewport: TABLET });

    test("[ER-01, SI-02] big buttons for gloves and AA contrast at the bay", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await serve(page);
      await open(page, `/plans/${PLAN.id}/dock`);
      await pictureReady(page);
      await expect(page.getByText(`Item 1 of ${String(COUNT)}`)).toBeVisible();

      // Every control of the dock is at least 56 px in both directions (ER-01, CLAUDE.md 8c).
      const controls = [
        page.getByRole("link", { name: "Plan", exact: true }),
        page.getByRole("button", { name: "Previous" }),
        page.getByRole("button", { name: "Next" }),
      ];
      for (const control of controls) {
        const box = await control.boundingBox();
        expect(box?.height ?? 0).toBeGreaterThanOrEqual(56);
        expect(box?.width ?? 0).toBeGreaterThanOrEqual(56);
      }

      // WCAG 2.2 AA: no contrast or other serious issue, at a step and at the end.
      const audit = async () => {
        const result = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
          .analyze();
        const serious = result.violations.filter((v) =>
          ["serious", "critical"].includes(v.impact ?? ""),
        );
        expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual(
          [],
        );
      };
      await audit();

      // A tap moves on; the step card follows.
      await page.getByRole("button", { name: "Next" }).tap();
      await expect(page.getByText(`Item 2 of ${String(COUNT)}`)).toBeVisible();
      await page.getByRole("button", { name: "Previous" }).tap();
      await expect(page.getByText(`Item 1 of ${String(COUNT)}`)).toBeVisible();
      // The arrow keys step too.
      await page.keyboard.press("ArrowRight");
      await page.keyboard.press("ArrowRight");
      await expect(page.getByText(`Item 3 of ${String(COUNT)}`)).toBeVisible();
      await audit();

      // The end of the load: the way back is as big, and the screen passes the audit too.
      await open(page, `/plans/${PLAN.id}/dock?step=done`);
      const back = page.getByRole("link", { name: "Back to the plan" });
      await expect(back).toBeVisible();
      expect((await back.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(56);
      await audit();
    });
  });
}
