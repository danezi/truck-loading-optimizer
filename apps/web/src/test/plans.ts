/** Plan answers for tests and stories: a real plan of the API, and variations of it. */
import type { PlanAnswer } from "../features/plan/model";
import fixture from "./fixtures/plan.json";
import reeferFixture from "./fixtures/reefer.json";

// Written by tools/web/plan_fixture.py from the API's own model and checked there.
export const PLAN = fixture as unknown as PlanAnswer;

// A reefer semi-trailer with a frozen and a chilled compartment and the movable bulkhead B1 at
// 560 cm, set before step 13 (P2.76), from the same tool. Served at the reference plan's address
// so that the page helpers work unchanged.
export const REEFER: PlanAnswer = { ...(reeferFixture as unknown as PlanAnswer), id: PLAN.id };

// The same reefer as if nothing stood behind B1: it is set after the last step.
export const REEFER_SET_AFTER: PlanAnswer = (() => {
  const copy = structuredClone(REEFER);
  for (const bulkhead of copy.instructions?.bulkheads ?? []) {
    bulkhead.before_step = null;
  }
  return copy;
})();

// The plan with other figures, findings or goods.
export function planWith(change: (plan: PlanAnswer) => void): PlanAnswer {
  const copy = structuredClone(PLAN);
  change(copy);
  return copy;
}

// The reference plan as if its second unit's stack held only with one listed top-over strap
// (ADR-0079) and its edge protector (ADR-0083): the strap and its path as the server gives them.
// Only what the screens read.
export const STRAPPED = planWith((answer) => {
  const second = answer.plan.placements.find((p) => p.loading_rank === 2);
  // A derived, read-only field of the plan: set as the server sets it.
  Object.assign(answer.plan, { valid_only_with_straps: true });
  answer.plan.straps = [
    {
      left_anchor: 0,
      right_anchor: 1,
      x_cm: 120,
      credited_to: second?.unit_id ?? "X/1",
      after_rank: 2,
    },
  ];
  // The edge protector the engine lists under the strap (ADR-0083).
  answer.plan.equipment = [
    {
      kind: "edge_protector",
      unit_ids: [second?.unit_id ?? "X/1"],
      reason: "edge protectors where strap 1 bears on the top edges",
      requirement: "AR-06",
      straps: [1],
      purpose: "strap",
    },
  ];
  if (answer.instructions) {
    answer.instructions.straps = [
      {
        number: 1,
        after_step: 2,
        credited_to: "X/1",
        x_cm: 120,
        left: { x_cm: 120, y_cm: -5, z_cm: 0 },
        right: { x_cm: 120, y_cm: 253, z_cm: 0 },
        path: [
          { y_cm: -5, z_cm: 0 },
          { y_cm: 60, z_cm: 200 },
          { y_cm: 120, z_cm: 200 },
          { y_cm: 253, z_cm: 0 },
        ],
        problem: null,
        stf_n: 2500,
        stf_max_n: 5000,
        lc_n: 20_000,
        left_point: 0,
        right_point: 1,
        edge_protectors: [{ unit_id: second?.unit_id ?? "X/1", purpose: "strap" }],
      },
    ];
    // The check's warning for the held stack, named on the step of the unit it credits.
    answer.validation.push({
      code: "lashing_required",
      severity: "warning",
      message: "X/1: held against sideways tipping only by strap 1",
      measured: null,
      limit: null,
      unit_of_measure: null,
      unit_ids: ["X/1"],
      line_ids: [],
    });
    const step = answer.instructions.steps.find((s) => s.rank === 2);
    step?.findings.push(answer.validation.length - 1);
    // How precisely it must stand (ADR-0081, P2.92): alone in its place, so with the margin.
    if (step !== undefined) {
      step.strap_placement = {
        column_step: 2,
        floor: true,
        below_steps: [],
        wall: "left wall",
        distance_cm: 84,
        tolerance_cm: 5,
        exact_reason: null,
      };
    }
  }
});

