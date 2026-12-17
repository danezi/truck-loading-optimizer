/**
 * Typed client of the TLO API (OpenAPI schema `docs/api/openapi.json`).
 *
 * `schema.d.ts` is generated from the schema by `pnpm api:generate` and never edited by hand; CI
 * checks it is in sync (`pnpm api:check`). Every path, parameter and response body is typed, so a
 * changed API breaks the build instead of the user's session.
 */
import createClient, { type Client, type Middleware } from "openapi-fetch";

import type { paths } from "./schema";

/** Timeout of every request in milliseconds (CLAUDE.md 2.5: timeouts on every external call). */
export const REQUEST_TIMEOUT_MS = 15_000;

/** The typed API client. */
export type ApiClient = Client<paths>;

/** Options of {@link createApiClient}. */
export interface ApiClientOptions {
  /**
   * Base URL of the API: `"/api"` (same origin, behind the web server) in production. An absolute
   * URL is for development only: the bearer token is sent to it.
   */
  baseUrl: string;
  /** Returns the session token, or `null` when signed out. Kept in memory only, never stored. */
  token?: () => string | null;
  /** Called with the token the server no longer accepts. */
  onRefused?: (token: string) => void;
  /** Fetch implementation (tests pass a stub). */
  fetch?: typeof globalThis.fetch;
  /** Request timeout in milliseconds; defaults to {@link REQUEST_TIMEOUT_MS}. */
  timeoutMs?: number;
}

/**
 * Create the typed API client.
 *
 * @param options - Base URL, token source and optional fetch.
 * @returns A client whose requests carry the bearer token and time out after `timeoutMs`
 *   (default {@link REQUEST_TIMEOUT_MS}) with a `TimeoutError`.
 */
export function createApiClient(options: ApiClientOptions): ApiClient {
  const client = createClient<paths>({
    baseUrl: options.baseUrl,
    ...(options.fetch ? { fetch: options.fetch } : {}),
  });
  const auth: Middleware = {
    onRequest({ request }) {
      const token = options.token?.() ?? null;
      // Signing in and out name their token themselves: it is not, or no longer, the session's.
      if (token !== null && !request.headers.has("Authorization")) {
        request.headers.set("Authorization", `Bearer ${token}`);
      }
      return request;
    },
    onResponse({ request, response }) {
      const sent = request.headers.get("Authorization");
      if (response.status === 401 && sent !== null) {
        options.onRefused?.(sent.replace("Bearer ", ""));
      }
      return undefined;
    },
  };
  const timeout: Middleware = {
    onRequest({ request }) {
      const timer = AbortSignal.timeout(options.timeoutMs ?? REQUEST_TIMEOUT_MS);
      // AbortSignal.any needs Chromium 116, Safari 17.4 or Firefox 124; older browsers keep the
      // timeout and lose only the caller's own cancellation.
      const signal =
        typeof AbortSignal.any === "function" ? AbortSignal.any([request.signal, timer]) : timer;
      return new Request(request, { signal });
    },
  };
  client.use(auth, timeout);
  return client;
}
