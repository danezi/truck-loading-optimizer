/**
 * A load list as the editor holds it (LI-01, LI-06).
 *
 * Lines may have gaps while the user works. Nothing is completed or judged here: the server
 * estimates missing weights and reports what is missing or suspicious (DM-01 to DM-03, SA-05), the
 * same way for typed and imported lines.
 */
import type { components } from "../../api/schema";
import {
  articleOf,
  emptyGoods,
  goodsOf,
  sidesOf,
  type Goods,
  type MassEstimate,
} from "../articles/goods";

type Schemas = components["schemas"];
/** A load list as the API stores it. */
export type LoadList = Schemas["LoadList"];
/** A line of it. */
export type LoadLine = Schemas["LoadLine"];
/** A line that may have gaps. */
export type DraftLine = Schemas["DraftLine"];
/** The server's answer to lines with gaps. */
export type Completion = Schemas["Completion"];
/** A finding of the server about the data of a line. */
export type Finding = Schemas["Finding"];

/** A side of the vehicle that can be opened: rear, left, right or the roof (ST-05, ADR-0067). */
export type OpeningSide = Schemas["OpeningSide"];

/** Every side, in the order the server stores them. */
export const OPENING_SIDES: readonly OpeningSide[] = ["rear", "left", "right", "top"];

/** How important a line is. */
export const PRIORITIES = [
  "mandatory",
  "desired",
  "optional",
] as const satisfies readonly LoadLine["priority"][];

/** A line in the editor. */
export interface Row {
  /** Id, unique in the list. */
  id: string;
  /** What is loaded; size and weight may be missing. */
  goods: Goods;
  /** Number of pieces. */
  quantity: number;
  /** Id of its stop, or `null`. */
  stopId: string | null;
  /** How important it is. */
  priority: LoadLine["priority"];
  /** Customer or room, or `null`. */
  group: string | null;
  /** Remarks, or `null`. */
  remarks: string | null;
  /** What the editor does not show. */
  rest: Pick<LoadLine, "position_wishes" | "dismantled_parts" | "value" | "customer_requirements">;
}

/** A delivery stop; its place in the list of stops is its place in the tour. */
export interface StopRow {
  /** Id, unique in the list. */
  id: string;
  /** Name, or empty. */
  name: string;
  /** The sides that can be opened to unload here; `null` or absent: the rear only (ST-05). */
  openings?: readonly OpeningSide[] | null;
}

/** The list in the editor. */
export interface ListDraft {
  /** Name. */
  name: string;
  /** The lines. */
  rows: readonly Row[];
  /** The stops; the first one is unloaded first. */
  stops: readonly StopRow[];
  /** The order of the stops comes from the order of the imported lines and nobody has confirmed it. */
  stopsAssumed: boolean;
  /** ISO 4217 code of the declared values, which the editor does not show; `null` when none. */
  currency?: string | null;
  /** The sides that can be opened at loading; `null` or absent: the rear only (ST-05). */
  loadingOpenings?: readonly OpeningSide[] | null;
  /**
   * How far from a side wall, in cm, the forklift at loading sets a unit; `null` or absent: not
   * declared, 120 cm assumed (ST-05, ADR-0068).
   */
  forkSideReachCm?: number | null;
  /**
   * The top-over lashing mode and the user's declared straps, kept as stored; `null` or absent:
   * off (AR-05, ADR-0079). The editor does not show it yet (plan step P2.88).
   */
  securing?: LoadList["securing"];
}

/** A list without lines. */
export const EMPTY_LIST: ListDraft = { name: "", rows: [], stops: [], stopsAssumed: false };

// Without a number of its own a line's goods carry the line's id; that is no article number. A stored
// estimate stays as it is until the size, the contents or the weight change (DM-02).
function rowOf(line: LoadLine): Row {
  const { id, article, quantity, stop_id, priority, group, remarks, ...rest } = line;
  const goods = goodsOf(article);
  return {
    id,
    goods: { ...goods, reference: goods.reference === id ? null : goods.reference },
    quantity,
    stopId: stop_id ?? null,
    priority,
    group: group ?? null,
    remarks: remarks ?? null,
    rest,
  };
}

function stopRows(stops: LoadList["stops"]): StopRow[] {
  return stops
    .toSorted((a, b) => a.sequence - b.sequence)
    .map(({ id, name, openings }) => ({ id, name: name ?? "", openings: openings ?? null }));
}

