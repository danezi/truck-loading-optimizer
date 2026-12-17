// page.evaluate() functions run in the browser.
/// <reference lib="dom" />
import { expect, test, type Page } from "@playwright/test";

import { DATA, open, openPlan, serve, signIn } from "./server.ts";

const CONTROLS =
  "button, a[href], input:not([aria-hidden=true]), select, textarea, summary, [role=tab], [role=option], [role=separator][tabindex]";

// The skip link is off the screen until it has the focus; everything else counts.
async function smallTargets(page: Page): Promise<string[]> {
  // While something pops in it is drawn a little smaller. Ask again and again: the promise of a
  // transition that another one replaces may never settle.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every(
        (animation) =>
          animation.playState !== "running" ||
          animation.effect?.getComputedTiming().iterations === Infinity,
      ),
  );
  // One question for all controls: a screen has hundreds, and asking for each takes half a minute.
  return page.evaluate((controls) => {
    const small: string[] = [];
    for (const control of document.querySelectorAll(controls)) {
      // A small control reacts to a tap anywhere on the label around it.
      const box = (control.closest("label") ?? control).getBoundingClientRect();
      const own = control.getBoundingClientRect();
      const visible =
        own.width > 0 && own.height > 0 && control.checkVisibility({ visibilityProperty: true });
      if (visible && Math.min(box.width, box.height) < 44) {
        small.push(
          `${control.outerHTML.slice(0, 200)}: ${String(box.width)} x ${String(box.height)}`,
        );
      }
    }
    return small;
  }, CONTROLS);
}

// Every target is large enough and the page does not scroll sideways.
async function fits(page: Page): Promise<void> {
  expect(await smallTargets(page)).toEqual([]);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, page.url()).toBe(0);
}

test.describe("[ER-04] keyboard", () => {
  test("the command palette opens with Ctrl+K and Cmd+K and gives the focus back", async ({
    page,
  }) => {
    await serve(page);
    await openPlan(page);
    const toggle = page.getByRole("button", { name: "Hide the load list" });
    await toggle.focus();
    for (const shortcut of ["Control+k", "Meta+k"]) {
      await page.keyboard.press(shortcut);
      await expect(page.getByRole("dialog").getByRole("combobox")).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(toggle).toBeFocused();
    }
    await page.keyboard.press("Control+k");
    await page.keyboard.type("settings");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/settings$/);
    await expect(page.getByRole("main")).toBeFocused();
  });

  test("the whole plan screen works without a mouse", async ({ page }) => {
    await serve(page);
    await openPlan(page);
    // The first stop of the page is the way past the top bar.
    const skip = page.getByRole("link", { name: "Skip to the content" });
    await skip.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused();

    // Every control is reached with Tab, in reading order, and shows the focus.
    await skip.focus();
    await page.keyboard.press("Shift+Tab");
    const reached: string[] = [];
    for (let i = 0; i < 60; i += 1) {
      await page.keyboard.press("Tab");
      const focus = await page.evaluate(() => {
        const element = document.activeElement;
        if (element === null || element === document.body) {
          return null;
        }
        const name = element.getAttribute("aria-label") ?? element.textContent;
        return { name, outline: getComputedStyle(element).outlineStyle };
      });
      if (focus === null) {
        break;
      }
      expect(focus.outline, focus.name).not.toBe("none");
      reached.push(focus.name);
    }
    const inOrder = [
      "Skip to the content",
      "Load plans",
      "Load lists",
      "Settings",
      "Search or run a command",
      "Sign out",
      "Drinks, Euro pallet",
      "Hide the load list",
      "Width of the load list",
      "Details",
    ].map((name) => reached.findIndex((text) => text.startsWith(name)));
    expect(Math.min(...inOrder), reached.join(" | ")).toBeGreaterThanOrEqual(0);
    expect([...inOrder].sort((a, b) => a - b)).toEqual(inOrder);

    const list = page.getByRole("complementary", { name: "Load list" });
    const drinks = list.getByRole("button", { name: /Drinks, Euro pallet/ });
    await drinks.focus();
    await page.keyboard.press("Enter");
    await expect(drinks).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("heading", { name: "Drinks, Euro pallet" })).toBeVisible();

    await page.keyboard.press("Control+b");
    await expect(list).toHaveCount(0);
    await page.keyboard.press("Control+Alt+b");
    await expect(page.getByRole("complementary")).toHaveCount(0);
    await page.keyboard.press("Control+b");
    await expect(list).toBeVisible();
  });
});

