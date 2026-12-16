/** Plans from the API (server state, TanStack Query). */
import { useQuery } from "@tanstack/react-query";

import type { ApiClient } from "../../api/client";
import { ApiProblem, problemKind, retryOnce } from "../../api/problem";
import type { components } from "../../api/schema";
import { useServices } from "../../app/context";
import { planView, type PlanAnswer } from "./model";

/** How often a running computation is asked for (ms). */
const POLL_MS = 1_000;

/** How often the server is asked again by itself while it does not answer (ms). */
const RETRY_MS = 30_000;

type Job = components["schemas"]["JobOut"];

const retryWhenOffline = (query: { state: { error: unknown } }) =>
  query.state.error !== null && problemKind(query.state.error) === "offline" ? RETRY_MS : false;

// A job's result is untyped in the API schema: check the parts that tell a plan answer apart.
function isPlanAnswer(value: unknown): value is PlanAnswer {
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

async function finished(api: ApiClient, first: Job, signal: AbortSignal): Promise<PlanAnswer> {
  let job = first;
  while (job.state === "running") {
    await pause(POLL_MS, signal);
    const { data, response } = await api.GET("/v1/plan-jobs/{job_id}", {
      params: { path: { job_id: job.id } },
      signal,
    });
    if (data === undefined) {
      throw new ApiProblem(response.status);
    }
    job = data;
  }
  if (job.state === "failed" || !isPlanAnswer(job.result)) {
    throw new Error("the plan could not be read");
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
 */
export async function readPlan(
  api: ApiClient,
  planId: string,
  signal: AbortSignal,
): Promise<PlanAnswer> {
  const { data, response } = await api.GET("/v1/plans/{plan_id}", {
    params: { path: { plan_id: planId } },
    signal,
  });
  if (data === undefined) {
    throw new ApiProblem(response.status);
  }
  return "state" in data ? finished(api, data, signal) : data;
}

/**
 * A plan, ready for the screens.
 *
 * @param planId - Id of the plan.
 * @returns The query.
 */
export function usePlan(planId: string) {
  const { api } = useServices();
  return useQuery({
    queryKey: ["plan", planId],
    queryFn: ({ signal }) => readPlan(api, planId, signal),
    select: planView,
    retry: retryOnce,
    refetchInterval: retryWhenOffline,
  });
}

/**
 * The plans the user may read.
 *
 * @returns The query.
 */
export function usePlans() {
  const { api } = useServices();
  return useQuery({
    queryKey: ["plans"],
    queryFn: async ({ signal }) => {
      const { data, response } = await api.GET("/v1/plans", {
        params: { query: { limit: PLANS_SHOWN } },
        signal,
      });
      if (data === undefined) {
        throw new ApiProblem(response.status);
      }
      return data;
    },
    retry: retryOnce,
    refetchInterval: retryWhenOffline,
  });
}

/** Plans asked for at once; the list says so when there may be more. */
export const PLANS_SHOWN = 100;
