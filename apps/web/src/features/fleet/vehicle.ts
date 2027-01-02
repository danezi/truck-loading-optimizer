/**
 * Vehicles as the form edits them (FL-01, FL-08).
 *
 * The form shows the common part of a vehicle. Everything it does not show (zones, lashing points,
 * load curve, ...) is carried along unchanged from the stored vehicle.
 */
import { z } from "../../lib/zod";

import type { components } from "../../api/schema";
import {
  NO_NUMBER,
  numberValue,
  optionalNumber,
  optionalText,
  requiredNumber,
  requiredText,
  type FieldErrorCode,
  type NumberRules,
  type NumberValue,
} from "../../lib/fields";
import type { UnitSystem } from "../../lib/units";

type Schemas = components["schemas"];
/** A vehicle as the API stores it. */
export type Vehicle = Schemas["Vehicle"];
/** Kind of load carrier. */
export type VehicleKind = Schemas["VehicleKind"];
/** Body type. */
export type BodyType = Schemas["BodyType"];
/** An axle group, kingpin or coupling. */
export type Support = Schemas["Support"];
/** A model of the catalogue. */
export type CatalogEntry = Schemas["CatalogEntry"];
/** A value a catalogue model can have. */
export type CatalogField = Schemas["CatalogField"];

/** The kinds of load carrier. */
export const VEHICLE_KINDS = [
  "van",
  "rigid_truck",
  "semi_trailer",
  "drawbar_trailer",
  "centre_axle_trailer",
  "container",
  "swap_body",
] as const satisfies readonly VehicleKind[];

/** The body types of everything but a container. */
export const BODY_TYPES = [
  "box",
  "curtainsider",
  "reefer",
  "flatbed",
] as const satisfies readonly BodyType[];

/** Sources of the tare. */
export const TARE_SOURCES = [
  "registration",
  "weighed",
  "estimated",
] as const satisfies readonly Schemas["TareSource"][];

/** One axle group, kingpin or coupling in the form. */
export interface SupportValues {
  /** Tells the cards apart. */
  key: string;
  /** The stored one, for what the form does not show. */
  base: Support | null;
  /** What it is; given by the kind of vehicle. */
  kind: Support["kind"];
  /** Its name, e.g. "Front axle". */
  label: string;
  /** Distance from the front wall of the cargo space; negative in front of it. */
  x: NumberValue;
  /** Permitted load. */
  maxLoad: NumberValue;
  /** Load when empty. */
  tareLoad: NumberValue;
  /** Number of axles. */
  axles: NumberValue;
  /** Distance between the axles of a group. */
  spacing: NumberValue;
  /** Whether it steers. */
  steering: boolean;
  /** Whether it is driven. */
  driven: boolean;
}

/** Values of the vehicle form. */
export interface VehicleValues {
  /** Name. */
  name: string;
  /** Make. */
  make: string;
  /** Model. */
  model: string;
  /** Registration number. */
  registration: string;
  /** Site, empty for the whole company. */
  site: string;
  /** Kind of load carrier. */
  kind: VehicleKind;
  /** Body type. */
  body: BodyType;
  /** Inner length. */
  length: NumberValue;
  /** Inner width. */
  width: NumberValue;
  /** Inner height. */
  height: NumberValue;
  /** Width of the rear door. */
  doorWidth: NumberValue;
  /** Height of the rear door. */
  doorHeight: NumberValue;
  /** Whether it can also be loaded from both sides. */
  openSides: boolean;
  /** Gross vehicle weight. */
  gross: NumberValue;
  /** Tare. */
  tare: NumberValue;
  /** Payload. */
  payload: NumberValue;
  /** Where the tare comes from. */
  tareSource: Schemas["TareSource"];
  /** Axles and couplings. */
  supports: readonly SupportValues[];
  /** The user has checked the unverified catalogue values. */
  confirmed: boolean;
}

/** Names of new supports, in the user's language. */
export interface SupportNames {
  /** Front axle. */
  front: string;
  /** Rear axle or axle group. */
  rear: string;
  /** Kingpin. */
  kingpin: string;
  /** Drawbar coupling. */
  coupling: string;
}

function newSupport(
  kind: Support["kind"],
  label: string,
  role: { steering?: boolean; driven?: boolean } = {},
): SupportValues {
  return {
    key: crypto.randomUUID(),
    base: null,
    kind,
    label,
    x: NO_NUMBER,
    maxLoad: NO_NUMBER,
    tareLoad: NO_NUMBER,
    axles: NO_NUMBER,
    spacing: NO_NUMBER,
    steering: role.steering ?? false,
    driven: role.driven ?? false,
  };
}

