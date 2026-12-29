import { describe, expect, it } from "vitest";

import { DATA } from "../../test/data-server";
import { emptyGoods } from "../articles/goods";
import {
  draftOf,
  EMPTY_LIST,
  estimatesOf,
  gapsOf,
  issuesOf,
  loadListOf,
  newRow,
  nextId,
  totalsOf,
  withImport,
  withMovedStop,
  withoutStop,
  withRow,
  withStop,
  type Completion,
} from "./list";

const { tour, removal } = DATA.files;
const stored = DATA.lists[0].load_list;
const ids = (list: { rows: readonly { id: string }[] }) => list.rows.map(({ id }) => id);

// A completion with a line at each stop, unloaded in this order.
const atStops = (stops: readonly string[], sequenceKnown = true): Completion => {
  const line = tour.answer.load_list?.lines[0];
  if (line === undefined) {
    throw new Error("the fixture's tour has lines");
  }
  return {
    load_list: {
      name: "x",
      lines: stops.map((stop, index) => ({ ...line, id: `L${String(index + 2)}`, stop_id: stop })),
      stops: stops.map((id, index) => ({ id, sequence: index + 1, name: null })),
    },
    excluded: [],
    incomplete: [],
    findings: sequenceKnown
      ? []
      : [{ code: "stop_order_assumed", severity: "warning", line_id: line.id, message: "x" }],
  };
};

describe("[LI-01] load list in the editor", () => {
  it("gives a stored list back unchanged when nothing was edited", () => {
    expect(loadListOf(draftOf(stored), new Map())).toEqual(stored);
  });

  it("[MA-08] keeps the currency and the customer requirements it does not show", () => {
    const [first, ...others] = stored.lines;
    const wanted = { facing: { face: "+L", toward: "rear" }, travel_axis: "L", accessible: true };
    const list = {
      ...stored,
      currency: "EUR",
      lines: first ? [{ ...first, customer_requirements: wanted }, ...others] : others,
    } as typeof stored;
    expect(loadListOf(draftOf(list), new Map())).toEqual(list);
  });

  it("[DM-02] keeps stored estimates and has only missing weights estimated", () => {
    const draft = withImport(EMPTY_LIST, removal.answer, "removal.csv");
    expect(gapsOf(draft).map(({ id }) => id)).toEqual(["L2"]); // the size is missing
    expect(loadListOf(draft, new Map())?.lines).toEqual(removal.answer.load_list?.lines);
    const [, books] = draft.rows;
    const cleared = books && { ...books, goods: { ...books.goods, massKg: null, massLowKg: null } };
    const again = cleared ? withRow(draft, cleared) : draft;
    expect(gapsOf(again)[1]).toMatchObject({ id: "L3", gross_mass_kg: null, length_cm: 60 });
    expect(loadListOf(again, estimatesOf(removal.answer))?.lines).toEqual(
      removal.answer.load_list?.lines,
    );
  });

  it("adds up pieces and weight, and says when a part is an estimate", () => {
    expect(totalsOf(draftOf(stored), undefined)).toEqual({
      pieces: 10,
      massKg: 3 * 480 + 2 * 145.5 + 260 + 4 * 35,
      estimated: false,
    });
    const gap = withRow(draftOf(stored), newRow(EMPTY_LIST, emptyGoods()));
    expect(totalsOf(gap, undefined)).toMatchObject({ pieces: 11, massKg: null });
    const estimates = new Map([["L1", { lowKg: 1, highKg: 2 }]]);
    expect(totalsOf(gap, estimates)).toMatchObject({ massKg: 2133, estimated: true });
  });

  it("numbers new lines after the highest one", () => {
    expect(nextId([])).toBe("L1");
    expect(nextId([{ id: "L9" }, { id: "L10" }, { id: "sofa" }])).toBe("L11");
  });

  it("never saves a line without its size or its stop", () => {
    const draft = withRow(withStop(draftOf(stored)), newRow(EMPTY_LIST, emptyGoods()));
    expect(loadListOf(draft, new Map())?.lines).toHaveLength(stored.lines.length);
    const lost = withoutStop(draftOf(stored), stored.stops[0]?.id ?? "");
    expect(loadListOf(lost, new Map())?.lines).toHaveLength(2);
    expect(issuesOf(lost, [])).toEqual([
      { code: "stop_missing", lineId: "L2", blocking: true },
      { code: "stop_missing", lineId: "L3", blocking: true },
    ]);
  });
});

