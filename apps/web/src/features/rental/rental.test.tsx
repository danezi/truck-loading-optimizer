import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { TFunction } from "i18next";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "../../api/schema";

import de from "../../i18n/locales/de.json";
import en from "../../i18n/locales/en.json";
import fr from "../../i18n/locales/fr.json";
import { renderApp } from "../../test/render";
import { RENTAL, rentalServer, type Sent } from "../../test/rental";
import { plainHint } from "./PlainStep";
import { doorProblems, JARGON, tripContents } from "./rental";

vi.mock("../plan/scene/PlanScene", () => ({
  default: () => null,
}));

type StepHint = components["schemas"]["StepHintOut"];

const LIST = RENTAL.list;
const RECOMMENDED = RENTAL.rental.recommended;
const TWO_TRIPS = RENTAL.rental.two_trips;

function texts(value: unknown): string[] {
  if (typeof value === "string") {
    return [value];
  }
  return typeof value === "object" && value !== null ? Object.values(value).flatMap(texts) : [];
}

// The card of a vehicle in the answer.
function card(vehicle: string): HTMLElement {
  const found = screen.getByRole("heading", { name: vehicle }).closest("article");
  if (found === null) {
    throw new Error(`no card for ${vehicle}`);
  }
  return found;
}

// Everything the user can read on the page, visible or for screen readers.
function readable(): string {
  return document.body.textContent;
}

describe("[LO-02, LO-05] the rental flow", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("recommends a vehicle with a licence warning and offers two trips in a smaller one", async () => {
    const sent: Sent[] = [];
    const { router } = renderApp({ path: "/rent", fetch: rentalServer(sent) });
    fireEvent.click(await screen.findByRole("link", { name: /Our move/ }));
    await waitFor(() => {
      expect(router.state.location.search).toBe(`?list=${LIST.id}`);
    });
    // Every vehicle is compared unless left out; the user holds a car licence.
    expect(await screen.findByRole("checkbox", { name: /Large van/ })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    await screen.findByRole("heading", { name: /Our answer/ });
    const best = card("Box truck 7.5 t");
    expect(within(best).getByText(/Everything fits in one trip\. It fills 18%/)).toBeDefined();
    // LO-05: the truck needs more than a car licence, and the answer says so.
    expect(
      within(best).getByText("You need a licence for trucks up to 7.5 t (C1) for this vehicle"),
    ).toBeDefined();
    const asked = sent.find((r) => r.path === "/v1/rental");
    expect(asked?.body).toEqual({
      load_list_id: LIST.id,
      vehicle_ids: RENTAL.vehicles.map((v) => v.id),
      licences: ["B"],
      seed: 0,
    });
    // LO-02: the smaller vehicle in two trips, with what goes in each.
    const twoTrips = within(card("Large van"));
    expect(twoTrips.getByText(/^Trip 1 · fills 29%/)).toBeDefined();
    expect(twoTrips.getByText(/^Trip 2 · fills 18%/)).toBeDefined();
    expect(twoTrips.queryByText(/licence/)).toBeNull();
  });

  it("names a door problem on the card of its vehicle, and a licence it does not know", async () => {
    if (RECOMMENDED === null) {
      throw new Error("the fixture recommends a vehicle");
    }
    const rental = {
      ...RENTAL.rental,
      recommended: { ...RECOMMENDED, licence: null },
      door_checks: [
        { vehicle_id: RECOMMENDED.vehicle_id, unit_id: "sofa-3-seat/1", status: "needs_tilting" },
      ],
    };
    renderApp({ path: `/rent?list=${LIST.id}`, fetch: rentalServer([], rental) });
    await screen.findByRole("checkbox", { name: /Large van/ });
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    await screen.findByRole("heading", { name: /Our answer/ });
    const best = within(card("Box truck 7.5 t"));
    expect(best.getByText(/^Sofa, three seats only goes in tilted/)).toBeDefined();
    expect(best.getByText("Check which licence this vehicle needs")).toBeDefined();
    expect(within(card("Large van")).queryByText(/tilted/)).toBeNull();
  });

  it("asks with the truck licence when the user holds it", async () => {
    const sent: Sent[] = [];
    renderApp({ path: `/rent?list=${LIST.id}`, fetch: rentalServer(sent) });
    fireEvent.click(await screen.findByRole("checkbox", { name: /trucks up to 7\.5 t/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Small van/ }));
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    await screen.findByRole("heading", { name: /Our answer/ });
    const asked = sent.find((r) => r.path === "/v1/rental")?.body as Record<string, unknown>;
    expect(asked.licences).toEqual(["B", "C1"]);
    expect(asked.vehicle_ids).not.toContain(RENTAL.vehicles[0]?.id);
  });

  it("says when nothing fits, and never asks without a vehicle", async () => {
    const sent: Sent[] = [];
    const none = { ...RENTAL.rental, recommended: null, drivable: null, two_trips: null };
    renderApp({ path: `/rent?list=${LIST.id}`, fetch: rentalServer(sent, none) });
    for (const vehicle of RENTAL.vehicles) {
      fireEvent.click(
        await screen.findByRole("checkbox", { name: new RegExp(vehicle.vehicle.name) }),
      );
    }
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    expect(screen.getByText("Tick at least one vehicle.")).toBeDefined();
    expect(sent.some((r) => r.path === "/v1/rental")).toBe(false);
    fireEvent.click(screen.getByRole("checkbox", { name: /Box truck/ }));
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    expect(
      await screen.findByText("None of these vehicles takes everything, not even in two trips."),
    ).toBeDefined();
  });
});

