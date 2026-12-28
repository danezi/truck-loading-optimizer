/**
 * Comparing variants of one plan from the web app (CA-05, LO-03; plan step P2.28, ADR-0058).
 *
 * The server plans the list for maximum fill, fast loading and, when further vehicles are
 * offered, fewest vehicles; it has the independent validator check every variant and computes
 * the same indicators for each. The app only shows the answer: it never decides whether a
 * variant is valid and never computes an indicator itself.
 */
import type { ApiClient } from "../../api/client";
import { answered } from "../../api/problem";
import type { components } from "../../api/schema";
import { jobResult } from "../plan/queries";
import { MAX_SPLIT_VEHICLES } from "../split/split";

/** The server's comparison: the variants in their fixed order and those not computed. */
export type VariantsAnswer = components["schemas"]["VariantsOut"];

/** One variant with its stored plans and indicators. */
export type Variant = components["schemas"]["VariantOut"];

/** The kinds of variant, in the server's order. */
export type VariantKind = components["schemas"]["VariantKind"];

/** The indicators every variant carries. */
export type VariantFigures = components["schemas"]["VariantFiguresOut"];

type VariantsRequest = components["schemas"]["VariantsRequest"];
type KeepTogether = components["schemas"]["KeepTogether"];

/** What a planner asks for. */
export interface VariantsOrder {
  /** Name of the comparison; each stored plan is named after it and its variant. */
  name: string;
  /** The stored load list. */
  listId: string;
  /** The vehicle of the single-vehicle variants. */
  vehicleId: string;
  /** Further vehicles offered to the fewest-vehicles variant, in fleet order. */
  extraVehicleIds: readonly string[];
  /** What the fewest-vehicles variant keeps in one vehicle. */
  keepTogether: KeepTogether;
}

/**
 * Whether a job's result is a comparison (the result is untyped in the API schema).
 *
 * @param value - The result.
 * @returns Whether it is a variants answer.
 */
export function isVariantsAnswer(value: unknown): value is VariantsAnswer {
  return typeof value === "object" && value !== null && "variants" in value && "skipped" in value;
}

/**
 * Plan a list in several ways and compare. Seed 0, no search and the server's rule sets: the
 * same request gives the same variants again (CLAUDE.md 2.3). A slow answer comes as a job;
 * this waits for it.
 *
 * @param api - The API client.
 * @param order - Name, list, vehicles and what to keep together.
 * @param signal - Cancels the request and the waiting.
 * @returns The comparison.
 * @throws {ApiProblem} If the server refuses the request.
 * @throws {Error} If the computation fails or does not finish in time.
 */
export async function compareVariants(
  api: ApiClient,
  order: VariantsOrder,
  signal: AbortSignal,
): Promise<VariantsAnswer> {
  const body = {
    name: order.name.trim(),
    load_list_id: order.listId,
    vehicle_id: order.vehicleId,
    extra_vehicle_ids: order.extraVehicleIds
      .filter((id) => id !== order.vehicleId)
      .slice(0, MAX_SPLIT_VEHICLES - 1),
    seed: 0,
    search_iterations: 0,
    keep_together: order.keepTogether,
  } satisfies Omit<VariantsRequest, "rule_sets">;
  const data = answered(
    await api.POST("/v1/variants", {
      // `rule_sets` has a server default; the generated type marks defaulted fields as required.
      body: body as VariantsRequest,
      signal,
    }),
  );
  return "state" in data ? jobResult(api, data, isVariantsAnswer, signal) : data;
}

/** Which way is better for an indicator that gets a "best" marker. */
type Better = "higher" | "lower";

/**
 * The indicators that get a "best" marker, and which way is better. The axle row gets none:
 * every validated plan is within the limits (ADR-0058).
 */
export const BEST: Partial<Record<keyof VariantFigures, Better>> = {
  vehicles_used: "lower",
  units_loaded: "higher",
  volume_share: "higher",
  handling_runs: "lower",
};

/**
 * The variants holding the best value of an indicator. Only variants that load every mandatory
 * unit compete (specification section 6.1 puts the mandatory units first); nothing is marked
 * when fewer than two compete or all of them tie.
 *
 * @param variants - The variants of the answer.
 * @param field - The indicator.
 * @returns The kinds of the variants to mark.
 */
export function bestOf(variants: readonly Variant[], field: keyof VariantFigures): VariantKind[] {
  const better = BEST[field];
  if (better === undefined) {
    return [];
  }
  const competing = variants.filter(
    (v) => v.status !== "refused" && v.figures !== null && v.figures.mandatory_left === 0,
  );
  const values = competing.map((v) => Number(v.figures?.[field]));
  if (competing.length < 2 || values.some((value) => !Number.isFinite(value))) {
    return [];
  }
  const best = better === "higher" ? Math.max(...values) : Math.min(...values);
  if (values.every((value) => value === best)) {
    return [];
  }
  return competing.filter((_, i) => values[i] === best).map((v) => v.kind);
}
