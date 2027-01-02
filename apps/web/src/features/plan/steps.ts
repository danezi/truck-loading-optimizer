/**
 * The loading steps of a plan, read from the server's instructions (SI-02, SI-03, ADR-0040).
 *
 * The server says what each unit rests on, which voids to fill and which findings name it; this
 * module only joins that with the units' boxes and articles for the screens. Nothing about safety
 * is computed here (CLAUDE.md 2.2).
 */
import type { TFunction } from "i18next";

import type { components } from "../../api/schema";
import { bulkheadsOf, type SetBulkhead } from "./bulkheads";
import { articleOf, lineIdOf, type PlacedBox, type PlanView } from "./model";
import { CM_PER_INCH, formatLength, type UnitSystem } from "../../lib/units";
import { barsOf, type LockingBarStep } from "./bars";
import { strapsOf, type StrapStep } from "./straps";

type Violation = components["schemas"]["Violation"];
type StepHint = components["schemas"]["StepHintOut"];
type Fragility = components["schemas"]["Fragility"];
type StepAxle = components["schemas"]["StepAxleOut"];
type StrapPlacementOut = components["schemas"]["StrapPlacementOut"];

/**
 * How precisely a unit of a strapped column must stand, as the server gives it (AR-05, ADR-0081,
 * P2.92). The check allowed for the floor unit standing up to the tolerance off its position;
 * the server gives that tolerance only where no other strapped column or strap comes near.
 */
export interface StrapPlacement {
  /** The loading step of the column's floor unit. */
  columnStep: number;
  /** Whether this step is that floor unit; a unit above it is placed on the unit below as shown. */
  floor: boolean;
  /** The steps it rests on directly (empty for the floor unit): an upper unit is measured from them. */
  belowSteps: number[];
  /** The floor unit's nearer side wall. */
  wall: StrapPlacementOut["wall"];
  /** The floor unit's distance from that wall (cm). */
  distanceCm: number;
  /** The margin across and along (cm); `null` or 0 means exactly where shown. */
  toleranceCm: number | null;
  /** Why it must stand exactly, or `null`. */
  exactReason: StrapPlacementOut["exact_reason"];
}

/** The load on board once a step's unit is in, as the server computed it (SI-05, ADR-0041). */
export interface StepLoad {
  /** Total mass on board (kg). */
  massKg: number;
  /** Centre of gravity of the load on board, in the vehicle frame (cm). */
  centreOfGravityCm: [number, number, number];
  /** Highest and lowest load on every support against its limit; empty without axle data. */
  axles: StepAxle[];
}

/** The load on a unit against what it may carry, with the full load (SI-04, EM-03). */
export interface Capacity {
  /** Load on top times the vertical dynamic factor (N). */
  loadN: number;
  /** The lowest limit that applies (N); 0 for "nothing on top"; `null` when unknown. */
  limitN: number | null;
  /** Whether nothing may rest on the unit. */
  nothingOnTop: boolean;
  /** Mass resting on it, directly or through others (kg, static), as the server gives it. */
  loadKg: number;
  /** Largest static mass it may carry (kg), or `null` when the limit is unknown. */
  limitKg: number | null;
  /** The vertical dynamic factor the check applies, or `null` without one. */
  dynamicFactor: number | null;
}

/** How a unit stands (SI-03): which of its own sides points up. */
export type Pose = "upright" | "upside_down" | "on_end" | "lying";

/**
 * Distances below this are said as "against the wall" (cm). A display threshold, below the 1 mm
 * to which the card rounds: the plan's own figure is still in the drawing and the PDF.
 */
export const AGAINST_WALL_CM = 0.05;

/** The walls the server names for a void. */
export const WALLS = ["headboard", "rear wall", "left wall", "right wall"] as const;

/** What the article itself asks of the loader (SI-03, DM-03). */
export interface Handling {
  /** This side up. */
  thisSideUp: boolean;
  /** Nothing may stand on it. */
  nothingOnTop: boolean;
  /** How fragile it is; `null` when not declared (stacking is then limited as a precaution). */
  fragility: Fragility | null;
  /** UN number of dangerous goods, or `null`. */
  unNumber: string | null;
}

