import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { json, PLAN, PLAN_PAGE, PLAN_PATH, planWith, server } from "../../test/plans";
import { renderApp } from "../../test/render";
import type { PlanSceneProps } from "./scene/PlanScene";

// jsdom has no graphics card: the picture itself is replaced by what it was asked to show.
const shown = vi.hoisted((): { props: unknown; broken: boolean } => ({
  props: undefined,
  broken: false,
}));
vi.mock("./scene/PlanScene", () => ({
  default: (props: PlanSceneProps) => {
    if (shown.broken) {
      throw new Error("no picture");
    }
    shown.props = props;
    return null;
  },
}));
const scene = () => shown.props as PlanSceneProps;

beforeEach(() => {
  shown.broken = false;
  shown.props = undefined;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
});
afterEach(() => {
  vi.restoreAllMocks();
});

async function open(plan = PLAN) {
  const app = renderApp({
    path: PLAN_PAGE,
    fetch: server({ [PLAN_PATH]: () => json(plan) }),
  });
  // The first opening of the 3D view in a file loads its code: more than a second on CI.
  await vi.waitFor(
    () => {
      expect(shown.props).toBeDefined();
    },
    { timeout: 8000 },
  );
  return app;
}

const display = () => {
  fireEvent.click(screen.getByRole("button", { name: "Display" }));
};

