/**
 * Display of lengths and masses in metric or imperial units (ER-03).
 *
 * Internally every length is in cm and every mass in kg (CLAUDE.md section 8); conversion happens
 * only here, at the display boundary. Numbers use the language's format through `Intl`.
 */

/** Unit system chosen by the user. */
export type UnitSystem = "metric" | "imperial";

/** Exact conversion factors (international inch and avoirdupois pound). */
export const CM_PER_INCH = 2.54;
/** Kilograms in one avoirdupois pound (exact by definition). */
export const KG_PER_POUND = 0.45359237;

function format(value: number, unit: string, locale: string): string {
  return new Intl.NumberFormat(locale, {
    style: "unit",
    unit,
    unitDisplay: "short",
    maximumFractionDigits: 1,
  }).format(value);
}

/**
 * Format a length for display.
 *
 * @param cm - Length in centimetres.
 * @param system - Unit system to show.
 * @param locale - Language tag for the number format, e.g. `"de"`.
 * @returns For example `"120 cm"` or `"47.2 in"`.
 * @throws {RangeError} If `cm` is not a finite number.
 */
export function formatLength(cm: number, system: UnitSystem, locale: string): string {
  if (!Number.isFinite(cm)) {
    throw new RangeError("length must be a finite number");
  }
  return system === "metric"
    ? format(cm, "centimeter", locale)
    : format(cm / CM_PER_INCH, "inch", locale);
}

/**
 * Format a mass for display.
 *
 * @param kg - Mass in kilograms.
 * @param system - Unit system to show.
 * @param locale - Language tag for the number format, e.g. `"fr"`.
 * @returns For example `"1 200 kg"` or `"2,645.5 lb"`.
 * @throws {RangeError} If `kg` is not a finite number.
 */
export function formatMass(kg: number, system: UnitSystem, locale: string): string {
  if (!Number.isFinite(kg)) {
    throw new RangeError("mass must be a finite number");
  }
  return system === "metric"
    ? format(kg, "kilogram", locale)
    : format(kg / KG_PER_POUND, "pound", locale);
}
