import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { open, RENTAL, serve } from "./server.ts";

// A common phone: 390 x 844 CSS pixels, touch (ADR-0045).
const PHONE = { width: 390, height: 844 };

// Words of the trade a private user does not know (LO-06); the unit tests hold the full list.
const JARGON =
  /\b(axles?|ADR|BCT|ECT|McKee|VDI|EN 12195|kN|daN|payload|tare|centre of gravity|dunnage|lashing|friction)\b/i;

async function plainWords(page: Page): Promise<void> {
  const text = await page.locator("body").innerText();
  expect(JARGON.exec(text)?.[0] ?? null).toBeNull();
}

async function audit(page: Page): Promise<void> {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  const serious = result.violations.filter((v) => ["serious", "critical"].includes(v.impact ?? ""));
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}

for (const theme of ["light", "dark"] as const) {
  test.describe(`rental flow on a phone (${theme})`, () => {
    test.use({ colorScheme: theme, hasTouch: true, viewport: PHONE });

    test("[LO-02, LO-05, LO-06] a removal list gives a vehicle and two trips, in plain words", async ({
      page,
    }) => {
      test.setTimeout(180_000);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await serve(page, { rental: true });
      await open(page, "/rent");

      // 1. The list of things.
      await page.getByRole("link", { name: /Our move/ }).tap();
      await expect(page.getByRole("checkbox", { name: /Large van/ })).toBeVisible();
      await plainWords(page);
      await audit(page);

      // 2. The vehicles, then the answer.
      await page.getByRole("button", { name: /Find my vehicle/ }).tap();
      await expect(page.getByRole("heading", { name: /Our answer/ })).toBeVisible();
      const best = page.getByRole("article").filter({ hasText: "Smallest vehicle for everything" });
      await expect(best.getByRole("heading", { name: "Box truck 7.5 t" })).toBeVisible();
      await expect(best.getByText(/licence for trucks up to 7\.5 t \(C1\)/)).toBeVisible();
      const trips = page.getByRole("article").filter({ hasText: "Or in two trips" });
      await expect(trips.getByRole("heading", { name: "Large van" })).toBeVisible();
      await expect(trips.getByText(/^Trip 1 · /)).toBeVisible();
      await expect(trips.getByText(/^Trip 2 · /)).toBeVisible();
      await plainWords(page);
      await audit(page);

      // 3. Step by step in the recommended vehicle; big enough for a thumb.
      const show = best.getByRole("button", { name: /Show me how to load it/ });
      expect((await show.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
      await show.tap();
      await expect(page).toHaveURL(new RegExp(`/rent/plans/${RENTAL.plan.id}`));
      const count = RENTAL.plan.plan.placements.length;
      await expect(page.getByText(`Item 1 of ${String(count)}`).first()).toBeVisible();
      await plainWords(page);
      await page.getByRole("button", { name: "Next" }).tap();
      await expect(page.getByText(`Item 2 of ${String(count)}`).first()).toBeVisible();
      await plainWords(page);
      await audit(page);

      // The end: tips for holding the load, and the way back.
      await open(page, `/rent/plans/${RENTAL.plan.id}?step=done`);
      await expect(page.getByText("Before you drive off", { exact: true })).toBeVisible();
      await expect(page.getByRole("link", { name: "Done" })).toBeVisible();
      await plainWords(page);
      await audit(page);
    });
  });
}