/**
 * The supports a kind of vehicle needs at least, without any numbers: they come from the papers of
 * the actual vehicle and are never guessed.
 *
 * @param kind - Kind of load carrier.
 * @param names - Names for them.
 * @returns Front to back; none for a container or swap body.
 */
export function supportsFor(kind: VehicleKind, names: SupportNames): SupportValues[] {
  switch (kind) {
    case "van":
    case "rigid_truck":
      return [
        newSupport("axle_group", names.front, { steering: true }),
        newSupport("axle_group", names.rear, { driven: true }),
      ];
    case "semi_trailer":
      return [newSupport("kingpin", names.kingpin), newSupport("axle_group", names.rear)];
    case "centre_axle_trailer":
      return [newSupport("drawbar_coupling", names.coupling), newSupport("axle_group", names.rear)];
    case "drawbar_trailer":
      return [newSupport("axle_group", names.front), newSupport("axle_group", names.rear)];
    default:
      return [];
  }
}

/**
 * One more axle group at the back, with a name that is not taken yet.
 *
 * @param supports - The present ones.
 * @param name - Name of an axle group.
 * @returns All of them.
 */
export function withAxle(supports: readonly SupportValues[], name: string): SupportValues[] {
  const taken = new Set(supports.map((s) => s.label));
  let number = supports.length + 1;
  while (taken.has(`${name} ${String(number)}`)) {
    number += 1;
  }
  return [...supports, newSupport("axle_group", `${name} ${String(number)}`)];
}

/**
 * Whether vehicles of a kind can have driven axles.
 *
 * @param kind - Kind of load carrier.
 * @returns `true` for a van or a rigid truck.
 */
export const isMotorised = (kind: VehicleKind) => kind === "van" || kind === "rigid_truck";

function rearDoor(vehicle: Vehicle) {
  return vehicle.openings.find((opening) => opening.wall === "rear");
}

const hasSides = (vehicle: Vehicle) => vehicle.openings.some((opening) => opening.wall !== "rear");

/**
 * An empty form.
 *
 * @param site - Site to start with, empty for the whole company.
 * @param names - Names of the axles.
 * @returns The form's values.
 */
export function emptyVehicle(site: string, names: SupportNames): VehicleValues {
  return {
    name: "",
    make: "",
    model: "",
    registration: "",
    site,
    kind: "rigid_truck",
    body: "box",
    length: NO_NUMBER,
    width: NO_NUMBER,
    height: NO_NUMBER,
    doorWidth: NO_NUMBER,
    doorHeight: NO_NUMBER,
    openSides: false,
    gross: NO_NUMBER,
    tare: NO_NUMBER,
    payload: NO_NUMBER,
    tareSource: "registration",
    supports: supportsFor("rigid_truck", names),
    confirmed: false,
  };
}

/**
 * Fill the form from a stored vehicle.
 *
 * @param vehicle - The vehicle.
 * @param site - Its site, or `null`.
 * @param system - Unit system of the screen.
 * @param locale - Language of the screen.
 * @returns The form's values.
 */
export function vehicleValues(
  vehicle: Vehicle,
  site: string | null,
  system: UnitSystem,
  locale: string,
): VehicleValues {
  const length = (cm: number | null | undefined) => numberValue(cm, "length", system, locale);
  const mass = (kg: number | null | undefined) => numberValue(kg, "mass", system, locale);
  const door = rearDoor(vehicle);
  return {
    name: vehicle.name,
    make: vehicle.make ?? "",
    model: vehicle.model_designation ?? "",
    registration: vehicle.registration ?? "",
    site: site ?? "",
    kind: vehicle.kind,
    body: vehicle.body_type,
    length: length(vehicle.interior.length_cm),
    width: length(vehicle.interior.width_cm),
    height: length(vehicle.interior.height_cm),
    doorWidth: length(door?.width_cm),
    doorHeight: length(door?.height_cm),
    openSides: hasSides(vehicle),
    gross: mass(vehicle.weights.gross_vehicle_weight_kg),
    tare: mass(vehicle.weights.tare_kg),
    payload: mass(vehicle.weights.payload_kg),
    tareSource: vehicle.weights.tare_source,
    supports: vehicle.supports.map((support) => ({
      key: support.label,
      base: support,
      kind: support.kind,
      label: support.label,
      x: length(support.x_cm),
      maxLoad: mass(support.max_load_kg),
      tareLoad: mass(support.tare_load_kg),
      axles: numberValue(support.axle_count, "plain", system, locale),
      spacing: length(support.axle_spacing_cm),
      steering: support.steering,
      driven: support.driven,
    })),
    confirmed: false,
  };
}

