/** Answers of a stub API for the end-to-end tests: the real plan of the unit tests' fixture. */
import { readFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

/** The plan answer written by tools/web/plan_fixture.py. */
export const PLAN = JSON.parse(
  readFileSync(new URL("../src/test/fixtures/plan.json", import.meta.url), "utf-8"),
) as { id: string; status: string; figures: { units_loaded: number } };

const LIST = [
  {
    id: PLAN.id,
    name: "Tour 118",
    status: PLAN.status,
    vehicle_id: null,
    load_list_id: null,
    placed: PLAN.figures.units_loaded,
    unplaced: 0,
  },
];

/** Answer the app's API calls without a server; with `offline` no call gets an answer. */
export async function serve(page: Page, { offline = false } = {}): Promise<void> {
  const answers: Record<string, unknown> = {
    "/api/health": { status: "ok", version: "1.0.0", components: [] },
    "/api/v1/plans": LIST,
    [`/api/v1/plans/${PLAN.id}`]: PLAN,
  };
  await page.unroute("**/api/**");
  await page.route("**/api/**", async (route) => {
    const answer = answers[new URL(route.request().url()).pathname];
    if (offline) {
      await route.abort();
    } else if (answer === undefined) {
      await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "" } } });
    } else {
      await route.fulfill({ json: answer });
    }
  });
}

/** Open the plan screen and wait until the plan is drawn. */
export async function openPlan(page: Page): Promise<void> {
  await page.goto(`/plans/${PLAN.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
}
