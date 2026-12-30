/**
 * What the 3D vehicle is made of, worked out from the vehicle's data (SI-01).
 *
 * Everything is in the vehicle frame of the plan (CLAUDE.md section 8): cm, x from the front wall to
 * the doors, y from the left wall, z up from the cargo floor. The cargo space, its openings, the
 * zones and every axle, kingpin and coupling stand where the data say. The rest (cab, wheel size,
 * chassis) is an illustration and carries no information.
 */
import type { components } from "../../../api/schema";
import type { Vector } from "../model";

type Vehicle = components["schemas"]["Vehicle"];
type Tractor = components["schemas"]["Tractor"];
type Zone = Vehicle["zones"][number];
type Support = components["schemas"]["Support"];

/** What a part of the vehicle is made of. */
export type Finish =
  "paint" | "steel" | "floor" | "lamp" | "beam" | "zone" | "clearance" | "bulkhead";

/** Where a movable bulkhead stands (cm), as {@link vehicleParts} draws it. */
export interface StandingBulkhead {
  /** Its name on the vehicle, e.g. "B1". */
  label: string;
  /** Front face from the headboard (cm). */
  xCm: number;
  /** Extent along the length (cm). */
  thicknessCm: number;
}

/** A box-shaped part. */
export interface Part {
  /** Its material. */
  finish: Finish;
  /** Corner nearest to the front wall, the left wall and the floor (cm). */
  min: Vector;
  /** Opposite corner (cm). */
  max: Vector;
  /** Too thin to throw a shadow: it would look like a strap across the goods. */
  thin?: true;
}

/** A wheel, or a pair of twin tyres. */
export interface Wheel {
  /** Its centre (cm). */
  center: Vector;
  /** Its radius (cm). */
  radius: number;
  /** Its width (cm). */
  width: number;
}

/** A side of the cargo space. */
export type WallName = "front" | "left" | "right" | "roof" | "rear";

/** A flat piece of a wall or a door. */
export interface Panel {
  /** The side it belongs to. */
  wall: WallName;
  /** Whether it closes an opening of the vehicle. */
  door: boolean;
  /** Lowest corner (cm); one coordinate is the same in both corners. */
  min: Vector;
  /** Highest corner (cm). */
  max: Vector;
}

/** The cab: its outline from the side, and its windows. */
export interface Cab {
  /** Outline as x and z (cm). */
  outline: readonly (readonly [number, number])[];
  /** Width from the left to the right side (cm). */
  y: readonly [number, number];
  /** Windows by their four corners, in order around the edge (cm). */
  windows: readonly (readonly [Vector, Vector, Vector, Vector])[];
}

/** The whole drawing. */
export interface VehicleParts {
  /** Height of the ground, negative: below the cargo floor (cm). */
  ground: number;
  /** Chassis, floor, posts and zones. */
  parts: Part[];
  /** One entry per wheel on the ground. */
  wheels: Wheel[];
  /** Walls, roof and doors. */
  panels: Panel[];
  /** The cab, if the vehicle has one or is drawn with its tractor. */
  cab: Cab | null;
}

/** Drawn between the axles of a group when the data do not say it (cm); usual on trailers. */
export const USUAL_AXLE_SPACING_CM = 131;

// Illustration only: usual figures where the data say nothing (cm).
const DECK_CM: Readonly<Record<Vehicle["kind"], number>> = {
  van: 70,
  rigid_truck: 110,
  semi_trailer: 120,
  drawbar_trailer: 110,
  centre_axle_trailer: 100,
  swap_body: 110,
  container: 16,
};
const WHEEL = { van: { radius: 33, width: 24 }, truck: { radius: 50, width: 30 } } as const;
const TWIN_TYRES_WIDTH_CM = 56;
const FLOOR_CM = 10;

/**
 * Where the single axles of a group stand: evenly spaced around its centre.
 *
 * @param support - The axle group.
 * @returns Positions along the vehicle (cm), from front to back.
 */
