import { expect, test } from "@playwright/test";

import { FILL, openPlan, pictureReady, PLAN, serve } from "./server.ts";

// The fixture comes from the engine and the validator (tools/web/plan_fixture.py): one more piece
// of the smallest article on board, at the first checked place.
const before = (PLAN as unknown as { plan: { placements: { unit_id: string }[] } }).plan;

test("[RP-01, CF-04] adding a suggested item keeps the plan valid and moves nothing", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const asked = await serve(page);
  await openPlan(page);
  await pictureReady(page);
  await page.getByRole("tab", { name: "Free space" }).click();

  // The free spaces, ranked; the first one that may take a load glows with its size.
  const spaces = page.getByRole("list", { name: "Free spaces" });
  await expect(spaces.getByRole("button", { pressed: true })).toContainText("estimate");
  const picture = page.getByRole("img", { name: /^3D view of/ });
  await expect(picture).toHaveAttribute("aria-label", /Free space \d+ \(.+\) glows/);

  // The gaps the check wants secured come with their measure (RP-04).
  await expect(page.getByText(/^Void of .+: secure it with .+\.$/).first()).toBeVisible();

  // One more piece: checked places, one previewed, then loaded.
  const item = page.getByRole("combobox", { name: "Item" });
  const option = item.locator("optgroup[label='One more of'] option", {
    hasText: /^Paper goods, carton$/,
  });
  await item.selectOption({ label: (await option.textContent()) ?? "" });
  await page.getByRole("button", { name: "Find places" }).click();
  const places = page.getByRole("list", { name: "Checked places" });
  await places.getByRole("button", { name: /^Place 1,/ }).click();
  await expect(picture).toHaveAttribute("aria-label", /Place 1 for Paper goods, carton glows/);
  await page.getByRole("button", { name: "Load it here" }).click();

  // The new plan: checked, with one unit more.
  await expect(page).toHaveURL(new RegExp(`/plans/${FILL.added.id}$`));
  await expect(page.getByText("Rules met")).toBeVisible();
  await expect(page.getByRole("img", { name: /^3D view of/ })).toHaveAttribute(
    "aria-label",
    new RegExp(`with ${String(FILL.added.plan.placements.length)} units`),
  );
  // It says it is a new plan and links back to the unchanged one.
  await expect(page.getByText("Item added")).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to the previous plan" })).toBeVisible();
  expect(asked.some((a) => a.method === "POST" && a.path.endsWith("/items"))).toBe(true);
  // Nothing already loaded moved: every earlier placement is in the new plan unchanged.
  const after = new Map(FILL.added.plan.placements.map((p) => [p.unit_id, JSON.stringify(p)]));
  for (const placement of before.placements) {
    expect(after.get(placement.unit_id)).toBe(JSON.stringify(placement));
  }
});
