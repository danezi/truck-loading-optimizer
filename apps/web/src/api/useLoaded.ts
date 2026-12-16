/** What a screen needs to know about data from the server. */
import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";

import { problemKind } from "./problem";

/** Data of a query, what is wrong with it, and how to ask again. */
export interface Loaded<T> {
  /** The data; with an `error` beside it, the data as last loaded before the connection was lost. */
  data: T | undefined;
  /** What went wrong, or `null`. */
  error: unknown;
  /** Asks the server again. */
  retry: () => void;
  /** Whether the server is being asked right now. */
  retrying: boolean;
}

/**
 * Decide what may stay on the screen when a query fails (CLAUDE.md 2.5).
 *
 * Old data stays only without a connection. Any other failure, e.g. a plan that was deleted or may
 * no longer be read, takes it off the screen. A failure without data is remembered while the server
 * is asked again, because the query itself forgets it: the message and its button stay in place.
 *
 * @param query - The query.
 * @returns Data, error and retry.
 */
export function useLoaded<T>(query: UseQueryResult<T, unknown>): Loaded<T> {
  const { data, error, isFetching, refetch } = query;
  const [last, setLast] = useState<unknown>(null);
  const current = error ?? (data === undefined ? last : null);
  if (current !== last) {
    setLast(current);
  }
  return {
    data: current === null || problemKind(current) === "offline" ? data : undefined,
    error: current,
    retry: () => void refetch(),
    retrying: isFetching,
  };
}
