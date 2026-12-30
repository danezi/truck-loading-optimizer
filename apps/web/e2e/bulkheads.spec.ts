import { expect, test } from "@playwright/test";

import { expectNoSeriousIssues } from "./axe.ts";
import { open, PLAN, REEFER, serve } from "./server.ts";

interface Figures {
  mass_kg: number;
  payload_kg: number;
  payload_used_kg: number;
  bulkheads: { label: string; mass_kg: number; in_tare: boolean | null; payload_kg: number }[];
}

// The reefer of the fixtures, its figures patched as the API gives them for a bulkhead of 90 kg
// outside the tare (the fixture's vehicle declares no bulkhead mass).
const figures = (REEFER as unknown as { figures: Figures }).figures;
const MASSIVE = {
  ...REEFER,
  figures: {
    ...figures,
    bulkheads: [{ label: "B1", mass_kg: 90, in_tare: false, payload_kg: 90 }],
    payload_used_kg: figures.mass_kg + 90,
  },
};

test.describe("bulkheads in the plan figures", () => {
  test("[RE-01, TE-02, SI-05] the top bar counts the bulkhead in the load and names it", async ({
    page,
  }) => {
    await serve(page, { plan: MASSIVE });
    await open(page, `/plans/${PLAN.id}`);
    const used = new Intl.NumberFormat("en").format(Math.ceil(figures.mass_kg + 90));
    await expect(page.getByText(`${used} kg`, { exact: true })).toBeVisible();
    await expect(page.getByText(/incl\. bulkheads 90 kg$/)).toBeVisible();
    await expect(page.getByText("90 kg, counted in the load")).toBeVisible();
    await expectNoSeriousIssues(page, "the plan with a bulkhead mass");
  });
});
