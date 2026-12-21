import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WORKSPACE_QUERY } from "../../app/media";
import { formatVolume } from "../../lib/units";
import { json, PLAN, PLAN_PAGE, PLAN_PATH, planWith, REFUSED, server } from "../../test/plans";
import { renderApp } from "../../test/render";
import {
  FRAGILE,
  isFiltered,
  marksOf,
  matches,
  NO_FILTER,
  unitRows,
  unitSelection,
  type ControlFilter,
} from "./control";
import { planView } from "./model";
import type { PlanSceneProps } from "./scene/PlanScene";
import { simulationOf } from "./steps";

const shown = vi.hoisted((): { props: unknown } => ({ props: undefined }));
vi.mock("./scene/PlanScene", () => ({
  default: (props: PlanSceneProps) => {
    shown.props = props;
    return null;
  },
}));
const scene = () => shown.props as PlanSceneProps;

const VIEW = planView(PLAN);
const ROWS = unitRows(VIEW, simulationOf(VIEW));
const STEPS = PLAN.instructions?.steps ?? [];

function row(rank: number) {
  const found = ROWS.find((entry) => entry.rank === rank);
  if (found === undefined) {
    throw new Error(`no step ${String(rank)}`);
  }
  return found;
}

describe("[CF-01, CF-02] every unit of the finished load", () => {
  it("lists every placed unit in loading order with what the server says about it", () => {
    expect(ROWS.map((entry) => entry.rank)).toEqual(STEPS.map((step) => step.rank));
    for (const step of STEPS) {
      const found = row(step.rank);
      expect(found.id).toBe(step.unit_id);
      expect(found.support).toEqual(step.support);
      expect(found.neighbours).toEqual(step.neighbours);
      expect(found.onFloor).toBe(step.on_floor);
      expect(found.capacity?.loadN).toBe(step.capacity?.load_n);
    }
  });

  it("reads what a unit carries from the supports of the others", () => {
    for (const entry of ROWS) {
      const above = STEPS.filter((step) => step.support.includes(entry.rank)).map((s) => s.rank);
      expect(entry.carries).toEqual(above);
    }
    expect(ROWS.some((entry) => (entry.carries ?? []).length > 0)).toBe(true);
  });

  it("says nothing about supports, neighbours or loads of a refused plan", () => {
    const refused = unitRows(planView(REFUSED), null);
    expect(refused.length).toBeGreaterThan(0);
    for (const entry of refused) {
      expect(entry.support).toBeNull();
      expect(entry.carries).toBeNull();
      expect(entry.neighbours).toBeNull();
      expect(entry.capacity).toBeNull();
    }
  });
});

describe("[CF-03] filters", () => {
  const count = (filter: Partial<ControlFilter>) =>
    ROWS.filter((entry) => matches(entry, { ...NO_FILTER, ...filter })).length;

  it("keeps one stop, one kind of goods or the fragile goods, and combines them", () => {
    expect(count({})).toBe(ROWS.length);
    expect(count({ stop: 2 })).toBe(15);
    expect(count({ stop: "none" })).toBe(0);
    // The drinks are declared of medium fragility; the rest of low fragility.
    expect(count({ fragileOnly: true })).toBe(3);
    expect(count({ type: "crate" })).toBe(7);
    expect(count({ type: "crate", stop: 3 })).toBe(4);
    expect(count({ fragileOnly: true, stop: 2 })).toBe(0);
    expect(isFiltered(NO_FILTER)).toBe(false);
    expect(isFiltered({ ...NO_FILTER, fragileOnly: true })).toBe(true);
  });

  it("counts goods of unknown fragility as fragile, and low fragility as not (DM-03)", () => {
    expect([...FRAGILE].sort()).toEqual(["high", "medium", "unknown"]);
    const base = row(1);
    const fragile = (fragility: typeof base.fragility) =>
      matches(
        { ...base, fragility, fragile: FRAGILE.has(fragility) },
        {
          ...NO_FILTER,
          fragileOnly: true,
        },
      );
    expect(fragile("unknown")).toBe(true);
    expect(fragile("high")).toBe(true);
    expect(fragile("low")).toBe(false);
    expect(fragile("none")).toBe(false);
  });

  it("counts glass as fragile whatever its declared fragility", () => {
    const glass = unitRows(
      planView(
        planWith((answer) => {
          for (const line of answer.plan.load_list.lines) {
            line.article.contents.fragility = "low";
            line.article.contents.categories = ["glass"];
            for (const part of line.dismantled_parts ?? []) {
              part.article.contents.categories = ["glass"];
            }
          }
        }),
      ),
      null,
    );
    expect(glass.every((entry) => entry.fragile)).toBe(true);
    expect(ROWS.filter((entry) => entry.fragile)).toHaveLength(3);
  });
});