describe("[SA-02] imported files in the editor", () => {
  it("takes over every line, also those with gaps, and names the list", () => {
    const draft = withImport(EMPTY_LIST, removal.answer, "Umzug Mai.csv");
    expect(draft.name).toBe("Umzug Mai");
    expect(ids(draft)).toEqual(["L2", "L3", "L4"]);
    expect(draft.rows[0]?.goods).toMatchObject({
      designation: "Washing machine",
      shape: null,
      massKg: 70,
    });
  });

  it("adds to a list without touching what is there", () => {
    const first = withImport(EMPTY_LIST, tour.answer, "tour.csv");
    const both = withImport(first, removal.answer, "other.csv");
    expect(both.name).toBe("tour");
    expect(both.rows.slice(0, 4)).toEqual(first.rows);
    expect(ids(both)).toEqual(["L2", "L3", "L4", "L5", "L6", "L7", "L8"]);
    expect(both.stops).toEqual(first.stops);
  });

  it("says when the order of the stops is a guess", () => {
    const known = withImport(EMPTY_LIST, atStops(["A"]), "a.csv");
    expect(known.stopsAssumed).toBe(false);
    expect(withImport(EMPTY_LIST, atStops(["A"], false), "a.csv").stopsAssumed).toBe(true);
    // Two files know their own order only.
    const both = withImport(known, atStops(["B"]), "b.csv");
    expect(both.stops.map(({ id }) => id)).toEqual(["A", "B"]);
    expect(issuesOf(both, [])).toEqual([
      { code: "stop_order_assumed", lineId: null, blocking: false },
    ]);
    expect(withMovedStop(both, 1, -1)).toMatchObject({
      stops: [{ id: "B" }, { id: "A" }],
      stopsAssumed: false,
    });
  });
});

describe("[ST-05] openings in use", () => {
  it("keeps the declared sides of the list and of each stop, and null when none", () => {
    const declared = {
      ...stored,
      loading_openings: ["rear", "left"],
      stops: stored.stops.map((stop, index) => ({
        ...stop,
        openings: index === 0 ? ["right"] : null,
      })),
    } as typeof stored;
    expect(loadListOf(draftOf(declared), new Map())).toEqual(declared);
    const draft = draftOf(stored);
    expect(draft.loadingOpenings).toBeNull();
    expect(loadListOf(draft, new Map())?.loading_openings).toBeNull();
  });

  it("keeps the declared openings and the currency when a file is imported", () => {
    const draft = { ...draftOf(stored), loadingOpenings: ["left"] as const, currency: "EUR" };
    const merged = withImport(draft, atStops(["A"]), "b.csv");
    expect(merged.loadingOpenings).toEqual(["left"]);
    expect(merged.currency).toBe("EUR");
  });
});

describe("[ST-05] fork reach at a side opening", () => {
  it("keeps a declared reach, and null when none", () => {
    const declared = {
      ...stored,
      loading_openings: ["left"],
      fork_side_reach_cm: 180,
    } as typeof stored;
    expect(draftOf(declared).forkSideReachCm).toBe(180);
    expect(loadListOf(draftOf(declared), new Map())).toEqual(declared);
    expect(loadListOf(draftOf(stored), new Map())?.fork_side_reach_cm).toBeNull();
  });

  it("keeps the declared reach when a file is imported", () => {
    const draft = { ...draftOf(stored), forkSideReachCm: 200 };
    expect(withImport(draft, atStops(["A"]), "b.csv").forkSideReachCm).toBe(200);
  });
});

describe("[LI-04] stops", () => {
  // The order in the list first, then the order in the file, then whether it must be confirmed.
  it.each([
    [["A"], ["B", "A"], true],
    [["A", "B"], ["B", "A"], true],
    [["A", "B"], ["B"], false],
    [["A"], ["A", "B"], false],
    [["A", "B"], ["A", "C"], true],
    [[], ["B", "A"], false],
  ])("never turns the order of a file round silently: %j + %j", (before, file, assumed) => {
    const draft = withImport(EMPTY_LIST, atStops(before), "a.csv");
    const merged = withImport(draft, atStops(file), "b.csv");
    expect(merged.stopsAssumed).toBe(assumed);
    expect(issuesOf(merged, []).some(({ code }) => code === "stop_order_assumed")).toBe(assumed);
  });

  it("gives every line to the first stop and takes it back with the last", () => {
    const line = newRow(EMPTY_LIST, emptyGoods());
    const one = withStop(withRow(EMPTY_LIST, line));
    expect(one.rows[0]?.stopId).toBe("S1");
    const two = withStop(one);
    expect(two.rows[0]?.stopId).toBe("S1");
    expect(newRow(two).stopId).toBe("S2");
    const none = withoutStop(withoutStop(two, "S2"), "S1");
    expect(none.rows[0]?.stopId).toBeNull();
    expect(issuesOf(none, [])).toEqual([]);
  });
});

describe("[SA-05] findings", () => {
  it("lists each line and kind once, blocking ones first", () => {
    const draft = withImport(EMPTY_LIST, removal.answer, "a.csv");
    const issues = issuesOf(draft, removal.answer.findings);
    expect(issues.map(({ code, lineId, blocking }) => [code, lineId, blocking])).toEqual([
      ["missing_dimensions", "L2", true],
      ["estimated_mass", "L3", false],
      ["suspicious_density", "L4", false],
      ["unknown_fragility", "L4", false],
    ]);
  });
});
