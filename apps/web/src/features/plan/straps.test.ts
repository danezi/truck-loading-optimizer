import { describe, expect, it } from "vitest";

import { strapsAt, type StrapStep } from "./straps";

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
  });

  it("shows each strap from the step it is applied after, and all with the whole load", () => {
    const straps = [strap(2), strap(5)];
    expect(strapsAt(straps, 0)).toEqual([]);
    expect(strapsAt(straps, 1).map((s) => s.afterStep)).toEqual([2]);
    expect(strapsAt(straps, 4).map((s) => s.afterStep)).toEqual([2, 5]);
    expect(strapsAt(straps, null)).toHaveLength(2);
  });
});
