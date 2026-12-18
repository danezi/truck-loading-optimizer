/**
 * The final control view: every placed unit with its data, filters, and what the picture marks
 * for a selection (CF-01, CF-02, CF-03).
 *
 * Supports, neighbours and the load on each unit come from the server's check (ADR-0040,
 * ADR-0041, ADR-0042); this module only joins them with the plan's units. "Carries" is the same
 * support relation read the other way round. Nothing about safety is computed here.
 */
import { goodsType, type FRAGILITY_CLASSES, type GOODS_TYPES } from "./colour-modes";
import { articleOf, lineIdOf, type PlacedBox, type PlanView } from "./model";
import { alongOf, poseOf, type Capacity, type Pose, type Simulation } from "./steps";

/** A kind of goods (SI-04). */
export type GoodsType = (typeof GOODS_TYPES)[number];
/** A fragility class; `unknown` when the article does not say. */
export type FragilityClass = (typeof FRAGILITY_CLASSES)[number];

/**
 * The classes the "fragile only" filter keeps: medium and high fragility, and goods whose
 * fragility is not declared, for which the rules assume limited stacking (DM-03). Low fragility
 * is ordinary goods that only need normal care. Glass is kept whatever its declared fragility
 * (see {@link UnitRow.fragile}).
 */
export const FRAGILE: ReadonlySet<FragilityClass> = new Set(["medium", "high", "unknown"]);

/** One placed unit of the control list (CF-01). */
export interface UnitRow {
  /** Unit id. */
  id: string;
  /** Its line. */
  lineId: string;
  /** Loading order, 1 first. */
  rank: number;
  /** Designation of its article. */
  name: string;
  /** Reference of its article. */
  reference: string;
  /** Number of its stop, or `null`. */
  stop: number | null;
  /** Name of its stop, or `null`. */
  stopName: string | null;
  /** Gross mass (kg). */
  massKg: number;
  /** Its box: place and size along the vehicle (cm). */
  box: PlacedBox;
  /** How it stands. */
  pose: Pose;
  /** Which of its own sides lies along the vehicle. */
  along: "L" | "W" | "H";
  /** Whether it stands on the floor; `null` when the server gives no steps (refused plan). */
  onFloor: boolean | null;
  /** Steps it rests on; `null` when the server gives none (refused plan). */
  support: number[] | null;
  /** Steps resting on it; `null` when unknown. */
  carries: number[] | null;
  /** Steps touching it at a side; `null` when unknown. */
  neighbours: number[] | null;
  /** Walls of the cargo space it touches; `null` when unknown. */
  walls: string[] | null;
  /** Load on it against its limit, or `null` when the server could not judge it. */
  capacity: Capacity | null;
  /** Kind of goods. */
  type: GoodsType;
  /** Fragility class. */
  fragility: FragilityClass;
  /** Whether the "fragile only" filter keeps it: a {@link FRAGILE} class, or glass (spec §4.3). */
  fragile: boolean;
  /** Whether its size or weight is estimated (DM-02). */
  estimated: boolean;
}

/**
 * Every placed unit in loading order, with what the server says about it.
 *
 * @param view - The plan.
 * @param simulation - Its loading steps, or `null` for a refused plan: supports, neighbours and
 *   loads are then unknown.
 * @returns One row per placed unit, by rank.
 * @throws {RangeError} If a placement names a line that does not exist.
 */
export function unitRows(view: PlanView, simulation: Simulation | null): UnitRow[] {
  const { answer, boxes } = view;
  const lines = new Map(answer.plan.load_list.lines.map((line) => [line.id, line]));
  const stops = new Map(answer.plan.load_list.stops.map((stop) => [stop.id, stop]));
  const placements = new Map(answer.plan.placements.map((p) => [p.unit_id, p]));
  const steps = new Map(simulation?.steps.map((step) => [step.box.id, step]) ?? []);
  const carries = new Map<number, number[]>();
  for (const step of simulation?.steps ?? []) {
    for (const below of step.support) {
      carries.set(below, [...(carries.get(below) ?? []), step.rank]);
    }
  }
  return boxes.map((box) => {
    const line = lines.get(lineIdOf(box.id));
    const placement = placements.get(box.id);
    if (line === undefined || placement === undefined) {
      throw new RangeError(`unknown unit ${box.id}`);
    }
    const article = articleOf(line, box.id);
    const stop = line.stop_id ? stops.get(line.stop_id) : undefined;
    const step = steps.get(box.id);
    const rank = placement.loading_rank;
    return {
      id: box.id,
      lineId: line.id,
      rank,
      name: article.designation,
      reference: article.reference,
      stop: stop?.sequence ?? null,
      stopName: stop?.name ?? null,
      massKg: article.gross_mass_kg,
      box,
      pose: poseOf(placement.rotation),
      along: alongOf(placement.rotation),
      onFloor: step?.onFloor ?? null,
      support: step?.support ?? null,
      carries: step === undefined ? null : (carries.get(rank) ?? []),
      neighbours: step?.neighbours ?? null,
      walls: step?.walls ?? null,
      capacity: step?.capacity ?? null,
      type: goodsType(article),
      fragility: article.contents.fragility ?? "unknown",
      fragile:
        FRAGILE.has(article.contents.fragility ?? "unknown") ||
        article.contents.categories.includes("glass"),
      estimated:
        step?.estimated ??
        (article.mass_source === "estimated" || article.dimensions_source === "estimated"),
    };
  });
}

