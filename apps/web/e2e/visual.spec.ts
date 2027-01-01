import { expect, test } from "@playwright/test";

import {
  DATA,
  open,
  openPlan,
  pictureReady,
  PLAN,
  REEFER,
  RENTAL,
  serve,
  STRAPPED,
} from "./server.ts";

// Fonts are drawn differently on each system: the pictures are made and compared on Linux, where
// CI runs (docs/testing.md says how to update them). Soft expectations compare every picture of
// a test, so one CI run reports all changed pictures.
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
        await pictureReady(page);
        await expect.soft(page).toHaveScreenshot(`plan-${device}-${theme}.png`);
      });
    }

    // Only the picture: the rest of the screen is in the pictures above.
    test("3D view", async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      const picture = page.getByRole("img", { name: /^3D view of/ });
      for (const [view, name] of [
        ["Doors", "doors"],
        ["Left side", "side"],
        ["Top", "top"],
      ] as const) {
        await page.getByRole("button", { name: view, exact: true }).click();
        await expect.soft(picture).toHaveScreenshot(`scene-${name}-${theme}.png`);
      }
      await page.getByRole("button", { name: "Overview" }).click();
      const display = page.getByRole("button", { name: "Display" });
      await display.click();
      await page.getByRole("combobox", { name: "Walls" }).selectOption("glass");
      await page.keyboard.press("Escape");
      await page.getByRole("button", { name: /^Drinks/ }).click();
      await expect.soft(picture).toHaveScreenshot(`scene-glass-selected-${theme}.png`);
      await display.click();
      await page.getByRole("combobox", { name: "Walls" }).selectOption("open");
      await page.getByRole("slider", { name: "Section to" }).fill("400");
      await page.keyboard.press("Escape");
      await expect.soft(picture).toHaveScreenshot(`scene-section-${theme}.png`);
    });

    // Colours by load versus capacity, with their legend over the picture (SI-04).
    test("colour mode", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await page.getByRole("button", { name: "Display" }).click();
      await page.getByRole("combobox", { name: "Colours" }).selectOption("capacity");
      await page.keyboard.press("Escape");
      await expect(page.getByRole("region", { name: "Load vs. capacity" })).toBeVisible();
      await expect
        .soft(page.getByRole("img", { name: /^3D view of/ }))
        .toHaveScreenshot(`scene-capacity-${theme}.png`);
    });

    // A loading step: the card in the inspector, the step's unit outlined, the next one as a ghost.
    test("loading step", async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      for (let step = 0; step < 22; step += 1) {
        await page.keyboard.press("ArrowRight");
      }
      await expect(page.getByRole("slider", { name: "Loading step" })).toHaveAttribute(
        "aria-valuetext",
        "Step 22 of 42",
      );
      await expect.soft(page).toHaveScreenshot(`plan-step-desktop-${theme}.png`);
    });

    // The control view (CF-01 to CF-03): the unit list filtered by stop, one unit selected, its
    // card and what is left in the inspector.
    test("control view", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await page.getByRole("tab", { name: "By unit" }).click();
      await page.getByRole("combobox", { name: "Stop" }).selectOption("3");
      const list = page.getByRole("list", { name: "By unit" });
      await list.getByRole("button").nth(1).click();
      await expect(page.getByRole("heading", { name: /^Step \d+: / })).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`plan-control-desktop-${theme}.png`);
    });

    // The free spaces (CF-04): the best space glows with its size, a place for one more item as
    // a ghost (RP-01).
    test("free space", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await page.getByRole("tab", { name: "Free space" }).click();
      const item = page.getByRole("combobox", { name: "Item" });
      const option = item.locator("optgroup[label='One more of'] option", {
        hasText: /^Paper goods, carton$/,
      });
      await item.selectOption({ label: (await option.textContent()) ?? "" });
      await page.getByRole("button", { name: "Find places" }).click();
      await page
        .getByRole("list", { name: "Checked places" })
        .getByRole("button", { name: /^Place 1,/ })
        .click();
      await expect(page.getByRole("img", { name: /^3D view of/ })).toHaveAttribute(
        "aria-label",
        /Place 1 for .+ glows/,
      );
      await expect.soft(page).toHaveScreenshot(`plan-free-space-desktop-${theme}.png`);
    });

    // The loading bay (ER-01): landscape and portrait tablet, at the second step.
    for (const [shape, viewport] of [
      ["landscape", { width: 1180, height: 820 }],
      ["portrait", { width: 820, height: 1180 }],
    ] as const) {
      test(`dock mode, ${shape}`, async ({ page }) => {
        await page.setViewportSize(viewport);
        await serve(page);
        await open(page, `/plans/${PLAN.id}/dock`);
        await pictureReady(page);
        await page.getByRole("button", { name: "Next" }).click();
        await expect(page.getByText(/^Item 2 of \d+$/)).toBeVisible();
        await expect.soft(page).toHaveScreenshot(`dock-${shape}-${theme}.png`);
      });
    }

    // A movable bulkhead (TE-02, P2.76): the step that sets it, with the wall in the picture.
    test("dock mode, bulkhead step", async ({ page }) => {
      await page.setViewportSize({ width: 1180, height: 820 });
      await serve(page, { plan: REEFER });
      await open(page, `/plans/${PLAN.id}/dock?step=13`);
      await pictureReady(page);
      await expect(page.getByRole("note", { name: "Bulkhead to set" })).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`dock-bulkhead-${theme}.png`);
    });

    // A top-over strap (AR-05, P2.88): the step after which it goes on, with the strap drawn.
    test("dock mode, strap step", async ({ page }) => {
      await page.setViewportSize({ width: 1180, height: 820 });
      await serve(page, { plan: STRAPPED });
      await open(page, `/plans/${PLAN.id}/dock?step=2`);
      await pictureReady(page);
      await expect(
        page.getByRole("note", { name: "Once this unit is in: apply straps" }),
      ).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`dock-strap-${theme}.png`);
    });

    // The rental flow on a phone (LO-02, LO-06): the answer, and one plain loading step.
    test("rental flow, phone", async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      await serve(page, { rental: true });
      await open(page, `/rent?list=${RENTAL.list.id}`);
      await page.getByRole("button", { name: /Find my vehicle/ }).click();
      await expect(page.getByRole("heading", { name: "Large van" })).toBeVisible();
      // The page scrolls inside the layout: the answer itself is the picture.
      const answer = page
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: /Our answer/ }) })
        .last();
      await expect.soft(answer).toHaveScreenshot(`rental-answer-${theme}.png`);
      await open(page, `/rent/plans/${RENTAL.plan.id}?step=2`);
      await pictureReady(page);
      await expect.soft(page).toHaveScreenshot(`rental-step-${theme}.png`);
    });

    test("command palette", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await page.keyboard.press("Control+k");
      await expect(page.getByRole("listbox")).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`palette-${theme}.png`, {
        // The caret blinks; toHaveScreenshot hides it.
        caret: "hide",
      });
    });

    test("list of plans", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await open(page, "/");
      await expect(page.getByRole("link", { name: /Tour 118/ })).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`plans-${theme}.png`);
    });

    test("new plan form", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await open(page, "/plans/new");
      await expect(page.getByRole("button", { name: "Compute the plan" })).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`new-plan-${theme}.png`, { fullPage: true });
    });

    test("split over several vehicles", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page, { split: "validated" });
      await open(page, "/plans/split");
      await page.getByRole("button", { name: "Split the load" }).click();
      await expect(page.getByRole("heading", { level: 2, name: "Result" })).toBeFocused();
      await expect.soft(page).toHaveScreenshot(`split-${theme}.png`, { fullPage: true });
    });

    test("plan variants", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page, { variants: "three" });
      await open(page, "/plans/variants");
      await page.getByRole("button", { name: "Compare variants" }).click();
      await expect(page.getByRole("heading", { level: 2, name: "Comparison" })).toBeFocused();
      await expect.soft(page).toHaveScreenshot(`variants-${theme}.png`, { fullPage: true });
    });

    test("no connection", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await open(page, "/lists");
      await serve(page, { offline: true });
      await page.getByRole("link", { name: "Load plans", exact: true }).click();
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
      await expect(page.getByText("Server unavailable")).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`offline-${theme}.png`);
    });

    test("sign-in", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await page.goto("/");
      await expect(page.getByText("Server connected")).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`sign-in-${theme}.png`);
    });

    test("load list with findings", async ({ page }) => {
      await page.setViewportSize({ width: 800, height: 1700 });
      await serve(page);
      await open(page, "/lists/new");
      await page.getByRole("button", { name: "Import a file" }).click();
      await page.getByLabel("CSV or Excel file").setInputFiles({
        name: "removal.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(DATA.files.removal.content),
      });
      await page.getByRole("button", { name: "Import", exact: true }).click();
      await expect(page.getByText("Checking the data…")).toHaveCount(0);
      await expect(page.getByText("Fragility unknown (1)")).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`list-findings-${theme}.png`);
    });

    test("vehicle catalogue", async ({ page }) => {
      await page.setViewportSize(SIZES.desktop);
      await serve(page);
      await open(page, "/fleet/new");
      await page
        .getByText(/All values with their sources/)
        .first()
        .click();
      await expect(page.getByRole("table")).toBeVisible();
      await expect.soft(page).toHaveScreenshot(`catalogue-${theme}.png`, { fullPage: true });
    });
  });
}
