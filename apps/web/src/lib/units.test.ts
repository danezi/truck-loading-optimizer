import { describe, expect, it } from "vitest";

import { CM_PER_INCH, KG_PER_POUND, formatLength, formatMass } from "./units";

describe("[ER-03] metric and imperial units", () => {
  it("shows centimetres and kilograms in the language's number format", () => {
    expect(formatLength(120, "metric", "en")).toBe("120 cm");
    expect(formatMass(1200, "metric", "en")).toBe("1,200 kg");
    expect(formatMass(1200.5, "metric", "de")).toBe("1.200,5 kg");
  });

  it("converts to inches and pounds with the exact factors", () => {
    expect(formatLength(CM_PER_INCH * 10, "imperial", "en")).toBe("10 in");
    expect(formatMass(KG_PER_POUND * 100, "imperial", "en")).toBe("100 lb");
    expect(formatLength(120, "imperial", "en")).toBe("47.2 in");
  });

  it("refuses values that are not finite", () => {
    expect(() => formatLength(Number.NaN, "metric", "en")).toThrow(RangeError);
    expect(() => formatMass(Number.POSITIVE_INFINITY, "imperial", "en")).toThrow(RangeError);
  });
});