/**
 * Open a stored list.
 *
 * @param list - The list.
 * @returns Its editor state.
 */
export function draftOf(list: LoadList): ListDraft {
  return {
    name: list.name,
    rows: list.lines.map(rowOf),
    stops: stopRows(list.stops),
    stopsAssumed: false,
    currency: list.currency ?? null,
    loadingOpenings: list.loading_openings ?? null,
    forkSideReachCm: list.fork_side_reach_cm ?? null,
    securing: list.securing ?? null,
  };
}

/**
 * The next free line id.
 *
 * @param rows - The present lines.
 * @returns For example `L7`.
 */
export function nextId(rows: readonly { id: string }[]): string {
  let highest = 0;
  for (const { id } of rows) {
    const number = /^L(\d+)$/.exec(id)?.[1];
    highest = Math.max(highest, number === undefined ? 0 : Number(number));
  }
  return `L${String(highest + 1)}`;
}

/**
 * A new line.
 *
 * @param draft - The list it goes into.
 * @param goods - What it loads; nothing yet by default.
 * @returns One piece for the last stop.
 */
export function newRow(draft: ListDraft, goods: Goods = emptyGoods()): Row {
  return {
    id: nextId(draft.rows),
    goods,
    quantity: 1,
    stopId: draft.stops.at(-1)?.id ?? null,
    priority: "mandatory",
    group: null,
    remarks: null,
    rest: { position_wishes: [] },
  };
}

/**
 * Put a line into the list, in its place if it is there already.
 *
 * @param draft - The list.
 * @param row - The line.
 * @returns The new list.
 */
export function withRow(draft: ListDraft, row: Row): ListDraft {
  const known = draft.rows.some(({ id }) => id === row.id);
  return {
    ...draft,
    rows: known ? draft.rows.map((r) => (r.id === row.id ? row : r)) : [...draft.rows, row],
  };
}

// An imported line without a size: what the file said about it.
function rowOfDraft(line: DraftLine): Row {
  const empty = emptyGoods();
  return {
    id: line.id,
    goods: {
      ...empty,
      designation: line.designation,
      reference: line.reference ?? null,
      sides: {
        length: line.length_cm ?? null,
        width: line.width_cm ?? null,
        height: line.height_cm ?? null,
      },
      massKg: line.gross_mass_kg ?? null,
      massSource: line.mass_source,
      sizeSource: line.dimensions_source,
      ...boxOf(line),
      rest: {
        ...empty.rest,
        contents: {
          ...empty.rest.contents,
          categories: line.categories,
          fragility: line.fragility ?? null,
        },
      },
    },
    quantity: line.quantity,
    stopId: line.stop_id ?? null,
    priority: line.priority,
    group: line.group ?? null,
    remarks: line.remarks ?? null,
    rest: { position_wishes: [] },
  };
}

// A line whose size is complete is a box, also when the server could not estimate its weight.
function boxOf({ length_cm, width_cm, height_cm }: DraftLine): Partial<Goods> {
  return typeof length_cm === "number" &&
    typeof width_cm === "number" &&
    typeof height_cm === "number"
    ? { shape: { kind: "box", size: { length_cm, width_cm, height_cm } } }
    : {};
}

const rank = (id: string) => Number(/\d+$/.exec(id)?.[0] ?? 0);

/**
 * Add an imported file to the list. Lines with gaps come along for correction; nothing is lost.
 *
 * @param draft - The list so far.
 * @param file - The server's reading of the file.
 * @param fileName - Name of the file; names a list that has no name yet.
 * @returns The new list.
 */
export function withImport(draft: ListDraft, file: Completion, fileName: string): ListDraft {
  // The server numbers the lines by their row in the file (L2, L3, ...).
  const imported = [
    ...(file.load_list?.lines ?? []).map(rowOf),
    ...file.incomplete.map(rowOfDraft),
  ].toSorted((a, b) => rank(a.id) - rank(b.id));
  const rows = [...draft.rows];
  for (const row of imported) {
    rows.push(draft.rows.length === 0 ? row : { ...row, id: nextId(rows) });
  }
  const stops = [...draft.stops];
  const listed = stopRows(file.load_list?.stops ?? []);
  // A stop that only a line with gaps names is not in the server's list of stops.
  const named = imported.flatMap(({ stopId }) =>
    stopId === null ? [] : [{ id: stopId, name: "" }],
  );
  for (const stop of [...listed, ...named]) {
    if (!stops.some(({ id }) => id === stop.id)) {
      stops.push({ ...stop, name: stop.name || stop.id }); // what the file calls it
    }
  }
  return {
    // What the editor does not take from the file (currency, openings in use, fork reach) stays.
    ...draft,
    name: draft.name.trim() === "" ? fileName.replace(/\.[^.]*$/, "").slice(0, 120) : draft.name,
    rows,
    stops,
    stopsAssumed:
      draft.stopsAssumed ||
      file.findings.some(({ code }) => code === "stop_order_assumed") ||
      !orderKnown(stops, draft.stops, listed),
  };
}

