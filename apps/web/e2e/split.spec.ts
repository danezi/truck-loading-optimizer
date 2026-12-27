import { expect, test } from "@playwright/test";

import { SECOND_VEHICLE } from "../src/test/split.ts";
import { expectNoSeriousIssues as audit } from "./axe.ts";
import { DATA, FILL, open, PLAN, serve } from "./server.ts";

for (const theme of ["light", "dark"] as const) {
  test.describe(`splitting a load over several vehicles (${theme})`, () => {
    test.use({ colorScheme: theme });

    test("[CA-03, LO-03] a planner splits a list and opens each vehicle's plan", async ({
      page,
    }) => {
      test.setTimeout(120_000);
      const asked = await serve(page, { split: "validated" });
      await open(page, "/");
      await page.getByRole("link", { name: "Split over several vehicles" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Split a load over several vehicles" }),
      ).toBeVisible();
      await expect(page.getByRole("checkbox", { name: SECOND_VEHICLE.name })).toBeChecked();
      await expect(page.getByText(/trained person must still approve/)).toBeVisible();
      await audit(page);

      await page.getByRole("button", { name: "Split the load" }).click();
      await expect(page.getByRole("heading", { level: 2, name: "Result" })).toBeFocused();
      await expect(
        page.getByText("Everything fits into 2 vehicles.", { exact: false }),
      ).toBeVisible();
      await audit(page);
      const sent = asked.find((r) => r.method === "POST" && r.path === "/v1/splits");
      expect(JSON.parse(sent?.body ?? "{}")).toMatchObject({
        load_list_id: DATA.lists[0]?.id,
        vehicles: [{ vehicle_id: DATA.vehicles[0]?.id }, { vehicle_id: SECOND_VEHICLE.id }],
        keep_together: "stop_and_group",
      });

      // Each vehicle's plan opens like any other plan, and the way back leads to the split.
      for (const [vehicle, plan] of [
        [/no\. 4/, PLAN.id],
        [/no\. 5/, FILL.added.id],
      ] as const) {
        await page.getByRole("link", { name: vehicle }).click();
        await expect(page).toHaveURL(new RegExp(`/plans/${plan}$`));
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await page.goBack();
        await expect(
          page.getByRole("heading", { level: 1, name: "Split a load over several vehicles" }),
        ).toBeVisible();
        // The form is shown again; the answer is computed again when asked.
        await page.getByRole("button", { name: "Split the load" }).click();
        await expect(page.getByRole("heading", { level: 2, name: "Result" })).toBeFocused();
      }
    });

    test("[LO-03] what does not fit is listed with its reason", async ({ page }) => {
      await serve(page, { split: "incomplete" });
      await open(page, "/plans/split");
      await page.getByRole("button", { name: "Split the load" }).click();
      await expect(page.getByText("2 mandatory pieces do not fit", { exact: false })).toBeVisible();
      await expect(page.getByText("2 × Cable drum")).toBeVisible();
      await audit(page);
    });
  });
}
