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
  await expect(page.locator("[aria-pressed=true]")).toHaveCount(2); // the view and the line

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