describe("[CF-02, CF-03] what the picture marks", () => {
  it("outlines a selected unit, thinly what carries it, and fades the rest", () => {
    const top = ROWS.find((entry) => (entry.support ?? []).length > 1);
    if (top === undefined) {
      throw new Error("no unit on two others");
    }
    const marks = marksOf(ROWS, unitSelection(top.id), NO_FILTER);
    expect([...marks.chosen]).toEqual([top.id]);
    expect([...marks.support].sort()).toEqual(
      (top.support ?? []).map((rank) => row(rank).id).sort(),
    );
    expect(marks.dimmed?.size).toBe(ROWS.length - 1 - (top.support ?? []).length);
  });

  it("outlines every unit of a selected line", () => {
    const marks = marksOf(ROWS, { line: "KE-130", unit: null }, NO_FILTER);
    expect(marks.chosen.size).toBe(16);
    expect(marks.support.size).toBe(0);
  });

  it("fades what the filters leave out, and nothing without them", () => {
    expect(marksOf(ROWS, null, NO_FILTER).dimmed).toBeNull();
    const marks = marksOf(ROWS, null, { ...NO_FILTER, stop: 2 });
    expect(marks.dimmed?.size).toBe(ROWS.length - 15);
    expect(marks.chosen.size).toBe(0);
  });

  it("fades both what the filters leave out and, while selected, what is not marked", () => {
    const top = ROWS.find((entry) => entry.stop === 2 && (entry.support ?? []).length > 0);
    if (top === undefined) {
      throw new Error("no stacked unit at stop 2");
    }
    const marks = marksOf(ROWS, unitSelection(top.id), { ...NO_FILTER, stop: 2 });
    const kept = new Set([top.id, ...(top.support ?? []).map((rank) => row(rank).id)]);
    for (const entry of ROWS) {
      expect(marks.dimmed?.has(entry.id)).toBe(!kept.has(entry.id));
    }
  });
});

// The desktop workspace: the inspector stands beside the 3D view.
function wideScreen() {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: query === WORKSPACE_QUERY,
        media: query,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }) as unknown as MediaQueryList,
  );
}

async function open(plan = PLAN) {
  const app = renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: () => json(plan) }) });
  // The first opening of the 3D view in a file loads its code: more than a second on CI.
  await vi.waitFor(
    () => {
      expect(shown.props).toBeDefined();
    },
    { timeout: 8000 },
  );
  fireEvent.mouseDown(screen.getByRole("tab", { name: "By unit" }));
  return app;
}

const unitList = () => screen.getByRole("list", { name: "By unit" });
const picture = () => screen.getByRole("img", { name: /^3D view of/ });

