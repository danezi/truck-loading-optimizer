/**
 * What the plan screens show, read from the API's plan answer.
 *
 * Only looks things up and adds up masses per stop. Space used, total mass and axle loads are the
 * server's figures and are never computed here (ADR-0037).
 */
import type { components } from "../../api/schema";
import { goodsForm, type GoodsForm } from "./scene/goods";

/** The API's answer for a plan. */
export type PlanAnswer = components["schemas"]["PlanOut"];
/** Why a unit is not loaded. */
export type UnplacedReason = components["schemas"]["UnplacedReason"];
/** What a check found. */
export type ViolationCode = components["schemas"]["ViolationCode"];

type Article = components["schemas"]["Article"];
type LoadLine = components["schemas"]["LoadLine"];

/** Length (x), width (y) and height (z) in cm. */
export type Vector = readonly [number, number, number];

/** A line of the load list with what was loaded of it. */
export interface PlanLine {
  /** Line id. */
  id: string;
  /** Designation of the article. */
  name: string;
  /** Reference of the article. */
  reference: string;
  /** Number of its stop, or `null`. */
  stop: number | null;
  /** Name of its stop, or `null`. */
  stopName: string | null;
  /** Mass of one piece (kg). */
  massKg: number;
  /** Size of one piece as entered (cm). */
  sizeCm: Vector;
  /** Pieces on board. */
  loaded: number;
  /** Pieces of the list. */
  total: number;
  /** First and last place in the loading order, or `null` when nothing is on board. */
  ranks: readonly [number, number] | null;
  /** Whether the size or mass is an estimate (DM-02). */
  estimated: boolean;
}

/** A delivery stop, or the goods without one. */
export interface PlanStop {
  /** Number in the tour, or `null` for goods without a stop. */
  number: number | null;
  /** Its name, or `null`. */
  name: string | null;
  /** Mass on board for it (kg). */
  massKg: number;
  /** Its lines, in list order. */
  lines: PlanLine[];
}

/** A placed unit as a box in the cargo space. */
export interface PlacedBox {
  /** Unit id. */
  id: string;
  /** Its line. */
  lineId: string;
  /** Number of its stop, or `null`. */
  stop: number | null;
  /** Corner nearest to the front wall, the left wall and the floor (cm). */
  origin: Vector;
  /** Size along the vehicle, across it and upwards (cm). */
  size: Vector;
  /** How it looks in the 3D scene. */
  form: GoodsForm;
}

/** Pieces of a line left out for one reason (CA-06). */
export interface LeftOut {
  /** Unique key. */
  key: string;
  /** Designation of the article. */
  name: string;
  /** Number of pieces. */
  pieces: number;
  /** Why. */
  reason: UnplacedReason;
  /** Precise reason of the engine (English). */
  details: string[];
}

/** Findings of one kind. */
export interface FindingGroup {
  /** Kind of finding. */
  code: ViolationCode;
  /** Errors forbid the load, warnings need a look. */
  severity: "error" | "warning";
  /** The messages (English), each once. */
  messages: string[];
}

/** Everything the plan screens show. */
export interface PlanView {
  /** The API's answer. */
  answer: PlanAnswer;
  /** Stops in tour order, goods without a stop last. */
  stops: PlanStop[];
  /** Placed units in loading order. */
  boxes: PlacedBox[];
  /** What stays behind, with reasons. */
  leftOut: LeftOut[];
  /** Findings, errors first. */
  findings: FindingGroup[];
}

function articleSize({ shape }: Article): Vector {
  if (shape.kind === "cylinder") {
    const { diameter_cm: d, length_cm: length } = shape;
    return shape.axis === "vertical" ? [d, d, length] : [length, d, d];
  }
  const { length_cm, width_cm, height_cm } = shape.size;
  return [length_cm, width_cm, height_cm];
}

/**
 * Size of a turned box along the vehicle's axes (ADR-0009).
 *
 * @param size - Length, width and height as described (cm).
 * @param rotation - For x, y and z: a sign and the side lying along that axis, e.g. `"-W+L+H"`.
 * @returns The size along x, y and z (cm).
 */