/** One loading step. */
export interface LoadingStep {
  /** Loading order, 1 first. */
  rank: number;
  /** The unit. */
  box: PlacedBox;
  /** Designation of its article. */
  name: string;
  /** Gross mass of one piece (kg). */
  massKg: number;
  /** Number of its stop, or `null`. */
  stop: number | null;
  /** Name of its stop, or `null`. */
  stopName: string | null;
  /** Rotation code (ADR-0009), e.g. `"+L+W+H"`. */
  rotation: string;
  /** How it stands. */
  pose: Pose;
  /** Which of its own sides lies along the vehicle. */
  along: "L" | "W" | "H";
  /** Whether it stands on the floor. */
  onFloor: boolean;
  /** Steps it rests on (empty on the floor). */
  support: number[];
  /** Steps whose units touch it at a side (CF-02). */
  neighbours: number[];
  /** The walls of the cargo space it touches (CF-02). */
  walls: (typeof WALLS)[number][];
  /** Of those, the steps whose size or weight is estimated. */
  supportEstimated: number[];
  /** Whether its size or weight is estimated (DM-02). */
  estimated: boolean;
  /** Voids to fill at this step. */
  hints: StepHint[];
  /** Steps at which a void next to it is filled. */
  laterHints: number[];
  /** The validator's findings that name it, errors first. */
  findings: Violation[];
  /** What its article asks. */
  handling: Handling;
  /** The load on board once it is in (SI-05). */
  load: StepLoad;
  /** The load on it against its limit, or `null` when the server could not judge it. */
  capacity: Capacity | null;
  /** Movable bulkheads to set before this unit goes in: it is the first behind them (TE-02). */
  bulkheads: SetBulkhead[];
  /** Top-over straps to apply once this unit is in (ADR-0079 section 5). */
  straps: StrapStep[];
  /** How precisely it must stand in a strapped column (ADR-0081), or `null`. */
  strapPlacement: StrapPlacement | null;
  /** Securing equipment to lay before it goes in, e.g. `"anti_slip_mat"` (AR-06, ADR-0082). */
  equipment: string[];
  /** Locking bars to set once this unit is in: it is the last they bear on (ADR-0084). */
  lockingBars: LockingBarStep[];
}

/** The steps of a plan and what holds for all of them. */
export interface Simulation {
  /** Steps in loading order. */
  steps: LoadingStep[];
  /** Whether the void check ran (AR-03); if not, "no void found" is never said. */
  voidsChecked: boolean;
  /** The void allowed without a measure (cm), when known. */
  maxGapCm: number | null;
  /** Findings that name no unit: shown during every step (DM-03). */
  planNotes: Violation[];
  /** Movable bulkheads with nothing behind them: set after the last step (TE-02). */
  bulkheadsAfter: SetBulkhead[];
  /** Whether the plan is valid only with its listed straps (ADR-0079 section 1). */
  validOnlyWithStraps: boolean;
}

/**
 * How a unit stands, from its rotation code (ADR-0009).
 *
 * @param rotation - E.g. `"+L+W+H"`.
 * @returns Which of its own sides points up.
 * @throws {RangeError} If the code is unknown.
 */
export function poseOf(rotation: string): Pose {
  switch (rotation.charAt(5)) {
    case "H":
      return rotation.charAt(4) === "+" ? "upright" : "upside_down";
    case "L":
      return "on_end";
    case "W":
      return "lying";
    default:
      throw new RangeError(`unknown rotation ${rotation}`);
  }
}

/**
 * Which of a unit's own sides lies along the vehicle, from its rotation code (ADR-0009).
 *
 * @param rotation - E.g. `"+L+W+H"`.
 * @returns The side along x.
 * @throws {RangeError} If the code is unknown.
 */
export function alongOf(rotation: string): "L" | "W" | "H" {
  const side = rotation.charAt(1);
  if (side !== "L" && side !== "W" && side !== "H") {
    throw new RangeError(`unknown rotation ${rotation}`);
  }
  return side;
}

/**
 * The loading steps of a plan.
 *
 * @param view - The plan.
 * @returns The steps, or `null` when the server gives none: the plan is refused and is not a
 *   loading instruction.
 * @throws {RangeError} If the instructions name a unit that is not placed.
 */
