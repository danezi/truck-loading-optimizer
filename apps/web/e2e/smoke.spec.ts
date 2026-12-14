import { expect, test } from "@playwright/test";

test.describe("smoke", () => {
  test("the app shell renders with the decision-support notice, without a server", async ({
    page,
  }) => {
    // Force the offline state, whatever listens on the API port (preview proxies /api to it).
    await page.route("**/api/**", (route) => route.abort());
    await page.goto("/");
    await expect(page).toHaveTitle("Load plans · Truck Loading Optimizer");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Load plans");
    await expect(page.getByText("must check and approve every plan")).toBeVisible();
    // The app says the server is unavailable and keeps working.
    await expect(page.getByRole("status")).toContainText("Server unavailable", {
      timeout: 20_000,
    });
  });

  test("[ER-03] the language and the units can be changed and are remembered", async ({ page }) => {
    await page.goto("/settings");
    await page.getByLabel("Language").selectOption("fr");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Paramètres");
    await expect(page.locator("html")).toHaveAttribute("lang", "fr");
    await page.getByLabel("Impériales (po, lb)").check();
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Paramètres");
    await expect(page.getByText(/47,2\s*po/)).toBeVisible();
  });
});
