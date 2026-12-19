import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import de from "../../i18n/locales/de.json";
import en from "../../i18n/locales/en.json";
import fr from "../../i18n/locales/fr.json";
import { renderApp } from "../../test/render";
import { RENTAL, rentalServer, type Sent } from "../../test/rental";
import { doorProblems, JARGON, tripContents } from "./rental";

vi.mock("../plan/scene/PlanScene", () => ({
  default: () => null,
}));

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
      fireEvent.click(screen.getByRole("button", { name: /^(Next|Done)$/ }));
      expect(readable()).not.toMatch(JARGON);
    }
    expect(screen.getByText("Before you drive off")).toBeDefined();
    expect(screen.getByRole("link", { name: "Done" }).getAttribute("href")).toBe("/rent");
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
          locale.app.notice,
        ],
      ];
      expect(words.filter((text) => JARGON.test(text))).toEqual([]);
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