describe("[LO-06] plain loading steps for a rented van", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("stores the chosen plan and shows its steps in everyday words, then the tips", async () => {
    const sent: Sent[] = [];
    const { router } = renderApp({ path: `/rent?list=${LIST.id}`, fetch: rentalServer(sent) });
    await screen.findByRole("checkbox", { name: /Large van/ });
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Show me how to load it/ }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/rent/plans/${RENTAL.plan.id}`);
    });
    expect(sent.find((r) => r.method === "POST" && r.path === "/v1/plans")?.body).toEqual({
      name: "Our move · Box truck 7.5 t",
      load_list_id: LIST.id,
      vehicle_id: RECOMMENDED?.vehicle_id,
      seed: 0,
      objective: "volume",
      search_iterations: 0,
    });
    const count = RENTAL.plan.plan.placements.length;
    expect(
      await screen.findByRole("heading", { name: "Sofa, three seats", level: 2 }),
    ).toBeDefined();
    expect(screen.getAllByText(`Item 1 of ${String(count)}`).length).toBeGreaterThan(0);
    expect(screen.getByText("Floor")).toBeDefined();
    expect(readable()).not.toMatch(JARGON);
    // To the end: the tips for holding the load, and the way back to the rental question.
    for (let index = 0; index < count; index += 1) {
      fireEvent.click(screen.getByRole("button", { name: /^(Next|Finish loading)$/ }));
      expect(readable()).not.toMatch(JARGON);
    }
    expect(screen.getByText("Before you drive off")).toBeDefined();
    expect(screen.getByRole("link", { name: "Done" }).getAttribute("href")).toBe("/rent");
    expect(readable()).not.toMatch(JARGON);
  });

  it.each([
    ["refused", "These steps did not pass our safety check"],
    ["incomplete", "Not everything fits any more"],
  ] as const)("does not show steps that the check gave as %s", async (status, title) => {
    const plan = { ...RENTAL.plan, status };
    const { router } = renderApp({
      path: `/rent?list=${LIST.id}`,
      fetch: rentalServer([], RENTAL.rental, plan),
    });
    await screen.findByRole("checkbox", { name: /Large van/ });
    fireEvent.click(screen.getByRole("button", { name: /Find my vehicle/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Show me how to load it/ }));
    expect(await screen.findByText(title)).toBeDefined();
    expect(router.state.location.pathname).toBe("/rent");
  });

  it("shows no steps of a refused plan opened by its address", async () => {
    const plan = { ...RENTAL.plan, status: "refused" as const };
    renderApp({
      path: `/rent/plans/${RENTAL.plan.id}`,
      fetch: rentalServer([], RENTAL.rental, plan),
    });
    expect(await screen.findByText(/These steps cannot be shown/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
    expect(screen.getByText(/As the driver, you are responsible/)).toBeDefined();
  });

  it("says how to hold each gap with what a removal has at hand", () => {
    const t = ((key: string, words?: Record<string, string>) =>
      `${key}${words ? ` ${JSON.stringify(words)}` : ""}`) as unknown as TFunction;
    const length = (cm: number) => `${String(cm)} cm`;
    const hint = (kind: StepHint["kind"], size_cm: number, direction: StepHint["direction"]) =>
      ({ kind, size_cm, direction, wall: null, other_rank: null }) as StepHint;
    expect(plainHint(hint("dunnage_bag_or_wedges", 12, "forward"), t, length)).toBe(
      'rental.step.fill {"size":"12 cm","side":"rental.step.side.forward"}',
    );
    // Too wide to fill, or a measure of the trade: a strap to the rings.
    expect(plainHint(hint("bracing_or_fill", 45, "left"), t, length)).toMatch(
      /^rental\.step\.strap /,
    );
    expect(plainHint(hint("timber_bracing", 5, "rearward"), t, length)).toMatch(
      /^rental\.step\.strap /,
    );
    expect(plainHint(hint("chocks", 0, "right"), t, length)).toBe("rental.step.wedge");
  });

  it("[AR-05] says to put on each listed strap, and that the load is safe only with it", async () => {
    const answer = structuredClone(RENTAL.plan);
    const first = answer.instructions?.steps[0];
    if (!answer.instructions || first === undefined) {
      throw new Error("the fixture needs steps");
    }
    Object.assign(answer.plan, { valid_only_with_straps: true });
    answer.instructions.straps = [
      {
        number: 1,
        after_step: 1,
        credited_to: first.unit_id,
        x_cm: 80,
        left: { x_cm: 80, y_cm: -5, z_cm: 0 },
        right: { x_cm: 80, y_cm: 205, z_cm: 0 },
        path: [
          { y_cm: -5, z_cm: 0 },
          { y_cm: 0, z_cm: 100 },
          { y_cm: 200, z_cm: 100 },
          { y_cm: 205, z_cm: 0 },
        ],
        problem: null,
        stf_n: 2500,
        stf_max_n: 5000,
        lc_n: 20_000,
        left_point: 0,
        right_point: 1,
        edge_protectors: [{ unit_id: first.unit_id, purpose: "packaging" }],
      },
    ];
    answer.validation.push({
      code: "lashing_required",
      severity: "warning",
      message: "held against sideways tipping only by strap 1",
      measured: null,
      limit: null,
      unit_of_measure: null,
      unit_ids: [first.unit_id],
      line_ids: [],
    });
    first.findings.push(answer.validation.length - 1);
    // How precisely it must stand for the strap to hold (ADR-0081, P2.92), in plain words.
    first.strap_placement = {
      column_step: 1,
      floor: true,
      below_steps: [],
      wall: "right wall",
      distance_cm: 12,
      tolerance_cm: 5,
      exact_reason: null,
    };
    // A mat the plan lists under it (ADR-0082), laid first, with the check's condition.
    first.equipment = ["anti_slip_mat"];
    answer.validation.push({
      code: "anti_slip_required",
      severity: "warning",
      message: "Valid only with an anti-slip mat under the whole footprint",
      measured: null,
      limit: null,
      unit_of_measure: null,
      unit_ids: [first.unit_id],
      line_ids: [],
    });
    first.findings.push(answer.validation.length - 1);
    renderApp({
      path: `/rent/plans/${answer.id}`,
      fetch: rentalServer([], RENTAL.rental, answer),
    });
    expect(
      await screen.findByText(/This plan is only safe with the straps it lists/),
    ).toBeDefined();
    expect(screen.getByText(/Now put strap 1 over the top of the stack/)).toBeDefined();
    // The edge protectors the plan lists under it, named by the step of the unit (ADR-0083).
    expect(
      screen.getByText(
        "Under strap 1, put edge protectors (hard corner pieces) on the top edges of what you loaded at step 1.",
      ),
    ).toBeDefined();
    expect(
      screen.getByText(
        "Leave a gap of 12 cm to the right wall at both ends (give or take 5 cm), and no more than 5 cm forward or back: the straps hold it only there",
      ),
    ).toBeDefined();
    expect(screen.getByText(/only safe with the strap the plan puts over it/)).toBeDefined();
    expect(screen.getByText(/^Before you load it, lay an anti-slip mat under it/)).toBeDefined();
    // The mat line says its condition: the check's finding is not repeated.
    expect(screen.queryByText(/holds only with a dry, clean anti-slip mat/)).toBeNull();
    expect(readable()).not.toMatch(JARGON);
  });

  it("[AR-06] says to set the listed locking bar after its last step", async () => {
    const answer = structuredClone(RENTAL.plan);
    const first = answer.instructions?.steps[0];
    if (!answer.instructions || first === undefined) {
      throw new Error("the fixture needs steps");
    }
    answer.instructions.locking_bars = [
      {
        number: 1,
        after_step: first.rank,
        unit_ids: [first.unit_id],
        steps: [first.rank],
        x_cm: 120,
        low_cm: 60,
        high_cm: 105,
        rail_cm: 95,
        force_n: 4711,
        spreader_board: true,
        problem: null,
        assumed_centre: [first.unit_id],
        put_back: false,
      },
    ];
    first.locking_bars = [1];
    renderApp({
      path: `/rent/plans/${answer.id}`,
      fetch: rentalServer([], RENTAL.rental, answer),
    });
    expect(
      await screen.findByText(
        `Then set locking bar 1 across the van, right behind what you loaded in step ${String(first.rank)}, about 120 cm from the front wall (cab side). It is the metal bar that clicks into the rails on both side walls: push it in fully and lock it. Without it, do not drive.`,
      ),
    ).toBeDefined();
    expect(screen.getByText("Use the rail about 95 cm above the floor.")).toBeDefined();
    expect(screen.getByText(/^Put a flat board between the bar and your things/)).toBeDefined();
    // 4711 N: 472 on the labels (daN, rounded up), about 481 kg (N / g, rounded up).
    expect(
      screen.getByText(
        "Check the label on each bar here: together they must show at least 472 (about 481 kg).",
      ),
    ).toBeDefined();
    // Where the goods are heaviest is not declared: the highest rail that still touches them.
    expect(screen.getByText(/use the highest rail that still touches them/)).toBeDefined();
    expect(readable()).not.toMatch(JARGON);
  });

  it("uses no word of the trade in any language", () => {
    for (const locale of [en, de, fr]) {
      const words = [
        ...texts(locale.rental),
        locale.nav.rent,
        locale.navShort.rent,
        // The texts of the dock screen that the rental mode shows too.
        ...[
          locale.dock.allLoaded,
          locale.dock.itemOf,
          locale.dock.previous,
          locale.dock.next,
          locale.dock.finish,
          locale.dock.progress,
          locale.dock.steps,
          locale.dock.noSteps,
        ],
      ];
      expect(words.filter((text) => JARGON.test(text))).toEqual([]);
    }
  });

  it("finds the trade's words in each language, also next to accented letters", () => {
    for (const word of [
      "Rear axle",
      "Die Achslast hinten",
      "l'essieu avant",
      "le centre de gravité.",
      "an der Stirnwand",
      "Zurrgurt",
      "the payload",
    ]) {
      expect(word).toMatch(JARGON);
    }
    // Parts of everyday words are not terms of the trade.
    for (const word of ["Taxes", "Startare", "Gravitéa", "écharge utile", "Mitarbeiter"]) {
      expect(word).not.toMatch(JARGON);
    }
  });
});

describe("[LO-02, LO-04] what the answer says", () => {
  it("lists what goes in each trip, in the order of the list", () => {
    const trips = (TWO_TRIPS?.plans ?? []).map((trip) => tripContents(trip.plan));
    const total = (lines: { count: number }[][]) =>
      lines.flat().reduce((sum, line) => sum + line.count, 0);
    expect(total(trips)).toBe(LIST.load_list.lines.reduce((sum, line) => sum + line.quantity, 0));
    expect(trips[0]?.map((line) => line.name)).toEqual(
      LIST.load_list.lines
        .map((line) => line.article.designation)
        .filter((name) => trips[0]?.some((line) => line.name === name)),
    );
  });

  it("names each thing that does not pass the doors once per vehicle", () => {
    const names = new Map([["sofa", "Sofa"]]);
    const checks = [
      { vehicle_id: "v1", unit_id: "sofa/1", status: "needs_tilting" },
      { vehicle_id: "v1", unit_id: "sofa/2", status: "needs_tilting" },
      { vehicle_id: "v2", unit_id: "sofa/1", status: "too_large_for_door" },
      { vehicle_id: "v2", unit_id: "box/1", status: "passes" },
    ];
    expect(doorProblems(checks, names)).toEqual([
      { vehicleId: "v1", name: "Sofa", status: "needs_tilting" },
      { vehicleId: "v2", name: "Sofa", status: "too_large_for_door" },
    ]);
  });
});
