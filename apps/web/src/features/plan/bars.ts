/**
 * The locking bars of a plan and after which step the loader sets each (AR-06, ADR-0084).
 *
 * The plan lists the bars; the server's instructions give each one's position, rail or height
 * band and force as the validator reads them. This module only passes them on to the step card
 * and the equipment list: whether a bar is needed or usable is decided by the validator, never
 * here (CLAUDE.md 2.2). No capacity is claimed: the loader checks the rated blocking capacity
 * (BC) on the bars' labels against the force.
 */
import type { TFunction } from "i18next";

import type { PlanAnswer } from "./model";

/** A listed locking bar. */
export interface LockingBarStep {
  /** Its number, 1 first, in the plan's equipment order. */
  number: number;
  /** The loading step after which it is set: the last of its units. */
  afterStep: number;
  /** The units whose rear faces it bears on, by loading rank. */
  unitIds: string[];
  /** Their loading steps. */
  steps: number[];
  /** Its front face (cm from the headboard), or `null` when the validator cannot read it. */
  xCm: number | null;
  /** The height band in which it bears on every unit at or above its centre of gravity (cm). */
  lowCm: number | null;
  highCm: number | null;
  /** The declared rail it goes in (cm above the floor), or `null` when none is declared. */
  railCm: number | null;
  /** The force the bars set here must take (N), or `null` when it cannot be sized. */
  forceN: number | null;
  /** Whether a spreader board goes between the bar and the rear faces. */
  spreaderBoard: boolean;
  /** Why the validator cannot use the listed bar, or `null`. */
  problem: string | null;
  /** Its units whose centre of gravity is not declared, taken at mid-height (DM-03). */
  assumedCentre: string[];
  /**
   * The stop after whose unloading it is set (ADR-0084 section 9), or `null` when it is set
   * during loading: such a bar is no loading step.
   */
  stopId: string | null;
  /** Whether it is still in place after a later stop: taken out to unload, it goes back in. */
  putBack: boolean;
  /**
   * The stop after which it is no longer in place (its units are unloaded there, or a bar
   * listed for that stop replaces it), or `null` while it stays to the end.
   */
  endedAt: string | null;
  /** The number of the bar that replaces it at the same position, or `null`. */
  replacedBy: number | null;
}

/** A locking bar as the server sends it; older answers lack the optional fields. */
interface LockingBarOut {
  number: number;
  after_step: number;
  unit_ids: string[];
  steps: number[];
  x_cm?: number | null;
  low_cm?: number | null;
  high_cm?: number | null;
  rail_cm?: number | null;
  force_n?: number | null;
  spreader_board: boolean;
  problem?: string | null;
  assumed_centre?: string[];
  stop_id?: string | null;
  put_back?: boolean;
  ended_at?: string | null;
  replaced_by?: number | null;
}

/**
 * The locking bars of a plan, in the plan's order.
 *
 * @param answer - The plan as the API answers it.
 * @returns One per listed bar; empty without bars or for a refused plan (which has no
 *   instructions and is never a loading instruction).
 */
export function barsOf(answer: PlanAnswer): LockingBarStep[] {
  return barsSent(answer.instructions ?? null).map((bar) => ({
    number: bar.number,
    afterStep: bar.after_step,
    unitIds: bar.unit_ids,
    steps: bar.steps,
    xCm: bar.x_cm ?? null,
    lowCm: bar.low_cm ?? null,
    highCm: bar.high_cm ?? null,
    railCm: bar.rail_cm ?? null,
    forceN: bar.force_n ?? null,
    spreaderBoard: bar.spreader_board,
    problem: bar.problem ?? null,
    assumedCentre: bar.assumed_centre ?? [],
    stopId: bar.stop_id ?? null,
    putBack: bar.put_back ?? false,
    endedAt: bar.ended_at ?? null,
    replacedBy: bar.replaced_by ?? null,
  }));
}

const indexes = new WeakMap<PlanAnswer, Map<string, LockingBarStep>>();

