/**
 * A trailer with any number of units, for the speed of the 3D scene (NF-03). Nobody could load it
 * like this: only the number of units and the variety of surfaces count.
 *
 * Shared by the unit tests and scripts/bench-scene.ts: no imports but types, so that Node loads it.
 */
import type { PlanAnswer } from "../features/plan/model";

const [ACROSS, HIGH] = [5, 4];
const [LENGTH, WIDTH, HEIGHT] = [1360, 245, 270];
const LINES = 10;

// The plan with `count` units of ten lines in a semi-trailer with three axles.
export function fullTrailer(plan: PlanAnswer, count: number): PlanAnswer {
  const answer = structuredClone(plan);
  const { vehicle, load_list: list } = answer.plan;
  vehicle.kind = "semi_trailer";
  vehicle.name = "Trailer";
  vehicle.interior = { length_cm: LENGTH, width_cm: WIDTH, height_cm: HEIGHT };
  const [first, second] = vehicle.supports;
  if (first === undefined || second === undefined) {
    throw new Error("the fixture needs two supports");
  }
  vehicle.supports = [
    { ...first, kind: "kingpin", label: "kingpin", x_cm: 120 },
    { ...second, label: "axles", x_cm: 890, axle_count: 3, axle_spacing_cm: 131 },
  ];
  const rows = Math.ceil(count / (ACROSS * HIGH));
  const size = {
    length_cm: LENGTH / rows,
    width_cm: WIDTH / ACROSS,
    height_cm: HEIGHT / HIGH - 5,
  };
  const known = list.lines;
  list.lines = Array.from({ length: LINES }, (_, i) => {
    const line = structuredClone(known[i % known.length]);
    if (line === undefined) {
      throw new Error("the fixture needs lines");
    }
    line.id = line.article.reference = `LINE-${String(i)}`;
    line.quantity = Math.ceil(count / LINES);
    const { shape } = line.article;
    if (shape.kind === "pallet" || shape.kind === "box") {
      shape.size = size;
    }
    return line;
  });
  answer.plan.placements = Array.from({ length: count }, (_, i) => {
    const line = Math.floor((i * LINES) / count);
    return {
      unit_id: `LINE-${String(line)}/${String((i % Math.ceil(count / LINES)) + 1)}`,
      position: {
        x_cm: Math.floor(i / (ACROSS * HIGH)) * size.length_cm,
        y_cm: (Math.floor(i / HIGH) % ACROSS) * size.width_cm,
        z_cm: (i % HIGH) * size.height_cm,
      },
      rotation: "+L+W+H",
      loading_rank: i + 1,
      supported_by: [],
      received_load_n: null,
    };
  });
  // Each unit stands on the one below it in its stack.
  answer.instructions = {
    voids_checked: true,
    max_gap_cm: 15,
    bulkheads: [],
    straps: [],
    locking_bars: [],
    steps: answer.plan.placements.map((p) => ({
      rank: p.loading_rank,
      unit_id: p.unit_id,
      on_floor: p.position.z_cm === 0,
      support: p.position.z_cm === 0 ? [] : [p.loading_rank - 1],
      neighbours: [],
      walls: [],
      equipment: [],
      locking_bars: [],
      estimated: false,
      hints: [],
      later_hints: [],
      findings: [],
      ways_in: ["rear"],
      // Figures of a test only: the server computes them (ADR-0041).
      load: {
        mass_kg: p.loading_rank * 400,
        centre_of_gravity: { x_cm: p.position.x_cm / 2, y_cm: 122, z_cm: 60 },
        axles: answer.figures.axles.map((axle) => ({ ...axle, lowest_kg: axle.load_kg * 0.9 })),
      },
      capacity: {
        load_n: 0,
        limit_n: 5000,
        nothing_on_top: false,
        dynamic_factor: 1.8,
        load_kg: 0,
        limit_kg: 5000 / (1.8 * 9.80665),
      },
    })),
  };
  answer.figures.units_loaded = answer.figures.units_total = count;
  return answer;
}
