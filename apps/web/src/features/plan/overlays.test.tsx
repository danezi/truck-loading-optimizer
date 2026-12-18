import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WORKSPACE_QUERY } from "../../app/media";
import { formatMass } from "../../lib/units";
import { json, PLAN, PLAN_PAGE, PLAN_PATH, planWith, REFUSED, server } from "../../test/plans";
import { renderApp } from "../../test/render";
import { capacityBand, COLOUR_MODES, colouring, goodsType } from "./colour-modes";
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

const STEPS = PLAN.instructions?.steps ?? [];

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
  await vi.waitFor(() => {
    expect(shown.props).toBeDefined();
  });
  return app;
}

function chooseColours(name: string) {
  fireEvent.click(screen.getByRole("button", { name: "Display" }));
  fireEvent.change(screen.getByRole("combobox", { name: "Colours" }), {
    target: { value: name },
  });
}

describe("[SI-05] [RE-01] [RE-02] loads at every step", () => {
  beforeEach(() => {
    shown.props = undefined;
    wideScreen();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the axle loads, the mass and the centre of gravity of the API at every step", async () => {
    expect(STEPS.length).toBeGreaterThan(1);
    expect(STEPS.every((step) => step.load.axles.length > 0)).toBe(true);
    await open();
    const kg = (value: number) => formatMass(Math.ceil(value), "metric", "en");
    for (const [index, step] of STEPS.entries()) {
      fireEvent.keyDown(document.body, { key: "ArrowRight" });
      const section = screen
        .getByRole("heading", { name: `Axles after step ${String(step.rank)}` })
        .closest("section");
      if (section === null) {
        throw new Error("no axle section");
      }
      const meters = within(section).getAllByRole("meter");
      expect(meters).toHaveLength(step.load.axles.length);
      step.load.axles.forEach((axle, i) => {
        const limit =
          axle.limit_kg === null ? "" : ` of ${formatMass(axle.limit_kg, "metric", "en")}`;
        expect(meters[i]?.getAttribute("aria-valuetext")).toContain(`${kg(axle.load_kg)}${limit}`);
      });
      expect(within(section).getByText(kg(step.load.mass_kg))).toBeDefined();
      const { x_cm, y_cm, z_cm } = step.load.centre_of_gravity;
      expect(scene().stepIndex).toBe(index);
      expect(scene().centre).toEqual([x_cm, y_cm, z_cm]);
    }
  });

  it("shows the full load's figures and centre of gravity without a step", async () => {
    await open();
    expect(scene().stepIndex).toBeNull();
    expect(screen.getByRole("heading", { name: "Axles, fully loaded" })).toBeDefined();
    const last = STEPS.at(-1);
    expect(last?.load.mass_kg).toBe(PLAN.figures.mass_kg);
    const { x_cm, y_cm, z_cm } = last?.load.centre_of_gravity ?? { x_cm: 0, y_cm: 0, z_cm: 0 };
    expect(scene().centre).toEqual([x_cm, y_cm, z_cm]);
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    fireEvent.click(screen.getByRole("switch", { name: "Centre of gravity" }));
    expect(scene().centre).toBeNull();
  });
});

describe("[SI-04] colour modes", () => {
  beforeEach(() => {
    shown.props = undefined;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("sorts load versus capacity into bands, never optimistic at a boundary", () => {
    expect(capacityBand(0, 0)).toBe("light");
    expect(capacityBand(0, null)).toBe("light");
    expect(capacityBand(50, 100)).toBe("light");
    expect(capacityBand(50.01, 100)).toBe("medium");
    expect(capacityBand(80, 100)).toBe("medium");
    expect(capacityBand(80.01, 100)).toBe("heavy");
    expect(capacityBand(100, 100)).toBe("heavy");
    expect(capacityBand(100.01, 100)).toBe("over");
    expect(capacityBand(1, 0)).toBe("over");
    expect(capacityBand(1, null)).toBe("unknown");
  });

  it("puts every unit into exactly one class of every mode", () => {
    const view = planView(PLAN);
    const simulation = simulationOf(view);
    for (const mode of COLOUR_MODES) {
      const { tints, legend } = colouring(mode, PLAN, simulation);
      if (mode === "packaging") {
        expect(tints.size).toBe(0);
        continue;
      }
      expect(tints.size).toBe(PLAN.plan.placements.length);
      expect(legend.reduce((sum, entry) => sum + entry.units, 0)).toBe(tints.size);
      expect(new Set(legend.map((entry) => entry.key)).size).toBe(legend.length);
    }
    const stops = colouring("stop", PLAN, simulation).legend.map((entry) => entry.stop);
    expect(stops).toEqual([1, 2, 3]);
    // Without steps (a refused plan) nothing is coloured by capacity.
    expect(colouring("capacity", PLAN, null).tints.size).toBe(0);
    const pallet = PLAN.plan.load_list.lines.find((line) => line.article.shape.kind === "pallet");
    expect(pallet && goodsType(pallet.article)).toBe("pallet");
  });

  it("colours the goods by stop and explains the colours with marks and names", async () => {
    await open();
    expect(scene().tints).toBeNull();
    expect(scene().stopLabels).toBe(true);
    chooseColours("stop");
    expect(scene().tints?.size).toBe(PLAN.plan.placements.length);
    const legend = screen.getByRole("region", { name: "By stop" });
    expect(within(legend).getAllByRole("listitem")).toHaveLength(3);
    expect(legend.textContent).toMatch(/items?/);
  });

  it("colours by load versus capacity with icons and texts, and hides the stop numbers", async () => {
    await open();
    chooseColours("capacity");
    expect(scene().stopLabels).toBe(false);
    const legend = screen.getByRole("region", { name: "Load versus capacity" });
    expect(within(legend).getByText(/dynamic factor included/)).toBeDefined();
    for (const item of within(legend).getAllByRole("listitem")) {
      expect(item.querySelector("svg")).not.toBeNull();
      expect(item.textContent).toMatch(/limit|Limit/);
    }
  });

  it("offers no load versus capacity for a refused plan", async () => {
    await open(REFUSED);
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    const option = screen.getByRole("option", { name: "Load versus capacity" });
    expect((option as HTMLOptionElement).disabled).toBe(true);
    expect(screen.getByText(/only for plans that passed the check/)).toBeDefined();
    // Nor a centre of gravity: there are no figures for a refused plan's steps.
    expect(scene().centre).toBeNull();
  });

  it("shows an unknown limit as unknown, not as light", () => {
    const blind = planWith((answer) => {
      for (const step of answer.instructions?.steps ?? []) {
        step.capacity = { load_n: 10, limit_n: null, nothing_on_top: false };
      }
    });
    const { legend } = colouring("capacity", blind, simulationOf(planView(blind)));
    expect(legend.map((entry) => entry.key)).toEqual(["unknown"]);
  });
});
