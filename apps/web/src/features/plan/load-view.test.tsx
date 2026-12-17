import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { json, PLAN, PLAN_PAGE, PLAN_PATH, server } from "../../test/plans";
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

async function open() {
  const app = renderApp({
    path: PLAN_PAGE,
    fetch: server({ [PLAN_PATH]: () => json(PLAN) }),
  });
  await vi.waitFor(() => {
    expect(shown.props).toBeDefined();
  });
  return app;
}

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

    fireEvent.change(screen.getByRole("combobox", { name: "Walls" }), {
      target: { value: "glass" },
    });
    expect(scene().walls).toBe("glass");

    const section = screen.getByRole("slider", { name: "Section" });
    expect(section.getAttribute("aria-valuetext")).toBe("None");
    fireEvent.change(section, { target: { value: "300" } });
    expect(scene().sectionCm).toBe(300);
    expect(section.getAttribute("aria-valuetext")).toBe("300 cm");
    fireEvent.change(section, { target: { value: "720" } });
    expect(scene().sectionCm).toBeNull();
  });

  it("selects in the load list what was clicked in the picture", async () => {
    await open();
    act(() => {
      scene().onSelect("KE-110");
    });
    expect(scene().selected).toBe("KE-110");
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
    expect(screen.getByText("This device cannot show the 3D view.")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Show in 3D" })).toBeNull();
  });

  it("falls back to the drawing when the picture fails, and keeps the plan", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    shown.broken = true;
    renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: () => json(PLAN) }) });
    expect(await screen.findByText("This device cannot show the 3D view.")).toBeDefined();
    expect(screen.getByRole("img", { name: /^Side view of/ })).toBeDefined();
    expect(screen.getByText("36.9%")).toBeDefined();
  });
});
