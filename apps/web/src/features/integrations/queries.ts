/**
 * API keys and webhooks from the API (IN-01, ADR-0051, ADR-0053).
 *
 * Only lists are cached. A key or a webhook secret, shown once when it is created or rotated, is
 * never put into the query cache: it lives in the dialog that shows it and goes with it.
 */
import { useQuery } from "@tanstack/react-query";

import { ApiProblem, answered, ASK_AGAIN, retryOnce } from "../../api/problem";
import type { components } from "../../api/schema";
import { useLoaded } from "../../api/useLoaded";
import { useServices } from "../../app/context";

/** An API key as an administrator sees it: never the key itself. */
export type StoredKey = components["schemas"]["KeyOut"];
/** What an API key may do. */
export type Scope = components["schemas"]["Scope"];
/** A webhook as an administrator sees it: never its secret. */
export type Webhook = components["schemas"]["SubscriptionOut"];
/** An event a webhook can receive. */
export type EventType = components["schemas"]["EventType"];
/** One event sent, or being sent, to a webhook. */
export type Delivery = components["schemas"]["DeliveryOut"];

/** Every scope, by resource then action, as the API lists them. */
export const SCOPES: readonly Scope[] = [
  "plans:read",
  "plans:write",
  "load_lists:read",
  "load_lists:write",
  "fleet:read",
  "fleet:write",
  "articles:read",
  "articles:write",
  "customers:read",
  "customers:write",
];

/** A scope as a translation key: `plans_read` for `plans:read` (i18next reads ":" as a namespace). */
export type ScopeKey = Scope extends `${infer R}:${infer A}` ? `${R}_${A}` : never;

/**
 * The translation key of a scope.
 *
 * @param scope - The scope.
 * @returns Its key under `integrations.scope`.
 */
export function scopeKey(scope: Scope): ScopeKey {
  return scope.replace(":", "_") as ScopeKey;
}

/** Every event a webhook can receive. */
export const EVENTS: readonly EventType[] = ["plan.ready", "loading.finished"];

/** Key of everything about API keys in the query cache. */
export const KEYS_KEY = ["api-keys"] as const;
/** Key of everything about webhooks in the query cache. */
export const WEBHOOKS_KEY = ["webhooks"] as const;

/**
 * Whether the server has no webhook signing key. Told apart from other 503 answers (overload, no
 * authentication) by the server's message: only this one is lasting and needs an operator.
 *
 * @param error - What a request threw.
 * @returns Whether webhooks are not set up on this server.
 */
export function webhooksOff(error: unknown): boolean {
  return (
    error instanceof ApiProblem &&
    error.status === 503 &&
    error.reason === "webhooks are not configured"
  );
}

// Asking again changes nothing while the server has no signing key.
const WEBHOOK_QUERY = {
  ...ASK_AGAIN,
  retry: (failures: number, error: unknown) => !webhooksOff(error) && retryOnce(failures, error),
} as const;

/** Keys asked for at once: the API keeps at most 50 active ones, revoked ones come on top. */
export const KEYS_SHOWN = 500;

/** How often a log with deliveries still being tried is asked again (ms). */
const PENDING_REFRESH_MS = 15_000;

/** Deliveries shown in a log, the most the API gives. */
export const DELIVERIES_SHOWN = 100;

/**
 * The company's API keys.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useApiKeys() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...KEYS_KEY, "list"],
      queryFn: async ({ signal }) => {
        const query = { limit: KEYS_SHOWN };
        return answered(await api.GET("/v1/api-keys", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}

/**
 * The company's webhooks, active ones first.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useWebhooks() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...WEBHOOKS_KEY, "list"],
      queryFn: async ({ signal }) => answered(await api.GET("/v1/webhooks", { signal })),
      ...WEBHOOK_QUERY,
    }),
  );
}

/**
 * The latest deliveries of a webhook, newest first.
 *
 * @param id - Id of the webhook.
 * @returns Its state (see {@link useLoaded}).
 */
export function useDeliveries(id: string) {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...WEBHOOKS_KEY, id, "deliveries"],
      queryFn: async ({ signal }) => {
        const params = { path: { subscription_id: id }, query: { limit: DELIVERIES_SHOWN } };
        return answered(
          await api.GET("/v1/webhooks/{subscription_id}/deliveries", { params, signal }),
        );
      },
      ...WEBHOOK_QUERY,
      // While an event is still being tried the log changes by itself: it is asked again.
      refetchInterval: (query) =>
        WEBHOOK_QUERY.refetchInterval(query) ||
        (query.state.data?.some(({ status }) => status === "pending") === true
          ? PENDING_REFRESH_MS
          : false),
    }),
  );
}
