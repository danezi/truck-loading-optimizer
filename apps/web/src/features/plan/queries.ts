/** Plans from the API (server state, TanStack Query). */
import { useQuery } from "@tanstack/react-query";

import type { ApiClient } from "../../api/client";
import { answered, ASK_AGAIN, retryOnce } from "../../api/problem";
import type { components } from "../../api/schema";
import { useLoaded } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { planView, type PlanAnswer, type PlanView } from "./model";
import { simulationOf, type Simulation } from "./steps";

/** How often a running computation is asked for (ms). */
const POLL_MS = 1_000;

/** How long a computation is waited for (ms); the check of a full trailer takes seconds. */
const MAX_WAIT_MS = 180_000;

/** Answers in a row that may get lost while waiting. */
const MAX_LOST_POLLS = 3;

/** A computation the server runs in the background. */
export type Job = components["schemas"]["JobOut"];

/**
 * Whether a job's result is a plan answer. The result is untyped in the API schema: the parts
 * that tell a plan answer apart are checked.
 *
 * @param value - The result.
 * @returns Whether it is a plan answer.
 */
export function isPlanAnswer(value: unknown): value is PlanAnswer {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    "plan" in value &&
    "figures" in value &&
    "validation" in value
  );
}

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("the page was left", "AbortError"));
      },
      { once: true },
    );
  });
}

async function poll(api: ApiClient, id: string, signal: AbortSignal): Promise<Job> {
  return answered(
    await api.GET("/v1/plan-jobs/{job_id}", { params: { path: { job_id: id } }, signal }),
  );
}

/**
 * Wait for a background computation and give its result.
 *
 * @param api - The API client.
 * @param first - The job the server answered with.
 * @param expected - Tells the expected result apart (the job's result is untyped).
 * @param signal - Cancels the waiting.
 * @returns The result.
 * @throws {Error} If the job fails, gives something else or does not finish in time.
 */
export async function jobResult<T>(
  api: ApiClient,
  first: Job,
  expected: (value: unknown) => value is T,
  signal: AbortSignal,
): Promise<T> {
  const deadline = Date.now() + MAX_WAIT_MS;
  let job = first;
  let failures = 0;
  while (job.state === "running") {
    if (Date.now() > deadline) {
      throw new Error("the check of the plan did not finish in time");
    }
    await pause(POLL_MS, signal);
    try {
      job = await poll(api, job.id, signal);
      failures = 0;
    } catch (error) {
      // The check goes on without us, and asking anew would start a second one: one lost answer
      // is not the end.
      failures += 1;
      if (signal.aborted || failures >= MAX_LOST_POLLS || !retryOnce(0, error)) {
        throw error;
      }
    }
  }
  if (job.state === "failed" || !expected(job.result)) {
    throw new Error("the computation failed");
  }
  return job.result;
}

/**
 * Read a plan. The validator checks a plan on every read, so a large one answers with a job first;
 * the query waits for it.
 *
 * @param api - The API client.
 * @param planId - Id of the plan.
 * @param signal - Cancels the request and the waiting.
 * @returns The plan answer.
 * @throws {ApiProblem} If the server refuses.
 * @throws {Error} If the check fails or does not finish in time.
 */
export async function readPlan(
  api: ApiClient,
  planId: string,
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const data = answered(
    await api.GET("/v1/plans/{plan_id}", { params: { path: { plan_id: planId } }, signal }),
  );
  return "state" in data ? jobResult(api, data, isPlanAnswer, signal) : data;
}

/** A plan, ready for the screens, with its loading steps. */
export type LoadedPlan = PlanView & {
  /** Its loading steps, `null` when it is refused (SI-03). */
  simulation: Simulation | null;
};

/**
 * A plan answer, ready for the screens. A broken answer fails here, like any other, and is
 * shown as a problem.
 *
 * @param answer - The server's answer.
 * @returns The plan with its loading steps.
 */
export function loaded(answer: PlanAnswer): LoadedPlan {
  const view = planView(answer);
  return { ...view, simulation: simulationOf(view) };
}

/**
 * A plan, ready for the screens.
 *
 * @param planId - Id of the plan.
 * @returns Its state (see {@link useLoaded}).
 */
export function usePlan(planId: string) {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["plan", planId],
      queryFn: ({ signal }) => readPlan(api, planId, signal),
      select: loaded,
      ...ASK_AGAIN,
    }),
  );
}

/**
 * The plans the user may read.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function usePlans() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["plans"],
      queryFn: async ({ signal }) =>
        answered(await api.GET("/v1/plans", { params: { query: { limit: PLANS_SHOWN } }, signal })),
      ...ASK_AGAIN,
    }),
  );
}

/** Plans asked for at once; the list says so when there may be more. */
export const PLANS_SHOWN = 100;
