import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOCK, PLANNER } from "../../test/account";
import { DATA, dataServer, problem, type SentRequest } from "../../test/data-server";
import { json, PLAN, planWith } from "../../test/plans";
import { renderApp } from "../../test/render";
import { SECOND_VEHICLE, splitFleet } from "../../test/split";
import { variantsAnswer, type VariantsKind } from "../../test/variants";
import { bestOf, type Variant } from "./variants";

const LIST = DATA.lists[0];
const FLEET = splitFleet(DATA.vehicles);
const FIRST = DATA.vehicles[0].vehicle.name;
const OTHER = planWith((answer) => {
  answer.id = "00000000-0000-4000-8000-000000000779";
});

// The master-data stub with two vehicles, and the variants answer of the given kind.
function variantsServer(
  sent: SentRequest[],
  kind: VariantsKind = "three",
  answers: Parameters<typeof dataServer>[0] = {},
) {
  return dataServer(
    {
      "GET /v1/vehicles": () => json(FLEET),
      "POST /v1/variants": () => json(variantsAnswer(kind, FLEET, [PLAN, OTHER]), 201),
      ...answers,
    },
    sent,
  );
}

// The cells of a row of the comparison, without its heading.
function row(name: RegExp): string[] {
  const header = screen.getByRole("rowheader", { name });
  const cells = within(header.closest("tr") ?? document.body).getAllByRole("cell");
  return cells.map((cell) => cell.textContent);
}

