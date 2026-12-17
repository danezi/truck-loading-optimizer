/**
 * Goods as the forms edit them: an article of the master data or the goods of one load list line
 * (MA-01, LI-01).
 *
 * The forms show the common part of an article. Everything they do not show (dangerous goods,
 * lashing points, temperature range, ...) is carried along unchanged in `rest`.
 */
import { z } from "../../lib/zod";

import type { components } from "../../api/schema";
import {
  numberValue,
  optionalNumber,
  optionalText,
  requiredNumber,
  requiredText,
  type NumberRules,
  type NumberValue,
} from "../../lib/fields";
import type { UnitSystem } from "../../lib/units";

type Schemas = components["schemas"];
/** An article as the API stores it. */
export type Article = Schemas["Article"];
/** Shape and size of a load unit. */
export type Shape = Article["shape"];
/** Kind of load unit. */
export type ShapeKind = Shape["kind"];
/** Where a value comes from. */
export type DataSource = Schemas["DataSource"];

/** The kinds of load unit, in the order of the form. */
export const SHAPE_KINDS = [
  "box",
  "pallet",
  "cylinder",
  "long_goods",
  "bag",
  "ibc",
  "machine",
  "roll_cage",
] as const satisfies readonly ShapeKind[];

/** Directions of a cylinder's axis. */
export const AXES = [
  "any",
  "vertical",
  "horizontal",
  "longitudinal",
  "transverse",
] as const satisfies readonly Schemas["CylinderAxis"][];

/** The pallet types. */
export const PALLET_TYPES = [
  "eur",
  "industrial",
  "half",
  "custom",
] as const satisfies readonly Schemas["PalletType"][];

/** Sources of a value. */
export const SOURCES = [
  "declared",
  "measured",
  "estimated",
] as const satisfies readonly DataSource[];

/** What goods contain. */
export const CATEGORIES = [
  "general",
  "glass",
  "liquid",
  "electronics",
  "food",
  "animal_feed",
  "pharmaceutical",
  "chemical",
  "heavy_metal",
  "textile",
  "furniture",
] as const satisfies readonly Schemas["ContentCategory"][];

/** How easily goods break; `unknown` is treated with care (DM-03). */
export const FRAGILITIES = ["unknown", "none", "low", "medium", "high"] as const;

/** Kinds of packaging. */
export const PACKAGINGS = [
  "unknown",
  "none",
  "single_wall_carton",
  "double_wall_carton",
  "triple_wall_carton",
  "wooden_crate",
  "plastic_container",
  "drum",
  "film",
  "other",
] as const satisfies readonly Schemas["PackagingType"][];

/** Whether something may stand on the goods. */
export const ON_TOP = ["unstated", "nothing", "allowed"] as const;

// Length and width of the standard pallets (cm), as in the domain model (PalletType.base_cm).
const PALLET_BASE = {
  eur: [120, 80],
  industrial: [120, 100],
  half: [80, 60],
  custom: null,
} as const;

/** The sides of a box as far as they are known (cm). */
export interface Sides {
  /** Length. */
  length: number | null;
  /** Width. */
  width: number | null;
  /** Height. */
  height: number | null;
}

/** Goods, possibly with gaps: a missing size blocks, a missing mass is estimated (DM-01, DM-02). */
export interface Goods {
  /** Name. */
  designation: string;
  /** Article number, or `null`. */
  reference: string | null;
  /** Shape with its size, or `null` while a side is missing. */
  shape: Shape | null;
  /** The sides that are known when `shape` is `null`. */
  sides: Sides;
  /** Mass of one piece, at its highest when it is estimated (kg), or `null`. */
  massKg: number | null;
  /** Lowest mass of an estimate (kg), or `null`. */
  massLowKg: number | null;
  /** Where the mass comes from. */
  massSource: DataSource;
  /** Where the size comes from. */
  sizeSource: DataSource;
  /** Everything else of the article. */
  rest: Omit<
    Article,
    | "designation"
    | "reference"
    | "shape"
    | "gross_mass_kg"
    | "mass_low_kg"
    | "mass_source"
    | "dimensions_source"
  >;
}

/** No side known. */
export const NO_SIDES: Sides = { length: null, width: null, height: null };

/**
 * New goods without any data.
 *
 * @returns Empty goods with the server's defaults.
 */
export function emptyGoods(): Goods {
  return {
    designation: "",
    reference: null,
    shape: null,
    sides: NO_SIDES,
    massKg: null,
    massLowKg: null,
    massSource: "declared",
    sizeSource: "declared",
    rest: {
      contents: { categories: [], emits_odour: false, odour_sensitive: false, soiling: false },
      orientation: { this_side_up: false },
      packaging: { type: "unknown" },
      stacking: {},
      handling_points: [],
      lashing_points: [],
      photos: [],
    },
  };
}

