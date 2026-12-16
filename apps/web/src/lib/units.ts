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

/**
 * Format a share of a limit, rounded up to 0.1 %: a load just above its limit never reads
 * "100 %".
 *
 * @param share - The share (1 = at the limit).
 * @param locale - Language tag for the number format.
 * @returns For example `"81.2 %"`.
 * @throws {RangeError} If `share` is not a finite number.
 */
export function formatLoadShare(share: number, locale: string): string {
  // A millionth of a step keeps 0.812 from becoming 81.3 % through floating-point noise.
  return formatShare(Math.ceil(share * 1000 - 1e-6) / 1000, locale);
}

/**
 * Format a share as a percentage with one decimal.
 *
 * @param share - The share (1 = all).
 * @param locale - Language tag for the number format, e.g. `"de"`.
 * @returns For example `"36.9%"` or `"36,9 %"`.
 * @throws {RangeError} If `share` is not a finite number.
 */
export function formatShare(share: number, locale: string): string {
  if (!Number.isFinite(share)) {
    throw new RangeError("share must be a finite number");
  }
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(
    // Intl writes -0 as "-0%".
    share === 0 ? 0 : share,
  );
}

/**
 * Format the size of a box, e.g. `"120 × 80 × 125 cm"`.
 *
 * @param sizeCm - Length, width and height in centimetres.
 * @param system - Unit system to show.
 * @param locale - Language tag for the number format.
 * @returns The three sides with one unit.
 * @throws {RangeError} If a side is not a finite number.
 */
export function formatSize(
  sizeCm: readonly [number, number, number],
  system: UnitSystem,
  locale: string,
): string {
  const [length, width, height] = sizeCm;
  const side = (cm: number) => {
    if (!Number.isFinite(cm)) {
      throw new RangeError("length must be a finite number");
    }
    return new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(
      system === "metric" ? cm : cm / CM_PER_INCH,
    );
  };
  return `${side(length)} × ${side(width)} × ${formatLength(height, system, locale)}`;
}