export function axlePositions(support: Support): number[] {
  const count = support.axle_count;
  const spacing = support.axle_spacing_cm ?? USUAL_AXLE_SPACING_CM;
  return Array.from({ length: count }, (_, i) => support.x_cm + (i - (count - 1) / 2) * spacing);
}

// The tractor has its own origin at its front axle; the fifth wheel sits under the kingpin.
function tractorSupports(vehicle: Vehicle, tractor: Tractor | null): Support[] {
  const kingpin = vehicle.supports.find((support) => support.kind === "kingpin");
  if (tractor === null || kingpin === undefined) {
    return [];
  }
  const shift = kingpin.x_cm - tractor.fifth_wheel_x_cm;
  return tractor.supports.map((support) => ({ ...support, x_cm: support.x_cm + shift }));
}

interface Rect {
  u: readonly [number, number];
  v: readonly [number, number];
}

/**
 * Cut a wall into flat pieces around its openings.
 *
 * @param wall - Extent of the wall: along it (u) and upwards (v), in cm.
 * @param openings - Doors in the same coordinates.
 * @returns Rectangles that cover the wall once, each either door or wall.
 */
export function cutWall(wall: Rect, openings: readonly Rect[]): (Rect & { door: boolean })[] {
  const cuts = (axis: "u" | "v") => {
    const [from, to] = wall[axis];
    const inside = openings.flatMap((o) => o[axis]).filter((at) => at > from && at < to);
    return [...new Set([from, ...inside, to])].sort((a, b) => a - b);
  };
  const us = cuts("u");
  const vs = cuts("v");
  const pieces: (Rect & { door: boolean })[] = [];
  for (const [j, v1] of vs.slice(1).entries()) {
    const v0 = vs[j] ?? v1;
    for (const [i, u1] of us.slice(1).entries()) {
      const u0 = us[i] ?? u1;
      const [u, v] = [(u0 + u1) / 2, (v0 + v1) / 2];
      const door = openings.some((o) => o.u[0] < u && u < o.u[1] && o.v[0] < v && v < o.v[1]);
      const last = pieces.at(-1);
      // Neighbours of the same kind in a row become one piece: fewer seams to see.
      if (last?.door === door && last.v[0] === v0 && last.u[1] === u0) {
        last.u = [last.u[0], u1];
      } else {
        pieces.push({ u: [u0, u1], v: [v0, v1], door });
      }
    }
  }
  return pieces;
}

function panelsOf(vehicle: Vehicle): Panel[] {
  const { length_cm: length, width_cm: width, height_cm: height } = vehicle.interior;
  if (vehicle.body_type === "flatbed") {
    return [{ wall: "front", door: false, min: [0, 0, 0], max: [0, width, Math.min(height, 120)] }];
  }
  const openings = (wall: "rear" | "left" | "right"): Rect[] =>
    vehicle.openings
      .filter((opening) => opening.wall === wall)
      .map((opening) => {
        const from = opening.offset_cm;
        const sill = opening.sill_cm;
        return {
          u: [from, from + opening.width_cm],
          v: [sill, sill + opening.height_cm],
        };
      });
  const side = (wall: "left" | "right", y: number) =>
    cutWall({ u: [0, length], v: [0, height] }, openings(wall)).map(({ u, v, door }): Panel => ({
      wall,
      door,
      min: [u[0], y, v[0]],
      max: [u[1], y, v[1]],
    }));
  return [
    { wall: "front", door: false, min: [0, 0, 0], max: [0, width, height] },
    { wall: "roof", door: false, min: [0, 0, height], max: [length, width, height] },
    ...side("left", 0),
    ...side("right", width),
    ...cutWall({ u: [0, width], v: [0, height] }, openings("rear")).map(
      ({ u, v, door }): Panel => ({
        wall: "rear",
        door,
        min: [length, u[0], v[0]],
        max: [length, u[1], v[1]],
      }),
    ),
  ];
}

