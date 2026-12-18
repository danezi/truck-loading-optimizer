import { describe, expect, it } from "vitest";

import {
  CM_PER_INCH,
  KG_PER_POUND,
  formatLength,
  formatLoadShare,
  formatMass,
  formatShare,
  formatSize,
  formatForce,
  formatVolume,
  CM3_PER_CUBIC_FOOT,
  N_PER_POUND_FORCE,
} from "./units";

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

describe("[RE-02] shares and sizes", () => {
  it("rounds a load up, so that a load above its limit never reads 100 %", () => {
    expect(formatLoadShare(0.812, "en")).toBe("81.2%");
    expect(formatLoadShare(1.00001, "en")).toBe("100.1%");
    expect(formatLoadShare(1, "en")).toBe("100%");
    expect(formatLoadShare(-0.00001, "en")).toBe("0%");
    expect(formatShare(0.36944, "de")).toMatch(/^36,9\s%$/);
    expect(() => formatShare(Number.NaN, "en")).toThrow(RangeError);
  });

  it("writes the three sides of a box with one unit", () => {
    expect(formatSize([120, 80, 125], "metric", "en")).toBe("120 × 80 × 125 cm");
    expect(formatSize([254, 127, 25.4], "imperial", "en")).toBe("100 × 50 × 10 in");
    expect(() => formatSize([Number.NaN, 1, 1], "metric", "en")).toThrow(RangeError);
  });
});

describe("[CF-06] [CF-02] volumes and forces", () => {
  it("writes volumes in cubic metres or cubic feet", () => {
    expect(formatVolume(28_567_000, "metric", "en")).toBe("28.57 m³");
    expect(formatVolume(353_000, "metric", "de")).toBe("0,35 m³");
    expect(formatVolume(100 * CM3_PER_CUBIC_FOOT, "imperial", "en")).toBe("100 ft³");
    expect(() => formatVolume(Number.POSITIVE_INFINITY, "metric", "en")).toThrow(RangeError);
  });

  it("rounds a load up and a limit down at the shown precision", () => {
    expect(formatForce(849.2, "metric", "en", "up")).toBe("850 N");
    expect(formatForce(849.8, "metric", "en", "down")).toBe("849 N");
    expect(formatForce(3_410, "metric", "en", "up")).toBe("3.5 kN");
    expect(formatForce(3_490, "metric", "en", "down")).toBe("3.4 kN");
    expect(formatForce(3_400, "metric", "en", "up")).toBe("3.4 kN");
    expect(formatForce(100 * N_PER_POUND_FORCE, "imperial", "en", "down")).toBe("100 lbf");
    expect(formatForce(0, "metric", "en", "up")).toBe("0 N");
    expect(() => formatForce(Number.NaN, "metric", "en", "up")).toThrow(RangeError);
  });
});
