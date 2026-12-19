/**
 * What the service worker does with a request (NF-04, ADR-0046).
 *
 * Pure: the service worker and the unit tests share it. The rule that matters most is the first
 * one below: nothing under `/api/` is ever cached. Plans, lists and accounts stay in memory only,
 * as the session does (ADR-0038): a device left in the loading bay keeps no company data on disk.
 */

/** Where the service worker gets the answer from. */
export type Route =
  /** A file of this version of the app: from the cache if it is intact, else the network. */
  | "shell"
  /**
   * A file of the app that this version does not have, e.g. a chunk a page of the previous version
   * still loads: from the previous version's cache, else the network.
   */
  | "kept"
  /** A page of the app: from the network, the cached app if the network fails. */
  | "page"
  /** Everything else, the API above all: the network only, never stored. */
  | "network";

/** What {@link routeOf} needs to know about a request. */
export interface RequestFacts {
  /** HTTP method. */
  method: string;
  /** Absolute URL. */
  url: string;
  /** Fetch mode; `navigate` for a page the browser opens. */
  mode: string;
}

/** The path under which the web server forwards to the API (see vite.config.ts). */
export const API_PREFIX = "/api";

// Paths that are not the app: the API, and what other services of the origin may need. A page
// there is never answered with the app (ADR-0046).
const NOT_THE_APP = [API_PREFIX, "/.well-known"];

/** Where the bundled files of every version are (Vite's `assets` folder). */
const ASSETS = "/assets/";

/** The cached copy of the app's page, served for every address of the app when offline. */
export const APP_PAGE = "/index.html";

function under(path: string, prefix: string): boolean {
  return path === prefix || path.startsWith(`${prefix}/`);
}

/**
 * Decide where the answer to a request comes from.
 *
 * @param request - Method, URL and mode of the request.
 * @param origin - The app's origin, e.g. `https://tlo.example`.
 * @param shell - Paths of this version's files, as cached at install.
 * @returns The route; `network` for anything not certainly the app's own static file.
 * @example
 * routeOf({ method: "GET", url: "https://tlo.example/api/v1/plans", mode: "cors" },
 *   "https://tlo.example", new Set()); // "network"
 */
export function routeOf(request: RequestFacts, origin: string, shell: ReadonlySet<string>): Route {
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== origin) {
    return "network";
  }
  // As the web server reads the path: decoded, so that "/%61pi" is the API too. Case is ignored to
  // stay on the safe side.
  let path: string;
  try {
    path = decodeURIComponent(url.pathname).toLowerCase();
  } catch {
    return "network";
  }
  if (NOT_THE_APP.some((prefix) => under(path, prefix))) {
    return "network";
  }
  if (request.mode === "navigate") {
    return "page";
  }
  if (shell.has(url.pathname)) {
    return "shell";
  }
  return url.pathname.startsWith(ASSETS) ? "kept" : "network";
}

/** Prefix of the cache names the app owns; other caches of the origin are never touched. */
export const CACHE_PREFIX = "tlo-shell-";

/**
 * The caches an activated version deletes: the app's older versions but the newest of them, which
 * a page still open on that version may need for a chunk it has not loaded yet.
 *
 * @param names - All cache names of the origin, in the order they were made (as `caches.keys()`
 *   gives them).
 * @param current - The cache of the version now active.
 * @returns The names to delete.
 */
export function staleCaches(names: readonly string[], current: string): string[] {
  const older = names.filter((name) => name.startsWith(CACHE_PREFIX) && name !== current);
  return older.slice(0, -1);
}

/**
 * The SHA-256 digest of a file, as the build wrote it into the worker.
 *
 * @param body - The file's bytes.
 * @returns 64 hex digits.
 */
export async function digestOf(body: ArrayBuffer): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", body));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** The header that marks the app's page as the offline copy (for tests and diagnosis). */
export const SOURCE_HEADER = "X-TLO-Source";

/**
 * A page from the network, or the cached app when the network fails or is too slow (CLAUDE.md
 * 2.5: a timeout on every external call).
 *
 * The request itself is passed on untouched, so the browser keeps its mode and headers. Only a
 * network failure (`TypeError`) or the timeout lead to the cached app; any other error is thrown.
 * Without a cached app the network's answer is awaited after all.
 *
 * @param ask - Asks the network.
 * @param cached - The cached app, or `undefined`.
 * @param timeoutMs - How long the network may take (ms).
 * @returns The answer.
 */
export async function networkFirst(
  ask: () => Promise<Response>,
  cached: () => Promise<Response | undefined>,
  timeoutMs: number,
): Promise<Response> {
  const asked = ask();
  // Read later or never: a late failure must not be reported as unhandled.
  asked.catch(() => undefined);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<"late">((resolve) => {
    timer = setTimeout(() => {
      resolve("late");
    }, timeoutMs);
  });
  let failure: TypeError | null = null;
  try {
    const answer = await Promise.race([asked, late]);
    if (answer !== "late") {
      return answer;
    }
  } catch (error) {
    if (!(error instanceof TypeError)) {
      throw error;
    }
    failure = error;
  } finally {
    clearTimeout(timer);
  }
  const copy = await cached();
  if (copy !== undefined) {
    return copy;
  }
  if (failure !== null) {
    throw failure;
  }
  return asked;
}
