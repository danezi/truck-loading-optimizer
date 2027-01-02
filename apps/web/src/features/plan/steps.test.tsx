import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  json,
  BARRED,
  MATTED,
  OUTDATED,
  PLAN,
  PLAN_PAGE,
  PLAN_PATH,
  planWith,
  REEFER,
  REFUSED,
  server,
  STRAPPED,
} from "../../test/plans";
import { renderApp } from "../../test/render";
import { planView } from "./model";
import { keyAction, playback, STEP_MS, type PlaybackState } from "./playback";
import type { PlanSceneProps } from "./scene/PlanScene";
import { arrivalShift, ease } from "./scene/motion";
import { marginLength, simulationOf } from "./steps";

const shown = vi.hoisted((): { props: unknown } => ({ props: undefined }));
vi.mock("./scene/PlanScene", () => ({
  default: (props: PlanSceneProps) => {
    shown.props = props;
    return null;
  },
}));
const scene = () => shown.props as PlanSceneProps;

const start: PlaybackState = { count: 3, current: null, playing: false, speed: 1, entering: false };

describe("[SI-02] playback", () => {
  it("plays from the first step, steps both ways and ends on the whole load", () => {
    let state = playback(start, { kind: "toggle" });
    expect(state).toMatchObject({ playing: true, current: 0, entering: true });
    state = playback(state, { kind: "tick" });
    expect(state).toMatchObject({ current: 1, entering: true });
    state = playback(state, { kind: "toggle" });
    expect(state).toMatchObject({ playing: false, current: 1 });
    state = playback(state, { kind: "previous" });
    expect(state).toMatchObject({ current: 0, entering: false });
    state = playback(state, { kind: "previous" });
    expect(state.current).toBe(0);
    state = playback(state, { kind: "go", to: 2 });
    expect(state.current).toBe(2);
    state = playback(state, { kind: "next" });
    expect(state.current).toBeNull();
    state = playback(state, { kind: "previous" });
    expect(state.current).toBe(2);
    // Playing from the last step starts again.
    expect(playback(state, { kind: "toggle" })).toMatchObject({ current: 0, playing: true });
  });

  it("lets a motion go on when it plays again after a pause", () => {
    let state = playback(start, { kind: "next" });
    expect(state.entering).toBe(true);
    state = playback(state, { kind: "toggle" });
    state = playback(state, { kind: "toggle" });
    expect(state).toMatchObject({ playing: false, current: 0, entering: true });
    state = playback(state, { kind: "toggle" });
    expect(state).toMatchObject({ playing: true, current: 0, entering: true });
  });

  it("stops on the last step and keeps the speed", () => {
    const last = { ...start, current: 2, playing: true };
    expect(playback(last, { kind: "tick" })).toMatchObject({ current: 2, playing: false });
    expect(playback(start, { kind: "speed", speed: 2 }).speed).toBe(2);
    expect(playback({ ...start, count: 0 }, { kind: "toggle" }).playing).toBe(false);
  });

  it("leaves Space and the arrows to fields, controls and dialogs", () => {
    const key = (key: string, target: Element, more = {}) =>
      keyAction({
        key,
        target,
        ctrlKey: false,
        metaKey: false,
        altKey: false,
        shiftKey: false,
        ...more,
      });
    const make = (tag: string, attributes: Record<string, string> = {}, parent = document.body) => {
      const element = document.createElement(tag);
      for (const [name, value] of Object.entries(attributes)) {
        element.setAttribute(name, value);
      }
      parent.append(element);
      return element;
    };
    make("input", { id: "i" });
    make("button", { id: "b" });
    make("input", { id: "r", type: "range" });
    make("span", { id: "d" }, make("div", { role: "dialog" }));
    make("div", { id: "p" });
    const by = (id: string) => document.getElementById(id) as Element;
    expect(key(" ", by("p"))).toEqual({ kind: "toggle" });
    expect(key("ArrowRight", by("p"))).toEqual({ kind: "next" });
    expect(key("ArrowLeft", by("b"))).toEqual({ kind: "previous" });
    expect(key(" ", by("b"))).toBeNull();
    expect(key(" ", by("i"))).toBeNull();
    expect(key("ArrowRight", by("r"))).toBeNull();
    expect(key("ArrowRight", by("d"))).toBeNull();
    expect(key("ArrowRight", by("p"), { ctrlKey: true })).toBeNull();
    expect(key("Enter", by("p"))).toBeNull();
  });

  it("moves a unit in through the doors and ends exactly in its place", () => {
    expect(ease(0)).toBe(0);
    expect(ease(1)).toBe(1);
    expect(ease(0.5)).toBeCloseTo(0.5);
    const first = arrivalShift(0, 100, 700);
    expect(first[0]).toBeGreaterThan(600); // behind the doors
    expect(first[2]).toBeGreaterThan(0); // carried, not dragged
    expect(arrivalShift(1, 100, 700)).toEqual([0, 0, 0]);
    expect(arrivalShift(2, 100, 700)).toEqual([0, 0, 0]);
  });
});

