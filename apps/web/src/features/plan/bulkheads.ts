/**
 * The movable bulkheads of a plan and when the loader sets each (TE-02, SI-03, ADR-0062).
 *
 * The plan records where each bulkhead stands; the server's instructions say before which step
 * it is set (before the first unit behind it). This module only joins the two for the step card
 * and the picture: nothing about compartments or temperatures is decided here (CLAUDE.md 2.2).
 */
import type { PlanAnswer } from "./model";

/** A movable bulkhead at its place in the plan. */
export interface SetBulkhead {
  /** Its name on the vehicle, e.g. "B1". */
  label: string;
  /** Front face from the headboard (cm). */
  xCm: number;
  /** Extent along the length (cm). */
  thicknessCm: number;
  /**
   * Rank of the first unit loaded behind it: it is set just before that step. `null` when
   * nothing lies behind it (set it after loading) or when the server gives no instructions (a
   * refused plan).
   */
  beforeStep: number | null;
}

/**
 * The movable bulkheads of a plan, front to back.
 *
 * @param answer - The plan as the API answers it.
 * @returns One per bulkhead with its position; empty for a vehicle without movable bulkheads or
 *   a plan that records no positions.
 * @throws {RangeError} If the plan records another number of positions than the vehicle has
 *   bulkheads: the server never answers so, and a guess would draw a wall in the wrong place.
 */
export function bulkheadsOf(answer: PlanAnswer): SetBulkhead[] {
  const layout = answer.plan.vehicle.multi_temperature;
  const positions = answer.plan.bulkhead_positions_cm;
  if (layout === null || layout === undefined || positions.length === 0) {
    return [];
  }
  if (positions.length !== layout.bulkheads.length) {
    throw new RangeError(
      `${String(positions.length)} bulkhead positions for ${String(layout.bulkheads.length)} bulkheads`,
    );
  }
  const steps = new Map(
    (answer.instructions?.bulkheads ?? []).map((step) => [step.label, step.before_step ?? null]),
  );
  return layout.bulkheads.map((bulkhead, index) => ({
    label: bulkhead.label,
    xCm: positions[index] ?? 0,
    thicknessCm: bulkhead.thickness_cm,
    beforeStep: steps.get(bulkhead.label) ?? null,
  }));
}

/**
 * The bulkheads that stand at a playback step.
 *
 * A bulkhead stands from the step it is set before; one with nothing behind it shows on the last
 * step, whose card says to set it; the whole load shows them all.
 *
 * @param bulkheads - The plan's bulkheads.
 * @param stepIndex - Index of the playback step (0 for step 1), or `null` for the whole load.
 * @param steps - Number of steps; 0 when unknown (a bulkhead set after loading then shows only
 *   with the whole load).
 * @returns Those in place at that step.
 */
export function standingAt(
  bulkheads: readonly SetBulkhead[],
  stepIndex: number | null,
  steps = 0,
): SetBulkhead[] {
  if (stepIndex === null) {
    return [...bulkheads];
  }
  const rank = stepIndex + 1;
  return bulkheads.filter((b) =>
    b.beforeStep === null ? steps > 0 && rank === steps : b.beforeStep <= rank,
  );
}