// Whether the merged stops are in an order somebody has given. The file knows the order of its own
// stops only: it must not be turned round silently, and how its new stops go with others already in
// the list is a guess (LI-04).
function orderKnown(
  merged: readonly StopRow[],
  before: readonly StopRow[],
  listed: readonly StopRow[],
): boolean {
  const has = (stops: readonly StopRow[], id: string) => stops.some((stop) => stop.id === id);
  const kept = merged.filter(({ id }) => has(listed, id));
  const sameOrder = kept.every(({ id }, index) => id === listed[index]?.id);
  const added = merged.some(({ id }) => !has(before, id));
  const others = merged.some(({ id }) => !has(listed, id));
  return sameOrder && !(added && others);
}

/**
 * Add a stop. The first one takes every line: a tour with stops has no line without one.
 *
 * @param draft - The list.
 * @returns The new list.
 */
export function withStop(draft: ListDraft): ListDraft {
  const taken = new Set(draft.stops.map(({ id }) => id));
  let number = draft.stops.length + 1;
  while (taken.has(`S${String(number)}`)) {
    number += 1;
  }
  const id = `S${String(number)}`;
  return {
    ...draft,
    stops: [...draft.stops, { id, name: "" }],
    rows: draft.stops.length === 0 ? draft.rows.map((row) => ({ ...row, stopId: id })) : draft.rows,
  };
}

/**
 * Remove a stop. Its lines stay and need another one, unless it was the last stop.
 *
 * @param draft - The list.
 * @param id - Id of the stop.
 * @returns The new list.
 */
export function withoutStop(draft: ListDraft, id: string): ListDraft {
  return {
    ...draft,
    stops: draft.stops.filter((stop) => stop.id !== id),
    rows: draft.rows.map((row) => (row.stopId === id ? { ...row, stopId: null } : row)),
  };
}

/**
 * Move a stop in the tour; whoever does this has looked at the order.
 *
 * @param draft - The list.
 * @param index - Place of the stop.
 * @param by - `-1` to unload it earlier, `1` later.
 * @returns The new list.
 */
export function withMovedStop(draft: ListDraft, index: number, by: -1 | 1): ListDraft {
  const stops = [...draft.stops];
  const [stop] = stops.splice(index, 1);
  if (stop !== undefined) {
    stops.splice(index + by, 0, stop);
  }
  return { ...draft, stops, stopsAssumed: false };
}

// Lines the server has to complete: the size or the weight is missing.
const hasGap = ({ goods }: Row) => goods.shape === null || goods.massKg === null;

/**
 * The lines with gaps as the server completes them.
 *
 * @param draft - The list.
 * @returns Draft lines without their stops, which play no part in an estimate.
 */
export function gapsOf(draft: ListDraft): DraftLine[] {
  return draft.rows.filter(hasGap).map(({ id, goods, quantity, priority }) => {
    const { length, width, height } = sidesOf(goods);
    return {
      id,
      designation: goods.designation,
      quantity,
      priority,
      length_cm: length,
      width_cm: width,
      height_cm: height,
      dimensions_source: goods.sizeSource,
      gross_mass_kg: goods.massKg,
      mass_source: goods.massSource,
      categories: goods.rest.contents.categories,
      fragility: goods.rest.contents.fragility ?? null,
    };
  });
}

/**
 * The server's estimates of missing weights.
 *
 * @param completion - Its answer to {@link gapsOf}.
 * @returns The estimate by line id.
 */
export function estimatesOf(completion: Completion): Map<string, MassEstimate> {
  return new Map(
    (completion.load_list?.lines ?? []).map(({ id, article }) => [
      id,
      { lowKg: article.mass_low_kg ?? null, highKg: article.gross_mass_kg },
    ]),
  );
}

