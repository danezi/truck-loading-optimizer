/**
 * What the production web server sends with the app's files (threat model T29, T31; ADR-0046,
 * ADR-0047). Pure data and functions: `serve-dist.ts` uses them, `web-headers.test.ts` pins them,
 * and the deployment step copies them.
 *
 * Production also sends `Strict-Transport-Security: max-age=63072000; includeSubDomains` over
 * HTTPS; the local measuring server speaks plain HTTP on 127.0.0.1, where that header is ignored.
 */

/**
 * The Content-Security-Policy of the app's pages: its own origin only, no inline script, no eval;
 * the service worker and the manifest from the origin too. Not yet the style nonce the Radix
 * dialog needs for its scroll lock (T29): the measured pages open no dialog, the deployment step
 * adds it.
 */
export const PAGE_POLICY = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data: blob:",
  "font-src 'self'",
  "connect-src 'self'",
  "worker-src 'self'",
  "manifest-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

/** The policy of the service worker script itself (T29): it fetches from its origin only. */
export const WORKER_POLICY = "default-src 'self'";

/** The service worker's address (ADR-0046). */
export const WORKER_PATH = "/sw.js";

/**
 * Headers on every answer.
 *
 * @param path - Path of the answer, with a leading slash.
 * @returns The security headers, with the service worker's own policy for `/sw.js`.
 */
export function securityHeaders(path: string): Record<string, string> {
  return {
    "Content-Security-Policy": path === WORKER_PATH ? WORKER_POLICY : PAGE_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  };
}

/**
 * How long a file may be cached: the content-named assets for a year, the rest never without
 * asking (index.html, sw.js: a new version must reach the device at once, ADR-0046).
 *
 * @param path - Path of the file in the build, with a leading slash.
 * @returns The Cache-Control value.
 */
export function cacheControl(path: string): string {
  return path.startsWith("/assets/") ? "public, max-age=31536000, immutable" : "no-cache";
}

/**
 * Whether a missing path may be answered with the app's page (a screen of the app) or must be a
 * 404. A file the server does not have (an old asset after a deploy, a mistyped `sw.js`) never
 * gets the page with status 200: the browser would take HTML for a script, and the service
 * worker could cache the page under a file's name (T31).
 *
 * @param path - Path of the request, with a leading slash.
 * @returns `true` for a page address such as `/plans/42`, `false` for `/assets/…` or `x.js`.
 */
export function isPagePath(path: string): boolean {
  const last = path.slice(path.lastIndexOf("/") + 1);
  return !path.startsWith("/assets/") && !path.startsWith("/api/") && !last.includes(".");
}
