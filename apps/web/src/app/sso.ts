/**
 * Single sign-on with the company's identity provider, the browser's part (IN-10, ADR-0054).
 *
 * The API is the OpenID client. The browser makes the PKCE verifier and keeps it, with the state
 * the API returns, in `sessionStorage` (this tab only) until the provider sends the person back
 * to `/auth/callback`. There the returned state must match the kept one, and the entry is
 * deleted before anything else happens: a sign-in link works once and only in the tab that
 * started it, so a code or state planted by someone else cannot complete here (login CSRF).
 * The verifier alone is useless (it needs the provider's code), and the session token itself
 * still lives in memory only (ADR-0038).
 */
import type { ApiClient } from "../api/client";
import { answered } from "../api/problem";
import type { Account } from "../stores/session";
import { revoke } from "./revoke";

/** Where the provider sends the browser back; also the API's `TLO_OIDC_REDIRECT_URI`. */
export const SSO_CALLBACK_PATH = "/auth/callback";

/** The `sessionStorage` key of the login in progress. */
export const PENDING_KEY = "tlo.sso.pending";

/** How long a started login is kept (ms): the API forgets it after 10 minutes too. */
export const PENDING_MS = 10 * 60 * 1000;

/** A login waiting for the provider's answer. */
export interface PendingLogin {
  /** The state the API returned; the provider sends it back unchanged. */
  state: string;
  /** The PKCE verifier (43 to 128 unreserved characters). */
  verifier: string;
  /** Where to go after signing in (a path of this app). */
  returnTo: string;
  /** When the login was started (ms since 1970). */
  startedAt: number;
}

function base64url(bytes: Uint8Array): string {
  let text = "";
  for (const byte of bytes) {
    text += String.fromCharCode(byte);
  }
  return btoa(text).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

/**
 * A fresh PKCE verifier: 32 random bytes, base64url (RFC 7636 §4.1).
 *
 * @returns 43 characters.
 */
export function newVerifier(): string {
  return base64url(crypto.getRandomValues(new Uint8Array(32)));
}

/**
 * The S256 challenge of a verifier (RFC 7636 §4.2).
 *
 * @param verifier - The verifier.
 * @returns base64url of its SHA-256, without padding.
 */
export async function challengeOf(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64url(new Uint8Array(digest));
}

/**
 * A path of this app to return to, or `/`: never another site (an open redirect).
 *
 * @param path - The wanted path.
 * @returns The path when it is local, else `/`.
 */
export function safeReturn(path: string | null | undefined): string {
  if (!path?.startsWith("/") || path.startsWith("//") || path.startsWith("/\\")) {
    return "/";
  }
  return path.startsWith(SSO_CALLBACK_PATH) ? "/" : path;
}

// This tab's storage, or null where the browser refuses it (private modes, strict settings).
function tabStorage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch (error) {
    if (error instanceof DOMException) {
      return null;
    }
    throw error;
  }
}

/** The browser refuses `sessionStorage`: the callback could not find the login again. */
export class StorageBlockedError extends Error {}

/**
 * The host the browser would be sent to, shown before it leaves: a tenant administrator
 * chooses the provider, so the person checks the address (T34).
 *
 * @param url - The provider's authorization address.
 * @returns Its host (with a port when one is given).
 */
export function providerHost(url: string): string {
  return new URL(url).host;
}

/**
 * Start a login with the company's provider and keep what the callback needs.
 *
 * @param api - The API client.
 * @param company - The company (tenant) number.
 * @param returnTo - Where to go after signing in.
 * @returns The provider's address to send the browser to.
 * @throws {StorageBlockedError} When this tab cannot keep the login (checked first: the person
 *   would otherwise type their password at the provider for nothing).
 * @throws {ApiProblem} 404 when the company has no single sign-on, 503 when it is not available.
 */
export async function startSso(api: ApiClient, company: string, returnTo: string): Promise<string> {
  const storage = tabStorage();
  if (storage === null) {
    throw new StorageBlockedError();
  }
  const verifier = newVerifier();
  const started = answered(
    await api.POST("/v1/auth/oidc/start", {
      body: { tenant: company, code_challenge: await challengeOf(verifier) },
    }),
  );
  const pending: PendingLogin = {
    state: started.state,
    verifier,
    returnTo: safeReturn(returnTo),
    startedAt: Date.now(),
  };
  try {
    storage.setItem(PENDING_KEY, JSON.stringify(pending));
  } catch (error) {
    // Full or refused storage (QuotaExceededError): the same as no storage.
    if (error instanceof DOMException) {
      throw new StorageBlockedError();
    }
    throw error;
  }
  return started.authorization_url;
}

/**
 * Take the login in progress if `state` is its state; it is deleted either way.
 *
 * @param state - The state the provider sent back.
 * @param now - The current time (ms since 1970).
 * @returns The login, or `null` when there is none, it is too old or another one.
 */
export function takePending(state: string | null, now = Date.now()): PendingLogin | null {
  const storage = tabStorage();
  const raw = storage?.getItem(PENDING_KEY) ?? null;
  storage?.removeItem(PENDING_KEY);
  if (raw === null || state === null) {
    return null;
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null) {
      return null;
    }
    const pending = parsed as Partial<PendingLogin>;
    const fresh = typeof pending.startedAt === "number" && now - pending.startedAt <= PENDING_MS;
    if (
      pending.state !== state ||
      typeof pending.verifier !== "string" ||
      typeof pending.returnTo !== "string" ||
      !fresh
    ) {
      return null;
    }
    return pending as PendingLogin;
  } catch (error) {
    if (error instanceof SyntaxError) {
      return null; // not ours or damaged: nothing to complete
    }
    throw error;
  }
}

/** What the provider sent back in the address. */
export interface ProviderAnswer {
  /** The authorization code. */
  code: string;
  /** The state. */
  state: string;
  /** The issuer that answered (RFC 9207), when the provider sends it. */
  iss: string | null;
}

/**
 * Finish a login: the API checks everything and opens a session; then read who that is.
 *
 * @param api - The API client.
 * @param answer - Code, state and issuer from the address.
 * @param verifier - The verifier kept since the start.
 * @returns The token, the account and when the session ends (ms since 1970).
 * @throws {ApiProblem} 401 when a check failed, 403 (`no_role`) without a mapped role.
 */
export async function finishSso(
  api: ApiClient,
  answer: ProviderAnswer,
  verifier: string,
): Promise<{ token: string; account: Account; endsAt: number | null }> {
  const { token, expires_at } = answered(
    await api.POST("/v1/auth/oidc/callback", {
      body: { state: answer.state, code: answer.code, code_verifier: verifier, iss: answer.iss },
    }),
  );
  try {
    const me = answered(
      await api.GET("/v1/auth/me", { headers: { Authorization: `Bearer ${token}` } }),
    );
    const endsAt = Date.parse(expires_at);
    return {
      token,
      account: { userId: me.user_id, company: me.tenant_id, login: "", sso: true, roles: me.roles },
      endsAt: Number.isNaN(endsAt) ? null : endsAt,
    };
  } catch (error) {
    void revoke(api, token); // nobody will use this session: it must not stay open
    throw error;
  }
}