describe("[CF-01, CF-02, CF-03, CF-06] the control view", () => {
  beforeEach(() => {
    shown.props = undefined;
    wideScreen();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("selects a unit of the list in the picture and in the inspector", async () => {
    await open();
    expect(within(unitList()).getAllByRole("button")).toHaveLength(ROWS.length);
    const top = row(5);
    fireEvent.click(within(unitList()).getByRole("button", { name: /^Step 5,/ }));
    expect([...(scene().highlight?.chosen ?? [])]).toEqual([top.id]);
    expect([...(scene().highlight?.support ?? [])]).toEqual([row(1).id]);
    expect(picture().getAttribute("aria-label")).toContain(
      `The unit of step 5 (${top.name}) is outlined, and thinly what it rests on.`,
    );
    const card = screen.getByRole("heading", { name: `Step 5: ${top.name}` });
    const details = card.closest("section");
    if (details === null) {
      throw new Error("no details");
    }
    expect(within(details).getByText("Rests on")).toBeDefined();
    expect(
      within(details).getByText(
        /^0 kg on it, may carry up to [\d,]+ kg \(0%\), with the full load$/,
      ),
    ).toBeDefined();
    expect(within(details).getByText(/margin for bumps on the road \(×1\.3\)/)).toBeDefined();
    // Its neighbours can be selected in turn, and the focus follows to the new card.
    fireEvent.click(within(details).getByRole("button", { name: "Select step 6" }));
    expect([...(scene().highlight?.chosen ?? [])]).toEqual([row(6).id]);
    expect(document.activeElement?.textContent).toBe(`Step 6: ${row(6).name}`);
    expect(
      within(unitList())
        .getByRole("button", { name: /^Step 6,/ })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
    expect(scene().highlight?.chosen.size).toBe(0);
  });

  it("names the walls a unit touches among its neighbours", async () => {
    await open();
    const first = row(1);
    expect(first.walls).toContain("headboard");
    fireEvent.click(within(unitList()).getByRole("button", { name: /^Step 1,/ }));
    const details = screen
      .getByRole("heading", { name: `Step 1: ${first.name}` })
      .closest("section");
    if (details === null) {
      throw new Error("no details");
    }
    expect(within(details).getByText(/^the front wall/)).toBeDefined();
  });

  it("selects in the list the unit clicked in the picture", async () => {
    await open();
    const unit = row(20);
    act(() => {
      scene().onSelect(unit.id);
    });
    expect(
      within(unitList())
        .getByRole("button", { name: /^Step 20,/ })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByRole("heading", { name: `Step 20: ${unit.name}` })).toBeDefined();
  });

  it("filters by stop and fragile goods in the list and in the picture", async () => {
    await open();
    fireEvent.change(screen.getByRole("combobox", { name: "Stop" }), { target: { value: "2" } });
    expect(screen.getByText("15 of 50 units")).toBeDefined();
    expect(within(unitList()).getAllByRole("button")).toHaveLength(15);
    expect(scene().dimmed?.size).toBe(35);
    expect(screen.getByText("Filtered: 15 of 50 units")).toBeDefined();
    expect(picture().getAttribute("aria-label")).toContain(
      "15 of 50 units match the filters; the others are faded.",
    );
    fireEvent.change(screen.getByRole("combobox", { name: "Stop" }), { target: { value: "all" } });
    fireEvent.click(screen.getByRole("switch", { name: "Fragile goods only" }));
    expect(within(unitList()).getAllByRole("button")).toHaveLength(3);
    fireEvent.change(screen.getByRole("combobox", { name: "Stop" }), { target: { value: "2" } });
    expect(screen.getByText("No unit matches these filters.")).toBeDefined();
    expect(screen.getAllByRole("button", { name: "Clear filters" }).length).toBeGreaterThan(1);
    // The note over the picture ends every filter.
    const note = screen.getByText("Filtered: 0 of 50 units").parentElement;
    if (note === null) {
      throw new Error("no note");
    }
    fireEvent.click(within(note).getByRole("button", { name: "Clear filters" }));
    expect(within(unitList()).getAllByRole("button")).toHaveLength(50);
    expect(scene().dimmed).toBeNull();
  });

  it("shows what is left: volume, weight and unusable voids, as the server says", async () => {
    const found = PLAN.indicators;
    if (found === null || found === undefined) {
      throw new Error("no indicators");
    }
    await open();
    const section = screen.getByRole("heading", { name: "What is left" }).closest("section");
    if (section === null) {
      throw new Error("no section");
    }
    const volume = (cm3: number) => formatVolume(cm3, "metric", "en", "down");
    expect(within(section).getByText(volume(found.remaining_volume_cm3))).toBeDefined();
    expect(within(section).getByText("62.3% of the cargo space")).toBeDefined();
    expect(within(section).getByText("5,210 kg")).toBeDefined();
    expect(within(section).getByText(/^Total payload left\./)).toBeDefined();
    expect(within(section).getAllByText(volume(found.too_small_volume_cm3))).toHaveLength(2);
    expect(within(section).getByText("Out of reach")).toBeDefined();
    // The vehicle has no forbidden zone.
    expect(within(section).queryByText("Forbidden zones")).toBeNull();
    expect(within(section).getByText(/^Counted: empty space of at least 10 cm/)).toBeDefined();
  });

  it("says when the check could not confirm what is left, and gives nothing for a refusal", async () => {
    await open(planWith((answer) => (answer.indicators = null)));
    expect(screen.getByText("What is left could not be confirmed by the check.")).toBeDefined();
  });

  it("gives no supports or loads for a refused plan", async () => {
    await open(REFUSED);
    expect(screen.queryByRole("heading", { name: "What is left" })).toBeNull();
    const first = unitRows(planView(REFUSED), null)[0];
    if (first === undefined) {
      throw new Error("no unit");
    }
    fireEvent.click(
      within(unitList()).getByRole("button", {
        name: new RegExp(`^Position ${String(first.rank)},`),
      }),
    );
    expect(
      screen.getByRole("heading", { name: `Position ${String(first.rank)}: ${first.name}` }),
    ).toBeDefined();
    expect(screen.queryByText("Rests on")).toBeNull();
    expect(screen.queryByText("Load received and admissible")).toBeNull();
    expect(screen.getAllByText(/^This plan is refused: the positions/).length).toBeGreaterThan(1);
  });
});
