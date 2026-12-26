import { expect, test } from "@playwright/test";

test.describe("smoke", () => {
  test("the app shell renders with the decision-support notice, without a server", async ({
    page,
  }) => {
    // Force the offline state, whatever listens on the API port (preview proxies /api to it).
    await page.route("**/api/**", (route) => route.abort());
    await page.goto("/");
    await expect(page).toHaveTitle("Sign in · Truck Loading Optimizer");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in");
    await expect(page.getByText("must check and approve every plan")).toBeVisible();
    // The app says the server is unavailable and keeps working.
    await expect(page.getByText("Server unavailable")).toBeVisible({ timeout: 20_000 });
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

  test.describe("when the German file cannot be fetched", () => {
    test.use({ locale: "de-DE" });

    test("[ER-03] the app starts in English and keeps the browser language unchosen", async ({
      page,
    }) => {
      const errors: string[] = [];
      page.on("console", (message) => {
        if (message.type() === "error") {
          errors.push(message.text());
        }
      });
      await page.route("**/api/**", (route) => route.abort());
      await page.route(/\/assets\/de-[^/]*\.js$/, (route) => route.abort());
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in");
      // One bad connection must not store English as the user's choice (ADR-0049).
      const stored = await page.evaluate(() => localStorage.getItem("tlo.preferences"));
      expect(stored ?? "").not.toContain('"language":"en"');
      expect(errors.length).toBeGreaterThan(0);
    });
  });
});
