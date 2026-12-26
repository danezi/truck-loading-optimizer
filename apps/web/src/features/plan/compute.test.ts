import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../../api/client";
import { json, PLAN, PLAN_PATH } from "../../test/plans";
import {
  computePlan,
  PLAN_NAME_MAX,
  planName,
  recomputePlan,
  SEARCH_ITERATIONS,
  SEARCH_UNIT_LIMIT,
  searchIterations,
} from "./compute";

const JOB = { id: "00000000-0000-4000-8000-000000000001", state: "running" };

interface Asked {
  method: string;
  path: string;
  body: unknown;
}

// A client whose server answers by "METHOD /path"; `asked` collects the requests.
function client(answers: Record<string, () => Response>, asked: Asked[] = []) {
  return createApiClient({
    baseUrl: "http://api.test",
    fetch: async (input) => {
      const request = input instanceof Request ? input : new Request(String(input));
      const path = new URL(request.url).pathname;
      const text = await request.text();
      asked.push({ method: request.method, path, body: text === "" ? null : JSON.parse(text) });
      const answer = answers[`${request.method} ${path}`];
      return answer ? answer() : json({ error: { code: "x", message: "x", details: [] } }, 404);
    },
  });
}

const ORDER = {
  name: "Tour 118 – Truck",
  listId: "00000000-0000-4000-8000-000000000401",
  vehicleId: "00000000-0000-4000-8000-000000000201",
  objective: "weight" as const,
  units: 24,
};

describe("[CA-01, CA-04] computing a plan", () => {
  it("names the plan after its list and vehicle, within the length the server takes", () => {
    expect(planName("Tour 118", "Truck 7.5 t")).toBe("Tour 118 – Truck 7.5 t");
    const long = planName("x".repeat(200), "Truck");
    expect(long.length).toBe(PLAN_NAME_MAX);
  });

  it("asks for the plan with the chosen objective and a fixed seed", async () => {
    const asked: Asked[] = [];
    const api = client({ "POST /v1/plans": () => json(PLAN, 201) }, asked);
    const plan = await computePlan(api, ORDER, new AbortController().signal);
    expect(plan.id).toBe(PLAN.id);
    expect(asked[0]?.body).toEqual({
      name: ORDER.name,
      load_list_id: ORDER.listId,
      vehicle_id: ORDER.vehicleId,
      objective: "weight",
      seed: 0,
      search_iterations: SEARCH_ITERATIONS,
    });
  });

  it("[CA-01] searches for a better plan on a short list only (decision D2, ADR-0050)", () => {
    expect(searchIterations(1)).toBe(SEARCH_ITERATIONS);
    expect(searchIterations(SEARCH_UNIT_LIMIT)).toBe(SEARCH_ITERATIONS);
    expect(searchIterations(SEARCH_UNIT_LIMIT + 1)).toBe(0);
    expect(searchIterations(Infinity)).toBe(0);
  });

  it("refuses with the server's problem instead of a plan", async () => {
    const api = client({
      "POST /v1/plans": () => json({ error: { code: "x", message: "x", details: [] } }, 422),
    });
    await expect(computePlan(api, ORDER, new AbortController().signal)).rejects.toMatchObject({
      status: 422,
    });
  });
});

describe("[CA-01, CA-07] waiting for a large plan", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("waits for the job of a large plan and gives its result", async () => {
    const api = client({
      "POST /v1/plans": () => json(JOB, 202),
      [`GET /v1/plan-jobs/${JOB.id}`]: () => json({ ...JOB, state: "done", result: PLAN }),
    });
    const result = computePlan(api, ORDER, new AbortController().signal);
    await vi.advanceTimersByTimeAsync(5_000);
    expect((await result).id).toBe(PLAN.id);
  });

  it("computes an outdated plan again from its current list", async () => {
    const asked: Asked[] = [];
    const api = client(
      {
        [`POST ${PLAN_PATH}/recompute`]: () => json(JOB, 202),
        [`GET /v1/plan-jobs/${JOB.id}`]: () => json({ ...JOB, state: "done", result: PLAN }),
      },
      asked,
    );
    const result = recomputePlan(api, PLAN.id, new AbortController().signal);
    await vi.advanceTimersByTimeAsync(5_000);
    expect((await result).id).toBe(PLAN.id);
    expect(asked[0]).toEqual({
      method: "POST",
      path: `${PLAN_PATH}/recompute`,
      body: { mode: "incremental" },
    });
  });
});