/** Which stop the filter keeps: all, the goods without a stop, or one stop by its number. */
export type StopFilter = "all" | "none" | number;

/** The filters of the control view (CF-03). */
export interface ControlFilter {
  /** Stop to keep. */
  stop: StopFilter;
  /** Kind of goods to keep, or `"all"`. */
  type: GoodsType | "all";
  /** Whether only fragile goods are kept (see {@link FRAGILE}). */
  fragileOnly: boolean;
}

/** No filter: every unit is shown. */
export const NO_FILTER: ControlFilter = { stop: "all", type: "all", fragileOnly: false };

/**
 * Whether a filter leaves anything out.
 *
 * @param filter - The filter.
 * @returns `true` unless it keeps everything.
 */
export function isFiltered(filter: ControlFilter): boolean {
  return filter.stop !== "all" || filter.type !== "all" || filter.fragileOnly;
}

/**
 * Whether a unit passes a filter.
 *
 * @param row - The unit.
 * @param filter - The filter.
 * @returns `true` when it is kept.
 */
export function matches(row: UnitRow, filter: ControlFilter): boolean {
  const stop =
    filter.stop === "all" ||
    (filter.stop === "none" ? row.stop === null : row.stop === filter.stop);
  const type = filter.type === "all" || row.type === filter.type;
  return stop && type && (!filter.fragileOnly || row.fragile);
}

/** What is selected: a line of the load list, or one of its units. */
export interface Selection {
  /** The line. */
  line: string;
  /** The unit, or `null` for the whole line. */
  unit: string | null;
}

/**
 * The selection of a unit.
 *
 * @param unitId - The unit.
 * @returns It, with its line.
 */
export function unitSelection(unitId: string): Selection {
  return { line: lineIdOf(unitId), unit: unitId };
}

/** What the picture marks. */
export interface Marks {
  /** Outlined strongly: the selected unit or the units of the selected line. */
  chosen: ReadonlySet<string>;
  /** Outlined thinly: the units the selected unit rests on. */
  support: ReadonlySet<string>;
  /** Faded: what the filters leave out, and everything else while something is selected. */
  dimmed: ReadonlySet<string> | null;
}

/**
 * What the picture marks for a selection and a filter (CF-02, CF-03).
 *
 * @param rows - Every placed unit.
 * @param selection - The selection, or `null`.
 * @param filter - The filter.
 * @returns Outlined and faded units.
 */
export function marksOf(
  rows: readonly UnitRow[],
  selection: Selection | null,
  filter: ControlFilter,
): Marks {
  const unit = selection?.unit ?? null;
  const chosen = new Set(
    rows
      .filter((row) => (unit === null ? row.lineId === selection?.line : row.id === unit))
      .map((row) => row.id),
  );
  const below = new Set(rows.find((row) => row.id === unit)?.support ?? []);
  const support = new Set(rows.filter((row) => below.has(row.rank)).map((row) => row.id));
  // Both fade: what the filters leave out, and while something is selected everything else. So
  // "the others are faded" stays true whatever is selected.
  const filtered = isFiltered(filter);
  const dimmed = rows
    .filter(
      (row) =>
        (filtered && !matches(row, filter)) ||
        (selection !== null && !chosen.has(row.id) && !support.has(row.id)),
    )
    .map((row) => row.id);
  return { chosen, support, dimmed: filtered || selection !== null ? new Set(dimmed) : null };
}
