// Data and drawing helpers shared by the three directions. Every load figure on the screens comes
// from the two sample plans (tools/design/sample_plans.py), never typed by hand.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server.browser";

import move from "./data/move.json";
import round from "./data/round.json";

export { move, round };

/** Number with thousands separators and a fixed number of decimals. */
export const num = (value, digits = 0) =>
  value.toLocaleString("en", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Markup of a Lucide icon. */
export const icon = (component, size = 18, strokeWidth = 1.75) =>
  renderToStaticMarkup(createElement(component, { size, strokeWidth, "aria-hidden": true }));

/** Size of a unit or line as text. */
export const dims = (size) => size.map((side) => num(side)).join(" × ");

/** Lines of a plan (reference, name, count, size and mass of one piece), in loading order. */
export function linesOf(plan) {
  const lines = new Map();
  for (const unit of plan.units) {
    const line = lines.get(unit.line) ?? { ...unit, count: 0, total: 0 };
    line.count += 1;
    line.total += unit.mass_kg;
    lines.set(unit.line, line);
  }
  return [...lines.values()];
}

/** Stops with their lines, piece count, mass and the stretch of floor (cm) they cover. */
export const stops = round.stops.map((stop) => {
  const units = round.units.filter((unit) => unit.stop === stop.id);
  return {
    ...stop,
    lines: linesOf(round).filter((line) => line.stop === stop.id),
    count: units.length,
    mass: units.reduce((sum, unit) => sum + unit.mass_kg, 0),
    from: Math.min(...units.map((unit) => unit.position_cm[0])),
    to: Math.max(...units.map((unit) => unit.position_cm[0] + unit.size_cm[0])),
  };
});

/** Key figures of a plan after a loading rank (all of it by default). */
export function figures(plan, rank = plan.units.length) {
  const step = plan.steps[rank - 1];
  const { payload_kg: payload } = plan.vehicle.weights;
  const volume = plan.units
    .slice(0, rank)
    .reduce((sum, unit) => sum + unit.size_cm.reduce((a, b) => a * b, 1), 0);
  return {
    mass: step.mass_kg,
    payload,
    massShare: (100 * step.mass_kg) / payload,
    fill: (100 * volume) / plan.volumes_cm3.body,
    loadedM3: volume / 1e6,
    bodyM3: plan.volumes_cm3.body / 1e6,
    cg: step.centre_of_gravity_cm,
    axles: plan.vehicle.supports.map((support) => {
      const load = step.axles_kg[`vehicle ${support.label}`];
      return {
        name: support.x_cm < 0 ? "Front axle" : "Rear axle",
        x: support.x_cm,
        load,
        max: support.max_load_kg,
        share: (100 * load) / support.max_load_kg,
      };
    }),
  };
}

/** The item of the step screens: loading rank 17 of 50. */
export const STEP = 17;
export const current = round.units[STEP - 1];
export const following = round.units[STEP];
/** Free floor at the doors, and its size as text. */
// The free space that reaches the doors and starts nearest to them.
export const floorSpace = round.free_spaces
  .filter(({ box }) => box.origin.x_cm + box.size.length_cm === round.vehicle.interior.length_cm)
  .reduce((best, space) => (space.box.origin.x_cm > best.box.origin.x_cm ? space : best));
export const floorSize = dims(
  ["length_cm", "width_cm", "height_cm"].map((side) => floorSpace.box.size[side]),
);
/** The selected item of the planner screens. */
export const picked = round.units.find((unit) => unit.id === "KE-110/1");

export const NOTICE =
  "Planning aid. A trained person must check the load and its securing before departure.";

/** What the independent validator checked for the sample round; the gaps are its one warning. */
export const CHECKS = [
  ["Everything fits", "No overlap, all goods inside the body"],
  ["Weight", `${num(figures(round).mass)} of ${num(figures(round).payload)} kg payload`],
  ...figures(round).axles.map((axle) => [axle.name, `${num(axle.load)} of ${num(axle.max)} kg`]),
  ["Stacking", "No carton or crate carries more than it can"],
  ["Unloading order", "Every stop can be unloaded without moving other goods"],
];

/** Work left to people before departure (decision support, not certification). */
export const HAND_CHECKS = [
  "Fill or lash the gaps between goods",
  "Secure the load with straps",
  "Close the curtain and the doors",
];

/** Pattern definitions for the to-scale views: one hatch per stop, so colour is not alone. */
export function patterns(style, fills, ink) {
  const marks = [
    `<path d="M-2 2l4-4M0 14L14 0M12 16l4-4" stroke="${ink}" stroke-width="1.4"/>`,
    "",
    `<circle cx="4" cy="4" r="1.5" fill="${ink}"/>`,
  ];
  const pattern = (fill, i) =>
    `<pattern id="${style}-${i + 1}" width="14" height="14" patternUnits="userSpaceOnUse"><rect width="14" height="14" fill="${fill}"/>${marks[i]}</pattern>`;
  return `<svg width="0" height="0" style="position:absolute"><defs>${fills.map(pattern).join("")}</defs></svg>`;
}

const sequenceOf = (plan, unit) => plan.stops.find((stop) => stop.id === unit.stop)?.sequence ?? 2;

const rect = (plan, style, unit, mark, x, y, width, height) =>
  `<rect class="${unit.id === mark ? "marked" : ""}" x="${x}" y="${y}" width="${width}" height="${height}" fill="url(#${style}-${sequenceOf(plan, unit)})"/>`;

/** Goods seen from the left side (x, height) as SVG rectangles; nearest goods last. */
export function sideRects(plan, style, { upTo = Infinity, mark } = {}) {
  return plan.units
    .filter((unit) => unit.rank <= upTo)
    .sort((a, b) => b.position_cm[1] - a.position_cm[1] || a.rank - b.rank)
    .map((unit) => {
      const [x, , z] = unit.position_cm;
      const [length, , height] = unit.size_cm;
      return rect(plan, style, unit, mark, x, -z - height, length, height);
    })
    .join("");
}

/** Goods seen from above (x to the right, left wall at the bottom); highest goods last. */
export function topRects(plan, style, { upTo = Infinity, mark } = {}) {
  const across = (plan.interior ?? plan.vehicle.interior).width_cm;
  return plan.units
    .filter((unit) => unit.rank <= upTo)
    .sort((a, b) => a.position_cm[2] - b.position_cm[2] || a.rank - b.rank)
    .map((unit) => {
      const [x, y] = unit.position_cm;
      const [length, width] = unit.size_cm;
      return rect(plan, style, unit, mark, x, across - y - width, length, width);
    })
    .join("");
}

/** Horizontal dimension line with ticks and its text (the length in cm by default). */
export function dimension(x0, x1, y, size, { text = num(x1 - x0), red = false } = {}) {
  return `<g class="dim ${red ? "red" : ""}"><path d="M${x0} ${y - 7}v14M${x1} ${y - 7}v14M${x0} ${y}H${x1}"/><path class="slash" d="M${x0 - 5} ${y + 5}l10-10M${x1 - 5} ${y + 5}l10-10"/><text x="${(x0 + x1) / 2}" y="${y - size * 0.4}" font-size="${size}" text-anchor="middle">${text}</text></g>`;
}

/** Curved arrow from the hovering item to its place, over the 3D stage. */
export function flight(project, unit, lift, colour, width) {
  const [x, y, z] = unit.position_cm.map((p, i) => p + unit.size_cm[i] / 2);
  const top = z + unit.size_cm[2] / 2 + 8;
  const [ax, ay] = project(x + lift[0], y, top + lift[2]);
  const [bx, by] = project(x, y, top);
  return `<svg class="over" width="100%" height="100%"><defs><marker id="tip" markerWidth="5" markerHeight="5" refX="2.5" refY="2.5" orient="auto"><path d="M0 0l5 2.5L0 5z" fill="${colour}"/></marker></defs><path d="M${ax} ${ay - 6}Q${(ax + bx) / 2} ${Math.min(ay, by) - 80} ${bx} ${by - 10}" fill="none" stroke="${colour}" stroke-width="${width}" marker-end="url(#tip)"/></svg>`;
}

/** Camera of the private move on a phone. */
export const phoneCamera = (style, zoom = 1, x = 110) =>
  style === "drawing"
    ? { from: [1370 + x, -1612, 1250], to: [x, 88, 30], span: 560 / zoom }
    : { from: [1025 + x, -1080, 720], to: [x, 88, 20], fov: 25 / zoom };