/** The catalogue value behind a field of the form. */
export const CATALOGUE_FIELDS = {
  length: "interior_length_cm",
  width: "interior_width_cm",
  height: "interior_height_cm",
  doorWidth: "rear_door_width_cm",
  doorHeight: "rear_door_height_cm",
  gross: "gross_vehicle_weight_kg",
  tare: "tare_kg",
  payload: "payload_kg",
} as const satisfies Partial<Record<keyof VehicleValues, CatalogField>>;

/** A field of the form the catalogue can fill. */
export type CatalogueName = keyof typeof CATALOGUE_FIELDS;

const CATALOGUE_NAMES = Object.keys(CATALOGUE_FIELDS) as CatalogueName[];

/**
 * A value of a catalogue model.
 *
 * @param entry - The model.
 * @param field - Which value.
 * @returns The value with its status and source, if the catalogue lists it.
 */
export function catalogueValue(entry: CatalogEntry, field: CatalogField) {
  return entry.values.find((value) => value.field === field);
}

/**
 * Fill the form from a catalogue model; what the catalogue does not know stays empty.
 *
 * @param entry - The model.
 * @param site - Site to start with, empty for the whole company.
 * @param names - Names of the axles.
 * @param system - Unit system of the screen.
 * @param locale - Language of the screen.
 * @returns The form's values.
 */
export function catalogueValues(
  entry: CatalogEntry,
  site: string,
  names: SupportNames,
  system: UnitSystem,
  locale: string,
): VehicleValues {
  const values = {
    ...emptyVehicle(site, names),
    name: entry.name,
    kind: entry.vehicle_kind,
    body: entry.body_type,
    tareSource: "estimated" as const, // the server marks a catalogue tare so (DM-02)
    supports: supportsFor(entry.vehicle_kind, names),
  };
  for (const name of CATALOGUE_NAMES) {
    const field = CATALOGUE_FIELDS[name];
    const measure = field.endsWith("_kg") ? "mass" : "length";
    values[name] = numberValue(catalogueValue(entry, field)?.value, measure, system, locale);
  }
  return values;
}

/**
 * Whether a value of a copy is still the catalogue's; one that was typed again is the user's own.
 *
 * @param value - The field's content.
 * @returns `true` while nobody has changed it.
 */
export function untouched(value: NumberValue): boolean {
  return value.kept?.text === value.text.trim();
}

/**
 * Whether the form still uses a catalogue value nobody has verified.
 *
 * @param entry - The model.
 * @param values - The form's values.
 * @returns The fields concerned.
 */
export function unverified(entry: CatalogEntry, values: VehicleValues): CatalogueName[] {
  return CATALOGUE_NAMES.filter(
    (name) =>
      catalogueValue(entry, CATALOGUE_FIELDS[name])?.status === "unverified" &&
      untouched(values[name]),
  );
}

/** What the vehicle form gives. */
export interface VehicleResult {
  /** The vehicle. */
  vehicle: Vehicle;
  /** Its site, or `null`. */
  site: string | null;
}

/** What the form is for. */
export interface VehicleRules {
  /** Unit system of the screen. */
  system: UnitSystem;
  /** The stored vehicle being changed, or `null`. */
  base: Vehicle | null;
  /** The catalogue model being copied, or `null`. */
  entry: CatalogEntry | null;
}

function supportSchema(values: VehicleValues, system: UnitSystem) {
  const length: NumberRules = { measure: "length", system };
  const mass: NumberRules = { measure: "mass", system };
  return z
    .object({
      key: z.string(),
      base: z.custom<Support | null>(),
      kind: z.custom<Support["kind"]>(),
      label: requiredText,
      x: requiredNumber({ ...length, min: -1_000_000 }),
      maxLoad: requiredNumber({ ...mass, above: 0 }),
      tareLoad: optionalNumber({ ...mass, min: 0 }),
      axles: optionalNumber({ measure: "plain", system, min: 1, max: 6, whole: true }),
      spacing: optionalNumber({ ...length, above: 0 }),
      steering: z.boolean(),
      driven: z.boolean(),
    })
    .transform((read, context): Support => {
      const group = read.kind === "axle_group";
      if (group && read.axles === null) {
        context.addIssue({ code: "custom", message: "required", path: ["axles"] });
      }
      return {
        min_load_kg: 0,
        liftable: false,
        ...read.base,
        kind: read.kind,
        label: read.label,
        x_cm: read.x,
        max_load_kg: read.maxLoad,
        tare_load_kg: read.tareLoad,
        axle_count: group ? (read.axles ?? 1) : 1,
        axle_spacing_cm: group && (read.axles ?? 1) > 1 ? read.spacing : null,
        steering: group && read.steering,
        driven: group && isMotorised(values.kind) && read.driven,
      };
    });
}

