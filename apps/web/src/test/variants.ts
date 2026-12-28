/**
 * A stub of the plan variants route (P2.28) for unit tests, stories and end-to-end tests. The
 * variant plans are plans the other stubs already serve, so that "Open plan" leads somewhere.
 *
 * No imports, so that Playwright can load it.
 */

/** What the variants answer of the stub is. */
export type VariantsKind = "three" | "one_vehicle" | "refused";

// The parts of the master data and of the plans the stub needs.
interface Vehicle {
  id: string;
  vehicle: { name: string };
}
interface StoredPlan {
  id: string;
  figures: unknown;
}

/**
 * The common indicators of a variant (the server computes them; these are made up).
 *
 * @param change - Values that differ from the first variant's.
 * @returns The indicators.
 */
function figures(change: Record<string, unknown>): Record<string, unknown> {
  return {
    vehicles_used: 1,
    units_loaded: 48,
    units_total: 50,
    mandatory_left: 0,
    mass_kg: 4620,
    payload_kg: 10000,
    volume_share: 0.82,
    floor_share: 0.91,
    remaining_volume_cm3: 2_400_000,
    unusable_volume_cm3: 900_000,
    remaining_weight_kg: 5380,
    axle_highest_share: 0.87,
    handling_runs: 21,
    ...change,
  };
}

/**
 * The answer of `POST /v1/variants`.
 *
 * - `three`: maximum fill and fast loading leave two optional crates in the first vehicle;
 *   fewest vehicles carries everything in two vehicles.
 * - `one_vehicle`: no further vehicle chosen: fewest vehicles is skipped; fast loading gives the
 *   same plan as maximum fill.
 * - `refused`: the check refused fast loading; maximum fill is kept.
 *
 * @param kind - Which answer.
 * @param vehicles - The fleet (two vehicles).
 * @param plans - The two stored plans the variants open.
 * @returns The answer body.
 */
export function variantsAnswer(
  kind: VariantsKind,
  vehicles: readonly Vehicle[],
  plans: readonly [StoredPlan, StoredPlan],
): unknown {
  const [first, second] = vehicles;
  const plan = (vehicle: Vehicle | undefined, stored: StoredPlan, status = "validated") => ({
    plan_id: stored.id,
    vehicle_id: vehicle?.id ?? "",
    vehicle_name: vehicle?.vehicle.name ?? "",
    status,
    figures: stored.figures,
  });
  const crates = [
    { line_id: "L5", designation: "Fittings, crate", priority: "optional", pieces: 2 },
  ];
  const maxFill = {
    kind: "max_fill",
    status: "validated",
    same_as: null,
    parameters: [
      { name: "builder", value: "best" },
      { name: "objective", value: "volume" },
    ],
    plans: [plan(first, plans[0])],
    figures: figures({}),
    left_over: crates,
    problems: [],
  };
  const fast = {
    kind: "fast_loading",
    status: "validated",
    same_as: null,
    parameters: [
      { name: "builder", value: "walls" },
      { name: "objective", value: "volume" },
    ],
    plans: [plan(first, plans[1])],
    figures: figures({ volume_share: 0.78, floor_share: 0.95, handling_runs: 9 }),
    left_over: crates,
    problems: [],
  };
  if (kind === "refused") {
    return {
      variants: [
        maxFill,
        {
          ...fast,
          status: "refused",
          parameters: [],
          plans: [],
          figures: null,
          left_over: [],
          problems: ["plan_refused"],
        },
      ],
      skipped: [{ kind: "fewest_vehicles", reason: "needs_two_vehicles" }],
    };
  }
  if (kind === "one_vehicle") {
    return {
      variants: [
        maxFill,
        { ...fast, same_as: "max_fill", plans: maxFill.plans, figures: maxFill.figures },
      ],
      skipped: [{ kind: "fewest_vehicles", reason: "needs_two_vehicles" }],
    };
  }
  return {
    variants: [
      maxFill,
      fast,
      {
        kind: "fewest_vehicles",
        status: "validated",
        same_as: null,
        parameters: [
          { name: "keep_together", value: "stop_and_group" },
          { name: "objective", value: "vehicle_count" },
        ],
        plans: [plan(first, plans[0]), plan(second, plans[1])],
        figures: figures({
          vehicles_used: 2,
          units_loaded: 50,
          mass_kg: 4790,
          payload_kg: 20000,
          volume_share: 0.43,
          floor_share: 0.5,
          remaining_volume_cm3: 21_000_000,
          unusable_volume_cm3: 1_400_000,
          remaining_weight_kg: 15210,
          axle_highest_share: 0.71,
          handling_runs: 26,
        }),
        left_over: [],
        problems: [],
      },
    ],
    skipped: [],
  };
}