export function simulationOf(view: PlanView): Simulation | null {
  const { answer, boxes } = view;
  const instructions = answer.instructions;
  if (instructions === null || answer.status === "refused") {
    return null;
  }
  const byId = new Map(boxes.map((box) => [box.id, box]));
  const lines = new Map(answer.plan.load_list.lines.map((line) => [line.id, line]));
  const stops = new Map(answer.plan.load_list.stops.map((stop) => [stop.id, stop]));
  const rotations = new Map(answer.plan.placements.map((p) => [p.unit_id, p.rotation]));
  const estimated = new Set(instructions.steps.filter((s) => s.estimated).map((s) => s.rank));
  const bulkheads = bulkheadsOf(answer);
  const straps = strapsOf(answer);
  const bars = barsOf(answer);
  const steps = instructions.steps.map((step): LoadingStep => {
    const box = byId.get(step.unit_id);
    const line = lines.get(lineIdOf(step.unit_id));
    const rotation = rotations.get(step.unit_id);
    if (box === undefined || line === undefined || rotation === undefined) {
      throw new RangeError(`unknown unit ${step.unit_id}`);
    }
    const article = articleOf(line, step.unit_id);
    const stop = line.stop_id ? stops.get(line.stop_id) : undefined;
    // A finding that cannot be read must not vanish: the card would then say "no void".
    const found = step.findings.map((index) => {
      const finding = answer.validation[index];
      if (finding === undefined) {
        throw new RangeError(`unknown finding ${String(index)} of ${step.unit_id}`);
      }
      return finding;
    });
    for (const hint of step.hints) {
      // A void up to a bulkhead names the bulkhead, not a wall (ADR-0069 section 4).
      const bulkhead = hint.bulkhead ?? null;
      if (
        hint.other_rank === null &&
        bulkhead === null &&
        !WALLS.some((wall) => wall === hint.wall)
      ) {
        throw new RangeError(`unknown wall ${String(hint.wall)} of ${step.unit_id}`);
      }
    }
    return {
      rank: step.rank,
      box,
      name: article.designation,
      massKg: article.gross_mass_kg,
      stop: stop?.sequence ?? null,
      stopName: stop?.name ?? null,
      rotation,
      pose: poseOf(rotation),
      along: alongOf(rotation),
      onFloor: step.on_floor,
      support: step.support,
      neighbours: step.neighbours,
      walls: step.walls,
      supportEstimated: step.support.filter((rank) => estimated.has(rank)),
      estimated: step.estimated,
      hints: step.hints,
      laterHints: step.later_hints,
      findings: [
        ...found.filter((f) => f.severity === "error"),
        ...found.filter((f) => f.severity !== "error"),
      ],
      handling: {
        thisSideUp: article.orientation.this_side_up,
        nothingOnTop: article.stacking.nothing_on_top === true,
        fragility: article.contents.fragility ?? null,
        unNumber: article.dangerous_goods?.un_number ?? null,
      },
      load: {
        massKg: step.load.mass_kg,
        centreOfGravityCm: [
          step.load.centre_of_gravity.x_cm,
          step.load.centre_of_gravity.y_cm,
          step.load.centre_of_gravity.z_cm,
        ],
        axles: step.load.axles,
      },
      capacity:
        step.capacity === null
          ? null
          : {
              loadN: step.capacity.load_n,
              limitN: step.capacity.limit_n ?? null,
              nothingOnTop: step.capacity.nothing_on_top,
              loadKg: step.capacity.load_kg,
              limitKg: step.capacity.limit_kg ?? null,
              dynamicFactor: step.capacity.dynamic_factor ?? null,
            },
      bulkheads: bulkheads.filter((bulkhead) => bulkhead.beforeStep === step.rank),
      straps: straps.filter((strap) => strap.afterStep === step.rank),
      strapPlacement:
        step.strap_placement == null
          ? null
          : {
              columnStep: step.strap_placement.column_step,
              floor: step.strap_placement.floor,
              belowSteps: step.strap_placement.below_steps,
              wall: step.strap_placement.wall,
              distanceCm: step.strap_placement.distance_cm,
              toleranceCm: step.strap_placement.tolerance_cm ?? null,
              exactReason: step.strap_placement.exact_reason ?? null,
            },
      equipment: step.equipment,
      // A bar set after a stop is no loading step (ADR-0084 section 9).
      lockingBars: bars.filter((bar) => bar.stopId === null && bar.afterStep === step.rank),
    };
  });
  const seen = new Set<string>();
  const planNotes = [...answer.validation, ...answer.plan.violations].filter((finding) => {
    const key = `${finding.code} ${finding.message}`;
    if (finding.unit_ids.length > 0 || seen.has(key)) {
      return false;
    }
    seen.add(key);
    return true;
  });
  return {
    steps,
    voidsChecked: instructions.voids_checked,
    maxGapCm: instructions.max_gap_cm ?? null,
    planNotes,
    bulkheadsAfter: bulkheads.filter((bulkhead) => bulkhead.beforeStep === null),
    validOnlyWithStraps: answer.plan.valid_only_with_straps,
  };
}