/**
 * Take an article apart.
 *
 * @param article - The stored article.
 * @returns The goods.
 */
export function goodsOf(article: Article): Goods {
  const {
    designation,
    reference,
    shape,
    gross_mass_kg,
    mass_low_kg,
    mass_source,
    dimensions_source,
    ...rest
  } = article;
  return {
    designation,
    reference,
    shape,
    sides: NO_SIDES,
    massKg: gross_mass_kg,
    massLowKg: mass_low_kg ?? null,
    massSource: mass_source,
    sizeSource: dimensions_source,
    rest,
  };
}

/** What the server estimated for a missing mass. */
export interface MassEstimate {
  /** Lowest mass (kg). */
  lowKg: number | null;
  /** Highest mass (kg), the one to plan with. */
  highKg: number;
}

/**
 * Put an article together.
 *
 * @param goods - The goods.
 * @param fallbackReference - Reference when there is none, e.g. the line's id.
 * @param estimate - The server's estimate when the mass is missing.
 * @returns The article, or `null` while size or mass are missing.
 */
export function articleOf(
  goods: Goods,
  fallbackReference: string,
  estimate?: MassEstimate,
): Article | null {
  const { shape, massKg } = goods;
  const mass = massKg ?? estimate?.highKg;
  if (shape === null || mass === undefined) {
    return null;
  }
  return {
    ...goods.rest,
    designation: goods.designation,
    reference: goods.reference ?? fallbackReference,
    shape,
    gross_mass_kg: mass,
    mass_low_kg: massKg === null ? (estimate?.lowKg ?? null) : goods.massLowKg,
    mass_source: massKg === null ? "estimated" : goods.massSource,
    dimensions_source: goods.sizeSource,
  };
}

/**
 * Size of the goods as a box, like the server's `bounding_box`.
 *
 * @param goods - The goods.
 * @returns The sides in cm; a missing one is `null`.
 */
export function sidesOf(goods: Goods): Sides {
  const { shape, sides } = goods;
  if (shape === null) {
    return sides;
  }
  if (shape.kind === "cylinder") {
    const { diameter_cm: d, length_cm: l } = shape;
    return shape.axis === "vertical"
      ? { length: d, width: d, height: l }
      : { length: l, width: d, height: d };
  }
  const { length_cm, width_cm, height_cm } = shape.size;
  return { length: length_cm, width: width_cm, height: height_cm };
}

/** Values of the goods form. */
export interface GoodsValues {
  /** Name. */
  designation: string;
  /** Article number. */
  reference: string;
  /** Kind of load unit. */
  shape: ShapeKind;
  /** Length of the box or of the cylinder. */
  length: NumberValue;
  /** Width. */
  width: NumberValue;
  /** Height. */
  height: NumberValue;
  /** Diameter of a cylinder. */
  diameter: NumberValue;
  /** Axis of a cylinder. */
  axis: (typeof AXES)[number];
  /** Pallet type. */
  palletType: (typeof PALLET_TYPES)[number];
  /** Length of a custom pallet base. */
  baseLength: NumberValue;
  /** Width of a custom pallet base. */
  baseWidth: NumberValue;
  /** Mass of one piece. */
  mass: NumberValue;
  /** Where the mass comes from. */
  massSource: DataSource;
  /** Where the size comes from. */
  sizeSource: DataSource;
  /** What is inside. */
  categories: readonly (typeof CATEGORIES)[number][];
  /** How easily it breaks. */
  fragility: (typeof FRAGILITIES)[number];
  /** Packaging. */
  packaging: (typeof PACKAGINGS)[number];
  /** Must stay upright. */
  upright: boolean;
  /** Whether something may stand on it. */
  onTop: (typeof ON_TOP)[number];
  /** The most that may rest on it, when something may. */
  maxOnTop: NumberValue;
}

function onTopOf(stacking: Article["stacking"]): GoodsValues["onTop"] {
  const { nothing_on_top, max_load_on_top_kg, max_levels } = stacking;
  if (nothing_on_top === true || max_load_on_top_kg === 0 || max_levels === 1) {
    return "nothing";
  }
  return nothing_on_top === false || typeof max_load_on_top_kg === "number"
    ? "allowed"
    : "unstated";
}

/**
 * Fill the form.
 *
 * @param goods - The goods.
 * @param system - Unit system of the screen.
 * @param locale - Language of the screen.
 * @returns The form's values.
 */