function mirrored(
  width: number,
  finish: Finish,
  [x0, x1]: readonly [number, number],
  [y0, y1]: readonly [number, number],
  [z0, z1]: readonly [number, number],
): Part[] {
  return [
    { finish, min: [x0, y0, z0], max: [x1, y1, z1] },
    { finish, min: [x0, width - y1, z0], max: [x1, width - y0, z1] },
  ];
}

function bodyParts(vehicle: Vehicle): Part[] {
  const { length_cm: length, width_cm: width, height_cm: height } = vehicle.interior;
  const floor: Part = { finish: "floor", min: [0, 0, -FLOOR_CM], max: [length, width, -0.2] };
  if (vehicle.body_type === "flatbed") {
    return [floor];
  }
  const post = vehicle.kind === "van" ? 4 : 6;
  const upright = [-FLOOR_CM, height] as const;
  const roof = [height, height + post] as const;
  const finish = vehicle.kind === "container" ? "steel" : "paint";
  const frame: Part[] = [
    ...mirrored(width, finish, [0, post], [-post, 0], upright),
    ...mirrored(width, finish, [length - post, length], [-post, 0], upright),
    ...mirrored(width, finish, [0, length], [-post, 0], roof),
    { finish, min: [length - post, 0, height], max: [length, width, height + post] },
    { finish, min: [0, 0, height], max: [post, width, height + post] },
  ];
  return [floor, ...frame.map((part): Part => ({ ...part, thin: true }))];
}

// Forbidden zones that are bodies. The others are air that has to stay free, e.g. in front of a
// refrigeration unit: they are see-through and never hide the load.
const BODIES: readonly Zone["kind"][] = [
  "wheel_arch",
  "refrigeration_unit",
  "bulkhead",
  "movable_bulkhead",
];

// What the load may not touch (FL-07). Nothing is drawn for zones that only have limits.
function zoneParts(vehicle: Vehicle): Part[] {
  return vehicle.zones
    .filter((zone) => zone.forbidden)
    .map(({ kind, region: { origin, size } }) => ({
      finish: BODIES.includes(kind) ? "zone" : "clearance",
      min: [origin.x_cm, origin.y_cm, origin.z_cm],
      max: [
        origin.x_cm + size.length_cm,
        origin.y_cm + size.width_cm,
        origin.z_cm + size.height_cm,
      ],
    }));
}

function truckCab(front: number, rearLimit: number, width: number, ground: number): Cab {
  const rear = Math.min(rearLimit, front + 84);
  const nose = Math.min(front - 112, rear - 150);
  const low = ground + 42;
  const top = ground + 315;
  const x = (value: number) => Math.min(value, rear);
  const screen = [
    [nose + 8, ground + 206],
    [nose + 40, top - 14],
  ] as const;
  return {
    y: [0, width],
    outline: [
      [rear, low + 30],
      [rear, top - 18],
      [Math.max(rear - 42, nose + 60), top],
      screen[1],
      screen[0],
      [nose, ground + 170],
      [nose, low - 8],
      [front - 66, low - 8],
      [front - 60, low + 22],
      [front - 38, low + 46],
      [x(front + 38), low + 46],
      [x(front + 60), low + 30],
    ],
    windows: [
      ...sideWindows(
        [
          [nose + 44, ground + 200],
          [nose + 54, ground + 276],
          [nose + 124, ground + 276],
          [nose + 124, ground + 200],
        ],
        width,
      ),
      windscreen(screen, width),
    ],
  };
}