export function rotatedSize(size: Vector, rotation: string): Vector {
  const side = (position: number): number => {
    const index = "LWH".indexOf(rotation.charAt(position));
    const value = index < 0 ? undefined : size[index];
    if (value === undefined) {
      throw new RangeError(`unknown rotation ${rotation}`);
    }
    return value;
  };
  return [side(1), side(3), side(5)];
}

/**
 * The article of a unit: "LINE/2" is the second piece of a line, "LINE/2/1/3" a part of it when
 * taken apart (LI-05).
 *
 * @param line - The unit's line.
 * @param unitId - The unit.
 * @returns Its article.
 * @throws {RangeError} If the part does not exist.
 */
export function articleOf(line: LoadLine, unitId: string): Article {
  const part = unitId.split("/")[2];
  if (part === undefined) {
    return line.article;
  }
  const found = line.dismantled_parts?.[Number(part) - 1];
  if (found === undefined) {
    throw new RangeError(`unknown part ${unitId}`);
  }
  return found.article;
}

/**
 * The line of a unit.
 *
 * @param unitId - The unit, e.g. `"LINE/2"`.
 * @returns The line id.
 */
export function lineIdOf(unitId: string): string {
  return unitId.split("/")[0] ?? unitId;
}

function leftOutOf(answer: PlanAnswer, names: ReadonlyMap<string, string>): LeftOut[] {
  const found = new Map<string, LeftOut>();
  const add = (
    line: string,
    name: string,
    pieces: number,
    reason: UnplacedReason,
    detail: string | null | undefined,
  ) => {
    const key = `${line} ${reason}`;
    const entry = found.get(key) ?? { key, name, pieces: 0, reason, details: [] };
    entry.pieces += pieces;
    if (detail && !entry.details.includes(detail)) {
      entry.details.push(detail);
    }
    found.set(key, entry);
  };
  for (const unit of answer.plan.unplaced) {
    const line = lineIdOf(unit.unit_id);
    add(line, names.get(line) ?? line, 1, unit.reason, unit.detail);
  }
  for (const line of answer.plan.excluded_lines) {
    add(line.line_id, line.designation, line.quantity, line.reason, line.detail);
  }
  return [...found.values()];
}

function findingsOf(answer: PlanAnswer): FindingGroup[] {
  const found = new Map<string, FindingGroup>();
  // The validator's findings, and what the plan itself records (estimated data, left out units).
  for (const { code, severity, message } of [...answer.validation, ...answer.plan.violations]) {
    const key = `${severity} ${code}`;
    const entry = found.get(key) ?? { code, severity, messages: [] };
    if (!entry.messages.includes(message)) {
      entry.messages.push(message);
    }
    found.set(key, entry);
  }
  const groups = [...found.values()];
  return [
    ...groups.filter((group) => group.severity === "error"),
    ...groups.filter((group) => group.severity === "warning"),
  ];
}

/**
 * Read a plan answer for the screens.
 *
 * @param answer - The API's answer.
 * @returns Stops with their lines, placed boxes, left out pieces and findings.
 * @throws {RangeError} If a placement names a line, part or rotation that does not exist.
 */
