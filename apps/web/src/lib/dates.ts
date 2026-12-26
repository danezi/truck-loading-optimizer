/** Display of points in time (ER-03): the language's format, the device's time zone. */

/**
 * A point in time as date and time, e.g. "26 Dec 2026, 14:05".
 *
 * @param iso - ISO 8601 time from the API.
 * @param language - Language of the display.
 * @param timeZone - Time zone; the device's by default (tests pass one).
 * @returns The formatted text.
 */
export function formatDateTime(iso: string, language: string, timeZone?: string): string {
  return new Intl.DateTimeFormat(language, {
    dateStyle: "medium",
    timeStyle: "short",
    ...(timeZone === undefined ? {} : { timeZone }),
  }).format(new Date(iso));
}

/**
 * A point in time as a date, e.g. "26 Dec 2026".
 *
 * @param iso - ISO 8601 time from the API.
 * @param language - Language of the display.
 * @param timeZone - Time zone; the device's by default (tests pass one).
 * @returns The formatted text.
 */
export function formatDate(iso: string, language: string, timeZone?: string): string {
  return new Intl.DateTimeFormat(language, {
    dateStyle: "medium",
    ...(timeZone === undefined ? {} : { timeZone }),
  }).format(new Date(iso));
}

const HOUR_MS = 3_600_000;

/**
 * How far a point in time is from now, e.g. "in 23 hours" or "in 5 days": hours below two days,
 * days above.
 *
 * @param iso - ISO 8601 time from the API.
 * @param now - The moment it is measured from (ms since 1970).
 * @param language - Language of the display.
 * @returns The formatted text.
 */
export function formatRelative(iso: string, now: number, language: string): string {
  const hours = (Date.parse(iso) - now) / HOUR_MS;
  const format = new Intl.RelativeTimeFormat(language, { numeric: "auto" });
  return Math.abs(hours) < 48
    ? format.format(Math.round(hours), "hour")
    : format.format(Math.round(hours / 24), "day");
}