describe("[SI-03] loading steps", () => {
  it("joins the server's steps with the units in loading order", () => {
    const simulation = simulationOf(planView(PLAN));
    expect(simulation).not.toBeNull();
    const steps = simulation?.steps ?? [];
    expect(steps.map((s) => s.rank)).toEqual(steps.map((_, i) => i + 1));
    expect(steps.map((s) => s.box.id)).toEqual(planView(PLAN).boxes.map((b) => b.id));
    for (const step of steps) {
      expect(step.support.every((rank) => rank < step.rank)).toBe(true);
      expect(step.onFloor).toBe(step.support.length === 0 && step.box.origin[2] < 0.001);
    }
  });

  it("has no steps for a refused or outdated plan (AR-07)", () => {
    expect(simulationOf(planView(REFUSED))).toBeNull();
    expect(simulationOf(planView(OUTDATED))).toBeNull();
  });

  it("keeps findings that name no unit for every step (DM-03)", () => {
    const plan = planWith((answer) => {
      answer.validation.push({
        code: "tipping",
        severity: "error",
        message: "tipping cannot be checked",
        unit_ids: [],
        line_ids: [],
      });
    });
    expect(simulationOf(planView(plan))?.planNotes.map((n) => n.message)).toContain(
      "tipping cannot be checked",
    );
  });
});