export function planView(answer: PlanAnswer): PlanView {
  const { load_list: list, placements } = answer.plan;
  const stopById = new Map(list.stops.map((stop) => [stop.id, stop]));
  const lines = new Map(list.lines.map((line) => [line.id, line]));
  const stopOf = (line: LoadLine) => (line.stop_id ? stopById.get(line.stop_id) : undefined);

  const boxes: PlacedBox[] = [];
  const loadedMass = new Map<string, number>();
  const ranks = new Map<string, number[]>();
  for (const placement of [...placements].sort((a, b) => a.loading_rank - b.loading_rank)) {
    const line = lines.get(lineIdOf(placement.unit_id));
    if (line === undefined) {
      throw new RangeError(`unknown line of ${placement.unit_id}`);
    }
    const article = articleOf(line, placement.unit_id);
    boxes.push({
      id: placement.unit_id,
      lineId: line.id,
      stop: stopOf(line)?.sequence ?? null,
      origin: [placement.position.x_cm, placement.position.y_cm, placement.position.z_cm],
      size: rotatedSize(articleSize(article), placement.rotation),
      form: goodsForm(article, placement.rotation),
    });
    loadedMass.set(line.id, (loadedMass.get(line.id) ?? 0) + article.gross_mass_kg);
    ranks.set(line.id, [...(ranks.get(line.id) ?? []), placement.loading_rank]);
  }

  const missing = new Map<string, number>();
  for (const unit of answer.plan.unplaced) {
    const id = lineIdOf(unit.unit_id);
    missing.set(id, (missing.get(id) ?? 0) + 1);
  }
  const stops = new Map<number | null, PlanStop>();
  for (const line of list.lines) {
    const stop = stopOf(line);
    const number = stop?.sequence ?? null;
    const own = ranks.get(line.id) ?? [];
    const entry = stops.get(number) ?? { number, name: stop?.name ?? null, massKg: 0, lines: [] };
    entry.massKg += loadedMass.get(line.id) ?? 0;
    entry.lines.push({
      id: line.id,
      name: line.article.designation,
      reference: line.article.reference,
      stop: number,
      stopName: stop?.name ?? null,
      massKg: line.article.gross_mass_kg,
      sizeCm: articleSize(line.article),
      loaded: own.length,
      total: own.length + (missing.get(line.id) ?? 0),
      ranks: own.length > 0 ? [Math.min(...own), Math.max(...own)] : null,
      estimated:
        line.article.mass_source === "estimated" || line.article.dimensions_source === "estimated",
    });
    stops.set(number, entry);
  }
  const names = new Map(list.lines.map((line) => [line.id, line.article.designation]));
  return {
    answer,
    stops: [...stops.values()].sort(
      (a, b) => (a.number ?? Number.MAX_SAFE_INTEGER) - (b.number ?? Number.MAX_SAFE_INTEGER),
    ),
    boxes,
    leftOut: leftOutOf(answer, names),
    findings: findingsOf(answer),
  };
}

/**
 * Whether the plan must be computed again before anything is said about it: the check no longer
 * confirms the stored status, or refuses the plan without naming an error (CLAUDE.md 2.4).
 *
 * @param view - The plan.
 * @returns `true` if so.
 */
export function isOutdated(view: PlanView): boolean {
  const { answer, findings } = view;
  return (
    answer.status === "refused" &&
    (answer.outdated || !findings.some((finding) => finding.severity === "error"))
  );
}

/** Load and limit of one axle, as the server answers them. */
export type AxleFigure = PlanAnswer["figures"]["axles"][number];

/**
 * Share of the limit an axle carries.
 *
 * @param axle - The server's figure.
 * @returns Load over limit (1 = at the limit), or `null` when the limit is unknown.
 */
export function axleShare(axle: AxleFigure): number | null {
  const { load_kg, limit_kg } = axle;
  return limit_kg === null || limit_kg <= 0 ? null : load_kg / limit_kg;
}

/**
 * The axle to show in the top bar.
 *
 * @param axles - The server's axle figures.
 * @returns The one furthest beyond its limit, else one with an unknown limit, else the one with the
 *   highest share; `null` without axle figures.
 */
export function highestAxle(axles: readonly AxleFigure[]): AxleFigure | null {
  // A known overload is worse than an unknown limit, which is worse than any load within one.
  const rank = (axle: AxleFigure) => axleShare(axle) ?? 1;
  let highest: AxleFigure | null = null;
  for (const axle of axles) {
    const worse =
      highest === null ||
      rank(axle) > rank(highest) ||
      (rank(axle) === rank(highest) && axleShare(axle) === null);
    if (worse) {
      highest = axle;
    }
  }
  return highest;
}
