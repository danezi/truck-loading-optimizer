import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiProblem, problemKind } from "../../api/problem";
import {
  EMPTY,
  INCOMPLETE,
  json,
  OUTDATED,
  PLAN,
  PLAN_LIST,
  PLAN_PAGE,
  PLAN_PATH,
  planWith,
  REFUSED,
  server,
} from "../../test/plans";
import { renderApp } from "../../test/render";
import { highestAxle, planView, rotatedSize, type PlanAnswer } from "./model";

const open = (answer: PlanAnswer, language?: "de") =>
  renderApp({
    path: PLAN_PAGE,
    fetch: server({ [PLAN_PATH]: () => json(answer) }),
    ...(language ? { language } : {}),
  });

// Opens a tab: the test window is narrow, so the three parts are tabs.
const tab = (name: string) => {
  fireEvent.mouseDown(screen.getByRole("tab", { name }));
};

describe("plan model", () => {
  it("[ADR-0009] turns a box as its rotation says", () => {
    expect(rotatedSize([120, 80, 125], "+L+W+H")).toEqual([120, 80, 125]);
    expect(rotatedSize([120, 80, 125], "-W+L+H")).toEqual([80, 120, 125]);
    expect(rotatedSize([120, 80, 125], "+H-L-W")).toEqual([125, 120, 80]);
    expect(() => rotatedSize([1, 2, 3], "nonsense")).toThrow(RangeError);
  });

  it("[CF-06] puts every unit of the real plan inside the vehicle, in stops that add up", () => {
    const view = planView(PLAN);
    const { length_cm, width_cm, height_cm } = PLAN.plan.vehicle.interior;
    expect(view.boxes).toHaveLength(42);
    for (const { origin, size } of view.boxes) {
      expect(origin[0] + size[0]).toBeLessThanOrEqual(length_cm + 1e-6);
      expect(origin[1] + size[1]).toBeLessThanOrEqual(width_cm + 1e-6);
      expect(origin[2] + size[2]).toBeLessThanOrEqual(height_cm + 1e-6);
    }
    expect(view.stops.map((stop) => [stop.number, stop.name, stop.massKg])).toEqual([
      [1, "Kehl", 1528],
      [2, "Offenburg", 1870],
      [3, "Freiburg", 1304],
    ]);
    const total = view.stops.reduce((sum, stop) => sum + stop.massKg, 0);
    expect(total).toBe(PLAN.figures.mass_kg);
  });

  it("[CA-06] groups what stays behind by line and reason, excluded lines included", () => {
    const answer = planWith((plan) => {
      plan.plan.unplaced = [
        { unit_id: "KE-110/1", reason: "no_space", detail: "full" },
        { unit_id: "KE-110/2", reason: "no_space", detail: "full" },
        { unit_id: "KE-110/3", reason: "payload", detail: null },
      ];
      plan.plan.excluded_lines = [
        {
          line_id: "X",
          designation: "Unknown crate",
          quantity: 4,
          priority: "mandatory",
          reason: "missing_data",
          detail: null,
        },
      ];
    });
    expect(planView(answer).leftOut.map((l) => [l.name, l.pieces, l.reason, l.details])).toEqual([
      ["Drinks, Euro pallet", 2, "no_space", ["full"]],
      ["Drinks, Euro pallet", 1, "payload", []],
      ["Unknown crate", 4, "missing_data", []],
    ]);
  });

  it("[LI-05] shows the parts of goods taken apart", () => {
    const answer = planWith((plan) => {
      const line = plan.plan.load_list.lines[0];
      const placement = plan.plan.placements.find((p) => p.unit_id === "KE-110/1");
      const other = plan.plan.load_list.lines[1]?.article;
      if (!line || !placement || !other) {
        throw new Error("the fixture changed");
      }
      line.dismantled_parts = [{ article: other, quantity: 1 }];
      placement.unit_id = "KE-110/1/1/1";
    });
    const box = planView(answer).boxes.find((b) => b.id === "KE-110/1/1/1");
    expect(box?.lineId).toBe("KE-110");
    expect([...(box?.size ?? [])].sort((a, b) => a - b)).toEqual([40, 40, 60]);
  });

  it("[RE-02] an unknown limit counts as worse than a load within its limit", () => {
    const axle = (label: string, load_kg: number, limit_kg: number | null) => ({
      tractor: false,
      label,
      load_kg,
      limit_kg,
    });
    expect(highestAxle([])).toBeNull();
    const highest = (...axles: ReturnType<typeof axle>[]) => highestAxle(axles)?.label;
    expect(highest(axle("a", 50, 100), axle("b", 90, 100), axle("c", 10, 100))).toBe("b");
    const unknown = axle("b", 1, null);
    expect(highest(axle("a", 99, 100), unknown)).toBe("b");
    // But it never hides a known overload.
    const over = axle("a", 106, 100);
    expect(highest(over, unknown)).toBe("a");
    expect(highest(unknown, over)).toBe("a");
  });
});

