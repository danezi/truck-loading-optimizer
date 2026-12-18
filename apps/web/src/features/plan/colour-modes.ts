/**
 * Colour modes of the 3D view (SI-04): by stop, by type of goods, by fragility, and by load
 * versus capacity. Each unit falls into one class; every class has a colour token, an icon and a
 * text, so colour never carries the meaning alone (CLAUDE.md 8c). The load-versus-capacity
 * figures come from the server (ADR-0041); this module only sorts them into bands.
 */
import {
  Ban,
  Box,
  Circle,
  CircleHelp,
  Cog,
  Gauge,
  Grid2x2,
  Layers,
  Package,
  ShieldCheck,
  ShoppingBag,
  TriangleAlert,
  Wine,
  type LucideIcon,
} from "lucide-react";

import type { components } from "../../api/schema";
import { articleOf, lineIdOf, type PlanAnswer } from "./model";
import { stopToken, type SceneToken } from "./scene/palette";
import type { Simulation } from "./steps";

type Article = components["schemas"]["Article"];

/** The colour modes; `packaging` is the natural look with the stop numbers. */
export const COLOUR_MODES = ["packaging", "stop", "type", "fragility", "capacity"] as const;

/** A colour mode. */
export type ColourMode = (typeof COLOUR_MODES)[number];

/** Types of goods, by how they are carried. */
export const GOODS_TYPES = ["box", "crate", "pallet", "round", "bag", "other"] as const;

/** Fragility classes; `unknown` when the article does not say. */
export const FRAGILITY_CLASSES = ["none", "low", "medium", "high", "unknown"] as const;

/** Bands of load versus capacity; `unknown` when the limit cannot be determined. */
export const CAPACITY_BANDS = ["light", "medium", "heavy", "over", "unknown"] as const;

/** Upper ends of the bands `light` and `medium` (share of the limit). */
export const CAPACITY_STEPS = [0.5, 0.8] as const;

/** One class of a colour mode, as the legend shows it. */
export interface ColourClass {
  /** Unique within its mode; also the translation key below `colours.<mode>.`. */
  key: string;
  /** Its colour. */
  token: SceneToken;
  /** Its icon. */
  icon: LucideIcon;
  /** Number of the stop, for the stop mode (shown as its mark). */
  stop?: number;
  /** Name of the stop, if it has one. */
  stopName?: string | null;
  /** How many units fall into it. */
  units: number;
}

/** What a colour mode gives the picture and the legend. */
export interface Colouring {
  /** The colour token of every unit, by unit id; empty for `packaging`. */
  tints: ReadonlyMap<string, SceneToken>;
  /** The classes that occur, in a fixed order. */
  legend: ColourClass[];
}

const TYPE_STYLE: Readonly<
  Record<(typeof GOODS_TYPES)[number], { token: SceneToken; icon: LucideIcon }>
> = {
  box: { token: "stop-1", icon: Package },
  crate: { token: "stop-5", icon: Grid2x2 },
  pallet: { token: "stop-2", icon: Layers },
  round: { token: "stop-3", icon: Circle },
  bag: { token: "stop-4", icon: ShoppingBag },
  other: { token: "stop-6", icon: Cog },
};

const FRAGILITY_STYLE: Readonly<
  Record<(typeof FRAGILITY_CLASSES)[number], { token: SceneToken; icon: LucideIcon }>
> = {
  none: { token: "heat-1", icon: ShieldCheck },
  low: { token: "heat-2", icon: Box },
  medium: { token: "heat-3", icon: Wine },
  high: { token: "heat-4", icon: TriangleAlert },
  unknown: { token: "stop-none", icon: CircleHelp },
};

const CAPACITY_STYLE: Readonly<
  Record<(typeof CAPACITY_BANDS)[number], { token: SceneToken; icon: LucideIcon }>
> = {
  light: { token: "heat-1", icon: ShieldCheck },
  medium: { token: "heat-2", icon: Gauge },
  heavy: { token: "heat-3", icon: TriangleAlert },
  over: { token: "heat-4", icon: Ban },
  unknown: { token: "stop-none", icon: CircleHelp },
};

/**
 * The type of goods of an article.
 *
 * @param article - The article.
 * @returns Its type.
 */
