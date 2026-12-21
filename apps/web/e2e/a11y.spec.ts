import { expect, test, type Page } from "@playwright/test";

import { expectNoSeriousIssues } from "./axe.ts";
import { DATA, open, openPlan, pictureReady, serve } from "./server.ts";

// Every key screen passes the WCAG 2.2 A and AA rules of axe without a serious finding, in both
// themes (ER-04, CLAUDE.md §8c, ADR-0047). The dock mode and the rental flow are audited at each
// step in dock.spec.ts and rental.spec.ts; the Storybook test audits every component on its own.

const DESKTOP = { width: 1440, height: 900 };
const TABLET = { width: 800, height: 1280 };

/** Wait until the screen has its heading and nothing is loading any more. */
async function settled(page: Page, heading: string | RegExp): Promise<void> {
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  await expect(page.locator("div[aria-busy=true]")).toHaveCount(0);
}

for (const theme of ["light", "dark"] as const) {
  test.describe(`[ER-04] accessibility of the key screens (${theme})`, () => {
    test.use({
      colorScheme: theme,
      viewport: DESKTOP,
      contextOptions: { reducedMotion: "reduce" },
    });

    test("sign-in, settings and an unknown address, signed out", async ({ page }) => {
      await serve(page);
      await page.goto("/");
      await expect(page.getByText("Server connected")).toBeVisible();
      await expectNoSeriousIssues(page, "the sign-in");
      await page.goto("/settings");
      await settled(page, "Settings");
      await expectNoSeriousIssues(page, "the settings");
      await page.goto("/no-such-page");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expectNoSeriousIssues(page, "the page not found");
    });

    test("list of plans and no connection", async ({ page }) => {
      await serve(page);
      await open(page, "/");
      await expect(page.getByRole("link", { name: /Tour 118/ })).toBeVisible();
      await expectNoSeriousIssues(page, "the list of plans");
      await serve(page, { offline: true });
      await page.getByRole("link", { name: "Load lists", exact: true }).click();
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
      await expectNoSeriousIssues(page, "a screen without connection");
    });

    test("settings signed in, and a screen whose code cannot be loaded", async ({ page }) => {
      await serve(page);
      // Settings asks for no sign-in: sign in first, then go there inside the app.
      await open(page, "/");
      await page.getByRole("link", { name: "Settings", exact: true }).click();
      await settled(page, "Settings");
      await expectNoSeriousIssues(page, "the settings, signed in");
      // The fleet screen's file does not arrive (network gone before the worker was installed).
      await page.route("**/assets/FleetPage-*.js", (route) => route.abort());
      await page.getByRole("link", { name: "Fleet", exact: true }).click();
      await expect(page.getByRole("alert")).toContainText("This screen could not be loaded");
      await expectNoSeriousIssues(page, "a screen that could not be loaded");
      // Once the file arrives, Try again opens the screen without a new sign-in.
      await page.unroute("**/assets/FleetPage-*.js");
      await page.getByRole("button", { name: "Try again" }).click();
      await settled(page, "Fleet");
    });

    test("plan screen: overview, step, control, free space, command palette", async ({ page }) => {
      test.setTimeout(180_000);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await expectNoSeriousIssues(page, "the plan");
      await page.keyboard.press("ArrowRight");
      await expect(page.getByRole("slider", { name: "Loading step" })).toHaveAttribute(
        "aria-valuetext",
        /^Step 1 of \d+$/,
      );
      await expectNoSeriousIssues(page, "a loading step");
      await page.getByRole("tab", { name: "By unit" }).click();
      await page.getByRole("list", { name: "By unit" }).getByRole("button").nth(1).click();
      await expect(page.getByRole("heading", { name: /^Step \d+: / })).toBeVisible();
      await expectNoSeriousIssues(page, "the control view");
      await page.getByRole("tab", { name: "Free space" }).click();
      const item = page.getByRole("combobox", { name: "Item" });
      const option = item.locator("optgroup[label='One more of'] option").first();
      await item.selectOption({ label: (await option.textContent()) ?? "" });
      await page.getByRole("button", { name: "Find places" }).click();
      await expect(page.getByRole("list", { name: "Checked places" })).toBeVisible();
      await expectNoSeriousIssues(page, "the free spaces");
      await page.keyboard.press("Control+k");
      await expect(page.getByRole("listbox")).toBeVisible();
      await expectNoSeriousIssues(page, "the command palette");
    });

    test("plan screen on a tablet", async ({ page }) => {
      await page.setViewportSize(TABLET);
      await serve(page);
      await openPlan(page);
      await pictureReady(page);
      await expectNoSeriousIssues(page, "the plan on a tablet");
    });

    test("load lists: list, import with findings, saved list", async ({ page }) => {
      await serve(page);
      await open(page, "/lists");
      await settled(page, "Load lists");
      await expectNoSeriousIssues(page, "the load lists");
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
      await expectNoSeriousIssues(page, "an imported list with findings");
      await open(page, `/lists/${DATA.lists[0]?.id ?? ""}`);
      await expect(page.getByRole("list", { name: "Lines" })).toBeVisible();
      await expectNoSeriousIssues(page, "a saved load list");
    });

    test("fleet: list, new vehicle with the catalogue, saved vehicle", async ({ page }) => {
      await serve(page);
      await open(page, "/fleet");
      await settled(page, "Fleet");
      await expectNoSeriousIssues(page, "the fleet");
      await open(page, "/fleet/new");
      await page
        .getByText(/All values with their sources/)
        .first()
        .click();
      await expect(page.getByRole("table")).toBeVisible();
      await expectNoSeriousIssues(page, "a new vehicle with the catalogue");
      await open(page, `/fleet/${DATA.vehicles[0]?.id ?? ""}`);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator("div[aria-busy=true]")).toHaveCount(0);
      await expectNoSeriousIssues(page, "a saved vehicle");
    });

    test("articles: list, new article, saved article", async ({ page }) => {
      await serve(page);
      await open(page, "/articles");
      await settled(page, "Articles");
      await expectNoSeriousIssues(page, "the articles");
      await open(page, "/articles/new");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expectNoSeriousIssues(page, "a new article");
      await open(page, `/articles/${DATA.articles[0]?.id ?? ""}`);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator("div[aria-busy=true]")).toHaveCount(0);
      await expectNoSeriousIssues(page, "a saved article");
    });
  });
}
