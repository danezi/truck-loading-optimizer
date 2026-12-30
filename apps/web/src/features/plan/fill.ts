/**
 * Free spaces, gaps and one more item for a finished load (CF-04, CF-05, RP-01, RP-04;
 * ADR-0043). Every figure is the server's: the spaces are confirmed by the validator, a place
 * for an item is checked with it before it is offered, and the plan with the item is checked
 * again before it is stored.
 */
import { useQuery } from "@tanstack/react-query";
import type { TFunction } from "i18next";

import type { ApiClient } from "../../api/client";
import { answered, ASK_AGAIN } from "../../api/problem";
import type { components } from "../../api/schema";
import { useLoaded } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { articleOf, type PlanView, type Vector } from "./model";
import { isPlanAnswer, jobResult } from "./queries";
import type { PlanAnswer } from "./model";
import type { Simulation } from "./steps";

/** The usable free spaces of a plan, as the server answers them. */
export type FreeSpaces = components["schemas"]["FreeSpacesOut"];
/** One usable free space. */
export type FreeSpace = components["schemas"]["FreeSpaceOut"];
/** A checked place for one more item; its size as loaded is three lengths (cm). */
export type Suggestion = Omit<components["schemas"]["SuggestionOut"], "size_cm"> & {
  size_cm: readonly number[];
};
/** Places for one more item, or why there is none. */
export type Suggestions = Omit<components["schemas"]["SuggestionsOut"], "suggestions"> & {
  suggestions: Suggestion[];
};
/** What to add: an unplaced unit of the plan, or a new line of one piece. */
export type ItemRef = components["schemas"]["ItemRef"];
type StepHint = components["schemas"]["StepHintOut"];
type BoxOut = components["schemas"]["BoxOut"];

/** A box of the cargo space, as the scene draws it (cm). */
export interface Volume {
  /** Unique key. */
  key: string;
  /** Corner nearest to the front wall, the left wall and the floor (cm). */
  origin: Vector;
  /** Size along the vehicle, across it and upwards (cm). */
  size: Vector;
  /** Text beside it, e.g. its dimensions, or `null`. */
  label: string | null;
  /**
   * `space` for an empty box, `area` for the part of it that may take the load shown,
   * `place` for where an item would go.
   */
  kind: "space" | "area" | "place";
}

/**
 * The box of a free space or of a load area, as the scene draws it.
 *
 * @param box - The server's box.
 * @returns Its corner and size.
 */
export function volumeOf(box: BoxOut): Pick<Volume, "origin" | "size"> {
  return {
    origin: [box.x_cm, box.y_cm, box.z_cm],
    size: [box.length_cm, box.width_cm, box.height_cm],
  };
}

/**
 * Whether the load area of a space is smaller than its floor. The admissible load holds on the
 * load area only (CF-04): on top of stacks of several heights that is one top face, so the
 * screen must name it rather than let the whole space read as able to take the load.
 *
 * @param space - The space, with a load area.
 * @returns `true` when the area leaves part of the floor out.
 */
export function areaIsSmaller(space: Pick<FreeSpace, "box" | "load_area">): boolean {
  const area = space.load_area;
  if (area === null) {
    return false;
  }
  const near = (a: number, b: number) => Math.abs(a - b) < 0.05;
  const { box } = space;
  return !(
    near(area.x_cm, box.x_cm) &&
    near(area.y_cm, box.y_cm) &&
    near(area.length_cm, box.length_cm) &&
    near(area.width_cm, box.width_cm)
  );
}

/** A gap the check wants filled (RP-04): the step whose unit it lies next to, and the measure. */
export interface Gap {
  /** Step of the unit; the gap is filled once that unit is in. */
  rank: number;
  /** Unit id of that step. */
  unitId: string;
  /** Designation of the unit. */
  name: string;
  /** The validator's void with its proposed measure. */
  hint: StepHint;
}

/**
 * Every gap of a finished load that needs a securing measure, in loading order (RP-04, AR-03).
 * They are the validator's voids above the allowed gap, as the steps carry them.
 *
 * @param simulation - The loading steps, or `null` for a refused plan.
 * @param names - Designation of each unit, by unit id.
 * @returns The gaps; empty for a refused plan.
 */
export function gapsOf(simulation: Simulation | null, names: ReadonlyMap<string, string>): Gap[] {
  return (simulation?.steps ?? []).flatMap((step) =>
    step.hints.map((hint) => ({
      rank: step.rank,
      unitId: step.box.id,
      name: names.get(step.box.id) ?? step.box.id,
      hint,
    })),
  );
}

/**
 * The wall a void reaches; a hint naming no wall, step or bulkhead is refused (no fallback).
 *
 * @param hint - The validator's void.
 * @returns The wall it names.
 */
function wallOf(hint: StepHint): NonNullable<StepHint["wall"]> {
  if (hint.wall == null) {
    throw new RangeError("a void hint names no wall, step or bulkhead");
  }
  return hint.wall;
}

/**
 * The sentence of a gap with its measure (RP-04), as the step card says it.
 *
 * @param hint - The validator's void.
 * @param t - Translation function.
 * @param length - Formats a length in cm.
 * @returns For example "Void of 25 cm towards the rear wall: secure it with …".
 */
