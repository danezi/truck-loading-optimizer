import { expect, test, type Page } from "@playwright/test";

import { openPlan, pictureReady, serve } from "./server.ts";

// The reference round (tools/web/plan_fixture.py): 50 units, 15 of them for stop 2, three
// pallets of drinks declared fragile.
async function controlList(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await serve(page);
  await openPlan(page);
  await pictureReady(page);
  await page.getByRole("tab", { name: "Each unit" }).click();
  return page.getByRole("list", { name: "Each unit" });
}

test("[CF-01] [CF-02] selecting in the list marks the unit in 3D, and the reverse", async ({
  page,
}) => {
  const list = await controlList(page);
  await expect(list.getByRole("button")).toHaveCount(50);
  const picture = page.getByRole("img", { name: /^3D view of/ });

  await list.getByRole("button", { name: /^Step 5,/ }).click();
  await expect(picture).toHaveAttribute("aria-label", /The unit of step 5 \(.+\) is outlined/);
  await expect(page.getByRole("heading", { name: /^Step 5: / })).toBeVisible();
  // What it rests on can be selected from its card, and the list follows.
  await page.getByRole("button", { name: "Select step 1" }).click();
  await expect(list.getByRole("button", { name: /^Step 1,/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(picture).toHaveAttribute("aria-label", /The unit of step 1 /);

  // A second press ends the selection. From above, the goods fill the middle of the picture: a
  // click there selects the unit under the pointer.
  await list.getByRole("button", { name: /^Step 1,/ }).click();
  await expect(picture).not.toHaveAttribute("aria-label", /is outlined/);
  await page.getByRole("button", { name: "Top", exact: true }).click();
  await picture.click();
  await expect(picture).toHaveAttribute("aria-label", /The unit of step (\d+) \(.+\) is outlined/);
  const label = (await picture.getAttribute("aria-label")) ?? "";
  const rank = /The unit of step (\d+)/.exec(label)?.[1] ?? "";
  await expect(list.getByRole("button", { name: new RegExp(`^Step ${rank},`) })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("[CF-03] filters by stop and fragile goods only", async ({ page }) => {
  const list = await controlList(page);
  const picture = page.getByRole("img", { name: /^3D view of/ });

  await page.getByRole("combobox", { name: "Stop" }).selectOption("2");
  await expect(list.getByRole("button")).toHaveCount(15);
  await expect(page.getByText("15 of 50 units", { exact: true })).toBeVisible();
  await expect(picture).toHaveAttribute("aria-label", /15 of 50 units match the filters/);

  await page.getByRole("combobox", { name: "Stop" }).selectOption("all");
  await page.getByRole("switch", { name: "Fragile goods only" }).click();
  await expect(list.getByRole("button")).toHaveCount(3);
  for (const name of await list.getByRole("button").allTextContents()) {
    expect(name).toContain("Drinks, Euro pallet");
  }

  await page.getByRole("button", { name: "Show all units" }).first().click();
  await expect(list.getByRole("button")).toHaveCount(50);
  await expect(picture).not.toHaveAttribute("aria-label", /match the filters/);
});