function vanCab(front: number, interior: Vehicle["interior"], ground: number): Cab {
  const { width_cm: width, height_cm: height } = interior;
  const nose = front - 85;
  const x = (value: number) => Math.min(value, -8);
  const screen = [
    [nose + 94, ground + 162],
    [Math.max(-70, nose + 130), height - 2],
  ] as const;
  return {
    y: [0, width],
    outline: [
      [-8, ground + 36],
      [-8, height + 2],
      screen[1],
      screen[0],
      [nose + 17, ground + 136],
      [nose, ground + 104],
      [nose, ground + 44],
      [front - 44, ground + 36],
      [front - 40, ground + 64],
      [front - 18, ground + 82],
      [x(front + 18), ground + 82],
      [x(front + 40), ground + 64],
      [x(front + 44), ground + 36],
    ],
    windows: [
      ...sideWindows(
        [
          [nose + 112, ground + 156],
          [Math.max(-66, nose + 142), height - 24],
          [-20, height - 24],
          [-20, ground + 156],
        ],
        width,
      ),
      windscreen(screen, width),
    ],
  };
}

type Point = readonly [number, number];

// The same window on both sides, just outside the cab.
function sideWindows([a, b, c, d]: readonly [Point, Point, Point, Point], width: number) {
  const at = ([x, z]: Point, y: number): Vector => [x, y, z];
  return [
    [at(a, -1), at(b, -1), at(c, -1), at(d, -1)],
    [at(d, width + 1), at(c, width + 1), at(b, width + 1), at(a, width + 1)],
  ] as const;
}

function windscreen(
  [low, high]: readonly [Point, Point],
  width: number,
): readonly [Vector, Vector, Vector, Vector] {
  const along = (share: number, y: number): Vector => [
    low[0] + (high[0] - low[0]) * share - 1.4,
    y,
    low[1] + (high[1] - low[1]) * share + 0.8,
  ];
  return [along(0.1, 14), along(0.92, 18), along(0.92, width - 18), along(0.1, width - 14)];
}

interface Frame {
  ground: number;
  width: number;
  length: number;
}

// Frame rails, side guards between the axles, and the rear bumper with its lamps.
function chassis(frame: Frame, from: number, axles: readonly number[], radius: number): Part[] {
  const { ground, width, length } = frame;
  const rails = mirrored(
    width,
    "steel",
    [from, length - 8],
    [width * 0.3, width * 0.36],
    [-FLOOR_CM - 22, -FLOOR_CM],
  );
  const guards = axles.slice(1).flatMap((axle, i) => {
    const gap = [(axles[i] ?? axle) + radius + 24, axle - radius - 16] as const;
    return gap[1] - gap[0] < 60
      ? []
      : [0, 26].flatMap((up) =>
          mirrored(width, "steel", gap, [2, 5], [ground + 40 + up, ground + 52 + up]),
        );
  });
  return [
    ...rails,
    ...guards,
    // The bumper hangs on two brackets under the rails.
    ...mirrored(
      width,
      "steel",
      [length - 14, length - 6],
      [width * 0.3, width * 0.36],
      [ground + 36, -FLOOR_CM - 22],
    ),
    {
      finish: "steel",
      min: [length - 6, 6, ground + 36],
      max: [length + 2, width - 6, ground + 50],
    },
    ...mirrored(width, "lamp", [length - 2, length + 4], [10, 34], [ground + 54, ground + 66]),
  ];
}

function wheelsOf(
  supports: readonly Support[],
  frame: Frame,
  track: number | null,
  size: { radius: number; width: number },
): Wheel[] {
  return supports
    .filter((support) => support.kind === "axle_group")
    .flatMap((support) => {
      const width = support.twin_tyres === true ? TWIN_TYRES_WIDTH_CM : size.width;
      const inset = track === null ? width / 2 - 4 : (frame.width - track) / 2;
      return axlePositions(support).flatMap((x) =>
        [inset, frame.width - inset].map((y): Wheel => ({
          center: [x, y, frame.ground + size.radius],
          radius: size.radius,
          width,
        })),
      );
    });
}

