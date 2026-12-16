import { expect, test } from "@playwright/test";

import { openPlan, serve } from "./server.ts";

// Fonts are drawn differently on each system: the pictures are made and compared on Linux, where
// CI runs (docs/testing.md says how to update them).
test.skip(process.platform !== "linux", "pictures are compared on Linux only");

const SIZES = {
  desktop: { width: 1440, height: 900 },
  tablet: { width: 800, height: 1280 },
} as const;

for (const theme of ["light", "dark"] as const) {
  test.describe(`visual snapshots (${theme})`, () => {
    test.use({ colorScheme: theme, contextOptions: { reducedMotion: "reduce" } });

    for (const [device, viewport] of Object.entries(SIZES)) {
      test(`plan on a ${device}`, async ({ page }) => {
        await page.setViewportSize(viewport);
        await serve(page);
        await openPlan(page);
        await expect(page).toHaveScreenshot(`plan-${device}-${theme}.png`);
      });
    }

    test("command palette", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await page.keyboard.press("Control+k");
      await expect(page.getByRole("listbox")).toBeVisible();
      await expect(page).toHaveScreenshot(`palette-${theme}.png`, {
        // The caret blinks; toHaveScreenshot hides it.
        caret: "hide",
      });
    });

    test("list of plans", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await page.goto("/");
      await expect(page.getByRole("link", { name: /Tour 118/ })).toBeVisible();
      await expect(page).toHaveScreenshot(`plans-${theme}.png`);
    });

    test("no connection", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page, { offline: true });
      await page.goto("/");
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
      await expect(page.getByText("Server unavailable")).toBeVisible();
      await expect(page).toHaveScreenshot(`offline-${theme}.png`);
    });
  });
}
