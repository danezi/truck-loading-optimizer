/// <reference lib="webworker" />
/**
 * The service worker (NF-04, ADR-0046): the app opens without a network, and the screens a plan
 * needs (the 3D scene, the dock) load even when the network dropped before they were first opened.
 *
 * It caches the app's own files only, listed with their SHA-256 digests at build time by
 * `pwa/plugin.ts`. A file is cached only if it is exactly what the build made, and served from the
 * cache only while it still is (threat T31). It never stores an answer of the API (see
 * `policy.ts`): the loaded plan lives in the page's memory, and a reload without a network shows
 * the sign-in form, which says that the network is missing.
 */
import {
  APP_PAGE,
  CACHE_PREFIX,
  digestOf,
  networkFirst,
  routeOf,
  SOURCE_HEADER,
  staleCaches,
} from "./policy";

declare const self: ServiceWorkerGlobalScope;

// Filled in by the build (pwa/plugin.ts): the app's files with their digests, and a digest of
// them all. The version changes with any file, so the browser installs a new worker.
declare const __TLO_FILES__: Readonly<Record<string, string>>;
declare const __TLO_VERSION__: string;

const FILES = new Map(Object.entries(__TLO_FILES__));
const CACHE = `${CACHE_PREFIX}${__TLO_VERSION__}`;
const SHELL = new Set(FILES.keys());

// A page asked for on a weak network falls back to the cached app after this long. Long enough
// for a slow mobile network to answer.
const PAGE_TIMEOUT_MS = 5_000;

// A copy of a body with the answer's status and headers: never flagged as redirected, so it may
// answer a navigation (a redirected answer may not).
function copyOf(body: ArrayBuffer, answer: Response, extra?: [string, string]): Response {
  const headers = new Headers(answer.headers);
  if (extra !== undefined) {
    headers.set(...extra);
  }
  return new Response(body, { status: answer.status, statusText: answer.statusText, headers });
}

// Fetch one file of this version and check it; anything else fails the installation, and the
// previous version stays in charge.
async function verified(path: string, digest: string): Promise<Response> {
  // Past the browser's HTTP cache: the files of this version, not an older copy.
  const answer = await fetch(new Request(path, { cache: "reload" }));
  if (!answer.ok || answer.redirected) {
    throw new Error(
      `${path}: status ${String(answer.status)}, redirected ${String(answer.redirected)}`,
    );
  }
  const body = await answer.arrayBuffer();
  if ((await digestOf(body)) !== digest) {
    throw new Error(`${path}: not the file of this version`);
  }
  return copyOf(body, answer);
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const answers = await Promise.all(
        [...FILES].map(async ([path, digest]) => [path, await verified(path, digest)] as const),
      );
      const cache = await caches.open(CACHE);
      await Promise.all(answers.map(([path, answer]) => cache.put(path, answer)));
      // At once: the previous version's cache is kept (staleCaches), so a page of that version
      // still finds the chunks it has not loaded yet.
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      await Promise.all(staleCaches(await caches.keys(), CACHE).map((name) => caches.delete(name)));
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("fetch", (event) => {
  const route = routeOf(event.request, self.location.origin, SHELL);
  if (route === "shell") {
    event.respondWith(fromCache(event.request));
  } else if (route === "kept") {
    event.respondWith(fromOlderCache(event.request));
  } else if (route === "page") {
    event.respondWith(networkFirst(() => fetch(event.request), offlinePage, PAGE_TIMEOUT_MS));
  }
  // "network": no answer from here; the browser asks the network as without a service worker.
});

// A cached file of this version, if it is still the file the build made.
async function intact(path: string): Promise<{ body: ArrayBuffer; answer: Response } | undefined> {
  const cache = await caches.open(CACHE);
  const answer = await cache.match(path, { ignoreVary: true });
  if (answer === undefined) {
    return undefined;
  }
  const body = await answer.arrayBuffer();
  if ((await digestOf(body)) === FILES.get(path)) {
    return { body, answer };
  }
  // Changed since installation (threat T31): never served, asked for again.
  await cache.delete(path);
  return undefined;
}

async function fromCache(request: Request): Promise<Response> {
  const file = await intact(new URL(request.url).pathname);
  return file === undefined ? fetch(request) : copyOf(file.body, file.answer);
}

async function offlinePage(): Promise<Response | undefined> {
  const file = await intact(APP_PAGE);
  return file === undefined
    ? undefined
    : copyOf(file.body, file.answer, [SOURCE_HEADER, "offline-copy"]);
}

// A file the previous version cached, for a page still open on that version. This worker does not
// know its digest; it was checked when that version installed it.
async function fromOlderCache(request: Request): Promise<Response> {
  const path = new URL(request.url).pathname;
  for (const name of await caches.keys()) {
    if (name.startsWith(CACHE_PREFIX) && name !== CACHE) {
      const answer = await (await caches.open(name)).match(path, { ignoreVary: true });
      if (answer !== undefined) {
        return answer;
      }
    }
  }
  return fetch(request);
}
