/** Load lists from the API, and the check of a list while it is edited (LI-01, SA-05). */
import { keepPreviousData, queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { ApiClient } from "../../api/client";
import { answered, ASK_AGAIN } from "../../api/problem";
import { ASK_ON_OPENING, useLoaded, useRecord } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { RECORDS_SHOWN } from "../../components/page";
import type { MassEstimate } from "../articles/goods";
import {
  estimatesOf,
  gapsOf,
  loadListOf,
  type Completion,
  type Finding,
  type ListDraft,
  type LoadList,
} from "./list";

/** Key of everything about stored lists in the query cache. */
export const LISTS_KEY = ["lists"] as const;

/**
 * The load lists of the company.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useLists() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...LISTS_KEY, "list"],
      queryFn: async ({ signal }) => {
        const query = { limit: RECORDS_SHOWN };
        return answered(await api.GET("/v1/load-lists", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}

/**
 * One load list with its findings.
 *
 * @param id - Id of the list.
 * @returns Its state (see {@link useLoaded}).
 */
export function useList(id: string) {
  const { api } = useServices();
  return useRecord(
    useQuery({
      queryKey: [...LISTS_KEY, id],
      queryFn: async ({ signal }) => {
        const params = { path: { list_id: id } };
        return answered(await api.GET("/v1/load-lists/{list_id}", { params, signal }));
      },
      ...ASK_AGAIN,
      ...ASK_ON_OPENING,
    }),
    id,
  );
}

/**
 * The common items with typical sizes and weights (LI-02).
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useCommonItems() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["items"],
      queryFn: async ({ signal }) => answered(await api.GET("/v1/items", { signal })),
      staleTime: Infinity,
      ...ASK_AGAIN,
    }),
  );
}

/** What the server makes of the list. */
export interface ListCheck {
  /** The list to save, or `null` while no line is complete. */
  list: LoadList | null;
  /** Everything missing or suspicious. */
  findings: readonly Finding[];
  /** Estimates of missing weights by line id. */
  estimates: ReadonlyMap<string, MassEstimate>;
}

/**
 * Have the server complete and check a list (SA-05): first the lines with gaps, then the whole.
 *
 * @param api - The API client.
 * @param draft - The list in the editor.
 * @param signal - Cancels the requests.
 * @returns The completed list and the findings.
 * @throws {ApiProblem} If the server refuses.
 */
export async function checkList(
  api: ApiClient,
  draft: ListDraft,
  signal?: AbortSignal,
): Promise<ListCheck> {
  const options = signal ? { signal } : {};
  const drafts = gapsOf(draft);
  const completion: Completion =
    drafts.length === 0
      ? { load_list: null, excluded: [], incomplete: [], findings: [] }
      : answered(
          await api.POST("/v1/load-lists/complete", { body: { name: "-", drafts }, ...options }),
        );
  const estimates = estimatesOf(completion);
  const list = loadListOf(draft, estimates);
  const check =
    list === null
      ? { findings: [] }
      : answered(await api.POST("/v1/load-lists/check", { body: list, ...options }));
  return {
    list,
    estimates,
    // The other findings of the completion come back with the check of the whole list.
    findings: [
      ...completion.findings.filter(({ severity }) => severity === "blocking"),
      ...check.findings,
    ],
  };
}

/**
 * The check as a query, so that saving reuses the answer the screen shows.
 *
 * @param api - The API client.
 * @param draft - The list in the editor.
 * @returns Options for `useQuery` and `fetchQuery`.
 */
export function checkQuery(api: ApiClient, draft: ListDraft) {
  // The name plays no part in the check: typing it asks nothing.
  const { rows, stops } = draft;
  return queryOptions({
    queryKey: ["list-check", rows, stops],
    queryFn: ({ signal }) => checkList(api, draft, signal),
    staleTime: Infinity,
    gcTime: 60_000,
    ...ASK_AGAIN,
  });
}

/** Time without a change before the list is checked (ms). */
const CHECK_DELAY_MS = 400;

/**
 * Check the list whenever it has changed (LI-06).
 *
 * @param draft - The list in the editor.
 * @param enabled - Whether the user may have lists checked.
 * @returns The last check, whether a newer one is on its way, and what is wrong.
 */
export function useListCheck(draft: ListDraft, enabled: boolean) {
  const { api } = useServices();
  const [settled, setSettled] = useState(draft);
  useEffect(() => {
    const timer = setTimeout(() => {
      setSettled(draft);
    }, CHECK_DELAY_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [draft]);
  const query = useQuery({
    ...checkQuery(api, settled),
    enabled: enabled && settled.rows.length > 0,
    placeholderData: keepPreviousData,
  });
  const current = settled.rows === draft.rows && settled.stops === draft.stops;
  return {
    check: draft.rows.length === 0 ? undefined : query.data,
    checking: !current || query.isFetching,
    error: query.error,
    retry: () => void query.refetch(),
  };
}
