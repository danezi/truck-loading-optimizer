/** Plan answers for tests and stories: a real plan of the API, and variations of it. */
import type { PlanAnswer } from "../features/plan/model";
import fixture from "./fixtures/plan.json";

// Written by tools/web/plan_fixture.py from the API's own model and checked there.
export const PLAN = fixture as unknown as PlanAnswer;

// The plan with other figures, findings or goods.
export function planWith(change: (plan: PlanAnswer) => void): PlanAnswer {
  const copy = structuredClone(PLAN);
  change(copy);
  return copy;
}

// Overloaded rear axle: the validator refuses it.
export const REFUSED = planWith((answer) => {
  answer.status = "refused";
  const rear = answer.figures.axles[1];
  if (rear === undefined) {
    throw new Error("the fixture needs two axles");
  }
  rear.load_kg = 12_190;
  answer.validation.unshift({
    code: "axle_overload",
    severity: "error",
    message:
      "full load: vehicle rear carries up to 12190 kg, above its limit of 11500 kg (manufacturer)",
    measured: 12_190,
    limit: 11_500,
    unit_of_measure: "kg",
    unit_ids: [],
    line_ids: [],
  });
});

// The rules have changed since: refused without an error finding until it is computed again.
export const OUTDATED = planWith((answer) => {
  answer.status = "refused";
  answer.outdated = true;
  answer.validation = [];
});

// Two pallets of drinks stay behind.
export const INCOMPLETE = planWith((answer) => {
  const out = answer.plan.placements.filter((p) => ["KE-110/2", "KE-110/3"].includes(p.unit_id));
  answer.status = "incomplete";
  answer.plan.placements = answer.plan.placements.filter((p) => !out.includes(p));
  answer.plan.unplaced = out.map((p) => ({
    unit_id: p.unit_id,
    reason: "no_space",
    detail: "no free space of 120 x 80 x 125 cm is left",
  }));
  answer.plan.violations = [
    {
      code: "mandatory_not_loaded",
      severity: "error",
      message: "2 mandatory unit(s) not loaded",
      measured: null,
      limit: null,
      unit_of_measure: null,
      unit_ids: out.map((p) => p.unit_id),
      line_ids: [],
    },
  ];
  answer.figures.units_loaded -= 2;
  answer.figures.mass_kg -= 960;
  answer.figures.volume_share -= (2 * 120 * 80 * 125) / (720 * 245 * 260);
});

// Nothing could be placed.
export const EMPTY = planWith((answer) => {
  answer.status = "incomplete";
  answer.plan.unplaced = answer.plan.placements.map((p) => ({
    unit_id: p.unit_id,
    reason: "does_not_fit_door",
    detail: null,
  }));
  answer.plan.placements = [];
  answer.figures = { ...answer.figures, units_loaded: 0, mass_kg: 0, volume_share: 0, axles: [] };
});

// A list of plans as the API answers it.
export const PLAN_LIST = [
  { id: PLAN.id, name: "Tour 118", status: "validated", placed: 50, unplaced: 0 },
  {
    id: "00000000-0000-4000-8000-000000000119",
    name: "Tour 119",
    status: "incomplete",
    placed: 31,
    unplaced: 4,
  },
  {
    id: "00000000-0000-4000-8000-000000000120",
    name: "Tour 120",
    status: "refused",
    placed: 12,
    unplaced: 0,
  },
].map((plan) => ({ ...plan, vehicle_id: null, load_list_id: null }));

// A JSON answer.
export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

// A stub server: answers by path, `/health` is always fine, anything else is not found.
export function server(
  answers: Readonly<Record<string, () => Response | Promise<Response>>>,
): typeof globalThis.fetch {
  return (input) => {
    const { pathname } = new URL(input instanceof Request ? input.url : String(input));
    if (pathname === "/health") {
      return Promise.resolve(json({ status: "ok", version: "9.9.9", components: [] }));
    }
    const answer = answers[pathname];
    return Promise.resolve(
      answer ? answer() : json({ error: { code: "not_found", message: "no", details: [] } }, 404),
    );
  };
}

// Address of the fixture's plan in the API and in the app.
export const PLAN_PATH = `/v1/plans/${PLAN.id}`;
export const PLAN_PAGE = `/plans/${PLAN.id}`;