export function goodsValues(goods: Goods, system: UnitSystem, locale: string): GoodsValues {
  const { shape, rest } = goods;
  const length = (cm: number | null | undefined) => numberValue(cm, "length", system, locale);
  const mass = (kg: number | null | undefined) => numberValue(kg, "mass", system, locale);
  const cylinder = shape?.kind === "cylinder" ? shape : null;
  const pallet = shape?.kind === "pallet" ? shape : null;
  const sides = cylinder ? { ...NO_SIDES, length: cylinder.length_cm } : sidesOf(goods);
  return {
    designation: goods.designation,
    reference: goods.reference ?? "",
    shape: shape?.kind ?? "box",
    length: length(sides.length),
    width: length(sides.width),
    height: length(sides.height),
    diameter: length(cylinder?.diameter_cm),
    axis: cylinder?.axis ?? "any",
    palletType: pallet?.pallet_type ?? "eur",
    baseLength: length(pallet?.base_length_cm),
    baseWidth: length(pallet?.base_width_cm),
    mass: mass(goods.massKg),
    massSource: goods.massSource,
    sizeSource: goods.sizeSource,
    categories: rest.contents.categories,
    fragility: rest.contents.fragility ?? "unknown",
    packaging: rest.packaging.type,
    upright: rest.orientation.this_side_up,
    onTop: onTopOf(rest.stacking),
    maxOnTop: mass(rest.stacking.max_load_on_top_kg),
  };
}

/** How strict the goods form is. */
export interface GoodsRules {
  /** Unit system of the screen. */
  system: UnitSystem;
  /** A line of a list: reference, mass and the sides of a box may be missing for now. */
  draft: boolean;
  /** The goods before editing; what the form does not show is taken from here. */
  base: Goods;
}

const ignored = z.custom<NumberValue>().transform((): number | null => null);

/**
 * The schema for the form's present choices: a cylinder needs a diameter, a box does not.
 *
 * @param values - The form's values.
 * @param rules - Units, strictness and the goods before editing.
 * @returns A schema from the values to the goods.
 */
export function goodsSchema(values: GoodsValues, rules: GoodsRules) {
  const { system, draft, base } = rules;
  const { shape } = values;
  const size: NumberRules = { measure: "length", system, above: 0 };
  const mass: NumberRules = { measure: "mass", system, above: 0 };
  const round = shape === "cylinder";
  const custom = shape === "pallet" && values.palletType === "custom";
  const side = draft && shape === "box" ? optionalNumber(size) : requiredNumber(size);
  return z
    .object({
      designation: requiredText,
      reference: draft ? optionalText() : requiredText,
      length: side,
      width: round ? ignored : side,
      height: round ? ignored : side,
      diameter: round ? requiredNumber(size) : ignored,
      baseLength: custom ? requiredNumber(size) : ignored,
      baseWidth: custom ? requiredNumber(size) : ignored,
      // The server estimates a missing mass for boxes; a cylinder fills its box only partly.
      mass: draft && !round ? optionalNumber(mass) : requiredNumber(mass),
      maxOnTop: values.onTop === "allowed" ? optionalNumber(mass) : ignored,
    })
    .transform((read, context): Goods => {
      const sized = shapeOf(values, read, base.shape);
      const orientation = orientationOf(base.rest.orientation, values.upright);
      if (orientation === null) {
        context.addIssue({ code: "custom", message: "upright", path: ["upright"] });
      }
      const sameMass = read.mass === base.massKg && values.massSource === base.massSource;
      const band = sameMass ? base.massLowKg : null;
      // The server estimates a line again when what its estimate was made from has changed.
      const outdated = draft && !round && band !== null && !sameBasis(base, sized, values);
      return {
        designation: read.designation,
        reference: read.reference,
        ...sized,
        massKg: outdated ? null : read.mass,
        massLowKg: outdated ? null : band,
        massSource: values.massSource,
        sizeSource: values.sizeSource,
        rest: {
          ...base.rest,
          contents: {
            ...base.rest.contents,
            categories: [...values.categories],
            fragility: values.fragility === "unknown" ? null : values.fragility,
          },
          packaging:
            values.packaging === base.rest.packaging.type
              ? base.rest.packaging
              : { type: values.packaging }, // strength values of another carton do not apply
          orientation: orientation ?? base.rest.orientation,
          stacking: stackingOf(base.rest.stacking, values.onTop, read.maxOnTop),
        },
      };
    });
}

type ReadSizes = Readonly<
  Record<"length" | "width" | "height" | "diameter" | "baseLength" | "baseWidth", number | null>
>;

function shapeOf(
  values: GoodsValues,
  read: ReadSizes,
  before: Shape | null,
): Pick<Goods, "shape" | "sides"> {
  const { length, width, height, diameter } = read;
  if (values.shape === "cylinder" && length !== null && diameter !== null) {
    return {
      shape: { kind: "cylinder", length_cm: length, diameter_cm: diameter, axis: values.axis },
      sides: NO_SIDES,
    };
  }
  if (length === null || width === null || height === null) {
    return { shape: null, sides: { length, width, height } };
  }
  const size = { length_cm: length, width_cm: width, height_cm: height };
  return { shape: boxedShape(values, read, size, before), sides: NO_SIDES };
}

