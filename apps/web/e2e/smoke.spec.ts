import { expect, test } from "@playwright/test";

test.describe("smoke", () => {
  test("the app shell renders with the decision-support notice", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveTitle("Truck Loading Optimizer");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      "Truck Loading Optimizer · planner",
    );
    await expect(page.getByText("must be validated by a trained person")).toBeVisible();
  });
});
