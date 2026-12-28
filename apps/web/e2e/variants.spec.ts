import { expect, test } from "@playwright/test";

import { SECOND_VEHICLE } from "../src/test/split.ts";
import { expectNoSeriousIssues as audit } from "./axe.ts";
import { DATA, FILL, open, PLAN, serve } from "./server.ts";

for (const theme of ["light", "dark"] as const) {
  test.describe(`comparing plan variants (${theme})`, () => {
    test.use({ colorScheme: theme });

    test("[CA-05, LO-03] a planner compares variants and opens one", async ({ page }) => {
      test.setTimeout(120_000);
      const asked = await serve(page, { variants: "three" });
      await open(page, "/");
      await page.getByRole("link", { name: "Compare variants" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Compare plan variants" }),
      ).toBeVisible();
      await page.getByRole("checkbox", { name: SECOND_VEHICLE.name }).check();
      await expect(page.getByRole("radio", { name: "Each stop and each group" })).toBeChecked();
      await expect(page.getByText(/trained person must still approve/)).toBeVisible();
      await audit(page);

      await page.getByRole("button", { name: "Compare variants" }).click();
      await expect(page.getByRole("heading", { level: 2, name: "Comparison" })).toBeFocused();
      const table = page.getByRole("table", { name: /Plan variants side by side/ });
      await expect(table.getByRole("columnheader")).toHaveCount(4);
      await expect(table.getByText("Fewer is quicker to load; not a time estimate")).toBeVisible();
      await audit(page);
      const sent = asked.find((r) => r.method === "POST" && r.path === "/v1/variants");
      expect(JSON.parse(sent?.body ?? "{}")).toMatchObject({
        load_list_id: DATA.lists[0]?.id,
        vehicle_id: DATA.vehicles[0]?.id,
        extra_vehicle_ids: [SECOND_VEHICLE.id],
      });

      // Each variant's plan opens like any other plan.
      for (const [name, plan] of [
        [/^Open plan\s?: Maximum fill$/, PLAN.id],
        [/^Open plan\s?: Fast loading$/, FILL.added.id],
      ] as const) {
        await page.getByRole("link", { name }).click();
        await expect(page).toHaveURL(new RegExp(`/plans/${plan}$`));
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await page.goBack();
        await expect(
          page.getByRole("heading", { level: 1, name: "Compare plan variants" }),
        ).toBeVisible();
        await page.getByRole("button", { name: "Compare variants" }).click();
        await expect(page.getByRole("heading", { level: 2, name: "Comparison" })).toBeFocused();
      }
    });

    test("[CA-05] the comparison fits a phone and scrolls with the keyboard", async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      await serve(page, { variants: "three" });
      await open(page, "/plans/variants");
      await page.getByRole("button", { name: "Compare variants" }).click();
      await expect(page.getByRole("heading", { level: 2, name: "Comparison" })).toBeFocused();
      // The page itself never scrolls sideways (WCAG 1.4.10); the table scrolls in its region.
      const widths = await page.evaluate(() => [
        document.documentElement.scrollWidth,
        window.innerWidth,
      ]);
      expect(widths[0]).toBeLessThanOrEqual(widths[1] ?? 0);
      const region = page.getByRole("region", { name: /Plan variants side by side/ });
      await region.focus();
      await page.keyboard.press("ArrowRight");
      await expect.poll(() => region.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
      await audit(page);
    });

    test("[OP-07, CA-05] a refused variant is shown as refused", async ({ page }) => {
      await serve(page, { variants: "refused" });
      await open(page, "/plans/variants");
      await page.getByRole("button", { name: "Compare variants" }).click();
      await expect(
        page.getByText("Fast loading: the independent check refused this variant.", {
          exact: false,
        }),
      ).toBeVisible();
      await audit(page);
    });
  });
}