describe("[SI-01] 3D view of a plan", () => {
  it("says that it is being prepared, then shows the picture with a description", async () => {
    await open();
    const picture = screen.getByRole("img", { name: /^3D view of .* with 50 units/ });
    expect(picture.dataset.ready).toBe("false");
    expect(screen.getByText("Preparing the 3D view…")).toBeDefined();
    act(() => {
      scene().onReady();
    });
    expect(picture.dataset.ready).toBe("true");
    expect(screen.queryByText("Preparing the 3D view…")).toBeNull();
  });

  it("offers views, turning, zooming, walls and section without a mouse", async () => {
    await open();
    expect(scene().move).toEqual({ kind: "view", view: "overview" });
    fireEvent.click(screen.getByRole("button", { name: "Doors" }));
    expect(scene().move).toEqual({ kind: "view", view: "doors" });
    fireEvent.click(screen.getByRole("button", { name: "Closer" }));
    const zoom = scene().move;
    expect(zoom).toMatchObject({ kind: "zoom" });
    // The same button again is a new wish.
    fireEvent.click(screen.getByRole("button", { name: "Closer" }));
    expect(scene().move).not.toBe(zoom);
    fireEvent.click(screen.getByRole("button", { name: "Turn to the left" }));
    expect(scene().move).toMatchObject({ kind: "turn" });

    display();
    fireEvent.change(screen.getByRole("combobox", { name: "Walls" }), {
      target: { value: "glass" },
    });
    expect(scene().walls).toBe("glass");

    const section = screen.getByRole("slider", { name: "Section to" });
    expect(section.getAttribute("aria-valuetext")).toBe("Doors");
    fireEvent.change(section, { target: { value: "300" } });
    expect(scene().sectionCm).toBe(300);
    expect(section.getAttribute("aria-valuetext")).toBe("300 cm");
    fireEvent.change(section, { target: { value: "720" } });
    expect(scene().sectionCm).toBeNull();
  });

  it("selects in the load list what was clicked in the picture", async () => {
    await open();
    act(() => {
      scene().onSelect("KE-110/2");
    });
    expect([...(scene().highlight?.chosen ?? [])]).toEqual(["KE-110/2"]);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Load list" }));
    expect(
      screen.getByRole("button", { name: /^Drinks, Euro pallet/ }).getAttribute("aria-pressed"),
    ).toBe("true");
  });

  it("switches to the drawing and back, and remembers it", async () => {
    const { services } = await open();
    fireEvent.click(screen.getByRole("button", { name: "Drawing" }));
    expect(screen.getByRole("img", { name: /^Side view of/ })).toBeDefined();
    expect(services.workspace.getState().view).toBe("drawing");
    fireEvent.click(screen.getByRole("button", { name: "Show in 3D" }));
    expect(screen.getByRole("img", { name: /^3D view of/ })).toBeDefined();
  });

  it("falls back to the drawing when the graphics card gives up", async () => {
    await open();
    act(() => {
      scene().onLost();
    });
    expect(screen.getByRole("img", { name: /^Side view of/ })).toBeDefined();
    expect(screen.getByText(/^The 3D view has stopped/)).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Try the 3D view again" }));
    expect(screen.getByRole("img", { name: /^3D view of/ })).toBeDefined();
  });

  it("falls back to the drawing when the picture fails, and keeps the plan", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    shown.broken = true;
    renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: () => json(PLAN) }) });
    expect(await screen.findByText(/^The 3D view has stopped/)).toBeDefined();
    expect(screen.getByRole("img", { name: /^Side view of/ })).toBeDefined();
    expect(screen.getByText("36.9%")).toBeDefined();
  });

  it("marks the view on screen until the user turns the picture", async () => {
    await open();
    const pressed = () =>
      within(screen.getByRole("group", { name: "3D view controls" }))
        .queryAllByRole("button", { pressed: true })
        .map((button) => button.textContent);
    expect(pressed()).toEqual(["Overview"]);
    fireEvent.click(screen.getByRole("button", { name: "Top" }));
    expect(pressed()).toEqual(["Top"]);
    act(() => {
      scene().onFree();
    });
    expect(pressed()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    fireEvent.click(screen.getByRole("button", { name: "Further away" }));
    expect(pressed()).toEqual([]);
  });

  it("the section can be switched off whatever the length of the vehicle", async () => {
    await open(
      planWith((answer) => {
        answer.plan.vehicle.interior.length_cm = 1362;
      }),
    );
    display();
    const section = screen.getByRole("slider", { name: "Section to" });
    fireEvent.change(section, { target: { value: "1360" } });
    expect(scene().sectionCm).toBe(1360);
    fireEvent.change(section, { target: { value: "1365" } });
    expect(section.getAttribute("max")).toBe("1365");
    expect(scene().sectionCm).toBeNull();
  });

  it("says when the section hides the selected item, and ends it", async () => {
    await open();
    act(() => {
      scene().onSelect("KE-110/1");
    });
    display();
    fireEvent.change(screen.getByRole("slider", { name: "Section to" }), {
      target: { value: "100" },
    });
    expect(screen.getByText("Cut at 100 cm")).toBeDefined();
    expect(screen.getByText("The selected item lies outside the section.")).toBeDefined();
    fireEvent.click(screen.getByText("End section"));
    expect(scene().sectionCm).toBeNull();
    expect(screen.queryByText("Cut at 100 cm")).toBeNull();
  });

  it("[CF-03] cuts a slice along the length, and says when the selected item is outside it", async () => {
    await open();
    act(() => {
      scene().onSelect("KE-110/1");
    });
    display();
    const start = screen.getByRole("slider", { name: "Section from" });
    expect(start.getAttribute("aria-valuetext")).toBe("Front wall");
    fireEvent.change(start, { target: { value: "300" } });
    fireEvent.change(screen.getByRole("slider", { name: "Section to" }), {
      target: { value: "500" },
    });
    expect(scene().sliceFromCm).toBe(300);
    expect(scene().sectionCm).toBe(500);
    // The end cannot come before the start, nor the start after the end.
    expect(screen.getByRole("slider", { name: "Section to" }).getAttribute("min")).toBe("305");
    expect(start.getAttribute("max")).toBe("495");
    expect(screen.getByText("Section from 300 cm to 500 cm")).toBeDefined();
    // The drinks stand from 410 cm to 530 cm: partly inside.
    expect(screen.queryByText("The selected item lies outside the section.")).toBeNull();
    fireEvent.change(screen.getByRole("slider", { name: "Section to" }), {
      target: { value: "720" },
    });
    fireEvent.change(start, { target: { value: "600" } });
    expect(screen.getByText("Section from 600 cm to 720 cm")).toBeDefined();
    expect(screen.getByText("The selected item lies outside the section.")).toBeDefined();
    fireEvent.change(start, { target: { value: "0" } });
    expect(scene().sliceFromCm).toBeNull();
    // Both ends back at the walls: no section left.
    expect(scene().sectionCm).toBeNull();
    expect(screen.queryByText(/^Section from \d/)).toBeNull();
  });

  it("says that it is not possible without 3D graphics", async () => {
    vi.resetModules();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const { renderApp: render } = await import("../../test/render");
    render({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: () => json(PLAN) }) });
    expect(await screen.findByText("This device cannot show the 3D view.")).toBeDefined();
    expect(screen.queryByRole("button", { name: /3D/ })).toBeNull();
  });
});
