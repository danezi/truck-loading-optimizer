import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DOCK, PLANNER } from "../../test/account";
import { DATA, dataServer, problem, type SentRequest } from "../../test/data-server";
import { json, OUTDATED, PLAN, PLAN_LIST, PLAN_PAGE, PLAN_PATH, planWith } from "../../test/plans";
import { renderApp } from "../../test/render";
import { SEARCH_ITERATIONS } from "./compute";

vi.mock("./scene/PlanScene", () => ({
  default: () => null,
}));

const LIST = DATA.lists[0];
const VEHICLE = DATA.vehicles[0];
const NEW = planWith((answer) => {
  answer.id = "00000000-0000-4000-8000-000000000777";
});

// The master-data stub, plus the plans a test computes and opens.
function planServer(sent: SentRequest[], answers: Parameters<typeof dataServer>[0] = {}) {
  return dataServer(
    {
      "POST /v1/plans": () => json(PLAN, 201),
      [`GET ${PLAN_PATH}`]: () => json(PLAN),
      [`GET /v1/plans/${NEW.id}`]: () => json(NEW),
      ...answers,
    },
    sent,
  );
}

describe("[CA-01, CA-04, LI-06] a planner computes a plan in the web app", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("computes the plan of a list for a vehicle and opens it", async () => {
    const sent: SentRequest[] = [];
    const { router } = renderApp({ path: "/", account: PLANNER, fetch: planServer(sent) });
    fireEvent.click(await screen.findByRole("link", { name: "New load plan" }));
    const name = await screen.findByRole("textbox", { name: /Name of the plan/ });
    expect(name).toHaveProperty("value", `${LIST.load_list.name} – ${VEHICLE.vehicle.name}`);
    // The fixture's vehicle has an estimated empty weight: the planner is told before computing.
    expect(screen.getByText(/empty weight of this vehicle is an estimate/)).toBeDefined();
    expect(screen.getByText(/trained person must still approve/)).toBeDefined();
    fireEvent.change(screen.getByRole("combobox", { name: /When not everything fits/ }), {
      target: { value: "weight" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Compute the plan" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(PLAN_PAGE);
    });
    expect(sent.find((r) => r.method === "POST" && r.path === "/v1/plans")?.body).toEqual({
      name: `${LIST.load_list.name} – ${VEHICLE.vehicle.name}`,
      load_list_id: LIST.id,
      vehicle_id: VEHICLE.id,
      objective: "weight",
      seed: 0,
      // The fixture's list is short: it gets the improvement search (decision D2, ADR-0050).
      search_iterations: SEARCH_ITERATIONS,
    });
  });

  it("chooses the list from the address and keeps a name the planner typed", async () => {
    const sent: SentRequest[] = [];
    renderApp({
      path: `/plans/new?list=${LIST.id}`,
      account: PLANNER,
      fetch: planServer(sent),
    });
    const name = await screen.findByRole("textbox", { name: /Name of the plan/ });
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: /Load list/ }).value).toBe(
      LIST.id,
    );
    fireEvent.change(name, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Compute the plan" }));
    expect(await screen.findByText("Give the plan a name.")).toBeDefined();
    expect(sent.some((r) => r.method === "POST")).toBe(false);
    fireEvent.change(name, { target: { value: "Monday" } });
    fireEvent.click(screen.getByRole("button", { name: "Compute the plan" }));
    await waitFor(() => {
      expect(sent.find((r) => r.method === "POST")?.body).toMatchObject({ name: "Monday" });
    });
  });

  it.each([
    [403, "Not computed: your role may not compute plans"],
    [404, "Not computed: the list or the vehicle no longer exists"],
    [422, "Not computed: the server cannot use this list or vehicle"],
    [503, "Not computed: the server could not answer"],
  ])("says clearly why a plan was not computed (%i)", async (status, text) => {
    const { router } = renderApp({
      path: "/plans/new",
      account: PLANNER,
      fetch: planServer([], { "POST /v1/plans": () => problem(status) }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Compute the plan" }));
    expect(await screen.findByText(new RegExp(text))).toBeDefined();
    expect(router.state.location.pathname).toBe("/plans/new");
  });

  it("says when the list from a link is not available instead of choosing another silently", async () => {
    renderApp({
      path: "/plans/new?list=00000000-0000-4000-8000-000000000999",
      account: PLANNER,
      fetch: planServer([]),
    });
    expect(await screen.findByText(/list or vehicle from the link is not available/)).toBeDefined();
  });

  it("stops waiting on request and says the plan may still appear", async () => {
    const base = planServer([]);
    // The computation never answers; only the user's stop ends the request.
    const fetch: typeof globalThis.fetch = (input, init) => {
      const request = input instanceof Request ? input : new Request(String(input), init);
      if (request.method === "POST" && new URL(request.url).pathname === "/v1/plans") {
        return new Promise((_, reject) => {
          request.signal.addEventListener("abort", () => {
            reject(request.signal.reason as Error);
          });
        });
      }
      return base(input, init);
    };
    const { router } = renderApp({ path: "/plans/new", account: PLANNER, fetch });
    fireEvent.click(await screen.findByRole("button", { name: "Compute the plan" }));
    expect(await screen.findByText("Computing and checking the plan")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Stop waiting" }));
    expect(await screen.findByText(/Stopped waiting/)).toBeDefined();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Compute the plan" }));
    expect(router.state.location.pathname).toBe("/plans/new");
  });

  it("passes on what the server found wrong", async () => {
    renderApp({
      path: "/plans/new",
      account: PLANNER,
      fetch: planServer([], {
        "POST /v1/plans": () => problem(422, [{ path: "name", message: "name is too long" }]),
      }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Compute the plan" }));
    expect(await screen.findByText("name is too long")).toBeDefined();
  });

  it("offers a load list first when there is none", async () => {
    renderApp({
      path: "/plans/new",
      account: PLANNER,
      fetch: planServer([], { "GET /v1/load-lists": () => json([]) }),
    });
    expect(await screen.findByRole("heading", { name: /No load list yet/ })).toBeDefined();
    expect(screen.getByRole("link", { name: "New load list" }).getAttribute("href")).toBe(
      "/lists/new",
    );
  });

  it("asks for a vehicle when the fleet is empty, without a link the role may not use", async () => {
    renderApp({
      path: "/plans/new",
      account: PLANNER,
      fetch: planServer([], { "GET /v1/vehicles": () => json([]) }),
    });
    expect(await screen.findByRole("heading", { name: /No vehicle yet/ })).toBeDefined();
    expect(screen.queryByRole("link", { name: "New vehicle" })).toBeNull();
  });

  it("offers the plan from a saved list, and not while it has unsaved changes", async () => {
    renderApp({ path: `/lists/${LIST.id}`, account: PLANNER, fetch: planServer([]) });
    const link = await screen.findByRole("link", { name: "Compute a plan" });
    expect(link.getAttribute("href")).toBe(`/plans/new?list=${LIST.id}`);
    fireEvent.change(screen.getByLabelText("Name of the list"), {
      target: { value: "Tour 119" },
    });
    expect(screen.queryByRole("link", { name: "Compute a plan" })).toBeNull();
  });
});

describe("[CA-07, LI-06] computing a plan again", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("computes an outdated plan again and opens the new one", async () => {
    const sent: SentRequest[] = [];
    const { router } = renderApp({
      path: PLAN_PAGE,
      account: PLANNER,
      fetch: planServer(sent, {
        [`GET ${PLAN_PATH}`]: () => json(OUTDATED),
        [`POST ${PLAN_PATH}/recompute`]: () => json(NEW, 201),
      }),
    });
    await screen.findByText(/no longer gives the result/);
    fireEvent.click(screen.getByRole("button", { name: "Compute again" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/plans/${NEW.id}`);
    });
    expect(sent.find((r) => r.path === `${PLAN_PATH}/recompute`)?.body).toEqual({
      mode: "incremental",
    });
  });

  it.each([
    [403, "your role may not compute plans for this vehicle"],
    [409, "the vehicle is archived"],
    [503, "the server could not answer"],
  ])("says why the plan was not computed again (%i) and stays on it", async (status, text) => {
    const { router } = renderApp({
      path: PLAN_PAGE,
      account: PLANNER,
      fetch: planServer([], {
        [`GET ${PLAN_PATH}`]: () => json(OUTDATED),
        [`POST ${PLAN_PATH}/recompute`]: () => problem(status),
      }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Compute again" }));
    expect(await screen.findByText(new RegExp(`Not computed again: ${text}`))).toBeDefined();
    expect(router.state.location.pathname).toBe(PLAN_PAGE);
  });

  it("offers it only for an outdated plan", async () => {
    renderApp({ path: PLAN_PAGE, account: PLANNER, fetch: planServer([]) });
    await screen.findAllByText(PLAN.plan.name);
    expect(screen.queryByRole("button", { name: "Compute again" })).toBeNull();
  });
});

describe("[CA-01] roles without the right to plan", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows no way to compute a plan", async () => {
    const fetch = planServer([]);
    const { unmount } = renderApp({ path: "/", account: DOCK, fetch });
    await screen.findByText(PLAN_LIST[0]?.name ?? "");
    expect(screen.queryByRole("link", { name: "New load plan" })).toBeNull();
    unmount();
    renderApp({
      path: PLAN_PAGE,
      account: DOCK,
      fetch: planServer([], { [`GET ${PLAN_PATH}`]: () => json(OUTDATED) }),
    });
    await screen.findByText(/no longer gives the result/);
    expect(screen.queryByRole("button", { name: "Compute again" })).toBeNull();
  });

  it("tells them on the address of the form", async () => {
    renderApp({ path: "/plans/new", account: DOCK, fetch: planServer([]) });
    expect(await screen.findByText(/Your role may not compute plans/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Compute the plan" })).toBeNull();
  });
});
