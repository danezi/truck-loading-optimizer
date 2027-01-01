import { expect, test } from "@playwright/test";

import { expectNoSeriousIssues } from "./axe.ts";
import { open, PLAN, serve, STRAPPED } from "./server.ts";

test.describe("top-over straps in the loading bay", () => {
  test("[AR-05, AR-07] the dock card lists the strap after its step and passes axe", async ({
    page,
  }) => {
    await serve(page, { plan: STRAPPED });
    await open(page, `/plans/${PLAN.id}/dock?step=2`);
    const note = page.getByRole("note", { name: "Once this unit is in: apply straps" });
    await expect(note).toBeVisible();
    await expect(note.getByText("Apply strap 1")).toBeVisible();
    await expect(note.getByText(/Tension: 250–500\s*daN on the far-side indicator/)).toBeVisible();
    await expectNoSeriousIssues(page, "the dock step with a strap");
  });
});