// Fill level, supports, brakes and fork entry of the same kind stay as they were.
function boxedShape(
  values: GoodsValues,
  read: ReadSizes,
  size: Schemas["Dimensions"],
  before: Shape | null,
): Shape {
  const { shape: kind, palletType } = values;
  switch (kind) {
    case "pallet": {
      const old = before?.kind === "pallet" && before.pallet_type === palletType ? before : {};
      const custom = palletType === "custom";
      return {
        ...old,
        kind,
        pallet_type: palletType,
        size,
        base_length_cm: custom ? read.baseLength : null,
        base_width_cm: custom ? read.baseWidth : null,
      };
    }
    case "bag":
      return { big_bag: before?.kind === "bag" && before.big_bag, kind, size };
    case "long_goods":
      return before?.kind === kind ? { ...before, size } : { kind, size };
    case "ibc":
      return before?.kind === kind ? { ...before, size } : { kind, size };
    case "roll_cage":
      return before?.kind === kind ? { ...before, size } : { kind, size };
    case "machine":
      return { kind, size };
    default:
      return { kind: "box", size };
  }
}

// Whether an estimated mass still belongs to the goods: same sides, same contents (DM-02).
function sameBasis(
  before: Goods,
  sized: Pick<Goods, "shape" | "sides">,
  { categories }: GoodsValues,
): boolean {
  const old = sidesOf(before);
  const now = sidesOf({ ...before, ...sized });
  const oldCategories = before.rest.contents.categories;
  return (
    old.length === now.length &&
    old.width === now.width &&
    old.height === now.height &&
    oldCategories.length === categories.length &&
    oldCategories.every((category) => categories.includes(category))
  );
}

// "This side up" narrows the orientations the shipper allows, it never widens them; `null` when
// none of them is upright. The last letter of an orientation is the side that stands vertically.
function orientationOf(
  before: Article["orientation"],
  upright: boolean,
): Article["orientation"] | null {
  if (before.this_side_up === upright) {
    return before;
  }
  if (!upright || !before.allowed) {
    return { ...before, this_side_up: upright };
  }
  const allowed = before.allowed.filter((orientation) => orientation.endsWith("H"));
  return allowed.length === 0 ? null : { ...before, allowed, this_side_up: true };
}

function stackingOf(
  before: Article["stacking"],
  onTop: GoodsValues["onTop"],
  maxKg: number | null,
): Article["stacking"] {
  const sameMax = maxKg === (before.max_load_on_top_kg ?? null);
  if (onTop === onTopOf(before) && (onTop !== "allowed" || sameMax)) {
    return before;
  }
  if (onTop === "nothing") {
    return { ...before, nothing_on_top: true, max_load_on_top_kg: null, max_levels: null };
  }
  return {
    ...before,
    nothing_on_top: onTop === "allowed" ? false : null,
    max_load_on_top_kg: onTop === "allowed" ? maxKg : null,
    max_levels: before.max_levels === 1 ? null : (before.max_levels ?? null),
  };
}

/**
 * The form's answer to another kind of pallet: an empty size starts with the pallet's base.
 *
 * @param values - The form's values.
 * @param palletType - The chosen pallet.
 * @param system - Unit system of the screen.
 * @param locale - Language of the screen.
 * @returns The values to change.
 */
export function withPallet(
  values: GoodsValues,
  palletType: GoodsValues["palletType"],
  system: UnitSystem,
  locale: string,
): Partial<GoodsValues> {
  const base = PALLET_BASE[palletType];
  const empty = values.length.text === "" && values.width.text === "";
  return {
    palletType,
    ...(empty && base !== null
      ? {
          length: numberValue(base[0], "length", system, locale),
          width: numberValue(base[1], "length", system, locale),
        }
      : {}),
  };
}

/**
 * The form's answer to a typed number whose value was an estimate: it is the user's own now. The
 * choice beside it shows this and can be changed back.
 *
 * @param source - The source so far.
 * @returns The new source.
 */
export function typedSource(source: DataSource): DataSource {
  return source === "estimated" ? "declared" : source;
}

const FIELD_OF: Readonly<Record<string, keyof GoodsValues>> = {
  designation: "designation",
  reference: "reference",
  length_cm: "length",
  width_cm: "width",
  height_cm: "height",
  diameter_cm: "diameter",
  base_length_cm: "baseLength",
  base_width_cm: "baseWidth",
  gross_mass_kg: "mass",
  max_load_on_top_kg: "maxOnTop",
};

/**
 * The form field of a path in the server's answer about an article.
 *
 * @param path - For example `shape.box.size.length_cm`.
 * @returns The field, or `null` if the form has none for it.
 */
export function goodsField(path: string): keyof GoodsValues | null {
  return FIELD_OF[path.split(".").at(-1) ?? ""] ?? null;
}
