/**
 * The top-over straps of a plan and after which step the loader applies each (AR-05, ADR-0079).
 *
 * The plan lists the straps; the server's instructions give each one's path as the validator
 * reads it. This module only passes them on to the step card and the picture: whether a strap
 * holds is decided by the validator, never here (CLAUDE.md 2.2).
 */
import type { TFunction } from "i18next";

import type { PlanAnswer, Vector } from "./model";

/** A listed top-over strap. */
export interface StrapStep {
  /** Its number, 1 first, in the plan's order. */
  number: number;
  /** The loading step after which it is applied. */
  afterStep: number;
  /** The floor unit whose stack it holds. */
  creditedTo: string;
  /** Its place along the length (cm from the headboard). */
  xCm: number;
  /** The left and right lashing points (cm, vehicle frame). */
  left: Vector;
  right: Vector;
  /** Its corners across the width, left anchor to right anchor, as `[y, z]` in cm. */
  path: [number, number][];
  /** Why the validator gives it no credit, or `null`. */
  problem: string | null;
  /** The STF the count assumes (N): the far-side indicator must show it; `null` if unknown. */
  stfN: number | null;
  /**
   * The most per leg the check allowed for (N): beyond it the goods below carry more than the
   * crushing, load-on-top and floor checks proved (ADR-0079 rule 13); `null` if unknown.
   */
  stfMaxN: number | null;
  /** The units that get an edge protector under it, in loading order (AR-06, ADR-0083). */
  edgeProtectors: EdgeProtector[];
}

/** An edge protector under a strap: the unit and why it is needed (ADR-0083). */
export interface EdgeProtector {
  /** The unit on whose top edges the strap bears. */
  unitId: string;
  /** `packaging`: protects the goods or their packaging; `strap`: protects the strap. */
  purpose: "packaging" | "strap";
}

/**
 * The straps of a plan, in the plan's order.
 *
 * @param answer - The plan as the API answers it.
 * @returns One per listed strap; empty with the lashing mode off or for a refused plan (which
 *   has no instructions and is never a loading instruction).
 */
export function strapsOf(answer: PlanAnswer): StrapStep[] {
  return (answer.instructions?.straps ?? []).map((strap) => ({
    number: strap.number,
    afterStep: strap.after_step,
    creditedTo: strap.credited_to,
    xCm: strap.x_cm,
    left: [strap.left.x_cm, strap.left.y_cm, strap.left.z_cm],
    right: [strap.right.x_cm, strap.right.y_cm, strap.right.z_cm],
    path: strap.path.map((corner) => [corner.y_cm, corner.z_cm]),
    problem: strap.problem ?? null,
    stfN: strap.stf_n ?? null,
    stfMaxN: strap.stf_max_n ?? null,
    edgeProtectors: edgesOf(strap).map((edge) => ({ unitId: edge.unit_id, purpose: edge.purpose })),
  }));
}

/**
 * The edge protectors of a strap as the server sends them (ADR-0083). Plans read before the
 * field existed lack it; the generated type marks it required because it has a default, so it
 * is read defensively here.
 *
 * @param strap - The strap as the server sends it.
 * @param strap.edge_protectors - Its edge protectors, when the server sends them.
 * @returns Its edge protectors, empty when the key is absent.
 */
function edgesOf(strap: {
  edge_protectors?: { unit_id: string; purpose: "packaging" | "strap" }[];
}): { unit_id: string; purpose: "packaging" | "strap" }[] {
  return strap.edge_protectors ?? [];
}

/**
 * The straps in place at a playback step: each from the step it is applied after.
 *
 * @param straps - The plan's straps.
 * @param stepIndex - Index of the playback step (0 for step 1), or `null` for the whole load.
 * @returns Those applied by then.
 */
export function strapsAt(straps: readonly StrapStep[], stepIndex: number | null): StrapStep[] {
  return stepIndex === null ? [...straps] : straps.filter((s) => s.afterStep <= stepIndex + 1);
}

/**
 * The tension of a strap on the far-side indicator (ADR-0079 section 5): a range from the STF
 * the count assumes to the most the clamp-force checks allowed for. The floor is rounded up and
 * the ceiling down, so neither is stated beyond the real value; when they meet, the one exact
 * value is given (to 0.1 daN), never an inverted range. Without a ceiling, the floor alone.
 *
 * @param strap - The strap.
 * @param t - The translation function.
 * @param language - The user's language, for the numbers.
 * @returns The line, or `null` when the STF is unknown.
 */
export function tensionText(
  strap: Pick<StrapStep, "stfN" | "stfMaxN">,
  t: TFunction,
  language: string,
): string | null {
  if (strap.stfN === null) return null;
  const whole = new Intl.NumberFormat(language);
  const low = Math.ceil(strap.stfN / 10);
  if (strap.stfMaxN === null) return t("steps.strapStfMin", { stf: whole.format(low) });
  const high = Math.floor(strap.stfMaxN / 10);
  if (high <= low) {
    const exact = new Intl.NumberFormat(language, { maximumFractionDigits: 1 });
    return t("steps.strapStfExact", { stf: exact.format(Math.floor(strap.stfMaxN) / 10) });
  }
  return t("steps.strapStf", { stf: whole.format(low), max: whole.format(high) });
}
