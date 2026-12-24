import { expect, test } from "@playwright/test";

import { expectNoSeriousIssues as audit } from "./axe.ts";
import { DATA, open, PLAN, serve } from "./server.ts";

for (const theme of ["light", "dark"] as const) {
  test.describe(`computing a plan (${theme})`, () => {
    test.use({ colorScheme: theme });

    test("[CA-01, CA-04] a planner computes a plan from a list and a vehicle and lands on it", async ({
      page,
    }) => {
      test.setTimeout(120_000);
      const asked = await serve(page);
      await open(page, "/");
      await page.getByRole("link", { name: "New load plan" }).click();
      await expect(page.getByRole("heading", { level: 1, name: "New load plan" })).toBeVisible();
      const list = DATA.lists[0];
      await expect(page.getByLabel("Load list", { exact: true })).toHaveValue(list?.id ?? "");
      await expect(page.getByText(/trained person must still approve/)).toBeVisible();
      await audit(page);

      await page.getByLabel(/When not everything fits/).selectOption("weight");
      await page.getByRole("button", { name: "Compute the plan" }).click();
      await expect(page).toHaveURL(new RegExp(`/plans/${PLAN.id}$`));
      await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
      const sent = asked.find((r) => r.method === "POST" && r.path === "/v1/plans");
      expect(JSON.parse(sent?.body ?? "{}")).toMatchObject({
        load_list_id: list?.id,
        vehicle_id: DATA.vehicles[0]?.id,
        objective: "weight",
        seed: 0,
      });
    });
  });
}