/**
 * Where a unit stands, in words: distances from the front wall, the left wall and the floor, or
 * "against" a wall below {@link AGAINST_WALL_CM} (SI-03).
 *
 * @param origin - Its corner nearest the front wall, the left wall and the floor (cm).
 * @param onFloor - Whether it stands on the floor.
 * @param t - The translation function.
 * @param length - Formats a length in cm for the user.
 * @param language - The language, for the capital letter.
 * @param texts - The texts: the planner's, or the rental flow's plain ones (LO-06).
 * @returns For example "310 cm from the front wall, against the left wall, on the floor".
 */
export function placeText(
  origin: readonly [number, number, number],
  onFloor: boolean,
  t: TFunction,
  length: (cm: number) => string,
  language: string,
  texts: "steps" | "rental.place" = "steps",
): string {
  const [x, y, z] = origin;
  const place = [
    x < AGAINST_WALL_CM
      ? t(`${texts}.againstFront`)
      : t(`${texts}.fromFront`, { distance: length(x) }),
    y < AGAINST_WALL_CM
      ? t(`${texts}.againstLeft`)
      : t(`${texts}.fromLeft`, { distance: length(y) }),
    onFloor ? t(`${texts}.onFloor`) : t(`${texts}.above`, { distance: length(z) }),
  ].join(", ");
  return place.charAt(0).toLocaleUpperCase(language) + place.slice(1);
}

/**
 * How precisely a unit of a strapped column must stand, in words (AR-05, LO-06, ADR-0081).
 *
 * The floor unit gets its distance from the nearer side wall and the margin the check allowed
 * for, or "exactly" with the reason when the server gives none (another strapped column, strap or
 * unit too close, or no tolerance in the rule set); a unit above it is placed on the unit it rests
 * on as shown, measured from it, because the check moved it only with the floor unit.
 *
 * @param placement - The server's placement for the step.
 * @param t - The translation function.
 * @param length - Formats a length in cm for the user.
 * @param texts - The planner's texts or the rental flow's plain ones (LO-06).
 * @param margin - Formats the margin, rounded down so that it never grants more than the check
 *   allowed (see {@link marginLength}).
 * @returns For example "Strapped stack: its left side 90 cm from the left wall, within ±5 cm
 *   across and along".
 */
export function strapPlaceText(
  placement: StrapPlacement,
  t: TFunction,
  length: (cm: number) => string,
  texts: "steps" | "rental.step" = "steps",
  margin: (cm: number) => string = length,
): string {
  if (!placement.floor) {
    return t(`${texts}.strapPlace.flush`, {
      step: placement.columnStep,
      below: (placement.belowSteps.length > 0 ? placement.belowSteps : [placement.columnStep]).join(
        ", ",
      ),
    });
  }
  // The face measured is named: the position line measures from the left wall (ADR-0081).
  const where = {
    distance: length(placement.distanceCm),
    wall: t(`steps.towards.${placement.wall}`),
    side: t(`steps.strapPlace.side.${placement.wall}`),
  };
  const tolerance = placement.toleranceCm;
  if (tolerance !== null && tolerance > 0) {
    return t(`${texts}.strapPlace.within`, { ...where, tolerance: margin(tolerance) });
  }
  return t(`${texts}.strapPlace.exact`, {
    ...where,
    why: t(`${texts}.strapPlace.why.${placement.exactReason ?? "unknown"}`),
  });
}

/**
 * A placement margin for the user, rounded down to a tenth of the shown unit (ADR-0081): 5 cm is
 * "5 cm" or "1.9 in", never "2 in" (5.08 cm), so the card never grants more than the check allowed.
 *
 * @param cm - The margin (cm).
 * @param units - The user's unit system.
 * @param language - The language, for the number format.
 * @returns The formatted margin.
 */
export function marginLength(cm: number, units: UnitSystem, language: string): string {
  const shown =
    units === "metric" ? Math.floor(cm * 10) / 10 : Math.floor((cm / CM_PER_INCH) * 10) / 10;
  return formatLength(units === "metric" ? shown : shown * CM_PER_INCH, units, language);
}
