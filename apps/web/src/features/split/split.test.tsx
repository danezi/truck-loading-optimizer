import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOCK, PLANNER } from "../../test/account";
import { DATA, dataServer, problem, type SentRequest } from "../../test/data-server";
import { json, PLAN, planWith } from "../../test/plans";
import { renderApp } from "../../test/render";
import { SECOND_VEHICLE, splitAnswer, splitFleet, type SplitKind } from "../../test/split";
import { leftOver, type Unassigned } from "./split";

const LIST = DATA.lists[0];
const FLEET = splitFleet(DATA.vehicles);
const OTHER = planWith((answer) => {
  answer.id = "00000000-0000-4000-8000-000000000778";
});

// The master-data stub with two vehicles, and the split answer of the given kind.
function splitServer(
  sent: SentRequest[],
  kind: SplitKind = "validated",
  answers: Parameters<typeof dataServer>[0] = {},
) {
  return dataServer(
    {
      "GET /v1/vehicles": () => json(FLEET),
      "POST /v1/splits": () => json(splitAnswer(kind, FLEET, [PLAN, OTHER]), 201),
      ...answers,
    },
    sent,
  );
}

describe("[CA-03, LO-03] a planner splits a list over several vehicles", () => {
  it("splits the list over the chosen vehicles and opens each vehicle's plan", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/", account: PLANNER, fetch: splitServer(sent) });
    fireEvent.click(await screen.findByRole("link", { name: "Split over several vehicles" }));
    const name = await screen.findByRole("textbox", { name: /Name of the plans/ });
    expect(name).toHaveProperty("value", LIST.load_list.name);
    // Every vehicle the planner may use is offered and chosen.
    expect(screen.getByRole("checkbox", { name: DATA.vehicles[0].vehicle.name })).toHaveProperty(
      "ariaChecked",
      "true",
    );
    expect(screen.getByRole("checkbox", { name: SECOND_VEHICLE.name })).toHaveProperty(
      "ariaChecked",
      "true",
    );
    // The fixture's vehicle has an estimated empty weight: the planner is told before splitting.
    expect(screen.getAllByText("Empty weight estimated")).toHaveLength(2);
    expect(screen.getByText(/empty weight of a chosen vehicle is an estimate/)).toBeDefined();
    fireEvent.click(screen.getByRole("radio", { name: "Each stop" }));
    fireEvent.click(screen.getByRole("button", { name: "Split the load" }));
    expect(
      await screen.findByText("Everything fits into 2 vehicles. Each plan meets the rules."),
    ).toBeDefined();
    expect(sent.find((r) => r.method === "POST" && r.path === "/v1/splits")?.body).toEqual({
      name: LIST.load_list.name,
      load_list_id: LIST.id,
      vehicles: FLEET.map((v) => ({ vehicle_id: v.id })),
      keep_together: "stop",
      objective: "vehicle_count",
      seed: 0,
    });
    // The result takes the focus, so that it is read out.
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Result" }));
    const vehicles = screen.getByRole("list", { name: "Vehicles used" });
    expect(within(vehicles).getAllByRole("listitem")).toHaveLength(2);
    expect(
      screen
        .getByRole("link", { name: `Open plan: ${DATA.vehicles[0].vehicle.name}` })
        .getAttribute("href"),
    ).toBe(`/plans/${PLAN.id}`);
    expect(
      screen.getByRole("link", { name: `Open plan: ${SECOND_VEHICLE.name}` }).getAttribute("href"),
    ).toBe(`/plans/${OTHER.id}`);
    // The stop delivered by both vehicles is named with them.
    expect(screen.getByText("Some deliveries are split over several vehicles")).toBeDefined();
    expect(
      screen.getByText(`Market: ${DATA.vehicles[0].vehicle.name}, ${SECOND_VEHICLE.name}`),
    ).toBeDefined();
  });

  it("sends only the chosen vehicles and needs at least one", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/plans/split", account: PLANNER, fetch: splitServer(sent) });
    const first = await screen.findByRole("checkbox", { name: DATA.vehicles[0].vehicle.name });
    const second = screen.getByRole("checkbox", { name: SECOND_VEHICLE.name });
    fireEvent.click(first);
    fireEvent.click(second);
    fireEvent.click(screen.getByRole("button", { name: "Split the load" }));
    expect(await screen.findByText("Choose at least one vehicle.")).toBeDefined();
    expect(sent.some((r) => r.method === "POST")).toBe(false);
    expect(document.activeElement).toBe(first);
    fireEvent.click(second);
    fireEvent.click(screen.getByRole("button", { name: "Split the load" }));
    await waitFor(() => {
      expect(sent.find((r) => r.method === "POST")?.body).toMatchObject({
        vehicles: [{ vehicle_id: SECOND_VEHICLE.id }],
      });
    });
  });

  it("lists what is left over with the reason, mandatory pieces first", async () => {
    renderApp({
      path: "/plans/split",
      account: PLANNER,
      fetch: splitServer([], "incomplete"),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Split the load" }));
    expect(
      await screen.findByText("2 mandatory pieces do not fit into the chosen vehicles."),
    ).toBeDefined();
    expect(screen.getByText("2 × Cable drum")).toBeDefined();
    expect(
      screen.getByText("No chosen vehicle can take it – Larger than the cargo space"),
    ).toBeDefined();
    expect(screen.getByText("1 × Fittings, crate")).toBeDefined();
    expect(screen.getByText("optional")).toBeDefined();
    expect(screen.getAllByRole("link", { name: /Open plan: / })).toHaveLength(1);
  });

  it("shows a refused split with its problems and no plan to open", async () => {
    renderApp({ path: "/plans/split", account: PLANNER, fetch: splitServer([], "refused") });
    fireEvent.click(await screen.findByRole("button", { name: "Split the load" }));
    expect(await screen.findByText("The split failed its check: no plan was saved.")).toBeDefined();
    expect(screen.getByText("Pieces are missing or counted twice.")).toBeDefined();
    expect(screen.getByText("A piece in a vehicle does not match the list.")).toBeDefined();
    expect(screen.queryByRole("link", { name: /Open plan: / })).toBeNull();
  });

  it.each([
    [403, "Not split: your role may not compute plans for these vehicles"],
    [422, "Not split: the server cannot use this choice"],
    [503, "Not split: the server could not answer"],
  ])("says clearly why a list was not split (%i)", async (status, text) => {
    renderApp({
      path: "/plans/split",
      account: PLANNER,
      fetch: splitServer([], "validated", { "POST /v1/splits": () => problem(status) }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Split the load" }));
    expect(await screen.findByText(new RegExp(text))).toBeDefined();
  });

  it("does not offer the split to a role that may not plan", async () => {
    renderApp({ path: "/plans/split", account: DOCK, fetch: splitServer([]) });
    expect(await screen.findByText(/Your role may not compute plans/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Split the load" })).toBeNull();
  });
});

describe("[LO-03] what is left over", () => {
  const unit = (id: string, change: Partial<Unassigned> = {}): Unassigned => ({
    unit_id: id,
    line_id: "L1",
    designation: "Box",
    priority: "mandatory",
    reason: "fleet_exhausted",
    engine_reason: null,
    detail: null,
    ...change,
  });

  it("counts the pieces per line and reason, mandatory ones first", () => {
    expect(
      leftOver([
        unit("L1/1", { priority: "optional", reason: "optional_only" }),
        unit("L1/2"),
        unit("L1/3"),
        unit("L2/1", { line_id: "L2", designation: "Crate" }),
      ]),
    ).toEqual([
      expect.objectContaining({ lineId: "L1", count: 2, mandatory: true }),
      expect.objectContaining({ lineId: "L2", count: 1, mandatory: true }),
      expect.objectContaining({ lineId: "L1", count: 1, mandatory: false }),
    ]);
  });
});

describe("[CA-03] a result always matches the choice above it", () => {
  it("clears the result when the choice of vehicles changes", async () => {
    renderApp({ path: "/plans/split", account: PLANNER, fetch: splitServer([]) });
    fireEvent.click(await screen.findByRole("button", { name: "Split the load" }));
    expect(await screen.findByRole("heading", { name: "Result" })).toBeDefined();
    fireEvent.click(screen.getByRole("checkbox", { name: SECOND_VEHICLE.name }));
    expect(screen.queryByRole("heading", { name: "Result" })).toBeNull();
  });
});