export function goodsType(article: Article): (typeof GOODS_TYPES)[number] {
  switch (article.shape.kind) {
    case "box":
      return article.packaging.type === "wooden_crate" ? "crate" : "box";
    case "pallet":
      return "pallet";
    case "cylinder":
      return "round";
    case "bag":
      return "bag";
    default:
      return "other";
  }
}

/**
 * The band of a load against its limit. A unit that carries nothing is `light` whatever its
 * limit, also when nothing may stand on it.
 *
 * @param loadN - Load on top with the dynamic factor (N).
 * @param limitN - Its limit (N), 0 for "nothing on top", or `null` when unknown.
 * @returns The band.
 */
export function capacityBand(
  loadN: number,
  limitN: number | null,
): (typeof CAPACITY_BANDS)[number] {
  if (loadN <= 0) {
    return "light";
  }
  if (limitN === null) {
    return "unknown";
  }
  const share = limitN > 0 ? loadN / limitN : Number.POSITIVE_INFINITY;
  if (share > 1) {
    return "over";
  }
  const [light, medium] = CAPACITY_STEPS;
  return share <= light ? "light" : share <= medium ? "medium" : "heavy";
}

interface Entry {
  key: string;
  token: SceneToken;
  icon: LucideIcon;
  order: number;
  stop?: number;
  stopName?: string | null;
}

/**
 * Sort the units of a plan into the classes of a colour mode.
 *
 * @param mode - The colour mode.
 * @param answer - The plan answer.
 * @param simulation - Its steps, needed for `capacity`; `null` for a refused plan.
 * @returns Colours by unit and the legend. `capacity` without steps colours nothing.
 */
export function colouring(
  mode: ColourMode,
  answer: PlanAnswer,
  simulation: Simulation | null,
): Colouring {
  if (mode === "packaging" || (mode === "capacity" && simulation === null)) {
    return { tints: new Map(), legend: [] };
  }
  const lines = new Map(answer.plan.load_list.lines.map((line) => [line.id, line]));
  const stops = new Map(answer.plan.load_list.stops.map((stop) => [stop.id, stop]));
  const capacities = new Map(simulation?.steps.map((s) => [s.box.id, s.capacity]) ?? []);
  const classify = (unitId: string): Entry => {
    const line = lines.get(lineIdOf(unitId));
    if (line === undefined) {
      throw new RangeError(`unknown unit ${unitId}`);
    }
    switch (mode) {
      case "stop": {
        const stop = line.stop_id ? stops.get(line.stop_id) : undefined;
        return stop === undefined
          ? { key: "none", token: "stop-none", icon: Package, order: Number.MAX_SAFE_INTEGER }
          : {
              key: `stop-${String(stop.sequence)}`,
              token: stopToken(stop.sequence),
              icon: Package,
              order: stop.sequence,
              stop: stop.sequence,
              stopName: stop.name ?? null,
            };
      }
      case "type": {
        const type = goodsType(articleOf(line, unitId));
        return { key: type, ...TYPE_STYLE[type], order: GOODS_TYPES.indexOf(type) };
      }
      case "fragility": {
        const fragility = articleOf(line, unitId).contents.fragility ?? "unknown";
        return {
          key: fragility,
          ...FRAGILITY_STYLE[fragility],
          order: FRAGILITY_CLASSES.indexOf(fragility),
        };
      }
      case "capacity": {
        const capacity = capacities.get(unitId) ?? null;
        const band = capacity === null ? "unknown" : capacityBand(capacity.loadN, capacity.limitN);
        return { key: band, ...CAPACITY_STYLE[band], order: CAPACITY_BANDS.indexOf(band) };
      }
    }
  };
  const tints = new Map<string, SceneToken>();
  const found = new Map<string, Entry & { units: number }>();
  for (const placement of answer.plan.placements) {
    const entry = classify(placement.unit_id);
    tints.set(placement.unit_id, entry.token);
    const known = found.get(entry.key);
    found.set(entry.key, { ...entry, units: (known?.units ?? 0) + 1 });
  }
  const legend = [...found.values()]
    .sort((a, b) => a.order - b.order)
    .map((entry): ColourClass => {
      const { key, token, icon, stop, stopName, units } = entry;
      return stop === undefined
        ? { key, token, icon, units }
        : { key, token, icon, stop, stopName: stopName ?? null, units };
    });
  return { tints, legend };
}
