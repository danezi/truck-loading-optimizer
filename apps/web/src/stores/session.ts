/**
 * The signed-in session (SE-02, ADR-0038).
 *
 * The token lives in memory only: a script that reads the browser's storage finds nothing, and a
 * reload asks for the password again. Of all this only the company's number is remembered on the
 * device, because nobody types it twice willingly; it is no secret and no personal data.
 */
import { create } from "zustand";

import type { components } from "../api/schema";
import { browserStorage } from "./preferences";

/** A role of the signed-in user, on one site or (`site_id` null) on all. */
export type RoleGrant = components["schemas"]["RoleGrant"];

/** Who is signed in. */
export interface Account {
  /** Id of the user. */
  userId: string;
  /** Number of the company (tenant). */
  company: string;
  /** What the user signed in with; shown when the session has ended (empty for `sso`). */
  login: string;
  /** Signed in through the company's identity provider (ADR-0054), not with a password. */
  sso?: boolean;
  /** The user's roles. */
  roles: readonly RoleGrant[];
}

/** The session and what changes it. */
export interface Session {
  /** `expired`: the server no longer knows the token; the screen waits for the same user. */
  status: "signedOut" | "signedIn" | "expired";
  /** The session token, or `null`. */
  token: string | null;
  /** When the server ends the session (ms since 1970), or `null` if that is not known. */
  endsAt: number | null;
  /** Who is or was signed in. */
  account: Account | null;
  /**
   * History key of the page with unsaved entries, or `null`. Kept here because the page itself
   * cannot guard them while it is hidden behind the sign-in form.
   */
  unsavedAt: string | null;
  /** Start a session. */
  start: (token: string, account: Account, endsAt?: number | null) => void;
  /** The server refused a token: ends the session if it is the current one. */
  expire: (token: string) => void;
  /** Say which page has unsaved entries. */
  setUnsaved: (key: string | null) => void;
  /** Forget everything. */
  end: () => void;
}

/**
 * Create the session store; it starts signed out.
 *
 * @returns A Zustand store hook, kept in memory only.
 */
export function createSession() {
  return create<Session>()((set) => ({
    status: "signedOut",
    token: null,
    endsAt: null,
    account: null,
    unsavedAt: null,
    start: (token, account, endsAt = null) => {
      // A time already over at the sign-in means a wrong clock on this device: the server decides.
      const known = endsAt !== null && endsAt > Date.now();
      set({ status: "signedIn", token, account, endsAt: known ? endsAt : null });
    },
    expire: (token) => {
      // A late answer to an old token says nothing about the new session.
      set((state) => (state.token === token ? { status: "expired", token: null } : state));
    },
    setUnsaved: (unsavedAt) => {
      set({ unsavedAt });
    },
    end: () => {
      set({ status: "signedOut", token: null, endsAt: null, account: null, unsavedAt: null });
    },
  }));
}

/** The session store type. */
export type SessionStore = ReturnType<typeof createSession>;

/** Key of the company's number in local storage. */
export const COMPANY_KEY = "tlo.company";

/**
 * The company used last on this device.
 *
 * @returns Its number, or an empty text.
 */
export function rememberedCompany(): string {
  try {
    return browserStorage()?.getItem(COMPANY_KEY) ?? "";
  } catch (error) {
    if (error instanceof DOMException) {
      return ""; // blocked storage: the user types the number
    }
    throw error;
  }
}

/**
 * Remember the company for the next sign-in on this device.
 *
 * @param company - Its number.
 */
export function rememberCompany(company: string): void {
  try {
    browserStorage()?.setItem(COMPANY_KEY, company);
  } catch (error) {
    if (!(error instanceof DOMException)) {
      throw error;
    }
    // Full or blocked storage: signing in still works, the number is typed again next time.
  }
}
