/**
 * How a unit moves into place in the step-by-step playback (SI-02). An illustration only: it is not
 * a handling or forklift path, and it always ends exactly at the plan's position.
 */
import type { Vector } from "../model";

/** How far behind the doors a unit starts (cm). */
export const OUTSIDE_CM = 80;

/** How high above its place a unit is carried in (cm). */
export const LIFT_CM = 8;

// Share of the time spent carrying it in; the rest lowers it.
const CARRY = 0.75;

/**
 * Ease in and out: slow at the start and at the end.
 *
 * @param t - Time from 0 to 1.
 * @returns Progress from 0 to 1.
 */
export function ease(t: number): number {
  const x = Math.min(Math.max(t, 0), 1);
  return x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2;
}

/**
 * Where a unit is during its arrival, as a shift from its place: it comes in through the doors
 * at the back, slightly raised, and is then lowered into place.
 *
 * @param t - Time from 0 (start) to 1 (in place).
 * @param originX - Its distance from the front wall (cm).
 * @param entryCm - Distance of the doors from the front wall (cm).
 * @returns The shift along x, y and z (cm); `[0, 0, 0]` from `t = 1` on.
 */
export function arrivalShift(t: number, originX: number, entryCm: number): Vector {
  if (t >= 1) {
    return [0, 0, 0];
  }
  const away = Math.max(entryCm - originX, 0) + OUTSIDE_CM;
  const carried = ease(t / CARRY);
  const lowered = ease((t - CARRY) / (1 - CARRY));
  return [away * (1 - carried), 0, LIFT_CM * (1 - lowered)];
}