describe("[SI-02] [SI-03] step-by-step in the 3D view", () => {
  beforeEach(() => {
    shown.props = undefined;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  async function open(plan = PLAN) {
    const app = renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: () => json(plan) }) });
    // The first opening of the 3D view in a file loads its code: more than a second on CI.
    await vi.waitFor(
      () => {
        expect(shown.props).toBeDefined();
      },
      { timeout: 8000 },
    );
    return app;
  }

  it("steps with the keyboard and says position, orientation, support and securing", async () => {
    await open();
    expect(scene().stepIndex).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(scene().stepIndex).toBe(0);
    expect(scene().entering).toBe(true);
    const card = screen.getByRole("region", { name: /./ });
    expect(within(card).getByRole("heading", { name: "Machine base, crate" })).toBeDefined();
    expect(within(card).getAllByText(/Step 1 of 42/).length).toBeGreaterThan(0);
    expect(
      within(card).getByText("Against the front wall, against the left wall, on the floor"),
    ).toBeDefined();
    expect(
      within(card).getByText(
        /^(Upright|Upside down|Standing on its end|Lying on its side), \w+ along the vehicle/,
      ),
    ).toBeDefined();
    expect(within(card).getByText(/^([+-][LWH]){3}$/)).toBeDefined();
    expect(within(card).getByText("The floor")).toBeDefined();
    expect(within(card).getByText(/dimension the lashing according to EN 12195-1/)).toBeDefined();
    expect(within(card).getByText(/It is not a certification of load securing/)).toBeDefined();
    expect(card.textContent).not.toMatch(/\bsafe\b/);
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    expect(scene().stepIndex).toBe(0);
    expect(scene().entering).toBe(false);
  });

  it("[TE-02] says to set the bulkhead before the first unit behind it", async () => {
    await open(REEFER);
    expect(scene().bulkheads).toEqual([{ label: "B1", xCm: 560, thicknessCm: 6, beforeStep: 13 }]);
    for (let rank = 1; rank <= 12; rank += 1) {
      fireEvent.keyDown(document.body, { key: "ArrowRight" });
    }
    const card = () => screen.getByRole("region", { name: /./ });
    expect(within(card()).getAllByText(/Step 12 of 34/).length).toBeGreaterThan(0);
    expect(within(card()).queryByRole("note", { name: "Bulkhead to set" })).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(within(card()).getAllByText(/Step 13 of 34/).length).toBeGreaterThan(0);
    const note = within(card()).getByRole("note", { name: "Bulkhead to set" });
    expect(note.textContent).toBe(
      "Set bulkhead B1Front face 560 cm from the front wall, before this step.",
    );
    expect(within(note).getByText("Set bulkhead B1")).toBeDefined();
    // Said first to screen readers too: it is done before the unit goes in.
    expect(card().textContent).toMatch(
      /^Set bulkhead B1\. Front face 560 cm from the front wall, before this step\. Step 13 of 34, /,
    );
    expect(scene().stepIndex).toBe(12);
  });

  it("[AR-05] [AR-07] says to apply the listed straps after their step and how", async () => {
    await open(STRAPPED);
    expect(scene().straps).toEqual([
      {
        number: 1,
        afterStep: 2,
        creditedTo: "X/1",
        xCm: 120,
        left: [120, -5, 0],
        right: [120, 253, 0],
        path: [
          [-5, 0],
          [60, 200],
          [120, 200],
          [253, 0],
        ],
        problem: null,
        stfN: 2500,
        stfMaxN: 5000,
        edgeProtectors: [{ unitId: "FR-310/2", purpose: "strap" }],
      },
    ]);
    expect(screen.getByText("Valid only with the listed straps")).toBeDefined();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const card = () => screen.getByRole("region", { name: /./ });
    expect(
      within(card()).queryByRole("note", { name: "Once this unit is in: apply straps" }),
    ).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", { name: "Once this unit is in: apply straps" });
    expect(within(note).getByText("Apply strap 1")).toBeDefined();
    expect(within(note).getByText(/120 cm from the front wall/)).toBeDefined();
    expect(within(note).getByText(/Tension: 250–500 daN on the far-side indicator/)).toBeDefined();
    // The check's own warning is on the card of the unit the strap holds.
    expect(
      within(card()).getByText(/Valid only with the listed straps \(to be applied/),
    ).toBeDefined();
    for (const words of [
      "Ratchet on one side only",
      "Each edge protector lies flat under the strap",
      "tension indicator on the far side",
      "Keep the door opening clear",
      "After the first kilometres",
    ]) {
      expect(within(note).getByText(new RegExp(words))).toBeDefined();
    }
    expect(within(card()).getByText(/accepts this plan only with the listed straps/)).toBeDefined();
    // Said to screen readers after the unit's place: it is done once the unit is in.
    expect(card().textContent).toMatch(
      /Step 2 of \d+, .*Once this unit is in: apply straps: Apply strap 1\. Across the load/,
    );
  });

  it("[AR-05] [LO-06] says how precisely a strapped unit must stand, under its position", async () => {
    await open(STRAPPED);
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    // A unit outside any strapped stack has no such line.
    expect(within(card()).queryByText(/Strapped stack/)).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(
      within(card()).getByText(
        "Strapped stack: its left side 84 cm from the left wall at its front and rear end, within ±5 cm across and along",
      ),
    ).toBeDefined();
    // Said to screen readers right after the position it qualifies.
    expect(card().textContent).toMatch(/on the floor\. Strapped stack: its left side 84 cm/);
    // The margin is flagged as an unverified assumption on the card too (CLAUDE.md 2.8).
    expect(within(card()).getByText("Margin: project assumption, not verified")).toBeDefined();
  });

  it("[AR-05] [LO-06] says to place it exactly, and why, when no margin is given", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(STRAPPED));
        const steps = answer.instructions?.steps ?? [];
        const second = steps.find((s) => s.rank === 2);
        const third = steps.find((s) => s.rank === 3);
        if (second?.strap_placement && third) {
          second.strap_placement.tolerance_cm = null;
          second.strap_placement.exact_reason = "across";
          third.strap_placement = { ...second.strap_placement, floor: false, below_steps: [2] };
        }
      }),
    );
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(
      within(card()).getByText(
        "Strapped stack: exactly here, its left side 84 cm from the left wall at its front and rear end, no margin across or along (another strapped stack stands close beside it)",
      ),
    ).toBeDefined();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(
      within(card()).getByText(
        "Strapped stack of step 2: place it on step 2 exactly as shown, measured from that unit, not from the walls",
      ),
    ).toBeDefined();
  });

  it("[AR-06] [AR-03] says to set the listed locking bar once its last unit is in", async () => {
    await open(BARRED);
    // Never hidden: the plan names the bar, its rail and the force to check on the labels.
    expect(screen.getByText("Valid only with the listed securing equipment")).toBeDefined();
    expect(
      screen.getByText(
        /^Locking bar 1 behind .+ \(after step 2\) at 120 cm from the headboard, in the side-wall rails at 95 cm\. Together, the bars set here must take 472 daN\. A spreader board goes between the bar and the rear faces\.$/,
      ),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(
      within(card()).queryByRole("note", { name: "Once this unit is in: set locking bars" }),
    ).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", {
      name: "Once this unit is in: set locking bars",
    });
    expect(within(note).getByText("Set locking bar 1")).toBeDefined();
    expect(
      within(note).getByText("Against the rear faces of steps 1, 2, 120 cm from the headboard"),
    ).toBeDefined();
    expect(within(note).getByText("In the side-wall rails at 95 cm")).toBeDefined();
    // The force rounded up, never down: the label must show at least this.
    expect(
      within(note).getByText(
        "Together, the bars set here must take 472 daN: check the blocking capacity (BC) on their labels",
      ),
    ).toBeDefined();
    expect(
      within(note).getByText("Put a spreader board between the bar and the rear faces"),
    ).toBeDefined();
    expect(within(note).getByText(/Insert it fully at both ends and lock it/)).toBeDefined();
  });

  it("[AR-06] [RE-01] lists a bar set after a stop on the plan, never at a loading step", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(BARRED));
        const item = answer.plan.equipment.find((e) => e.kind === "locking_bar");
        const bar = answer.instructions?.locking_bars[0];
        const [first, second] = answer.plan.load_list.stops;
        if (item && bar && answer.instructions && first && second) {
          item.stop_id = first.id;
          bar.stop_id = first.id;
          bar.ended_at = second.id;
          // The server sets no loading step for it (ADR-0084 section 9).
          for (const step of answer.instructions.steps) step.locking_bars = [];
        }
      }),
    );
    // The stops are named as on the rest of the screen, never by identifier.
    expect(
      screen.getByText(
        /^Locking bar 1 behind .+ \(after unloading at stop Kehl\) at 120 cm from the headboard, .+ After unloading at stop Offenburg it is no longer needed: stow it secured\.$/,
      ),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(
      within(card()).queryByRole("note", { name: "Once this unit is in: set locking bars" }),
    ).toBeNull();
  });

  it("[AR-06] [RE-01] says a bar still needed after a stop goes back in, and what replaces it", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(BARRED));
        const bar = answer.instructions?.locking_bars[0];
        const second = answer.plan.load_list.stops[1];
        if (bar && second) {
          bar.put_back = true;
          bar.ended_at = second.id;
          bar.replaced_by = 2;
        }
      }),
    );
    // The plan page says it on the bar's own line, with its later fate.
    expect(
      screen.getByText(
        /in the side-wall rails at 95 cm\. .+ If it is taken out to unload at a stop, it goes back in the same rail and position, against the rear faces, with no play, before driving on\. After unloading at stop Offenburg, locking bar 2 replaces it at this position\.$/,
      ),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", {
      name: "Once this unit is in: set locking bars",
    });
    expect(
      within(note).getByText(
        "If a bar set here is taken out to unload at a stop, it goes back in the same rail and position, against the rear faces, with no play, before driving on.",
      ),
    ).toBeDefined();
  });

  it("[AR-06] [DM-03] gives the height band, rounded inwards, when no rail heights are declared", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(BARRED));
        const bar = answer.instructions?.locking_bars[0];
        if (bar) {
          bar.rail_cm = null;
          bar.force_n = null;
          bar.spreader_board = false;
        }
      }),
    );
    expect(
      screen.getByText(
        /in a side-wall rail between 61 cm and 104 cm above the floor, if there is one \(rail heights not declared\); otherwise timber bracing\. Force unknown/,
      ),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", {
      name: "Once this unit is in: set locking bars",
    });
    expect(
      within(note).getByText(
        "In a side-wall rail between 61 cm and 104 cm above the floor, if there is one; otherwise timber bracing",
      ),
    ).toBeDefined();
    expect(within(note).queryByText(/spreader board/)).toBeNull();
  });

  it("[AR-06] [LO-06] says to lay the listed anti-slip mat before the unit goes in", async () => {
    await open(MATTED);
    // Never hidden: the plan names the equipment it relies on, with the step.
    expect(screen.getByText("Valid only with the listed securing equipment")).toBeDefined();
    expect(
      screen.getByText(/^Anti-slip mat under the whole footprint of .+, before step 2$/),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(within(card()).queryByRole("note", { name: "Anti-slip mat" })).toBeNull();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", { name: "Anti-slip mat" });
    expect(within(note).getByText("First lay an anti-slip mat")).toBeDefined();
    expect(within(note).getByText(/^Under the whole footprint: \d+ cm × \d+ cm$/)).toBeDefined();
    expect(
      within(note).getByText(/A wet, oily, icy or worn mat does not hold; re-tension/),
    ).toBeDefined();
    // Said to screen readers before the unit's place: it is done before the unit goes in.
    expect(card().textContent).toMatch(
      /First lay an anti-slip mat\. Under the whole footprint.*Step 2 of/,
    );
  });

  it("[AR-06] names the edge protectors under each strap and lists them on the plan", async () => {
    await open(STRAPPED);
    // Never hidden: the plan names the equipment it relies on, with the strap and the purpose.
    expect(screen.getByText("Valid only with the listed securing equipment")).toBeDefined();
    expect(
      screen.getByText(
        /^Edge protectors on the top edges of .+ under strap 1 \(after step 2\): they protect the strap from the sharp edges$/,
      ),
    ).toBeDefined();
    const card = () => screen.getByRole("region", { name: /./ });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(card()).getByRole("note", { name: "Once this unit is in: apply straps" });
    expect(
      within(note).getByText(
        "Edge protectors on the top edges: unit of step 2 (protects the strap)",
      ),
    ).toBeDefined();
  });

  it("[AR-06] says in red when the check cannot use the listed mat", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(MATTED));
        answer.validation.push({
          code: "equipment",
          severity: "error",
          message: "the anti-slip mat under X/1 cannot be used: a strap crosses it",
          measured: null,
          limit: null,
          unit_of_measure: null,
          unit_ids: ["X/1"],
          line_ids: [],
        });
        answer.instructions?.steps
          .find((s) => s.rank === 2)
          ?.findings.push(answer.validation.length - 1);
      }),
    );
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = within(screen.getByRole("region", { name: /./ })).getByRole("note", {
      name: "Anti-slip mat",
    });
    expect(
      within(note).getByText(/the anti-slip mat under X\/1 cannot be used/).textContent,
    ).toMatch(/^Error: /);
  });

  it("[AR-05] says when the check gives a listed strap no credit", async () => {
    await open(
      planWith((answer) => {
        Object.assign(answer, structuredClone(STRAPPED));
        const strap = answer.instructions?.straps[0];
        if (strap !== undefined) {
          strap.problem = "its right anchor is too weak";
        }
      }),
    );
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    const note = screen.getByRole("note", { name: "Once this unit is in: apply straps" });
    expect(
      within(note).getByText(
        "The check gives this strap no credit: its right anchor is too weak. Do not rely on this strap: have the plan computed again and checked.",
      ),
    ).toBeDefined();
  });

  it("plays with Space, frames each step and stops following when the user turns the view", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await open();
    fireEvent.keyDown(document.body, { key: " " });
    expect(scene().stepIndex).toBe(0);
    expect(scene().move).toMatchObject({ kind: "frame" });
    expect(scene().motionMs).toBeGreaterThan(0);
    act(() => {
      vi.advanceTimersByTime(STEP_MS);
    });
    expect(scene().stepIndex).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "2×" }));
    expect(scene().motionMs).toBeLessThan(1000);
    fireEvent.keyDown(document.body, { key: " " });
    act(() => {
      vi.advanceTimersByTime(STEP_MS * 2);
    });
    expect(scene().stepIndex).toBe(1);
    const framed = scene().move;
    act(() => {
      scene().onFree();
    });
    expect(screen.getByRole("button", { name: "Follow camera" }).getAttribute("aria-pressed")).toBe(
      "false",
    );
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(scene().move).toBe(framed);
    fireEvent.click(screen.getByRole("button", { name: "Show the whole load" }));
    expect(scene().stepIndex).toBeNull();
  });

  it("never says 'no void' for a unit whose void is filled at a later step (AR-03)", async () => {
    await open();
    fireEvent.change(screen.getByRole("slider", { name: "Loading step" }), {
      target: { value: "9" },
    });
    const card = screen.getByRole("region", { name: /./ });
    expect(within(card).getByText("A void next to it is filled at step 20.")).toBeDefined();
    expect(card.textContent).not.toMatch(/No void larger than/);
  });

  it("[AR-05] names the bulkhead a void reaches and says not to brace against it", async () => {
    const plan = planWith((answer) => {
      const first = answer.instructions?.steps[0];
      if (first === undefined) {
        throw new RangeError("the fixture has a first step");
      }
      first.hints = [
        {
          kind: "locking_bar",
          size_cm: 40,
          direction: "rearward",
          wall: null,
          other_rank: null,
          bulkhead: "B1",
        },
      ];
    });
    await open(plan);
    fireEvent.change(screen.getByRole("slider", { name: "Loading step" }), {
      target: { value: "1" },
    });
    const card = screen.getByRole("region", { name: /./ });
    expect(
      within(card).getByText(
        "Void of 40 cm towards bulkhead B1 (do not brace against it): secure it with a locking bar in the rails.",
      ),
    ).toBeDefined();
  });

  it.each(["ergonomic_height", "ergonomics_not_checked"] as const)(
    "lists %s findings first under handling, not securing (ST-04)",
    async (code) => {
      const plan = planWith((answer) => {
        const first = answer.instructions?.steps[0];
        if (first === undefined) {
          throw new RangeError("the fixture has a first step");
        }
        // Only this finding names the unit, and it leaves no void to fill.
        first.hints = [];
        first.findings = [answer.validation.length];
        answer.validation.push({
          code,
          severity: "warning",
          message: "placed too high",
          unit_ids: [first.unit_id],
          line_ids: [],
        });
      });
      await open(plan);
      fireEvent.change(screen.getByRole("slider", { name: "Loading step" }), {
        target: { value: "1" },
      });
      const card = screen.getByRole("region", { name: /./ });
      const text = card.textContent;
      expect(within(card).getByText("placed too high")).toBeDefined();
      expect(text.indexOf("placed too high")).toBeGreaterThan(text.indexOf("Handling"));
      // First in the list, above the plain flags, and its severity is said in words too.
      expect(text.indexOf("placed too high")).toBeLessThan(text.indexOf("Fragility"));
      expect(text).toMatch(/Warning: /);
      expect(text).toMatch(/No void larger than/);
    },
  );

  it("puts units in place without motion when the user prefers reduced motion", async () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) =>
        ({
          matches: query.includes("reduced-motion"),
          media: query,
          addEventListener: () => undefined,
          removeEventListener: () => undefined,
        }) as unknown as MediaQueryList,
    );
    await open();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(scene().stepIndex).toBe(0);
    expect(scene().motionMs).toBe(0);
  });

  it("offers no steps for a refused plan", async () => {
    await open(REFUSED);
    expect(screen.getByText(/it has no loading steps/)).toBeDefined();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(scene().stepIndex).toBeNull();
    expect(screen.queryByRole("button", { name: "Play the loading steps" })).toBeNull();
  });
});

describe("[AR-05] placement margin", () => {
  it("is rounded down in the shown unit, never granting more than the check allowed", () => {
    expect(marginLength(5, "metric", "en")).toBe("5 cm");
    expect(marginLength(7.58, "metric", "en")).toBe("7.5 cm");
    // 5 cm is 1.97 in: "2 in" would be 5.08 cm.
    expect(marginLength(5, "imperial", "en")).toBe("1.9 in");
  });
});
