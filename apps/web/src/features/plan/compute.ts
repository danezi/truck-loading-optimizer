/**
 * Computing a plan from the web app (CA-01, CA-04, CA-07, LI-06; plan step P1.51).
 *
 * The server computes the plan, has the independent validator check it and stores it with its
 * status, `validated`, `incomplete` or `refused` (CLAUDE.md 2.2): the app never decides whether a
 * plan is valid.
 * A large load answers with a job first; these functions wait for it.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";

import type { ApiClient } from "../../api/client";
import { answered } from "../../api/problem";
import type { components } from "../../api/schema";
import { useServices } from "../../app/context";
import type { PlanAnswer } from "./model";
import { isPlanAnswer, jobResult } from "./queries";

type PlanRequest = components["schemas"]["PlanRequest"];

/** What the engine maximises among the units it may leave out (CA-04). */
export type Objective = components["schemas"]["Objective"];

/** The objectives in the order the form offers them; the server's default first. */
export const OBJECTIVES: readonly Objective[] = ["volume", "count", "weight", "value", "priority"];

/** What a planner asks for. */
export interface PlanOrder {
  /** Name of the plan, 1 to 120 characters. */
  name: string;
  /** The stored load list. */
  listId: string;
  /** The fleet vehicle. */
  vehicleId: string;
  /** What counts most when not everything fits. */
  objective: Objective;
  /** Units in the list: a short list gets the improvement search (decision D2, ADR-0050). */
  units: number;
}

/** Rounds of the improvement search for a short list (ADR-0021, ADR-0050). */
export const SEARCH_ITERATIONS = 30;

/** Longest list, in units, that gets the improvement search. */
export const SEARCH_UNIT_LIMIT = 50;

/**
 * Rounds of the improvement search to ask for.
 *
 * The constructive plan alone can leave goods behind that fit: on a 7.5 t truck with little
 * front-axle reserve it placed 12 of 24 units, and 20 rounds placed all 24 in about a second. A
 * short list gets 30 rounds (about 6 s for 50 units); a long one the constructive plan, which
 * answers within the server's wait. The search is seeded: the same list and vehicle give the
 * same plan unless the server's time budget cuts the search, which the plan then records.
 *
 * @param units - Units in the load list.
 * @returns The rounds: {@link SEARCH_ITERATIONS} up to {@link SEARCH_UNIT_LIMIT} units, else 0.
 */
export function searchIterations(units: number): number {
  return units <= SEARCH_UNIT_LIMIT ? SEARCH_ITERATIONS : 0;
}

/** Longest plan name the server takes. */
export const PLAN_NAME_MAX = 120;

/**
 * A name for a plan from its list and vehicle, shortened to what the server takes.
 *
 * @param listName - Name of the load list.
 * @param vehicleName - Name of the vehicle.
 * @returns For example "Tour 118 – Truck 7.5 t".
 */
export function planName(listName: string, vehicleName: string): string {
  const name = [listName.trim(), vehicleName.trim()].filter(Boolean).join(" – ");
  // By code points, so that a character outside the basic plane is never cut in half.
  return Array.from(name).slice(0, PLAN_NAME_MAX).join("").trimEnd();
}

/**
 * Compute, check and store a plan. Seed 0 and the server's rule sets: the same list and vehicle
 * give the same plan again (CLAUDE.md 2.3).
 *
 * @param api - The API client.
 * @param order - Name, list, vehicle and objective.
 * @param signal - Cancels the request and the waiting.
 * @returns The stored plan, with the status the validator gave it.
 * @throws {ApiProblem} If the server refuses the request.
 * @throws {Error} If the computation fails or does not finish in time.
 */
export async function computePlan(
  api: ApiClient,
  order: PlanOrder,
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const body = {
    name: order.name.trim(),
    load_list_id: order.listId,
    vehicle_id: order.vehicleId,
    seed: 0,
    objective: order.objective,
    search_iterations: searchIterations(order.units),
  } satisfies Omit<PlanRequest, "rule_sets">;
  const data = answered(
    await api.POST("/v1/plans", {
      // `rule_sets` has a server default; the generated type marks defaulted fields as required.
      body: body as PlanRequest,
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isPlanAnswer, signal) : data;
}

/**
 * Compute a plan again from the current state of its load list (CA-07, LI-06). The placements
 * that still hold are kept; the result is a new plan, checked again, and the old one stays.
 *
 * @param api - The API client.
 * @param planId - The plan to compute again.
 * @param signal - Cancels the request and the waiting.
 * @returns The new plan.
 * @throws {ApiProblem} If the server refuses the request.
 * @throws {Error} If the computation fails or does not finish in time.
 */
export async function recomputePlan(
  api: ApiClient,
  planId: string,
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const data = answered(
    await api.POST("/v1/plans/{plan_id}/recompute", {
      params: { path: { plan_id: planId } },
      body: { mode: "incremental" },
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isPlanAnswer, signal) : data;
}

/** State of {@link useComputeAgain}. */
export interface ComputeAgain {
  /** Starts the computation; the new plan opens when it is stored. */
  run: () => void;
  /** Whether it is computing now. */
  pending: boolean;
  /** Why the last attempt failed, `null` if it did not. */
  error: Error | null;
}

/**
 * Compute a plan again from its current load list and open the new plan (CA-07, LI-06).
 *
 * @param planId - The plan on screen.
 * @returns How to start it and its state.
 */
export function useComputeAgain(planId: string): ComputeAgain {
  const { api } = useServices();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const abort = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      abort.current?.abort();
    },
    [],
  );
  const again = useMutation({
    mutationFn: () => {
      abort.current = new AbortController();
      return recomputePlan(api, planId, abort.current.signal);
    },
    // Also after a failure: a timed-out request may still have stored a plan.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["plans"] }),
    onSuccess: (plan) => {
      void navigate(`/plans/${encodeURIComponent(plan.id)}`);
    },
  });
  return {
    run: () => {
      if (!again.isPending) {
        again.mutate();
      }
    },
    pending: again.isPending,
    error: again.error,
  };
}
