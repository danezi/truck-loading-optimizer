/** What a screen needs to know about data from the server. */
import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";

import { problemKind } from "./problem";

/**
 * Keep the last value known of a record while nothing newer is there.
 *
 * @param id - Which record; another one starts anew.
 * @param value - The value now, or `undefined`.
 * @returns The value, or the last one of the same record.
 */
export function useHeld<T>(id: string, value: T | undefined): T | undefined {
  const [held, setHeld] = useState<{ id: string; value: T } | null>(null);
  if (value !== undefined && (held?.id !== id || held.value !== value)) {
    setHeld({ id, value });
  }
  return value ?? (held?.id === id ? held.value : undefined);
}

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

/** Options of a query for a record that will be edited: always ask the server on opening it. */
export const ASK_ON_OPENING = { refetchOnMount: "always" } as const;

/**
 * A record for an editor (ADR-0038).
 *
 * The editor opens with an answer asked for now, never with an older copy from the cache: saving
 * that would undo what a colleague changed in the meantime. Once open, it stays open whatever
 * happens to the query, so that nothing typed is lost.
 *
 * @param query - The query, with {@link ASK_ON_OPENING}.
 * @param id - Which record.
 * @returns Data, error and retry.
 */
export function useRecord<T>(query: UseQueryResult<T, unknown>, id: string): Loaded<T> {
  const loaded = useLoaded(query);
  const fresh = query.isSuccess && query.isFetchedAfterMount ? query.data : undefined;
  return { ...loaded, data: useHeld(id, fresh) };
}