/**
 * The schema for the form's present choices.
 *
 * @param values - The form's values.
 * @param rules - Units and what the form is for.
 * @returns A schema from the values to the vehicle.
 */
export function vehicleSchema(values: VehicleValues, rules: VehicleRules) {
  const { system, base, entry } = rules;
  const side = requiredNumber({ measure: "length", system, above: 0 });
  const mass = requiredNumber({ measure: "mass", system, above: 0 });
  return z
    .object({
      name: requiredText,
      make: optionalText(),
      model: optionalText(),
      registration: optionalText(),
      site: z.string(),
      length: side,
      width: side,
      height: side,
      doorWidth: side,
      doorHeight: side,
      gross: mass,
      tare: mass,
      payload: mass,
      supports: z.array(supportSchema(values, system)),
    })
    .transform((read, context): VehicleResult => {
      const wrong = (field: keyof VehicleValues, message: FieldErrorCode) => {
        context.addIssue({ code: "custom", message, path: [field] });
      };
      if (read.doorWidth > read.width) {
        wrong("doorWidth", "door");
      }
      if (read.doorHeight > read.height) {
        wrong("doorHeight", "door");
      }
      if (read.tare >= read.gross) {
        wrong("tare", "tare");
      } else if (read.payload > read.gross - read.tare) {
        wrong("payload", "payload");
      }
      if (entry !== null && unverified(entry, values).length > 0 && !values.confirmed) {
        wrong("confirmed", "confirm");
      }
      const interior = { length_cm: read.length, width_cm: read.width, height_cm: read.height };
      const openings = openingsOf(values, interior, read.doorWidth, read.doorHeight, base);
      const sides = openings.filter(({ wall }) => wall !== "rear");
      if (sides.some((side) => side.offset_cm + side.width_cm > interior.length_cm)) {
        wrong("length", "sideDoor");
      }
      if (sides.some((side) => side.sill_cm + side.height_cm > interior.height_cm)) {
        wrong("height", "sideDoor");
      }
      // Roof openings have no fields yet: a smaller body must still hold them (ADR-0061).
      const roofs = base?.roof_openings ?? [];
      if (roofs.some((roof) => roof.offset_x_cm + roof.length_cm > interior.length_cm)) {
        wrong("length", "roofOpening");
      }
      if (roofs.some((roof) => roof.offset_y_cm + roof.width_cm > interior.width_cm)) {
        wrong("width", "roofOpening");
      }
      // Movable bulkheads have no fields yet either: each must keep room behind it (ADR-0062).
      const bulkheads = base?.multi_temperature?.bulkheads ?? [];
      if (
        bulkheads.some(
          (bulkhead) => bulkhead.max_x_cm + bulkhead.thickness_cm >= interior.length_cm,
        )
      ) {
        wrong("length", "bulkhead");
      }
      // Load sharing has no fields yet: the edited axles must still match it (ADR-0064), else
      // the server would refuse the vehicle and the form could not remove the sharing.
      const sharing = base?.load_sharing ?? [];
      if (sharing.length > 0) {
        const order = read.supports.toSorted((a, b) => a.x_cm - b.x_cm);
        const at = (label: string) => order.findIndex((support) => support.label === label);
        const broken = sharing.some(({ supports: [first = "", second = ""] }) => {
          const index = at(first);
          return index < 0 || at(second) !== index + 1;
        });
        if (broken || order.some((support) => support.tare_load_kg === null)) {
          wrong("supports", "loadSharing");
        }
      }
      return {
        site: read.site === "" ? null : read.site,
        vehicle: {
          archived: false,
          equipment: {
            body_certification: "unknown",
            has_double_deck: false,
            has_rails: false,
            lashing_points: [],
            locking_bar_count: 0,
            // Rail heights are entered in a later step (P2.96); none declared here.
            rail_heights_cm: [],
          },
          floor: {},
          operating_masses: [],
          zones: [],
          // The form has no roof openings yet: an edited vehicle keeps its own (ADR-0061).
          roof_openings: [],
          // Nor load sharing between axle groups: an edited vehicle keeps its own, and the
          // server rejects it if the edited supports no longer match (ADR-0064).
          load_sharing: [],
          ...base,
          name: read.name,
          make: read.make,
          model_designation: read.model,
          registration: read.registration,
          kind: values.kind,
          body_type: values.kind === "container" ? "container" : values.body,
          interior,
          openings,
          weights: {
            gross_vehicle_weight_kg: read.gross,
            tare_kg: read.tare,
            payload_kg: read.payload,
            tare_source: values.tareSource,
          },
          supports: read.supports.toSorted((a, b) => a.x_cm - b.x_cm),
        },
      };
    });
}