describe("plan screen", () => {
  it("[RE-01] [TE-02] counts a bulkhead outside the tare in the load and names every bulkhead", async () => {
    const plan = planWith((answer) => {
      answer.figures.bulkheads = [
        { label: "B1", mass_kg: 80, in_tare: false, payload_kg: 80 },
        { label: "B2", mass_kg: 70, in_tare: null, payload_kg: 70 },
        { label: "B3", mass_kg: 60, in_tare: true, payload_kg: 0 },
      ];
      answer.figures.payload_used_kg = answer.figures.mass_kg + 150;
    });
    open(plan);
    expect(await screen.findByText("4,852 kg")).toBeDefined();
    // The top bar sums the bulkheads counted in the load; the inspector names each.
    expect(
      screen.getByText("of 10,000 kg · incl. bulkheads 150 kg · tare not known"),
    ).toBeDefined();
    tab("Details");
    const row = (name: string) => screen.getByText(name).closest("div")?.textContent;
    expect(row("Bulkhead B1")).toBe("Bulkhead B180 kg, counted in the load");
    expect(row("Bulkhead B2")).toBe(
      "Bulkhead B270 kg, counted in the load: tare not known, check the vehicle's tare weight",
    );
    expect(row("Bulkhead B3")).toBe("Bulkhead B360 kg, part of the tare (shifts the axle loads)");
  });

  it("[CF-06] shows the server's figures, the load list and the details of an item", async () => {
    open(PLAN);
    expect(await screen.findByRole("heading", { level: 1, name: "Tour 118" })).toBeDefined();
    expect(document.title).toBe("Tour 118 · Truck Loading Optimizer");
    expect(screen.getByText("Rules met")).toBeDefined();
    expect(screen.getByText("35.3%")).toBeDefined();
    expect(screen.getByText("4,702 kg")).toBeDefined();
    expect(screen.getByText("of 10,000 kg")).toBeDefined();
    // 5294.6 of 7100 kg (74.57 %), rounded up.
    expect(screen.getByText("74.6%")).toBeDefined();
    expect(screen.getByRole("img", { name: /^Side view of .* with 42 units/ })).toBeDefined();

    tab("Load list");
    const drinks = screen.getByRole("button", {
      name: /^Drinks, Euro pallet ?3 of 3 pieces planned$/,
    });
    fireEvent.click(drinks);
    expect(drinks.getAttribute("aria-pressed")).toBe("true");
    // On a narrow screen the details open right there.
    expect(screen.getByText("KE-110")).toBeDefined();
    tab("Details");
    expect(screen.getByRole("heading", { name: "Drinks, Euro pallet" })).toBeDefined();
    expect(screen.getByText("120 × 80 × 125 cm")).toBeDefined();
    expect(screen.getByText("480 kg")).toBeDefined();
    expect(screen.getByText("1, Kehl")).toBeDefined();
    const front = screen.getByRole("meter", { name: "Front" });
    expect(front.getAttribute("aria-valuetext")).toBe(
      "74.6%, 5,295 kg of 7,100 kg, Within the limit",
    );
  });

  it("[OP-07] never shows a refused plan as fine", async () => {
    open(REFUSED);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Do not load");
    expect(screen.getByText("Refused")).toBeDefined();
    expect(screen.queryByText("Rules met")).toBeNull();
    expect(screen.getByText("Over the limit")).toBeDefined();
    // The banner leads to the reasons.
    fireEvent.click(screen.getByRole("button", { name: "Show the findings" }));
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Findings" }));
    const findings = screen.getByRole("region", { name: "Findings" });
    expect(within(findings).getAllByRole("listitem")[0]?.textContent).toContain(
      "Axle load too high",
    );
    // 106 %: drawn past the limit, not as a full bar.
    expect(screen.getByRole("meter", { name: "Rear" }).getAttribute("aria-valuenow")).toBe("106");
  });

  it("[CA-06] says in the user's language why pieces stay behind", async () => {
    open(INCOMPLETE, "de");
    expect(await screen.findByText("Unvollständig")).toBeDefined();
    tab("Ladeliste");
    expect(screen.getByText("1 von 3")).toBeDefined();
    const section = screen.getByRole("heading", { name: "Nicht eingeplant" }).closest("section");
    expect(section?.textContent).toContain("Kein Platz mehr");
    tab("Details");
    expect(screen.getByText("Pflichtware ist nicht eingeplant")).toBeDefined();
  });

  it("says when nothing could be loaded", async () => {
    open(EMPTY);
    expect(await screen.findByRole("heading", { name: "Nothing could be placed" })).toBeDefined();
    expect(screen.getByText("Nothing planned")).toBeDefined();
  });

  it("waits for the check of a large plan", async () => {
    const job = { id: "00000000-0000-4000-8000-000000000001", state: "running" };
    const states = [json(job), json({ ...job, state: "done", result: PLAN })];
    renderApp({
      path: PLAN_PAGE,
      fetch: server({
        [PLAN_PATH]: () => json(job, 202),
        [`/v1/plan-jobs/${job.id}`]: () => states.shift() ?? json({}, 500),
      }),
    });
    expect(screen.getByText("Loading the plan…")).toBeDefined();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Tour 118" }, { timeout: 5000 }),
    ).toBeDefined();
  });

  it.each([
    [401, "Sign in"],
    [403, "There is nothing here"],
    [404, "There is nothing here"],
  ])("explains a %i answer without a useless retry", async (status, title) => {
    const answer = () => json({ error: { code: "x", message: "x", details: [] } }, status);
    renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: answer }) });
    expect(await screen.findByRole("heading", { name: title })).toBeDefined();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("recovers from a server error with the retry button", async () => {
    const answer = vi.fn(() => json({ error: {} }, 500));
    renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: answer }) });
    const retry = await screen.findByRole("button", { name: "Try again" }, { timeout: 5000 });
    expect(answer).toHaveBeenCalledTimes(2);
    answer.mockImplementation(() => json(PLAN));
    fireEvent.click(retry);
    expect(await screen.findByRole("heading", { level: 1, name: "Tour 118" })).toBeDefined();
  });

  it("[NF-04] keeps a loaded plan on screen when the connection is lost", async () => {
    const answer = vi.fn((): Promise<Response> => Promise.resolve(json(PLAN)));
    const { queryClient } = renderApp({
      path: PLAN_PAGE,
      fetch: server({ [PLAN_PATH]: answer }),
    });
    await screen.findByText("35.3%");
    answer.mockImplementation(() => Promise.reject(new TypeError("network down")));
    await act(() => queryClient.invalidateQueries());
    expect(
      await screen.findByText(/this is the plan as last loaded/, {}, { timeout: 5000 }),
    ).toBeDefined();
    expect(screen.getByText("35.3%")).toBeDefined();
  });

  it.each([
    [401, "Sign in"],
    [404, "There is nothing here"],
    [500, "The server could not answer"],
  ])("[OP-07] takes a loaded plan off the screen after a %i answer", async (status, title) => {
    const answer = vi.fn(() => json(PLAN));
    const { queryClient } = renderApp({
      path: PLAN_PAGE,
      fetch: server({ [PLAN_PATH]: answer }),
    });
    await screen.findByText("Rules met");
    answer.mockImplementation(() => json({ error: {} }, status));
    await act(() => queryClient.invalidateQueries());
    expect(await screen.findByRole("heading", { name: title }, { timeout: 5000 })).toBeDefined();
    // After a 401 the page is hidden, not removed: what the user has entered is still there.
    const plan = screen.queryByText("Rules met");
    const hidden = plan?.closest("[style*='display: none']") ?? null;
    expect(hidden !== null).toBe(status === 401);
    expect(plan !== null).toBe(status === 401);
    expect(screen.queryByText(/No connection/)).toBeNull();
  });

  it("[OP-07] takes a loaded plan off the screen when a newer answer cannot be read", async () => {
    const answer = vi.fn(() => json(PLAN));
    const { queryClient } = renderApp({
      path: PLAN_PAGE,
      fetch: server({ [PLAN_PATH]: answer }),
    });
    await screen.findByText("Rules met");
    const odd = planWith((plan) => {
      const first = plan.plan.placements[0];
      if (first) {
        first.unit_id = "not-in-the-list/1";
      }
    });
    answer.mockImplementation(() => json(odd));
    await act(() => queryClient.invalidateQueries());
    expect(
      await screen.findByRole("heading", { name: "The server could not answer" }),
    ).toBeDefined();
    expect(screen.queryByText("Rules met")).toBeNull();
  });

  it("[OP-07] says why a plan without an error finding is refused", async () => {
    open(OUTDATED);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Compute the plan again");
    fireEvent.click(within(alert).getByRole("button", { name: "Show the findings" }));
    const findings = screen.getByRole("region", { name: "Findings" });
    expect(findings.textContent).toContain("Compute the plan again");
    expect(screen.queryByText("The check found nothing.")).toBeNull();
  });

  it("[ER-04] keeps the message and the button while it asks again", async () => {
    const answer = vi.fn((): Response | Promise<Response> => json({ error: {} }, 500));
    renderApp({ path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: answer }) });
    const retry = await screen.findByRole("button", { name: "Try again" }, { timeout: 5000 });
    let respond: (response: Response) => void = () => undefined;
    answer.mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          respond = resolve;
        }),
    );
    retry.focus();
    fireEvent.click(retry);
    await waitFor(() => {
      expect(retry.getAttribute("aria-busy")).toBe("true");
    });
    expect(document.activeElement).toBe(retry);
    expect(screen.queryByText("Loading the plan…")).toBeNull();
    respond(json(PLAN));
    await screen.findByRole("heading", { level: 1, name: "Tour 118" });
    // The button is gone: the focus moves on to the content, not to nowhere.
    expect(document.activeElement).toBe(screen.getByRole("main"));
  });

  it("sorts errors by what the user can do", () => {
    expect(problemKind(new TypeError("fetch failed"))).toBe("offline");
    expect(problemKind(new DOMException("timed out", "TimeoutError"))).toBe("offline");
    expect(problemKind(new ApiProblem(503))).toBe("failed");
    expect(problemKind(new Error("bug"))).toBe("failed");
  });
});

