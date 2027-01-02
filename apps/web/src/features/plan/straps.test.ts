import type { TFunction } from "i18next";
import { describe, expect, it } from "vitest";

import { strapsAt, tensionText, type StrapStep } from "./straps";

describe("[AR-05] straps in place at a playback step", () => {
  const strap = (afterStep: number): StrapStep => ({
    number: afterStep,
    afterStep,
    creditedTo: "A/1",
    xCm: 100,
    left: [100, -5, 0],
    right: [100, 253, 0],
    path: [],
    problem: null,
    stfN: 2500,
    stfMaxN: 5000,
    edgeProtectors: [],
  });

  it("shows each strap from the step it is applied after, and all with the whole load", () => {
    const straps = [strap(2), strap(5)];
    expect(strapsAt(straps, 0)).toEqual([]);
    expect(strapsAt(straps, 1).map((s) => s.afterStep)).toEqual([2]);
    expect(strapsAt(straps, 4).map((s) => s.afterStep)).toEqual([2, 5]);
    expect(strapsAt(straps, null)).toHaveLength(2);
  });
});

describe("[AR-05] the tension line of a strap", () => {
  const t = ((key: string, words: Record<string, string>) =>
    `${key} ${JSON.stringify(words)}`) as unknown as TFunction;

  it("gives the range, the floor rounded up and the ceiling down", () => {
    expect(tensionText({ stfN: 2505, stfMaxN: 5009 }, t, "en")).toBe(
      'steps.strapStf {"stf":"251","max":"500"}',
    );
  });

  it("gives one exact value, never an inverted range, when floor and ceiling meet", () => {
    expect(tensionText({ stfN: 2505, stfMaxN: 2505 }, t, "en")).toBe(
      'steps.strapStfExact {"stf":"250.5"}',
    );
    expect(tensionText({ stfN: 2500, stfMaxN: 2500 }, t, "de")).toBe(
      'steps.strapStfExact {"stf":"250"}',
    );
  });

  it("keeps the floor without a ceiling, and says nothing without an STF", () => {
    expect(tensionText({ stfN: 2500, stfMaxN: null }, t, "en")).toBe(
      'steps.strapStfMin {"stf":"250"}',
    );
    expect(tensionText({ stfN: null, stfMaxN: 5000 }, t, "en")).toBeNull();
  });
});