describe("[CA-05, LO-03] a planner compares variants of one plan", () => {
  it("compares the variants with the same indicators and opens each plan", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/", account: PLANNER, fetch: variantsServer(sent) });
    fireEvent.click(await screen.findByRole("link", { name: "Compare variants" }));
    const name = await screen.findByRole("textbox", { name: /Name of the plans/ });
    expect(name).toHaveProperty("value", LIST.load_list.name);
    // Keep-together only matters for the fewest-vehicles variant: shown once a vehicle is added.
    expect(screen.queryByRole("radio", { name: "Each stop" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: SECOND_VEHICLE.name }));
    fireEvent.click(await screen.findByRole("radio", { name: "Each stop" }));
    fireEvent.click(screen.getByRole("button", { name: "Compare variants" }));
    expect(await screen.findByRole("heading", { name: "Comparison" })).toBeDefined();
    expect(sent.find((r) => r.method === "POST" && r.path === "/v1/variants")?.body).toEqual({
      name: LIST.load_list.name,
      load_list_id: LIST.id,
      vehicle_id: DATA.vehicles[0].id,
      extra_vehicle_ids: [SECOND_VEHICLE.id],
      keep_together: "stop",
      seed: 0,
      search_iterations: 0,
    });
    // The result takes the focus, so that it is read out.
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Comparison" }));
    const table = screen.getByRole("table", { name: /Plan variants side by side/ });
    const heads = within(table).getAllByRole("columnheader");
    expect(heads.slice(1).map((h) => within(h).getAllByText(/./)[0]?.textContent)).toEqual([
      "Maximum fill",
      "Fast loading",
      "Fewest vehicles",
    ]);
    // Every row has a value for every variant.
    for (const header of within(table).getAllByRole("rowheader")) {
      const cells = within(header.closest("tr") ?? document.body).getAllByRole("cell");
      expect(cells).toHaveLength(3);
    }
    expect(row(/^Pieces loaded/)).toEqual(["8 / 10", "8 / 10", "10 / 10Best"]);
    // Only variants that load every mandatory piece compete; the axle row gets no marker.
    expect(row(/^Article or orientation changes/)).toEqual(["21", "9Best", "26"]);
    expect(row(/^Highest axle load/).join(" ")).not.toContain("Best");
    expect(screen.getByText("Fewer is quicker to load; not a time estimate")).toBeDefined();
    expect(row(/^Left over/)).toEqual([
      "2 × Fittings, crateoptional",
      "2 × Fittings, crateoptional",
      "Nothing",
    ]);
    expect(screen.getByRole("link", { name: "Open plan: Maximum fill" }).getAttribute("href")).toBe(
      `/plans/${PLAN.id}`,
    );
    expect(
      screen
        .getByRole("link", { name: `${SECOND_VEHICLE.name}: Open plan, Fewest vehicles` })
        .getAttribute("href"),
    ).toBe(`/plans/${OTHER.id}`);
    expect(
      screen.getByRole("link", { name: `${FIRST}: Open plan, Fewest vehicles` }),
    ).toBeDefined();
    // How each variant was computed, as its plan records it (explainability).
    const [, fast] = screen.getAllByText("How it was computed");
    fireEvent.click(fast ?? document.body);
    expect(screen.getByText("walls")).toBeDefined();
  });

  it("names a variant that gives the same plan and a variant not computed", async () => {
    renderApp({
      path: "/plans/variants",
      account: PLANNER,
      fetch: variantsServer([], "one_vehicle"),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Compare variants" }));
    expect(await screen.findByText("Same plan as Maximum fill")).toBeDefined();
    expect(screen.getByText("Not computed")).toBeDefined();
    expect(screen.getByText("Fewest vehicles: choose further vehicles to see it")).toBeDefined();
    // Equal values: no best marker.
    expect(screen.queryByText("Best")).toBeNull();
  });

  it("shows a refused variant as refused, never with figures", async () => {
    renderApp({ path: "/plans/variants", account: PLANNER, fetch: variantsServer([], "refused") });
    fireEvent.click(await screen.findByRole("button", { name: "Compare variants" }));
    expect(
      await screen.findByText(
        "Fast loading: the independent check refused this variant. No plan was saved for it.",
      ),
    ).toBeDefined();
    expect(screen.getByText("The independent check refused the plan.")).toBeDefined();
    expect(row(/^Pieces loaded/)).toEqual(["8 / 10", "—No figures: refused"]);
    expect(screen.getAllByRole("link", { name: /Open plan/ })).toHaveLength(1);
  });

  it("sends only the main vehicle when no further vehicle is chosen", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/plans/variants", account: PLANNER, fetch: variantsServer(sent) });
    fireEvent.click(await screen.findByRole("button", { name: "Compare variants" }));
    await waitFor(() => {
      expect(sent.find((r) => r.method === "POST")?.body).toMatchObject({
        vehicle_id: DATA.vehicles[0].id,
        extra_vehicle_ids: [],
      });
    });
  });

  it.each([
    [403, "Not compared: your role may not compute plans for these vehicles"],
    [422, "Not compared: the server cannot use this choice"],
    [503, "Not compared: the server could not answer"],
  ])("says clearly why the variants were not compared (%i)", async (status, text) => {
    renderApp({
      path: "/plans/variants",
      account: PLANNER,
      fetch: variantsServer([], "three", { "POST /v1/variants": () => problem(status) }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Compare variants" }));
    expect(await screen.findByText(new RegExp(text))).toBeDefined();
  });

  it("does not offer the comparison to a role that may not plan", async () => {
    renderApp({ path: "/plans/variants", account: DOCK, fetch: variantsServer([]) });
    expect(await screen.findByText(/Your role may not compute plans/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Compare variants" })).toBeNull();
  });

  it("clears the result when the choice changes", async () => {
    renderApp({ path: "/plans/variants", account: PLANNER, fetch: variantsServer([]) });
    fireEvent.click(await screen.findByRole("button", { name: "Compare variants" }));
    expect(await screen.findByRole("heading", { name: "Comparison" })).toBeDefined();
    fireEvent.click(screen.getByRole("checkbox", { name: SECOND_VEHICLE.name }));
    expect(screen.queryByRole("heading", { name: "Comparison" })).toBeNull();
  });
});

describe("[CA-05] the best value of a row", () => {
  const variant = (kind: Variant["kind"], change: Record<string, unknown>): Variant =>
    ({
      kind,
      status: "validated",
      same_as: null,
      parameters: [],
      plans: [],
      left_over: [],
      problems: [],
      figures: { mandatory_left: 0, units_loaded: 10, handling_runs: 5, ...change },
    }) as unknown as Variant;

  it("marks the best among complete variants only", () => {
    const variants = [
      variant("max_fill", { units_loaded: 12, mandatory_left: 1 }),
      variant("fast_loading", { units_loaded: 10 }),
      variant("fewest_vehicles", { units_loaded: 11 }),
    ];
    expect(bestOf(variants, "units_loaded")).toEqual(["fewest_vehicles"]);
    expect(bestOf(variants, "axle_highest_share")).toEqual([]);
  });

  it("marks nothing on a tie of all or with fewer than two competing", () => {
    expect(bestOf([variant("max_fill", {}), variant("fast_loading", {})], "handling_runs")).toEqual(
      [],
    );
    expect(bestOf([variant("max_fill", {})], "handling_runs")).toEqual([]);
  });
});