// A movable bulkhead set by the loader: a solid wall across the whole cargo space (ADR-0062).
function bulkheadParts(vehicle: Vehicle, bulkheads: readonly StandingBulkhead[]): Part[] {
  const { width_cm: width, height_cm: height } = vehicle.interior;
  return bulkheads.map(({ xCm, thicknessCm }) => ({
    finish: "bulkhead",
    min: [xCm, 0, 0],
    max: [xCm + thicknessCm, width, height],
  }));
}

/**
 * Work out the drawing of a vehicle.
 *
 * @param vehicle - The load carrier of the plan.
 * @param tractor - Its tractor, for a semi-trailer combination, or `null`.
 * @param bulkheads - The movable bulkheads standing in the cargo space (TE-02); none by default.
 * @returns Its parts in the vehicle frame (cm).
 */
export function vehicleParts(
  vehicle: Vehicle,
  tractor: Tractor | null,
  bulkheads: readonly StandingBulkhead[] = [],
): VehicleParts {
  const { length_cm: length, width_cm: width } = vehicle.interior;
  const deck = vehicle.floor.floor_height_above_ground_cm ?? DECK_CM[vehicle.kind];
  const ground = -deck;
  const frame: Frame = { ground, width, length };
  const own = vehicle.supports;
  const pulled = tractorSupports(vehicle, tractor);
  const groups = [...pulled, ...own].filter((support) => support.kind === "axle_group");
  const usual = vehicle.kind === "van" ? WHEEL.van : WHEEL.truck;
  // A low floor has small wheels: they never stick out of it.
  const size = { ...usual, radius: Math.max(12, Math.min(usual.radius, (deck - 4) / 2)) };
  const axles = own.filter((s) => s.kind === "axle_group").flatMap(axlePositions);
  const front = groups[0]?.x_cm ?? 0;
  const parts = [
    ...bodyParts(vehicle),
    ...zoneParts(vehicle),
    ...bulkheadParts(vehicle, bulkheads),
  ];
  let cab: Cab | null = null;
  switch (vehicle.kind) {
    case "van":
      cab = vanCab(front, vehicle.interior, ground);
      parts.push(
        ...mirrored(width, "paint", [0, length], [-2, 0], [ground + 34, -FLOOR_CM]),
        {
          finish: "steel",
          min: [length, 8, ground + 34],
          max: [length + 8, width - 8, ground + 52],
        },
        ...mirrored(width, "lamp", [length, length + 2], [-3, 5], [20, 62]),
        ...headlights(front - 85, width, ground + 84),
      );
      break;
    case "rigid_truck": {
      cab = truckCab(front, -18, width, ground);
      parts.push(
        ...chassis(frame, front - 60, axles, size.radius),
        ...headlights(front - 112, width, ground + 62),
        ...mirrors(front - 84, width, ground),
      );
      break;
    }
    case "semi_trailer": {
      const kingpin = own.find((support) => support.kind === "kingpin")?.x_cm ?? 0;
      parts.push(...chassis(frame, 20, axles, size.radius), {
        finish: "steel",
        min: [kingpin - 5, width / 2 - 5, -FLOOR_CM - 12],
        max: [kingpin + 5, width / 2 + 5, -FLOOR_CM],
      });
      if (pulled.length > 0) {
        const last = Math.max(...pulled.flatMap(axlePositions));
        cab = truckCab(front, -40, width, ground);
        parts.push(
          ...mirrored(
            width,
            "steel",
            [front - 60, last + 60],
            [width * 0.32, width * 0.38],
            [ground + 62, ground + 84],
          ),
          ...headlights(front - 112, width, ground + 62),
          ...mirrors(front - 84, width, ground),
        );
      } else {
        // Without a tractor the trailer stands on its legs.
        const leg = Math.min(kingpin + 230, (axles[0] ?? length) - 130);
        parts.push(
          ...mirrored(width, "steel", [leg, leg + 14], [40, 54], [ground + 4, -FLOOR_CM]),
          ...mirrored(width, "steel", [leg - 8, leg + 22], [34, 60], [ground, ground + 4]),
        );
      }
      break;
    }
    case "drawbar_trailer":
    case "centre_axle_trailer": {
      const coupling = own.find((support) => support.kind === "drawbar_coupling")?.x_cm;
      parts.push(...chassis(frame, 0, axles, size.radius));
      if (coupling !== undefined && coupling < 0) {
        parts.push({
          finish: "steel",
          min: [coupling, width / 2 - 8, ground + 52],
          max: [40, width / 2 + 8, ground + 68],
        });
      }
      break;
    }
    case "swap_body":
      for (const x of [60, length - 74]) {
        parts.push(...mirrored(width, "steel", [x, x + 14], [6, 20], [ground, -FLOOR_CM]));
      }
      break;
    case "container":
      for (const x of [0, length - 18]) {
        parts.push(...mirrored(width, "steel", [x, x + 18], [-6, 12], [ground, -FLOOR_CM]));
      }
  }
  return {
    ground,
    parts: parts.flatMap((part) => belowCargo(part, vehicle.interior, ground)),
    panels: panelsOf(vehicle),
    cab,
    wheels: wheelsOf([...pulled, ...own], frame, vehicle.track_width_cm ?? null, size),
  };
}

