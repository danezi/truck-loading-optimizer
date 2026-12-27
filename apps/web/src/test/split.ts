/**
 * A stub of the split route (P2.27) for unit tests, stories and end-to-end tests: two vehicles of
 * the fleet and the three kinds of answer. The vehicle plans are plans the other stubs already
 * serve, so that "Open plan" leads somewhere.
 *
 * No imports, so that Playwright can load it.
 */

/** The second vehicle of the fleet: a copy of the fixture's vehicle under another name. */
export const SECOND_VEHICLE = {
  id: "00000000-0000-4000-8000-000000000202",
  name: "Truck 7.5 t, no. 5",
};

/** What the split answer of the stub is. */
export type SplitKind = "validated" | "incomplete" | "refused";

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
 * The fleet with the second vehicle after the fixture's own.
 *
 * @param vehicles - The vehicles of the master-data fixture.
 * @returns The fleet.
 */
export function splitFleet<T extends Vehicle>(vehicles: readonly T[]): T[] {
  const [first] = vehicles;
  if (first === undefined) {
    return [];
  }
  return [
    ...vehicles,
    {
      ...first,
      id: SECOND_VEHICLE.id,
      vehicle: { ...first.vehicle, name: SECOND_VEHICLE.name },
    },
  ];
}

/**
 * The answer of `POST /v1/splits`.
 *
 * - `validated`: both vehicles, everything fits; the stop "Market" is delivered by both.
 * - `incomplete`: one vehicle; the two cable drums fit into no vehicle and one optional piece
 *   stays out.
 * - `refused`: the check of the split failed: no vehicle and the problem codes.
 *
 * @param kind - Which answer.
 * @param vehicles - The fleet of {@link splitFleet}.
 * @param plans - The two stored plans the vehicles open.
 * @returns The answer body.
 */
export function splitAnswer(
  kind: SplitKind,
  vehicles: readonly Vehicle[],
  plans: readonly [StoredPlan, StoredPlan],
): unknown {
  const [first, second] = vehicles;
  const used = (vehicle: Vehicle | undefined, plan: StoredPlan) => ({
    plan_id: plan.id,
    vehicle_id: vehicle?.id ?? "",
    vehicle_name: vehicle?.vehicle.name ?? "",
    status: "validated",
    figures: plan.figures,
    cost: null,
  });
  const base = {
    objective: "vehicle_count",
    keep_together: "stop_and_group",
    total_cost: null,
    budget_reached: false,
  };
  if (kind === "refused") {
    return {
      ...base,
      status: "refused",
      vehicles: [],
      unassigned: [],
      splits: [],
      mandatory_unassigned: 0,
      problems: ["unit_identity", "unit_partition"],
    };
  }
  if (kind === "incomplete") {
    const drum = (n: number) => ({
      unit_id: `L3/${String(n)}`,
      line_id: "L3",
      designation: "Cable drum",
      priority: "mandatory",
      reason: "refused_by_every_vehicle",
      engine_reason: "does_not_fit_vehicle",
      detail: null,
    });
    return {
      ...base,
      status: "incomplete",
      vehicles: [used(first, plans[0])],
      unassigned: [
        drum(1),
        drum(2),
        {
          unit_id: "L5/4",
          line_id: "L5",
          designation: "Fittings, crate",
          priority: "optional",
          reason: "left_out_of_its_block_vehicle",
          engine_reason: "no_space",
          detail: null,
        },
      ],
      splits: [],
      mandatory_unassigned: 2,
      problems: [],
    };
  }
  return {
    ...base,
    status: "validated",
    vehicles: [used(first, plans[0]), used(second, plans[1])],
    unassigned: [],
    splits: [
      { stop_id: "Market", group: null, line_id: null, vehicle_ids: vehicles.map((v) => v.id) },
    ],
    mandatory_unassigned: 0,
    problems: [],
  };
}
