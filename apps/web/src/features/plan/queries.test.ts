import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../../api/client";
import { json, PLAN, PLAN_PATH, server } from "../../test/plans";
import { readPlan } from "./queries";

const JOB = { id: "00000000-0000-4000-8000-000000000001", state: "running" };

// Reads the plan; its job answers with `poll`.
function read(poll: () => Response | Promise<Response>) {
  const plan = vi.fn(() => json(JOB, 202));
  const job = vi.fn(poll);
  const api = createApiClient({
    baseUrl: "http://api.test",
    fetch: server({ [PLAN_PATH]: plan, [`/v1/plan-jobs/${JOB.id}`]: job }),
  });
  const leave = new AbortController();
  const result = readPlan(api, PLAN.id, leave.signal).then(
    (answer) => answer,
    (error: unknown) => error,
  );
  return { plan, job, leave, result };
}

describe("waiting for the check of a large plan", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("gives up with an error when the check never finishes", async () => {
    const { result } = read(() => json(JOB));
    await vi.advanceTimersByTimeAsync(200_000);
    expect(await result).toMatchObject({ message: expect.stringContaining("in time") as string });
  });

  it("goes on with the same check when an answer gets lost", async () => {
    const answers = [
      () => Promise.reject(new TypeError("network down")),
      () => json({ error: {} }, 503),
      () => json({ ...JOB, state: "done", result: PLAN }),
    ];
    const { plan, result } = read(() => (answers.shift() ?? (() => json(JOB)))());
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await result).toMatchObject({ id: PLAN.id });
    expect(plan).toHaveBeenCalledTimes(1);
  });

  it("stops after three lost answers, and at once when the job is gone", async () => {
    const lost = read(() => Promise.reject(new TypeError("network down")));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await lost.result).toBeInstanceOf(TypeError);
    expect(lost.job).toHaveBeenCalledTimes(3);
    const gone = read(() => json({ error: {} }, 404));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await gone.result).toMatchObject({ status: 404 });
    expect(gone.job).toHaveBeenCalledTimes(1);
  });

  it("stops asking when the page is left", async () => {
    const { job, leave, result } = read(() => json(JOB));
    await vi.advanceTimersByTimeAsync(1_500);
    leave.abort();
    expect(await result).toMatchObject({ name: "AbortError" });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(job).toHaveBeenCalledTimes(1);
  });
});