// The strapped plan with an anti-slip mat under the strapped unit (ADR-0082): listed by the plan,
// laid before its step, with the check's condition on that step.
export const MATTED = planWith((answer) => {
  Object.assign(answer, structuredClone(STRAPPED));
  const second = answer.plan.placements.find((p) => p.loading_rank === 2);
  const unit = second?.unit_id ?? "X/1";
  answer.plan.equipment = [
    {
      kind: "anti_slip_mat",
      unit_ids: [unit],
      reason: "friction 0.6",
      requirement: "AR-06",
      straps: [],
    },
    ...answer.plan.equipment,
  ];
  answer.validation.push({
    code: "anti_slip_required",
    severity: "warning",
    message: `Valid only with an anti-slip mat under the whole footprint of ${unit}.`,
    measured: null,
    limit: null,
    unit_of_measure: null,
    unit_ids: [unit],
    line_ids: [],
  });
  const step = answer.instructions?.steps.find((s) => s.rank === 2);
  if (step !== undefined) {
    step.equipment = ["anti_slip_mat"];
    step.findings.push(answer.validation.length - 1);
  }
});

// A locking bar behind the first two units (ADR-0084): listed by the plan, set after step 2,
// with the validator's reading in the instructions and the check's condition on that step.
export const BARRED = planWith((answer) => {
  const units = answer.plan.placements
    .filter((p) => p.loading_rank <= 2)
    .sort((a, b) => a.loading_rank - b.loading_rank)
    .map((p) => p.unit_id);
  answer.plan.equipment = [
    {
      kind: "locking_bar",
      unit_ids: units,
      reason: "a void towards the doors",
      requirement: "AR-06",
      straps: [],
    },
  ];
  answer.validation.push({
    code: "locking_bar_required",
    severity: "warning",
    message: `Set a locking bar in the side-wall rails at 95 cm against the rear faces of ${units.join(", ")}.`,
    measured: null,
    limit: null,
    unit_of_measure: null,
    unit_ids: units,
    line_ids: [],
  });
  if (answer.instructions) {
    answer.instructions.locking_bars = [
      {
        number: 1,
        after_step: 2,
        unit_ids: units,
        steps: [1, 2],
        x_cm: 120,
        low_cm: 60.2,
        high_cm: 104.8,
        rail_cm: 95,
        force_n: 4711,
        spreader_board: true,
        problem: null,
        assumed_centre: [],
        put_back: false,
      },
    ];
    const step = answer.instructions.steps.find((s) => s.rank === 2);
    if (step !== undefined) {
      step.locking_bars = [1];
      step.findings.push(answer.validation.length - 1);
    }
  }
});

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
  // The loading order stays without gaps, as the domain demands.
  const ranks = new Map(
    [...answer.plan.placements]
      .sort((a, b) => a.loading_rank - b.loading_rank)
      .map((p, index) => [p.loading_rank, index + 1]),
  );
  const renumber = (rank: number) => ranks.get(rank) ?? rank;
  for (const placement of answer.plan.placements) {
    placement.loading_rank = renumber(placement.loading_rank);
  }
  if (answer.instructions) {
    const gone = new Set(out.map((p) => p.unit_id));
    answer.instructions.steps = answer.instructions.steps
      .filter((s) => !gone.has(s.unit_id))
      .map((s) => ({
        ...s,
        rank: renumber(s.rank),
        support: s.support.map(renumber),
        later_hints: s.later_hints.map(renumber),
        hints: s.hints.map((h) => ({
          ...h,
          other_rank: h.other_rank === null ? null : renumber(h.other_rank),
        })),
      }));
  }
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
  answer.figures.payload_used_kg -= 960;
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
  if (answer.instructions) {
    answer.instructions.steps = [];
  }
  answer.figures = {
    ...answer.figures,
    units_loaded: 0,
    mass_kg: 0,
    payload_used_kg: 0,
    volume_share: 0,
    axles: [],
  };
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
