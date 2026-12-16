import { expect, test, type Locator } from "@playwright/test";

import { openStory, STORY_IDS } from "./stories.ts";

const CONTROLS =
  "button, a[href], input:not([aria-hidden=true]), select, textarea, [role=checkbox], [role=radio], [role=switch], [role=tab], [role=option], [role=separator][tabindex], summary";

// Size of what reacts to a tap: the control, or the label around it. `null` when not shown.
async function target(control: Locator): Promise<{ width: number; height: number } | null> {
  if (!(await control.isVisible())) {
    return null;
  }
  const label = control.locator("xpath=ancestor::label");
  return ((await label.count()) > 0 ? label.first() : control).boundingBox();
}

for (const id of STORY_IDS) {
  test(`[ER-01] ${id} has touch targets of at least 44 px`, async ({ page }) => {
    await openStory(page, id, "light");
    let checked = 0;
    for (const control of await page.locator(CONTROLS).all()) {
      const size = await target(control);
      if (size !== null) {
        checked += 1;
        const what = `${await control.ariaSnapshot()}: ${String(size.width)} x ${String(size.height)}`;
        expect(Math.min(size.width, size.height), what).toBeGreaterThanOrEqual(44);
      }
    }
    if (id.startsWith("components-button--")) {
      expect(checked, "a button story must have a button to measure").toBeGreaterThan(0);
    }
  });
}

test("[ER-01] a tap beside the small control still toggles it", async ({ page }) => {
  await openStory(page, "components-form--checkboxes", "light");
  const box = page.getByRole("checkbox", { name: "Keep upright" });
  await expect(box).not.toBeChecked();
  const bounds = await box.boundingBox();
  if (bounds === null) {
    throw new Error("the checkbox is not visible");
  }
  await page.mouse.click(bounds.x + bounds.width / 2, bounds.y - 8);
  await expect(box).toBeChecked();
});

test("[ER-01] dock mode buttons are at least 56 px high", async ({ page }) => {
  await openStory(page, "components-button--dock-mode", "light");
  const buttons = await page.locator("#storybook-root").getByRole("button").all();
  expect(buttons).toHaveLength(3);
  for (const button of buttons) {
    expect((await button.boundingBox())?.height).toBeGreaterThanOrEqual(56);
  }
});