function openingsOf(
  values: VehicleValues,
  interior: Vehicle["interior"],
  doorWidth: number,
  doorHeight: number,
  base: Vehicle | null,
): Vehicle["openings"] {
  const old = base === null ? undefined : rearDoor(base);
  const sameWidths = old?.width_cm === doorWidth && base?.interior.width_cm === interior.width_cm;
  const rear: Vehicle["openings"][number] = {
    wall: "rear",
    sill_cm: old?.sill_cm ?? 0,
    // A door whose place is not known is in the middle, as for a catalogue model.
    offset_cm: sameWidths ? old.offset_cm : (interior.width_cm - doorWidth) / 2,
    width_cm: doorWidth,
    height_cm: doorHeight,
  };
  // A second rear opening is rare and not shown by the form: it stays.
  const others = (base?.openings ?? []).filter((o) => o.wall === "rear" && o !== old);
  if (!values.openSides) {
    return [rear, ...others];
  }
  const sides = (base?.openings ?? []).filter((opening) => opening.wall !== "rear");
  const whole = {
    offset_cm: 0,
    sill_cm: 0,
    width_cm: interior.length_cm,
    height_cm: interior.height_cm,
  };
  // Stored side doors stay as they are: a door must never become wider than it is, or a piece behind
  // a wall counts as reachable (LI-04). Only a side that is open as a whole follows the body.
  const isWhole = (side: Vehicle["openings"][number]) =>
    side.offset_cm === 0 &&
    side.sill_cm === 0 &&
    side.width_cm === base?.interior.length_cm &&
    side.height_cm === base.interior.height_cm;
  return [
    rear,
    ...others,
    ...(sides.length > 0
      ? sides.map((side) => (isWhole(side) ? { ...side, ...whole } : side))
      : (["left", "right"] as const).map((wall) => ({ wall, ...whole }))),
  ];
}

/**
 * The request that copies a catalogue model with the user's values (FL-08).
 *
 * @param entry - The model.
 * @param values - The form's values.
 * @param result - What the form gave.
 * @param result.vehicle - The vehicle.
 * @param result.site - Its site.
 * @returns The body; only values typed by the user are sent, so the server keeps the sources of the others.
 */
export function catalogueCopy(
  entry: CatalogEntry,
  values: VehicleValues,
  { vehicle, site }: VehicleResult,
): Schemas["CatalogueCopy"] {
  const [door] = vehicle.openings;
  const numbers: Record<CatalogueName, number | undefined> = {
    length: vehicle.interior.length_cm,
    width: vehicle.interior.width_cm,
    height: vehicle.interior.height_cm,
    doorWidth: door?.width_cm,
    doorHeight: door?.height_cm,
    gross: vehicle.weights.gross_vehicle_weight_kg,
    tare: vehicle.weights.tare_kg,
    payload: vehicle.weights.payload_kg,
  };
  const changes: Record<string, number> = {};
  for (const name of CATALOGUE_NAMES) {
    const value = numbers[name];
    if (value !== undefined && !untouched(values[name])) {
      changes[CATALOGUE_FIELDS[name]] = value;
    }
  }
  return {
    entry_id: entry.id,
    name: vehicle.name,
    make: vehicle.make ?? null,
    registration: vehicle.registration ?? null,
    site_id: site,
    changes,
    accept_unverified: values.confirmed,
    supports: vehicle.supports,
  };
}

const FIELD_OF: Readonly<Record<string, string>> = {
  ...Object.fromEntries(CATALOGUE_NAMES.map((name) => [`changes.${CATALOGUE_FIELDS[name]}`, name])),
  site_id: "site",
  name: "name",
  make: "make",
  registration: "registration",
  "vehicle.name": "name",
  "vehicle.make": "make",
  "vehicle.model_designation": "model",
  "vehicle.registration": "registration",
  "vehicle.interior.length_cm": "length",
  "vehicle.interior.width_cm": "width",
  "vehicle.interior.height_cm": "height",
  "vehicle.weights.gross_vehicle_weight_kg": "gross",
  "vehicle.weights.tare_kg": "tare",
  "vehicle.weights.payload_kg": "payload",
};

/**
 * The form field of a path in the server's answer.
 *
 * @param path - For example `vehicle.weights.payload_kg` or `changes.tare_kg`.
 * @returns The field, or `null` if the form has none for it.
 */
export function vehicleField(path: string): string | null {
  return FIELD_OF[path] ?? null;
}
