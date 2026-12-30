import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  json,
  PLAN,
  PLAN_PAGE,
  PLAN_PATH,
  REEFER,
  REEFER_SET_AFTER,
  REFUSED,
  server,
} from "../../test/plans";
import { renderApp } from "../../test/render";
import type { PlanAnswer } from "./model";
import type { PlanSceneProps } from "./scene/PlanScene";

const shown = vi.hoisted((): { props: unknown } => ({ props: undefined }));
vi.mock("./scene/PlanScene", () => ({
  default: (props: PlanSceneProps) => {
    shown.props = props;
    return null;
  },
}));
const scene = () => shown.props as PlanSceneProps;

const COUNT = PLAN.plan.placements.length;
const DOCK = `${PLAN_PAGE}/dock`;

function open(plan: PlanAnswer = PLAN, path = DOCK) {
  return renderApp({ path, fetch: server({ [PLAN_PATH]: () => json(plan) }) });
}

describe("[ER-01, SI-02, SI-03] the dock mode", () => {
  beforeEach(() => {
    shown.props = undefined;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    Reflect.deleteProperty(navigator, "wakeLock");
  });

  it("starts at the first item with a large card and steps with big buttons", async () => {
    const { router } = open();
    expect(await screen.findByText(`Item 1 of ${String(COUNT)}`)).toBeDefined();
    const card = screen.getByRole("heading", { level: 3 });
    // Dock size: large type, never the muted colour.
    expect(card.className).toContain("text-3xl");
    expect(card.closest("section")?.className).toContain("text-lg");
    expect(card.closest("section")?.querySelector(".text-muted-foreground")).toBeNull();
    const previous = screen.getByRole("button", { name: "Previous" });
    const next = screen.getByRole("button", { name: "Next" });
    // 64 px high (h-16): at least 56 px, for gloves (ER-01).
    for (const button of [previous, next]) {
      expect(button.className).toContain("h-16");
    }
    expect(previous.getAttribute("aria-disabled")).toBe("true");
    // Not the end of the load before the first unit is in.
    expect(screen.queryByText(/^Check the load securing before the doors close/)).toBeNull();
    // The picture frames the first unit and outlines it.
    await waitFor(() => {
      expect(scene().stepIndex).toBe(0);
    });
    expect(scene().move.kind).toBe("frame");
    expect([...(scene().highlight?.chosen ?? [])]).toEqual([PLAN.plan.placements[0]?.unit_id]);
    fireEvent.click(next);
    expect(screen.getByText(`Item 2 of ${String(COUNT)}`)).toBeDefined();
    expect(scene().entering).toBe(true);
    // The address keeps the step, so a reload or a shared link opens it again.
    await waitFor(() => {
      expect(router.state.location.search).toBe("?step=2");
    });
    fireEvent.click(previous);
    expect(screen.getByText(`Item 1 of ${String(COUNT)}`)).toBeDefined();
    // The first step stays: Previous does nothing there.
    fireEvent.click(previous);
    expect(screen.getByText(`Item 1 of ${String(COUNT)}`)).toBeDefined();
  });

  it("steps with the arrow keys and ends with a reminder to check the securing", async () => {
    open();
    await screen.findByText(`Item 1 of ${String(COUNT)}`);
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    for (let index = 1; index < COUNT; index += 1) {
      fireEvent.keyDown(window, { key: "ArrowRight" });
    }
    expect(screen.getByText(`Item ${String(COUNT)} of ${String(COUNT)}`)).toBeDefined();
    // Space does not play in the dock.
    fireEvent.keyDown(window, { key: " " });
    expect(screen.getByText(`Item ${String(COUNT)} of ${String(COUNT)}`)).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByRole("heading", { name: `All ${String(COUNT)} items are loaded` }));
    expect(screen.getByText(/^Check the load securing before the doors close/)).toBeDefined();
    // At the end Next gives way to the way back; the right arrow does not start again.
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
    expect(screen.getByRole("link", { name: "Back to the plan" }).getAttribute("href")).toBe(
      PLAN_PAGE,
    );
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByRole("heading", { name: `All ${String(COUNT)} items are loaded` }));
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(screen.getByText(`Item ${String(COUNT)} of ${String(COUNT)}`)).toBeDefined();
  });

  it("says that a refused plan has no steps, and keeps the notice and the way out", async () => {
    open(REFUSED);
    expect(await screen.findByText(/^This plan has no loading steps/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
    expect(screen.getByText(/decision support only/)).toBeDefined();
    expect(screen.getByRole("link", { name: "Plan" }).getAttribute("href")).toBe(PLAN_PAGE);
  });

  it("opens at the step the address names", async () => {
    open(PLAN, `${DOCK}?step=3`);
    expect(await screen.findByText(`Item 3 of ${String(COUNT)}`)).toBeDefined();
    await waitFor(() => {
      expect(scene().stepIndex).toBe(2);
    });
  });

  it("[NF-04] says in large words that the network is gone and the steps still work", async () => {
    open();
    expect(await screen.findByText(`Item 1 of ${String(COUNT)}`)).toBeDefined();
    const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    try {
      act(() => {
        window.dispatchEvent(new Event("offline"));
      });
      const pill = screen.getByText("No network").closest("[role=status]");
      expect(pill?.className).toContain("bg-warning");
      expect(pill?.className).toContain("text-lg");
      expect(pill?.textContent).toContain("Steps still work. Saving waits for the network.");
      // The steps go on.
      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      expect(screen.getAllByText(`Item 2 of ${String(COUNT)}`).length).toBeGreaterThan(0);
    } finally {
      onLine.mockRestore();
    }
  });

  it("[TE-02] keeps a bulkhead set after loading on the last step and the end screen", async () => {
    open(REEFER_SET_AFTER, `${DOCK}?step=34`);
    const note = await screen.findByRole("note", { name: "Bulkhead to set" });
    expect(note.textContent).toBe(
      "Set bulkhead B1Front face 560 cm from the front wall, after the last step.",
    );
    // The wall is drawn on that step, where the card says to set it.
    await waitFor(() => {
      expect(scene().steps).toBe(34);
    });
    expect(scene().bulkheads?.map((b) => b.label)).toEqual(["B1"]);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(await screen.findByRole("heading", { name: "All 34 items are loaded" })).toBeDefined();
    expect(screen.getByRole("note", { name: "Bulkhead to set" }).textContent).toContain(
      "Set bulkhead B1",
    );
  });

  it("has no bulkhead note when the bulkhead was set before a step", async () => {
    open(REEFER, `${DOCK}?step=done`);
    expect(await screen.findByRole("heading", { name: "All 34 items are loaded" })).toBeDefined();
    expect(screen.queryByRole("note", { name: "Bulkhead to set" })).toBeNull();
  });

  it("opens the end of the load for step=done", async () => {
    open(PLAN, `${DOCK}?step=done`);
    expect(
      await screen.findByRole("heading", { name: `All ${String(COUNT)} items are loaded` }),
    ).toBeDefined();
  });

  it("is opened from the plan screen and keeps the tablet awake while open", async () => {
    const release = vi.fn(() => Promise.resolve());
    const request = vi.fn(() => Promise.resolve({ release }));
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
    const { router, unmount } = open(PLAN, PLAN_PAGE);
    const link = await screen.findByRole("link", { name: "Dock mode" });
    fireEvent.click(link);
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(DOCK);
    });
    expect(await screen.findByText(`Item 1 of ${String(COUNT)}`)).toBeDefined();
    expect(request).toHaveBeenCalledWith("screen");
    await act(async () => {
      unmount();
      await Promise.resolve();
    });
    expect(release).toHaveBeenCalled();
  });
});
