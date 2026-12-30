import { describe, expect, it } from "vitest";

import { PLAN, REEFER } from "../../test/plans";
import { bulkheadsOf, standingAt } from "./bulkheads";
import { planView } from "./model";
import { vehicleParts } from "./scene/vehicle-parts";
import { simulationOf } from "./steps";

const B1 = { label: "B1", xCm: 560, thicknessCm: 6, beforeStep: 13 };

describe("[TE-02, SI-03] movable bulkheads of a plan", () => {
  it("joins the plan's positions with the step each is set before", () => {
    expect(bulkheadsOf(REEFER)).toEqual([B1]);
    expect(bulkheadsOf(PLAN)).toEqual([]);
  });

  it("refuses positions that do not match the vehicle's bulkheads", () => {
    const wrong = structuredClone(REEFER);
    wrong.plan.bulkhead_positions_cm = [560, 900];
    expect(() => bulkheadsOf(wrong)).toThrow(RangeError);
  });

  it("has no step for a refused plan, but still the position", () => {
    const refused = structuredClone(REEFER);
    refused.instructions = null;
    expect(bulkheadsOf(refused)).toEqual([{ ...B1, beforeStep: null }]);
  });

  it("stands from the step it is set before, and always in the whole load", () => {
    const bulkheads = bulkheadsOf(REEFER);
    expect(standingAt(bulkheads, 11)).toEqual([]); // step 12
    expect(standingAt(bulkheads, 12)).toEqual(bulkheads); // step 13
    expect(standingAt(bulkheads, null)).toEqual(bulkheads);
    // Set after loading: shown on the last step, whose card says so, and in the whole load.
    const after = [{ ...B1, beforeStep: null }];
    expect(standingAt(after, 32, 34)).toEqual([]);
    expect(standingAt(after, 33, 34)).toEqual(after);
    expect(standingAt(after, 33)).toEqual([]);
  });

  it("names the bulkhead at the first unit behind it, or after the last step", () => {
    const simulation = simulationOf(planView(REEFER));
    expect(simulation?.steps.filter((s) => s.bulkheads.length > 0).map((s) => s.rank)).toEqual([
      13,
    ]);
    expect(simulation?.bulkheadsAfter).toEqual([]);
    // The first unit behind it starts at or behind its back face.
    const first = simulation?.steps[12];
    expect(first?.box.origin[0]).toBeGreaterThanOrEqual(566 - 1e-6);
    const nothingBehind = structuredClone(REEFER);
    for (const step of nothingBehind.instructions?.bulkheads ?? []) {
      step.before_step = null;
    }
    const after = simulationOf(planView(nothingBehind));
    expect(after?.bulkheadsAfter).toEqual([{ ...B1, beforeStep: null }]);
    expect(after?.steps.every((s) => s.bulkheads.length === 0)).toBe(true);
  });

  it("draws a standing bulkhead as a wall across the whole cargo space", () => {
    const { vehicle } = REEFER.plan;
    const plain = vehicleParts(vehicle, REEFER.plan.tractor ?? null);
    const drawn = vehicleParts(vehicle, REEFER.plan.tractor ?? null, [B1]);
    expect(drawn.parts.length).toBe(plain.parts.length + 1);
    const { width_cm, height_cm } = vehicle.interior;
    expect(drawn.parts).toContainEqual({
      finish: "bulkhead",
      min: [560, 0, 0],
      max: [566, width_cm, height_cm],
    });
  });
});