/**
 * The list as the API stores it.
 *
 * @param draft - The list.
 * @param estimates - Estimates of missing weights by line id.
 * @returns The complete lines; `null` if there is none. A line without a size is left out: it has a
 *   blocking finding, and a list with one is never saved.
 */
export function loadListOf(
  draft: ListDraft,
  estimates: ReadonlyMap<string, MassEstimate>,
): LoadList | null {
  const lines = draft.rows.flatMap((row): LoadLine[] => {
    const article = articleOf(row.goods, row.id, estimates.get(row.id));
    // A missing stop is the editor's own blocking finding; the server would refuse the whole list.
    if (article === null || (draft.stops.length > 0 && row.stopId === null)) {
      return [];
    }
    return [
      {
        ...row.rest,
        id: row.id,
        article,
        quantity: row.quantity,
        stop_id: row.stopId,
        priority: row.priority,
        group: row.group,
        remarks: row.remarks,
      },
    ];
  });
  return lines.length === 0
    ? null
    : {
        name: draft.name.trim() || "-",
        lines,
        stops: draft.stops.map(({ id, name, openings }, index) => ({
          id,
          name: name.trim() || null,
          sequence: index + 1,
          openings: openings ? [...openings] : null,
        })),
        currency: draft.currency ?? null,
        loading_openings: draft.loadingOpenings ? [...draft.loadingOpenings] : null,
        fork_side_reach_cm: draft.forkSideReachCm ?? null,
        securing: draft.securing ?? null,
      };
}

/** What a finding is about: the server's codes, and a stop that is missing. */
export type IssueCode = Finding["code"] | "stop_missing";

/** The findings about a line. */
export type LineIssueCode = Exclude<IssueCode, "stop_order_assumed">;

/** A finding about one line, or about the whole list (`lineId` null). */
export interface Issue {
  /** What it is about. */
  code: IssueCode;
  /** The line, or `null`. */
  lineId: string | null;
  /** Whether the list cannot be saved with it. */
  blocking: boolean;
}

/**
 * Every finding about the list, blocking ones first.
 *
 * @param draft - The list.
 * @param findings - What the server found.
 * @returns The findings, each line and code once.
 */
export function issuesOf(draft: ListDraft, findings: readonly Finding[]): Issue[] {
  const issues: Issue[] = findings.map(({ code, line_id, severity }) => ({
    code,
    lineId: line_id,
    blocking: severity === "blocking",
  }));
  if (draft.stops.length > 0) {
    for (const { id, stopId } of draft.rows) {
      if (stopId === null) {
        issues.push({ code: "stop_missing", lineId: id, blocking: true });
      }
    }
  }
  if (draft.stopsAssumed && draft.stops.length > 1) {
    issues.push({ code: "stop_order_assumed", lineId: null, blocking: false });
  }
  const seen = new Set<string>();
  return issues
    .filter(({ code, lineId }) => {
      const key = `${code} ${lineId ?? ""}`;
      return !seen.has(key) && seen.add(key).size > 0;
    })
    .toSorted((a, b) => Number(b.blocking) - Number(a.blocking));
}

/**
 * How a finding looks: what stops the list, what may be wrong, and what is only an estimate.
 *
 * @param issue - The finding.
 * @returns The tone of its badge.
 */
export function toneOf(issue: Issue): "danger" | "warning" | "info" {
  const { code, blocking } = issue;
  if (blocking) {
    return "danger";
  }
  return code === "estimated_mass" || code === "estimated_dimensions" ? "info" : "warning";
}

/**
 * Pieces and weight of the whole list.
 *
 * @param draft - The list.
 * @param estimates - Estimates of missing weights by line id.
 * @returns The pieces, the weight at its highest (kg; `null` while one is unknown), and whether a
 *   part of it is an estimate.
 */
export function totalsOf(
  draft: ListDraft,
  estimates: ReadonlyMap<string, MassEstimate> | undefined,
): { pieces: number; massKg: number | null; estimated: boolean } {
  let massKg: number | null = 0;
  let estimated = false;
  for (const { id, goods, quantity } of draft.rows) {
    const mass = goods.massKg ?? estimates?.get(id)?.highKg;
    estimated ||= goods.massKg === null || goods.massSource === "estimated";
    massKg = massKg === null || mass === undefined ? null : massKg + mass * quantity;
  }
  return { pieces: draft.rows.reduce((sum, { quantity }) => sum + quantity, 0), massKg, estimated };
}
