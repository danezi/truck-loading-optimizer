import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WORKSPACE_QUERY } from "../../app/media";
import { json, PLAN, PLAN_PAGE, PLAN_PATH, planWith, REFUSED, server } from "../../test/plans";
import { renderApp } from "../../test/render";
import fillFixture from "../../test/fixtures/fill.json";
import { gapsOf, itemChoices, type FreeSpaces, type Suggestions } from "./fill";
import { planView, type PlanAnswer } from "./model";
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

// Written by tools/web/plan_fixture.py with the engine and the validator (P1.43).
const FILL = fillFixture as unknown as {
  free_spaces: FreeSpaces;
  line_id: string;
  suggestions: Suggestions;
  added: PlanAnswer;
};
const VIEW = planView(PLAN);

describe("[RP-04] gaps to secure", () => {
  it("lists every void hint of the steps with its step and unit", () => {
    const simulation = simulationOf(VIEW);
    const names = new Map(VIEW.boxes.map((box) => [box.id, box.lineId]));
    const gaps = gapsOf(simulation, names);
    const hints = (PLAN.instructions?.steps ?? []).flatMap((step) =>
      step.hints.map((hint) => [step.rank, hint.kind]),
    );
    expect(gaps.map((gap) => [gap.rank, gap.hint.kind])).toEqual(hints);
    expect(gaps.length).toBeGreaterThan(0);
    expect(gapsOf(null, names)).toEqual([]);
  });
});