describe("plan list", () => {
  it("[OP-07] lists the plans with their status and links to them", async () => {
    renderApp({ fetch: server({ "/v1/plans": () => json(PLAN_LIST) }) });
    const link = await screen.findByRole("link", { name: /Tour 119/ });
    expect(link.textContent).toContain("31 of 35 planned");
    expect(link.textContent).toContain("Incomplete");
    expect(link.getAttribute("href")).toBe("/plans/00000000-0000-4000-8000-000000000119");
  });

  it("[NF-04] says when the list is from before the connection was lost", async () => {
    const answer = vi.fn((): Promise<Response> => Promise.resolve(json(PLAN_LIST)));
    const { queryClient } = renderApp({ fetch: server({ "/v1/plans": answer }) });
    await screen.findByRole("link", { name: /Tour 119/ });
    answer.mockImplementation(() => Promise.reject(new TypeError("network down")));
    await act(() => queryClient.invalidateQueries());
    expect(
      await screen.findByText(/this is what was loaded last/, {}, { timeout: 5000 }),
    ).toBeDefined();
    expect(screen.getByRole("link", { name: /Tour 119/ })).toBeDefined();
    // Signed out: the list is no longer for these eyes.
    answer.mockImplementation(() => Promise.resolve(json({ error: {} }, 401)));
    await act(() => queryClient.invalidateQueries());
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeDefined();
    expect(screen.queryByRole("link", { name: /Tour 119/ })).toBeNull();
  });

  it("shows an unknown status as not checked", async () => {
    const odd = [{ ...PLAN_LIST[0], status: "brand-new" }];
    renderApp({ fetch: server({ "/v1/plans": () => json(odd) }) });
    await waitFor(() => {
      expect(screen.getByText("Not checked")).toBeDefined();
    });
  });
});