/**
 * The key of a listed bar: its stop (empty during loading) and its units.
 *
 * @param stopId - The stop after which it is set, or `null` during loading.
 * @param unitIds - Its units.
 * @returns The key.
 */
export function barKey(stopId: string | null, unitIds: readonly string[]): string {
  return `${stopId ?? ""}|${unitIds.join(" ")}`;
}

/**
 * The bars of a plan by {@link barKey}, built once per answer (a plan may list thousands).
 *
 * @param answer - The plan as the API answers it.
 * @returns The bars by key.
 */
export function barIndex(answer: PlanAnswer): Map<string, LockingBarStep> {
  let found = indexes.get(answer);
  if (found === undefined) {
    found = new Map(barsOf(answer).map((bar) => [barKey(bar.stopId, bar.unitIds), bar]));
    indexes.set(answer, found);
  }
  return found;
}

/**
 * A stop as the screens name it: its name, else its number in the round; the identifier only
 * when the list no longer has it.
 *
 * @param answer - The plan as the API answers it.
 * @param stopId - The stop's identifier.
 * @returns Its name or number.
 */
export function stopName(answer: PlanAnswer, stopId: string): string {
  const stop = answer.plan.load_list.stops.find((s) => s.id === stopId);
  if (stop === undefined) return stopId;
  return stop.name ?? String(stop.sequence);
}

/**
 * The bars as the server sends them. Answers read before the field existed lack it; the
 * generated type marks it required because it has a default, so it is read defensively here.
 *
 * @param instructions - The plan's instructions, or `null` for a refused plan.
 * @param instructions.locking_bars - Its locking bars, when the server sends them.
 * @returns The bars, empty when the key is absent.
 */
function barsSent(instructions: { locking_bars?: LockingBarOut[] } | null): LockingBarOut[] {
  return instructions?.locking_bars ?? [];
}

/**
 * Where a bar goes and what it must take, in words (ADR-0084 section 8). The band is rounded
 * inwards and the force upwards: the text never grants more than the check allowed.
 *
 * @param bar - The bar.
 * @param t - The translation function.
 * @param length - Formats a length in cm in the user's units.
 * @param language - The display language, for the force.
 * @param prefix - The key namespace (`steps` or `plan`).
 * @returns The rail sentence, the force sentence and the spreader-board sentence (or `null`).
 */
export function barText(
  bar: LockingBarStep,
  t: TFunction,
  length: (cm: number) => string,
  language: string,
  prefix: "steps" | "plan",
): { rail: string; force: string; board: string | null } {
  // No rail and no band: said as unknown, never a made-up height (CLAUDE.md 2.5).
  const rail =
    bar.railCm !== null
      ? t(`${prefix}.barRail`, { rail: length(bar.railCm) })
      : bar.lowCm === null || bar.highCm === null
        ? t(`${prefix}.barHeightUnknown`)
        : t(`${prefix}.barBand`, inwards(bar.lowCm, bar.highCm, length));
  const force =
    bar.forceN === null
      ? t(`${prefix}.barUnsized`)
      : t(`${prefix}.barForce`, {
          force: new Intl.NumberFormat(language).format(Math.ceil(bar.forceN / 10)),
        });
  return { rail, force, board: bar.spreaderBoard ? t(`${prefix}.barBoard`) : null };
}

/**
 * A height band rounded inwards to whole cm; to 0.1 cm when whole cm would invert it.
 *
 * @param lowCm - Its lower bound (cm).
 * @param highCm - Its upper bound (cm).
 * @param length - Formats a length in cm in the user's units.
 * @returns The formatted bounds.
 */
export function inwards(
  lowCm: number,
  highCm: number,
  length: (cm: number) => string,
): { low: string; high: string } {
  const low = Math.ceil(lowCm - 1e-9);
  const high = Math.floor(highCm + 1e-9);
  if (low <= high) {
    return { low: length(low), high: length(high) };
  }
  const low1 = Math.ceil(lowCm * 10 - 1e-9) / 10;
  // Narrower than 0.1 cm: one height, never an inverted range.
  return { low: length(low1), high: length(Math.max(low1, Math.floor(highCm * 10 + 1e-9) / 10)) };
}
