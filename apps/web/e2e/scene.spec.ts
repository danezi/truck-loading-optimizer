import { expect, test } from "@playwright/test";

import { openPlan, pictureReady, serve } from "./server.ts";

test("[SI-01] a click on the load in the 3D view shows its details", async ({ page }) => {
  const foreign: string[] = [];
  const errors: string[] = [];
  page.on("request", (request) => {
    const { protocol, hostname } = new URL(request.url());
    if (protocol.startsWith("http") && hostname !== "127.0.0.1") {
      foreign.push(request.url());
    }
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(message.text());
    }
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await serve(page);
  await openPlan(page);
  await pictureReady(page);

  const hint = page.getByText(
    "Select an item in the load list or in the 3D view to see its details.",
  );
  await expect(hint).toBeVisible();
  // From above the goods fill the middle of the picture.
  await page.getByRole("button", { name: "Top", exact: true }).click();
  const picture = page.getByRole("img", { name: /^3D view of/ });
  await picture.click();
  await expect(hint).toHaveCount(0);
  // The view and the line; the playback's speed and camera mode are pressed too.
  await expect(page.locator("[aria-pressed=true]")).toHaveCount(4);

  // Everything comes from our own server (threat model T29), and the shaders compile.
  expect(foreign).toEqual([]);
  expect(errors).toEqual([]);
});

test("[SI-01] the drawing replaces the 3D view on request and stays after a reload", async ({
  page,
}) => {
  await serve(page);
  await openPlan(page);
  await page.getByRole("button", { name: "Drawing" }).click();
  await expect(page.getByRole("img", { name: /^Side view of/ })).toBeVisible();
  await openPlan(page);
  await expect(page.getByRole("img", { name: /^Side view of/ })).toBeVisible();
  await page.getByRole("button", { name: "Show in 3D" }).click();
  await pictureReady(page);

  // The picture can be left and opened again: its end is no failure of the graphics card.
  await page.getByRole("button", { name: "Drawing" }).click();
  await page.waitForTimeout(1500);
  await page.getByRole("button", { name: "Show in 3D" }).click();
  await pictureReady(page);
});

test("[SI-02] [SI-03] Space plays and pauses, the arrow keys step, each step says what to do", async ({
  page,
}) => {
  await serve(page);
  await openPlan(page);
  await pictureReady(page);
  const timeline = page.getByRole("slider", { name: "Loading step" });
  await expect(timeline).toHaveAttribute("aria-valuetext", "Whole load, 50 units");

  await page.keyboard.press("ArrowRight");
  await expect(timeline).toHaveAttribute("aria-valuetext", "Step 1 of 50");
  const card = page.getByRole("region", { name: "Machine base, crate" });
  for (const part of ["Position", "Orientation", "Rests on", "Securing"]) {
    await expect(card.getByText(part, { exact: true })).toBeVisible();
  }
  await expect(card.getByText(/^Against the front wall/)).toBeVisible();
  await expect(card.getByText(/not a certification of load securing/)).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(timeline).toHaveAttribute("aria-valuetext", "Step 3 of 50");
  await page.keyboard.press("ArrowLeft");
  await expect(timeline).toHaveAttribute("aria-valuetext", "Step 2 of 50");

  // Space plays: the steps move on by themselves until Space again.
  await page.keyboard.press("Space");
  await expect(page.getByRole("button", { name: "Pause" })).toBeVisible();
  // On a slow runner playback can pass step 3 before the check reads it: any later step shows
  // that it moved on.
  await expect(timeline).not.toHaveAttribute("aria-valuetext", "Step 2 of 50", {
    timeout: 10_000,
  });
  await page.keyboard.press("Space");
  await expect(page.getByRole("button", { name: "Play the loading steps" })).toBeVisible();
  const paused = await timeline.getAttribute("aria-valuetext");
  await page.waitForTimeout(4000);
  await expect(timeline).toHaveAttribute("aria-valuetext", paused ?? "");

  // In a field, the keys type: the playback does not move.
  await page
    .getByRole("button", { name: /Search or run a command|Ctrl K/ })
    .first()
    .click();
  await page.keyboard.press("Space");
  await page.keyboard.press("Escape");
  await expect(timeline).toHaveAttribute("aria-valuetext", paused ?? "");
  await page.getByRole("button", { name: "Show the whole load" }).click();
  await expect(timeline).toHaveAttribute("aria-valuetext", "Whole load, 50 units");
});

test("[SI-04] [SI-05] axle loads follow the steps and each colour mode has a legend", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await serve(page);
  await openPlan(page);
  await pictureReady(page);
  await expect(page.getByRole("heading", { name: "Axles, fully loaded" })).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("heading", { name: "Axles after step 1" })).toBeVisible();
  await expect(page.getByText(/^While loading, these figures are for information/)).toBeVisible();

  const display = page.getByRole("button", { name: "Display" });
  for (const [mode, legend] of [
    ["stop", "Stop"],
    ["type", "Type of goods"],
    ["fragility", "Fragility"],
    ["capacity", "Load vs. capacity"],
  ] as const) {
    await display.click();
    await page.getByRole("combobox", { name: "Colours" }).selectOption(mode);
    await page.keyboard.press("Escape");
    const region = page.getByRole("region", { name: legend, exact: true });
    await expect(region).toBeVisible();
    await expect(region.getByRole("listitem").first()).toContainText(/\d+ units?/);
  }
});
