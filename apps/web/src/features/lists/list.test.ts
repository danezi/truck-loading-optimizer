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

// A completion of one line at a stop.
const atStop = (stop: string, sequenceKnown = true): Completion => {
  const line = tour.answer.load_list?.lines[0];
  if (line === undefined) {
    throw new Error("the fixture's tour has lines");
  }
  return {
    load_list: {
      name: "x",
      lines: [{ ...line, stop_id: stop }],
      stops: [{ id: stop, sequence: 1, name: null }],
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

  it("asks for the server's estimate again instead of keeping an old one", () => {
    const list = removal.answer.load_list;
    const draft = list && draftOf(list);
    const [books] = draft ? gapsOf(draft) : [];
    expect(books).toMatchObject({ id: "L3", gross_mass_kg: null, length_cm: 60 });
    expect(list && draft && loadListOf(draft, estimatesOf(removal.answer))?.lines).toEqual(
      list?.lines,
    );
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
    const known = withImport(EMPTY_LIST, atStop("A"), "a.csv");
    expect(known.stopsAssumed).toBe(false);
    expect(withImport(EMPTY_LIST, atStop("A", false), "a.csv").stopsAssumed).toBe(true);
    // Two files know their own order only.
    const both = withImport(known, atStop("B"), "b.csv");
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

describe("[LI-04] stops", () => {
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