// The illustration never reaches into the cargo space. Under a low floor its parts become flatter,
// or there is no room for them at all.
function belowCargo(
  part: Part,
  { length_cm: length, width_cm: width }: Vehicle["interior"],
  ground: number,
): Part[] {
  const { finish, min, max, thin } = part;
  // The frame stands around the cargo space; floor and zones come from the data.
  if (thin === true || ["floor", "zone", "clearance", "bulkhead"].includes(finish)) {
    return [part];
  }
  const under = min[0] < length && max[0] > 0 && min[1] < width && max[1] > 0;
  const bottom = Math.max(min[2], ground);
  const top = under ? Math.min(max[2], -FLOOR_CM) : max[2];
  return min[0] < max[0] && min[1] < max[1] && bottom < top
    ? [{ ...part, min: [min[0], min[1], bottom], max: [max[0], max[1], top] }]
    : [];
}

function headlights(nose: number, width: number, z: number): Part[] {
  return mirrored(width, "beam", [nose - 3, nose + 2], [14, 44], [z, z + 14]);
}

function mirrors(x: number, width: number, ground: number): Part[] {
  return mirrored(width, "steel", [x - 8, x + 2], [-20, -8], [ground + 205, ground + 268]);
}

/**
 * Whether the distance between the axles of a group is unknown and drawn as usual: the screen says
 * so (CLAUDE.md 2.5).
 *
 * @param vehicle - The load carrier.
 * @param tractor - Its tractor, or `null`.
 * @returns `true` if at least one distance is assumed.
 */
export function hasUnknownSpacing(vehicle: Vehicle, tractor: Tractor | null): boolean {
  return [...vehicle.supports, ...tractorSupports(vehicle, tractor)].some(
    (support) => support.axle_count > 1 && support.axle_spacing_cm === null,
  );
}

/**
 * The space a drawing takes up.
 *
 * @param drawing - The parts of the vehicle.
 * @returns Lowest and highest corner (cm).
 */
export function boundsOf(drawing: VehicleParts): { min: Vector; max: Vector } {
  const points: Vector[] = [
    ...drawing.parts.flatMap(({ min, max }) => [min, max]),
    ...drawing.panels.flatMap(({ min, max }) => [min, max]),
    ...drawing.wheels.map(({ center: [x, y], radius }): Vector => [x - radius, y, drawing.ground]),
    ...(drawing.cab?.outline ?? []).map(([x, z]): Vector => [x, 0, z]),
  ];
  const along = (axis: 0 | 1 | 2) => points.map((point) => point[axis]);
  return {
    min: [Math.min(...along(0)), Math.min(...along(1)), Math.min(...along(2))],
    max: [Math.max(...along(0)), Math.max(...along(1)), Math.max(...along(2))],
  };
}
