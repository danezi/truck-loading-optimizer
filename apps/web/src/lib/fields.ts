/**
 * What a form field holds, and the Zod schemas that check it (CLAUDE.md 2.5: validate every input).
 *
 * A number stays text while it is typed. It is read once, when the form is sent: with a decimal
 * point or comma, never with a thousands separator (`1.234` could be off by a factor of 1000 and is
 * refused, as in the CSV import), and converted to cm or kg there (CLAUDE.md section 8).
 * Error messages are codes; `form.error.<code>` translates them.
 */
import { z } from "./zod";

import type en from "../i18n/locales/en.json";
import { CM_PER_INCH, KG_PER_POUND, type UnitSystem } from "./units";

// Zod otherwise compiles its checks with `new Function`, which a strict content security policy
// blocks.
z.config({ jitless: true });

/** Code of a field error. */
export type FieldErrorCode = keyof (typeof en)["form"]["error"];

/** What a number measures; decides its unit on the screen. */
export type Measure = "length" | "mass" | "plain";

/** A number being typed. */
export interface NumberValue {
  /** What the field shows. */
  text: string;
  /** What it showed first and the exact value behind it: 47.244 in stays 120 cm until edited. */
  kept?: { text: string; value: number };
}

/** An empty number field. */
export const NO_NUMBER: NumberValue = { text: "" };

// A number that could hold a thousands separator.
const AMBIGUOUS = /^[+-]?[1-9]\d{0,2}([.,]\d{3})+$/;
const NUMBER = /^[+-]?\d+([.,]\d+)?$/;

function factor(measure: Measure, system: UnitSystem): number {
  if (system === "metric" || measure === "plain") {
    return 1;
  }
  return measure === "length" ? CM_PER_INCH : KG_PER_POUND;
}

/**
 * Put a stored value into a field.
 *
 * @param value - The value in cm, kg or without a unit; `null` for an empty field.
 * @param measure - What it measures.
 * @param system - Unit system of the screen.
 * @param locale - Language, for the decimal sign.
 * @returns The field's content, with up to three decimals.
 */
export function numberValue(
  value: number | null | undefined,
  measure: Measure,
  system: UnitSystem,
  locale: string,
): NumberValue {
  if (value === null || value === undefined) {
    return NO_NUMBER;
  }
  let text = new Intl.NumberFormat("en", { maximumFractionDigits: 3, useGrouping: false }).format(
    value / factor(measure, system),
  );
  if (AMBIGUOUS.test(text)) {
    text += "0"; // 1.234 would be refused as ambiguous
  }
  if (locale !== "en") {
    text = text.replace(".", ",");
  }
  return { text, kept: { text, value } };
}

/** What a number field accepts. */
export interface NumberRules {
  /** What the number measures. */
  measure: Measure;
  /** Unit system of the screen. */
  system: UnitSystem;
  /** Smallest value in cm or kg. */
  min?: number;
  /** Value it must be above, in cm or kg. */
  above?: number;
  /** Largest value in cm or kg; a million by default, like the server. */
  max?: number;
  /** Whole numbers only. */
  whole?: boolean;
}

function read(value: NumberValue, rules: NumberRules): number | null | FieldErrorCode {
  const text = value.text.trim();
  if (text === "") {
    return null;
  }
  if (value.kept?.text === text) {
    return value.kept.value;
  }
  if (AMBIGUOUS.test(text)) {
    return "ambiguous";
  }
  if (!NUMBER.test(text)) {
    return "number";
  }
  const number = Number(text.replace(",", ".")) * factor(rules.measure, rules.system);
  if (rules.whole === true && !Number.isInteger(number)) {
    return "whole";
  }
  if (rules.above !== undefined && number <= rules.above) {
    return "aboveZero";
  }
  if (rules.min !== undefined && number < rules.min) {
    return "tooSmall";
  }
  return number > (rules.max ?? 1_000_000) ? "tooLarge" : number;
}

/**
 * A number that may be left out.
 *
 * @param rules - What it accepts.
 * @returns A schema from the field's content to the value in cm or kg, `null` when empty.
 */
export function optionalNumber(rules: NumberRules) {
  return z.custom<NumberValue>().transform((value, context): number | null => {
    const result = read(value, rules);
    if (typeof result === "string") {
      context.addIssue({ code: "custom", message: result });
      return z.NEVER;
    }
    return result;
  });
}

/**
 * A number that must be given.
 *
 * @param rules - What it accepts.
 * @returns A schema from the field's content to the value in cm or kg.
 */
export function requiredNumber(rules: NumberRules) {
  return optionalNumber(rules).transform((value, context): number => {
    if (value === null) {
      context.addIssue({ code: "custom", message: "required" });
      return z.NEVER;
    }
    return value;
  });
}

const required = "required" satisfies FieldErrorCode;
const tooLong = "tooLong" satisfies FieldErrorCode;

/** A name or other one-line text that must be given (1 to 120 characters, like the server). */
export const requiredText = z.string().trim().min(1, required).max(120, tooLong);

/**
 * A text that may be left out.
 *
 * @param max - Longest text.
 * @returns A schema that gives `null` for an empty text.
 */
export function optionalText(max = 120) {
  return z
    .string()
    .trim()
    .max(max, tooLong)
    .transform((text) => (text === "" ? null : text));
}
