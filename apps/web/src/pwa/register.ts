/**
 * Registers the service worker (NF-04, ADR-0046).
 *
 * Only in a production build: in development the files change all the time and a cache would
 * show old code. A failed registration is reported, never fatal: the app works online without it.
 *
 * @param container - The browser's service worker container, if it has one.
 * @param log - Where a failure is reported.
 * @returns Whether a registration was started.
 */
export function registerServiceWorker(
  container: ServiceWorkerContainer | undefined,
  log: (message: string, error: unknown) => void = console.warn,
): boolean {
  if (container === undefined) {
    return false;
  }
  // updateViaCache "none": the browser checks sw.js itself on every visit, whatever the web
  // server's cache headers say, so that a new version is found at once.
  container.register("/sw.js", { scope: "/", updateViaCache: "none" }).catch((error: unknown) => {
    log("The app will not open offline: the service worker was not registered.", error);
  });
  return true;
}