test("[ER-04] the keyboard focus is never lost", async ({ page }) => {
  await serve(page);
  await open(page, "/");
  const main = page.getByRole("main");

  // From the list into a plan: the focus waits at the content, also when the plan arrives.
  const link = page.getByRole("link", { name: /Tour 118/ });
  await link.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
  await expect(main).toBeFocused();

  // A shortcut hides the panel the focus is in.
  const list = page.getByRole("complementary", { name: "Load list" });
  await list.getByRole("button", { name: /Drinks, Euro pallet/ }).focus();
  await page.keyboard.press("Control+b");
  await expect(list).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Show the load list" })).toBeFocused();

  // A command to another page that keeps the button the palette was opened with.
  await open(page, "/");
  await page.getByRole("button", { name: "Search or run a command" }).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.type("settings");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(main).toBeFocused();
});

test("panels are resized by dragging and keep their width after a reload", async ({ page }) => {
  await serve(page);
  await openPlan(page);
  const list = page.getByRole("complementary", { name: "Load list" });
  await expect(list).toHaveCSS("width", "296px");
  const grip = await page.getByRole("separator", { name: "Width of the load list" }).boundingBox();
  if (grip === null) {
    throw new Error("the grip is not visible");
  }
  await page.mouse.move(grip.x + 10, grip.y + 10);
  await page.mouse.down();
  await page.mouse.move(grip.x + 74, grip.y + 10, { steps: 4 });
  await page.mouse.up();
  await expect(list).toHaveCSS("width", "360px");
  await page.reload();
  await signIn(page);
  await expect(list).toHaveCSS("width", "360px");
});

for (const [device, viewport] of Object.entries({
  desktop: { width: 1440, height: 900 },
  tablet: { width: 800, height: 1280 },
  phone: { width: 360, height: 740 },
})) {
  test(`[ER-01] every target is at least 44 px and nothing is cut off (${device})`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await serve(page);
    await openPlan(page);
    const parts = device === "desktop" ? [null] : ["View", "Load list", "Details"];
    for (const part of parts) {
      if (part !== null) {
        await page.getByRole("tab", { name: part }).click();
      }
      await fits(page);
    }
    await page.keyboard.press("Control+k");
    await expect(page.getByRole("listbox")).toBeVisible();
    expect(await smallTargets(page)).toEqual([]);
  });

  test(`[ER-01] the forms have large targets and nothing is cut off (${device})`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await serve(page);
    await page.goto("/lists/new");
    await fits(page); // the sign-in form
    await signIn(page);
    await page.getByRole("button", { name: "Import a file" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await fits(page);
    await page.getByLabel("CSV or Excel file").setInputFiles({
      name: "removal.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(DATA.files.removal.content),
    });
    await page.getByRole("button", { name: "Import", exact: true }).click();
    await expect(page.getByRole("region", { name: "Check the data" })).toBeVisible();
    await fits(page);
    await page.getByRole("button", { name: "Enter the size: Washing machine" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await fits(page);
    for (const path of [
      "/fleet",
      "/fleet/new",
      "/fleet/new?model=container-20-gp",
      "/articles/new",
    ]) {
      await open(page, path);
      await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toBeVisible();
      await fits(page);
    }
  });
}

test("the offline state says so and recovers by itself when asked again", async ({ page }) => {
  await serve(page);
  await open(page, "/lists");
  await serve(page, { offline: true });
  await page.getByRole("link", { name: "Load plans", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No connection to the server" })).toBeVisible();
  await serve(page);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: /Tour 118/ })).toBeVisible();
});
