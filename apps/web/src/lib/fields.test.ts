import { describe, expect, it } from "vitest";
import type { z } from "./zod";

import {
  numberValue,
  optionalNumber,
  optionalText,
  requiredNumber,
  requiredText,
  type NumberValue,
} from "./fields";

const cm = { measure: "length", system: "metric" } as const;
const inches = { measure: "length", system: "imperial" } as const;

// What a schema says about a typed text: the value, or the code of the error.
function read(schema: z.ZodType<number | null, NumberValue>, text: string) {
  const result = schema.safeParse({ text });
  return result.success ? result.data : result.error.issues[0]?.message;
}

describe("[ER-03] number fields", () => {
  it.each([
    ["47.5", 47.5],
    ["47,5", 47.5],
    [" 120 ", 120],
    ["-110", -110],
    ["0.125", 0.125],
    ["1234", 1234],
    ["1.2340", 1.234],
    ["", null],
    // Could be off by a factor of 1000: refused as in the import.
    ["1.234", "ambiguous"],
    ["1,234,567", "ambiguous"],
    ["12 cm", "number"],
    ["1e3", "number"],
    ["1.2.3", "number"],
  ])("reads %j as %j", (text, expected) => {
    expect(read(optionalNumber(cm), text)).toBe(expected);
  });

  it("converts to cm and kg once, when it is read", () => {
    expect(read(optionalNumber(inches), "10")).toBeCloseTo(25.4);
    expect(read(optionalNumber({ measure: "mass", system: "imperial" }), "10")).toBeCloseTo(4.536);
    expect(read(optionalNumber({ measure: "plain", system: "imperial" }), "10")).toBe(10);
  });

  it("keeps the exact value behind a rounded figure until it is edited", () => {
    const field = numberValue(120, "length", "imperial", "de");
    // Not 47,244, which could also mean 47244.
    expect(field.text).toBe("47,2440");
    expect(optionalNumber(inches).parse(field)).toBe(120);
    expect(optionalNumber(inches).parse({ ...field, text: "47,25" })).toBeCloseTo(120.015);
  });

  it("never shows a figure it would refuse to read", () => {
    const field = numberValue(1.234, "length", "metric", "en");
    expect(read(optionalNumber(cm), field.text)).toBe(1.234);
    expect(numberValue(null, "length", "metric", "en").text).toBe("");
  });

  it("checks the limits of a field", () => {
    expect(read(requiredNumber(cm), "")).toBe("required");
    expect(read(optionalNumber({ ...cm, above: 0 }), "0")).toBe("aboveZero");
    expect(read(optionalNumber({ ...cm, min: 1 }), "0")).toBe("tooSmall");
    expect(read(optionalNumber({ ...cm, whole: true }), "1.5")).toBe("whole");
    expect(read(optionalNumber(cm), "2000000")).toBe("tooLarge");
  });
});

describe("text fields", () => {
  it("trims, and treats blanks as nothing", () => {
    expect(optionalText().parse("  ")).toBeNull();
    expect(optionalText().parse(" KE-110 ")).toBe("KE-110");
    expect(requiredText.safeParse("  ").error?.issues[0]?.message).toBe("required");
    expect(requiredText.safeParse("x".repeat(121)).error?.issues[0]?.message).toBe("tooLong");
  });
});