describe("[RP-01, RP-02] what can be added", () => {
  it("offers one more piece of every line on board under a new id, and every unit left out", () => {
    const choices = itemChoices(VIEW);
    const lines = PLAN.plan.load_list.lines;
    expect(choices.filter((choice) => choice.kind === "more")).toHaveLength(lines.length);
    const ids = new Set(lines.map((line) => line.id));
    for (const choice of choices) {
      const line = "line" in choice.item ? choice.item.line : null;
      expect(line?.quantity).toBe(1);
      expect(ids.has(line?.id ?? "")).toBe(false);
    }
    // The fixture's item is the one the web app makes.
    const more = choices.find((choice) => choice.key === `more ${FILL.line_id}`);
    expect(more?.item).toEqual(fillFixture.item);
    const left = itemChoices(
      planView(
        planWith((answer) => {
          answer.plan.unplaced = [{ unit_id: `${FILL.line_id}/1`, reason: "no_space" }];
        }),
      ),
    );
    expect(left.filter((choice) => choice.kind === "left").map((choice) => choice.item)).toEqual([
      { unit_id: `${FILL.line_id}/1` },
    ]);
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

async function open(plan: PlanAnswer = PLAN, added: PlanAnswer = FILL.added) {
  const app = renderApp({
    path: PLAN_PAGE,
    fetch: server({
      [PLAN_PATH]: () => json(plan),
      [`${PLAN_PATH}/free-spaces`]: () =>
        plan.status === "refused"
          ? json({ error: { code: "conflict" } }, 409)
          : json(FILL.free_spaces),
      [`${PLAN_PATH}/suggestions`]: () => json(FILL.suggestions),
      [`${PLAN_PATH}/items`]: () => json(added, 201),
      [`/v1/plans/${FILL.added.id}`]: () => json(FILL.added),
    }),
  });
  // The first opening of the 3D view in a file loads its code: more than a second on CI.
  await vi.waitFor(
    () => {
      expect(shown.props).toBeDefined();
    },
    { timeout: 8000 },
  );
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Free space" }));
  return app;
}

describe("[CF-04, CF-05, RP-01, RP-04] the free-space panel", () => {
  beforeEach(() => {
    shown.props = undefined;
    wideScreen();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists the free spaces by rank and shows the chosen one in 3D with its size", async () => {
    await open();
    const list = await screen.findByRole("list", { name: "Free spaces" });
    const spaces = FILL.free_spaces.spaces;
    const loadable = spaces.filter((space) => space.admissible_load_kg > 0);
    // Spaces that may take a load come first; the others are listed apart, as volume only.
    expect(within(list).getAllByRole("button")).toHaveLength(loadable.length);
    const volumeOnly = screen.getByRole("list", { name: "No load allowed (volume only)" });
    expect(within(volumeOnly).getAllByRole("button")).toHaveLength(spaces.length - loadable.length);
    expect(within(volumeOnly).getAllByText(/nothing may go here/)).toHaveLength(
      spaces.length - loadable.length,
    );
    expect(
      screen
        .getByText(`${String(loadable.length)} of ${String(spaces.length)} spaces can take a load`)
        .getAttribute("role"),
    ).toBe("status");
    // The best space that may take a load is shown from the start, glowing with its size.
    const best = spaces.find((space) => space.admissible_load_kg > 0);
    const first = within(list).getByRole("button", {
      name: new RegExp(`^Space ${String(best?.rank)},`),
    });
    expect(first.getAttribute("aria-pressed")).toBe("true");
    await waitFor(() => {
      expect(scene().volumes?.map((volume) => volume.kind)).toEqual(["space", "area"]);
    });
    const [volume, area] = scene().volumes ?? [];
    const box = best?.box;
    expect(volume?.origin).toEqual([box?.x_cm, box?.y_cm, box?.z_cm]);
    expect(volume?.label).toMatch(/^\d+ × \d+ × \d+ cm$/);
    // CF-04: on top of the load the admissible load holds on its load area only, drawn and
    // named, never on the whole space.
    const where = best?.load_area;
    expect(area?.origin).toEqual([where?.x_cm, where?.y_cm, where?.z_cm]);
    expect(area?.size.slice(0, 2)).toEqual([where?.length_cm, where?.width_cm]);
    // Facts in words: floor, reach and the estimated load with its area.
    expect(first.textContent).toMatch(/on top of the load/);
    expect(first.textContent).toMatch(
      new RegExp(
        `up to [\\d,]+ kg on an area of ${String(where?.length_cm)} cm × ${String(where?.width_cm)} cm, estimate`,
      ),
    );
    expect(screen.getByText(/^Spaces overlap/)).toBeDefined();
    // Another one replaces it; pressing it again hides it.
    const second = within(volumeOnly).getByRole("button", { name: /^Space 1,/ });
    fireEvent.click(second);
    expect(second.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(second);
    await waitFor(() => {
      expect(scene().volumes).toEqual([]);
    });
  });

  it("names every gap with its securing measure and selects its unit", async () => {
    await open();
    const section = screen.getByRole("heading", { name: "Gaps to secure" }).closest("section");
    if (section === null) {
      throw new Error("no section");
    }
    expect(
      within(section).getAllByText(/^Void of .+: secure it with .+\.$/).length,
    ).toBeGreaterThan(0);
    const [button] = within(section).getAllByRole("button", { name: /^Select step \d+$/ });
    if (button === undefined) {
      throw new Error("no gap");
    }
    fireEvent.click(button);
    expect(scene().highlight?.chosen.size).toBe(1);
  });

  it("finds checked places for one more item, previews one and loads it into a new plan", async () => {
    const { router } = await open();
    fireEvent.change(screen.getByRole("combobox", { name: "Item" }), {
      target: { value: `more ${FILL.line_id}` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find places" }));
    const places = await screen.findByRole("list", { name: "Checked places" });
    expect(within(places).getAllByRole("button")).toHaveLength(FILL.suggestions.suggestions.length);
    // Nothing to load before a place is chosen.
    const load = screen.getByRole("button", { name: "Load it here" });
    expect(load).toHaveProperty("disabled", true);
    fireEvent.click(within(places).getByRole("button", { name: /^Place 1,/ }));
    await waitFor(() => {
      expect(scene().volumes?.map((volume) => volume.kind)).toContain("place");
    });
    const place = scene().volumes?.find((volume) => volume.kind === "place");
    const best = FILL.suggestions.suggestions[0];
    expect(place?.origin).toEqual([best?.x_cm, best?.y_cm, best?.z_cm]);
    expect(screen.getByRole("img", { name: /^3D view of/ }).getAttribute("aria-label")).toContain(
      "Place 1 for",
    );
    expect(screen.getByText(/^The plan with the item is checked again/)).toBeDefined();
    // While a place is previewed it is the only glow, labelled with the item.
    expect(scene().volumes?.map((volume) => volume.kind)).toEqual(["place"]);
    expect(place?.label).toMatch(/^Place 1 · \S/);
    await act(async () => {
      fireEvent.click(load);
      await Promise.resolve();
    });
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/plans/${FILL.added.id}`);
    });
    // The new plan says it is new, opens on the free space and links back to the unchanged one.
    const added = await screen.findByText("Item added");
    expect(added.closest("[role=status]")?.textContent).toMatch(/previous one is unchanged/);
    expect(
      screen.getByRole("link", { name: "Back to the previous plan" }).getAttribute("href"),
    ).toBe(`/plans/${PLAN.id}`);
    expect(screen.getByRole("tab", { name: "Free space" }).getAttribute("aria-selected")).toBe(
      "true",
    );
  });

  it("stays on the plan and says so when the check refuses the plan with the item", async () => {
    const { router } = await open(PLAN, { ...FILL.added, status: "refused" });
    fireEvent.change(screen.getByRole("combobox", { name: "Item" }), {
      target: { value: `more ${FILL.line_id}` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find places" }));
    const places = await screen.findByRole("list", { name: "Checked places" });
    // The search result is announced through a region that was there before it.
    expect(screen.getByText(/^\d+ checked places? found$/).getAttribute("aria-live")).toBe(
      "polite",
    );
    // A disabled "Load it here" says why.
    const load = screen.getByRole("button", { name: "Load it here" });
    expect(load.getAttribute("aria-describedby")).not.toBeNull();
    expect(screen.getByText("Choose a place to preview it.")).toBeDefined();
    fireEvent.click(within(places).getByRole("button", { name: /^Place 1,/ }));
    await act(async () => {
      fireEvent.click(load);
      await Promise.resolve();
    });
    expect(await screen.findByText(/^The check refused the plan with this item/)).toBeDefined();
    expect(router.state.location.pathname).toBe(`/plans/${PLAN.id}`);
  });

  it("says that a refused plan has no free spaces", async () => {
    await open(REFUSED);
    expect(screen.getByText("A refused plan has no free spaces to fill.")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Find places" })).toBeNull();
  });
});
