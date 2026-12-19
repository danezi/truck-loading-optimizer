/**
 * The rental question for private users (LO-02, LO-04, LO-05, LO-06, ADR-0045): which of the
 * vehicles they can rent takes their things, in one trip or in two, and the loading plan of the
 * one they choose. Every answer comes from the engine and was re-checked by the validator on the
 * server; nothing here decides anything.
 */
import type { ApiClient } from "../../api/client";
import { answered } from "../../api/problem";
import type { components } from "../../api/schema";
import { lineIdOf, type PlanAnswer } from "../plan/model";
import { isPlanAnswer, jobResult } from "../plan/queries";

/** The server's answer to the rental question. */
export type RentalAnswer = components["schemas"]["RentalOut"];

/** One vehicle of the answer with its plans, one per trip. */
export type RentalOption = components["schemas"]["OptionOut"];

/** A licence category (Directive 2006/126/EC). */
export type Licence = components["schemas"]["LicenceCategory"];

/** A unit that does not simply pass a vehicle's doors. */
export type DoorCheck = components["schemas"]["DoorCheckOut"];

// The generated types mark every field with a default as required. The rule sets are left to the
// server, which applies its own default set, as for every other plan of the app.
type RentalBody = components["schemas"]["RentalRequest"];
type PlanBody = components["schemas"]["PlanRequest"];

/** The licences of somebody who may also drive trucks up to 7.5 t. */
export const TRUCK_LICENCES: readonly Licence[] = ["B", "C1"];

/** The licence of almost every private user: a car licence. */
export const CAR_LICENCE: readonly Licence[] = ["B"];

/** One seed for the question and the stored plan, so that both give the same plan (OP-05). */
const SEED = 0;

/** Vehicles asked about at once; the server takes at most 20. */
export const MAX_VEHICLES = 20;

/**
 * Whether a job's result is a rental answer (the result is untyped in the API schema).
 *
 * @param value - The result.
 * @returns Whether it is a rental answer.
 */
export function isRentalAnswer(value: unknown): value is RentalAnswer {
  return (
    typeof value === "object" &&
    value !== null &&
    "recommended" in value &&
    "two_trips" in value &&
    "door_checks" in value
  );
}

/** What the rental question needs. */
export interface RentalQuestion {
  /** The list of things to move. */
  listId: string;
  /** The vehicles that can be rented, at most {@link MAX_VEHICLES}. */
  vehicleIds: readonly string[];
  /** The licences the user holds (LO-05). */
  licences: readonly Licence[];
}

/**
 * Ask which vehicle takes the list (LO-02). A slow answer comes as a job; this waits for it.
 *
 * @param api - The API client.
 * @param question - List, vehicles and licences.
 * @param signal - Cancels the request and the waiting.
 * @returns The recommended vehicle, one the user may drive, two trips in a smaller one.
 * @throws {ApiProblem} If the server refuses.
 */
export async function askRental(
  api: ApiClient,
  question: RentalQuestion,
  signal: AbortSignal,
): Promise<RentalAnswer> {
  const data = answered(
    await api.POST("/v1/rental", {
      body: {
        load_list_id: question.listId,
        vehicle_ids: question.vehicleIds.slice(0, MAX_VEHICLES),
        licences: [...question.licences],
        seed: SEED,
      } satisfies Omit<RentalBody, "rule_sets"> as RentalBody,
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isRentalAnswer, signal) : data;
}

/**
 * Store the loading plan of the chosen vehicle, for the step-by-step screen. The engine is
 * deterministic: with the same list, vehicle and seed it gives the plan of the answer again, and
 * the validator checks it once more before it is stored.
 *
 * @param api - The API client.
 * @param plan - Name, list and vehicle.
 * @param plan.name - Name of the plan.
 * @param plan.listId - The list.
 * @param plan.vehicleId - The chosen vehicle.
 * @param signal - Cancels the request and the waiting.
 * @returns The stored plan.
 * @throws {ApiProblem} If the server refuses.
 */
export async function storePlan(
  api: ApiClient,
  plan: { name: string; listId: string; vehicleId: string },
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const data = answered(
    await api.POST("/v1/plans", {
      // The engine's settings of the rental question: the same plan comes out again.
      body: {
        name: plan.name,
        load_list_id: plan.listId,
        vehicle_id: plan.vehicleId,
        seed: SEED,
        objective: "volume",
        search_iterations: 0,
      } satisfies Omit<PlanBody, "rule_sets"> as PlanBody,
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isPlanAnswer, signal) : data;
}

/** How many pieces of one thing go in a trip. */
export interface TripLine {
  /** What it is, as the list names it. */
  name: string;
  /** How many pieces. */
  count: number;
}

/**
 * What goes in one trip: the pieces the plan loads, counted per line of the list, in the order of
 * the list.
 *
 * @param plan - The plan of the trip.
 * @returns The things and how many of each.
 */
export function tripContents(plan: components["schemas"]["LoadPlan"]): TripLine[] {
  const counts = new Map<string, number>();
  for (const placement of plan.placements) {
    const line = lineIdOf(placement.unit_id);
    counts.set(line, (counts.get(line) ?? 0) + 1);
  }
  return plan.load_list.lines.flatMap((line) => {
    const count = counts.get(line.id) ?? 0;
    return count === 0 ? [] : [{ name: line.article.designation, count }];
  });
}

/** A thing that does not go through a vehicle's doors, in words the user knows. */
export interface DoorProblem {
  /** Vehicle id. */
  vehicleId: string;
  /** What it is. */
  name: string;
  /** Why (LO-04). */
  status: "needs_tilting" | "too_large_for_door" | "too_large_for_body";
}

const DOOR_STATUSES = ["needs_tilting", "too_large_for_door", "too_large_for_body"] as const;

/**
 * The things that do not simply pass the doors, one entry per thing and vehicle (the pieces of a
 * line share their size).
 *
 * @param checks - The door checks of the answer.
 * @param names - Designation per line id.
 * @returns The problems, in the order of the answer.
 */
export function doorProblems(
  checks: readonly DoorCheck[],
  names: ReadonlyMap<string, string>,
): DoorProblem[] {
  const seen = new Set<string>();
  return checks.flatMap((check) => {
    const status = DOOR_STATUSES.find((known) => known === check.status);
    const line = lineIdOf(check.unit_id);
    const key = `${check.vehicle_id} ${line}`;
    if (status === undefined || seen.has(key)) {
      return [];
    }
    seen.add(key);
    return [{ vehicleId: check.vehicle_id, name: names.get(line) ?? line, status }];
  });
}

/**
 * Words of the trade that a private user does not know, in the three languages (LO-06). The flow
 * never shows them; a test reads every screen for them. Securing a load ("Ladungssicherung",
 * "arrimage") is everyday language and stays. Word edges are letters of any script (`\p{L}`), not
 * `\b`, which only knows ASCII letters and would miss "gravité" or split "Stirnwände".
 */
export const JARGON =
  /(?<!\p{L})(axles?|achsen?|achslast\p{L}*|essieux?|ADR|BCT|ECT|McKee|VDI|EN 12195|kN|daN|payload|nutzlast|charge utile|tare|leergewicht|centre of gravity|schwerpunkt|centre de gravité|dunnage|stauholz|lashing|zurr\p{L}*|friction|reibbeiwert|headboard|stirnw[aä]nd\p{L}*)(?!\p{L})/iu;