export function hintText(hint: StepHint, t: TFunction, length: (cm: number) => string): string {
  return t("steps.hint", {
    size: length(hint.size_cm),
    towards: hint.bulkhead
      ? t("steps.towards.bulkhead", { label: hint.bulkhead })
      : hint.other_rank === null
        ? t(`steps.towards.${wallOf(hint)}`)
        : t("steps.towards.step", { rank: hint.other_rank }),
    measure: t(`steps.measure.${hint.kind}`),
  });
}

/** Something the user may add to a finished load. */
export interface ItemChoice {
  /** Unique key. */
  key: string;
  /** What the list shows. */
  name: string;
  /** `more` for one more piece of a line on board, `left` for a unit the plan left out. */
  kind: "more" | "left";
  /** What the server is asked for. */
  item: ItemRef;
}

// A line id that is not in the plan yet; the server refuses a known one.
function freshId(base: string, taken: ReadonlySet<string>): string {
  for (let n = 1; ; n += 1) {
    const suffix = `.more-${String(n)}`;
    const id = `${base.slice(0, 64 - suffix.length)}${suffix}`;
    if (!taken.has(id)) {
      return id;
    }
  }
}

/**
 * What can be added to a finished load (RP-01, RP-02): one more piece of every line on board,
 * and each unit the plan left out.
 *
 * @param view - The plan.
 * @returns The choices, lines on board first.
 */
export function itemChoices(view: PlanView): ItemChoice[] {
  const { plan } = view.answer;
  const lines = plan.load_list.lines;
  const taken = new Set(lines.map((line) => line.id));
  const loaded = new Set(plan.placements.map((placement) => placement.unit_id.split("/")[0]));
  const more: ItemChoice[] = lines
    .filter((line) => loaded.has(line.id))
    .map((line) => ({
      key: `more ${line.id}`,
      name: line.article.designation,
      kind: "more",
      item: {
        // Dismantled parts are a choice of the plan; one more piece comes whole.
        line: { ...line, id: freshId(line.id, taken), quantity: 1, dismantled_parts: null },
      },
    }));
  const names = new Map(lines.map((line) => [line.id, line]));
  const left: ItemChoice[] = plan.unplaced.map((unit) => {
    const line = names.get(unit.unit_id.split("/")[0] ?? "");
    return {
      key: `left ${unit.unit_id}`,
      name: line === undefined ? unit.unit_id : articleOf(line, unit.unit_id).designation,
      kind: "left",
      item: { unit_id: unit.unit_id },
    };
  });
  return [...more, ...left];
}

function isFreeSpaces(value: unknown): value is FreeSpaces {
  return typeof value === "object" && value !== null && "spaces" in value && "total" in value;
}

function isSuggestions(value: unknown): value is Suggestions {
  return typeof value === "object" && value !== null && "suggestions" in value;
}

/**
 * Read the usable free spaces of a plan, waiting for the computation when it takes longer.
 *
 * @param api - The API client.
 * @param planId - Id of the plan.
 * @param signal - Cancels the request and the waiting.
 * @returns The spaces, ranked.
 * @throws {ApiProblem} If the server refuses, e.g. for a refused plan (409).
 */
export async function readFreeSpaces(
  api: ApiClient,
  planId: string,
  signal: AbortSignal,
): Promise<FreeSpaces> {
  const data = answered(
    await api.GET("/v1/plans/{plan_id}/free-spaces", {
      params: { path: { plan_id: planId } },
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isFreeSpaces, signal) : data;
}

/**
 * The usable free spaces of a plan (CF-04, CF-05), asked for only when shown.
 *
 * @param planId - Id of the plan.
 * @param enabled - Whether they are shown.
 * @returns Their state (see {@link useLoaded}).
 */
export function useFreeSpaces(planId: string, enabled: boolean) {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["plan", planId, "free-spaces"],
      queryFn: ({ signal }) => readFreeSpaces(api, planId, signal),
      enabled,
      ...ASK_AGAIN,
    }),
  );
}

/**
 * Ask for checked places of one more item, without moving what is loaded (RP-01).
 *
 * @param api - The API client.
 * @param planId - Id of the plan.
 * @param item - What to add.
 * @param signal - Cancels the request and the waiting.
 * @returns The places, best first, or why there is none.
 * @throws {ApiProblem} If the server refuses.
 */
export async function suggestPlaces(
  api: ApiClient,
  planId: string,
  item: ItemRef,
  signal: AbortSignal,
): Promise<Suggestions> {
  const data = answered(
    await api.POST("/v1/plans/{plan_id}/suggestions", {
      params: { path: { plan_id: planId } },
      body: { item, limit: MAX_PLACES },
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isSuggestions, signal) : data;
}

/**
 * Load one more item at a place and store the result as a new plan, checked again (RP-01).
 *
 * @param api - The API client.
 * @param planId - Id of the plan.
 * @param item - What to add.
 * @param rank - Rank of the place among the suggestions.
 * @param signal - Cancels the request and the waiting.
 * @returns The new plan.
 * @throws {ApiProblem} If the server refuses, e.g. when the place is gone (409).
 */
export async function addItem(
  api: ApiClient,
  planId: string,
  item: ItemRef,
  rank: number,
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const data = answered(
    await api.POST("/v1/plans/{plan_id}/items", {
      params: { path: { plan_id: planId } },
      body: { item, rank },
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isPlanAnswer, signal) : data;
}

/** Places asked for at once; the server gives at most five. */
export const MAX_PLACES = 3;
