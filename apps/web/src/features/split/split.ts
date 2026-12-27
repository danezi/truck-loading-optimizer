/**
 * Splitting a load list over several vehicles from the web app (CA-03, LO-03; plan step P2.27).
 *
 * The server assigns the list to as few of the chosen vehicles as it can (ADR-0057), plans each
 * one, has the independent validator check every plan and checks on its own that no unit is lost
 * or mixed up. The app only shows the answer: it never decides whether a split or a plan is valid.
 */
import type { ApiClient } from "../../api/client";
import { answered } from "../../api/problem";
import type { components } from "../../api/schema";
import { jobResult } from "../plan/queries";

/** The server's split: the vehicles side by side, what is left, what was cut. */
export type SplitAnswer = components["schemas"]["SplitOut"];

/** One vehicle of the split with its stored plan. */
export type SplitVehicle = components["schemas"]["SplitVehicleOut"];

/** A unit no vehicle carries, with why. */
export type Unassigned = components["schemas"]["UnassignedOut"];

/** A stop, group or line delivered by more than one vehicle. */
export type BlockSplit = components["schemas"]["BlockSplitOut"];

/** What the split keeps in one vehicle when it can (LI-04). */
export type KeepTogether = components["schemas"]["KeepTogether"];

/** Why a unit is in no vehicle. */
export type UnassignedReason = components["schemas"]["UnassignedReason"];

type SplitRequest = components["schemas"]["SplitRequest"];

/** The ways of keeping units together, the server's default first. */
export const KEEP_TOGETHER: readonly KeepTogether[] = ["stop_and_group", "stop", "line"];

/** Vehicles the server considers at most in one split. */
export const MAX_SPLIT_VEHICLES = 100;

/** What a planner asks for. */
export interface SplitOrder {
  /** Name of the split; each vehicle plan is named after it and its vehicle. */
  name: string;
  /** The stored load list. */
  listId: string;
  /** The fleet vehicles offered, at most {@link MAX_SPLIT_VEHICLES}. */
  vehicleIds: readonly string[];
  /** What to keep in one vehicle. */
  keepTogether: KeepTogether;
}

/**
 * Whether a job's result is a split (the result is untyped in the API schema).
 *
 * @param value - The result.
 * @returns Whether it is a split answer.
 */
export function isSplitAnswer(value: unknown): value is SplitAnswer {
  return (
    typeof value === "object" &&
    value !== null &&
    "vehicles" in value &&
    "unassigned" in value &&
    "splits" in value &&
    "problems" in value
  );
}

/**
 * Split a list over the fewest of the offered vehicles. Seed 0 and the server's rule sets: the
 * same list and vehicles give the same split again (CLAUDE.md 2.3). A slow answer comes as a job;
 * this waits for it.
 *
 * @param api - The API client.
 * @param order - Name, list, vehicles and what to keep together.
 * @param signal - Cancels the request and the waiting.
 * @returns The split, with the status the server gave it.
 * @throws {ApiProblem} If the server refuses the request.
 * @throws {Error} If the computation fails or does not finish in time.
 */
export async function splitList(
  api: ApiClient,
  order: SplitOrder,
  signal: AbortSignal,
): Promise<SplitAnswer> {
  const body = {
    name: order.name.trim(),
    load_list_id: order.listId,
    vehicles: order.vehicleIds.slice(0, MAX_SPLIT_VEHICLES).map((id) => ({ vehicle_id: id })),
    seed: 0,
    // No costs from this screen: the fewest vehicles.
    objective: "vehicle_count",
    keep_together: order.keepTogether,
  } satisfies Omit<SplitRequest, "rule_sets">;
  const data = answered(
    await api.POST("/v1/splits", {
      // `rule_sets` has a server default; the generated type marks defaulted fields as required.
      body: body as SplitRequest,
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isSplitAnswer, signal) : data;
}

/** Pieces of one line left over for the same reason. */
export interface LeftOver {
  /** The line of the list. */
  lineId: string;
  /** What it is, as the list names it. */
  designation: string;
  /** How many pieces. */
  count: number;
  /** Why no vehicle carries them. */
  reason: UnassignedReason;
  /** Why the last vehicle tried refused them, when one did. */
  engineReason: Unassigned["engine_reason"];
  /** Whether they must be loaded. */
  mandatory: boolean;
}

/**
 * The units left over, counted per line and reason, in the order of the answer (list order),
 * mandatory ones first.
 *
 * @param unassigned - `unassigned` of the answer.
 * @returns One entry per line and reason.
 */
export function leftOver(unassigned: readonly Unassigned[]): LeftOver[] {
  const found = new Map<string, LeftOver>();
  for (const unit of unassigned) {
    const key = `${unit.line_id} ${unit.reason} ${unit.engine_reason ?? ""}`;
    const known = found.get(key);
    if (known) {
      known.count += 1;
    } else {
      found.set(key, {
        lineId: unit.line_id,
        designation: unit.designation,
        count: 1,
        reason: unit.reason,
        engineReason: unit.engine_reason,
        mandatory: unit.priority === "mandatory",
      });
    }
  }
  const entries = [...found.values()];
  return [...entries.filter((e) => e.mandatory), ...entries.filter((e) => !e.mandatory)];
}
