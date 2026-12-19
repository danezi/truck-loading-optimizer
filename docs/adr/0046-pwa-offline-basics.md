---
status: accepted
date: 2026-12-19
---

# 0046 PWA offline basics: the app's files cached, the plan kept in memory

## Context and Problem Statement

Plan step P1.46 makes the web app installable and keeps the current plan and its steps usable at
the dock when the network drops (NF-04). The loading bay often has a weak network: a tablet that
loses it in the middle of a load must go on showing the steps.

Two earlier decisions set the frame. The session token lives in memory only and a reload asks for
the password again (ADR-0038); a tablet left in the bay keeps no data overnight (threat T30).
The answers of the API are `no-store` (T29). An offline copy of plans on the device would undo
both.

Today, without a service worker, a plan already open keeps working offline: the steps are computed
on the server and held by the page (ADR-0040, ADR-0044). Two things fail: a reload without a
network shows the browser's error page, and a screen whose code was not loaded yet (the 3D scene
is a separate file of 1.3 MB) cannot open.

## Decision Drivers

- The plan the user sees offline is the plan the server checked, never a copy that may be out of
  date without saying so.
- No company data on the device's disk (ADR-0038, T30, GDPR minimal data).
- Deterministic build: the same sources give the same files (CLAUDE.md 2.3).
- Few new dependencies (supply chain, SBOM).
- A clear offline state on every screen (CLAUDE.md 8c: states designed for everything).

## Considered Options

1. A hand-written service worker that caches the app's own files only; the plan stays in the
   page's memory; an offline badge.
2. `vite-plugin-pwa` (Workbox) with the same caching rules.
3. Option 1 plus the last opened plan stored in IndexedDB, to show it after a reload offline.

### Pros and cons of the rejected options

- **vite-plugin-pwa.** Good, because it is the usual tool and handles updates. Bad, because
  `workbox-build` brings Babel, Rollup plugins and a minifier into the build (dozens of packages)
  for about a hundred lines of logic we need, and its generated worker is harder to review.
- **Plan in IndexedDB.** Good, because a reload or a restarted tablet would show the plan without a
  network. Bad, because the plan (goods, stops, customers' places) would stay on the disk of a
  shared device, readable without signing in, against ADR-0038 and T30; and a stored plan could be
  out of date without the server saying so. Left out; if the bays need it, it needs its own
  decision (encryption, expiry, sign-out) and a security review.

## Decision Outcome

Chosen option: "1. A hand-written service worker that caches the app's own files only", because
it keeps every plan shown a plan the server checked, stores no company data on the device, adds
no dependency and stays small enough to review in full.

- **Installable.** `public/manifest.webmanifest` (name, standalone display, the page background
  as theme colour, light and dark in `index.html`: the accent stays for actions and warnings) and
  self-made icons drawn by `tools/web/pwa_icons.py` (32, 192 and 512 px, a maskable 512 px, an
  Apple touch icon), linked from `index.html`. A test keeps their colours equal to the tokens.
- **The worker.** `src/pwa/service-worker.ts`, built by `pwa/plugin.ts` as a second entry of the
  Vite build, written as `sw.js` at the root. Once every file is written, the plugin reads them
  back (the build and `public/`, without source maps) and puts each path with its SHA-256 digest,
  and a version made of them all, into `sw.js`. Read from the disk, the digests are those of the
  bytes the server sends. The same sources give the same `sw.js`; any change gives a new one,
  which the browser installs. The build fails if a file would sit under `/api`.
- **Only the build's files (threat T31).** At installation each file is fetched past the HTTP
  cache and cached only if the answer is 200, not redirected and its digest matches; otherwise the
  installation fails and the previous version stays in charge. A cached file is checked again
  each time it is served, and deleted and fetched again if it changed. The server must therefore
  serve the files unchanged (no per-response nonce written into `index.html`); a server that
  rewrites them makes the installation fail, which is safe: the app then works online only.
- **What it answers.** The rules are in `src/pwa/policy.ts`, pure and unit-tested:
  - nothing under `/api` ever (decoded, any case), whatever the method or mode, and no page under
    `/.well-known`: plans, lists and accounts stay in memory;
  - this version's files from the cache;
  - a bundled file this version does not have (`/assets/...`) from the previous version's cache,
    for a page still open on that version, else the network;
  - a page from the network, passed on untouched; the cached `index.html` only on a network
    failure or after 5 s, marked `X-TLO-Source: offline-copy`; any other error is reported, never
    hidden behind the copy;
  - everything else from the network, untouched.
- **Updates.** A new version caches its files, activates at once and deletes the app's older
  caches but the newest of them (`tlo-shell-*`, nothing else). A page still open on the previous
  version thus finds the chunks it has not loaded yet, offline too; its next load takes the new
  version. The browser checks `sw.js` itself on every visit (`updateViaCache: "none"`).
- **Emergency.** A faulty worker is removed by deploying an `sw.js` that deletes the `tlo-shell-*`
  caches in `activate` and unregisters itself, or by sending `Clear-Site-Data: "cache"` (never
  `"storage"`, which would also wipe the company number and the preferences).
- **Registration.** Only in a production build, after the page has loaded; a failure is logged and
  the app works online as before. Development runs without a worker.
- **Offline state.** The server status badge says "No network" in words (also on a phone) when
  the browser reports no network; screen readers hear that the loaded steps can still be followed
  and that computing and saving resume with the network. In the dock it is a large warning pill
  with the short line "Steps still work. Saving waits for the network.", readable at arm's length,
  shown only while something is wrong. The sign-in form says before anyone types that signing in
  needs the network.
- **After a reload offline.** The app opens from the cache with the sign-in form and the "No
  network" badge: the session was in memory, and signing in needs the server.

### Consequences

- Good, because a plan open at the dock stays viewable step by step with the network gone, the 3D
  scene included, and the user sees that the network is missing.
- Good, because no answer of the API is ever written to the device; the end-to-end test reads the
  cache and checks it.
- Good, because the app opens without a network (the sign-in form) instead of the browser's error.
- Bad, because a reload or a restarted tablet without a network loses the plan until the network
  returns. Persisting plans is a separate decision (see option 3).
- Bad, because NF-04 also asks for checking by scan and synchronising later: not in this step.
- Bad, because a script injected into the page (T29) could write to Cache Storage; the digests
  stop it from being served for this version's files, but the previous version's files are served
  as that version checked them (T31, residual).
- Neutral: the production web server must serve `sw.js` with `Cache-Control: no-cache` and its own
  CSP, `/index.html` unchanged with status 200 and no redirect, and a page policy with
  `worker-src 'self'` and `manifest-src 'self'` (deployment step; threat-model T29, T31).
- Neutral: the deliverable of P1.46 said "offline cache of plans"; it now reads "the loaded plan
  kept in memory", because of option 3's drawbacks.

### Confirmation

- `apps/web/src/pwa/pwa.test.ts`: the routing rules (never the API, also encoded, the app's
  files, the previous version's chunks, pages, `/.well-known`, other origins and methods), the old
  caches deleted but the newest, the digest, the page strategy (in time, failure, other errors,
  timeout with and without a copy), the registration and its failure.
- `apps/web/pwa/plugin.test.ts`: the file list with digests (no worker, no source maps), a version
  that is the same for the same files and changes with any of them, no file under `/api`, the
  placeholders filled in (a `$` in a name included).
- `apps/web/src/app/app.test.tsx`: the badge says "No network" and stops when the network is back.
- `apps/web/e2e/offline.spec.ts` with the worker on: the dock loaded, a reload online from the
  network, the network cut; steps with the 3D picture, to the plan and back, a reload answered by
  the offline copy, only the app's own files in the app's caches; and, without WebGL (the drawing
  is faster), every step to the end.
- `tools/web/tests/test_pwa_icons.py`: the icons are the drawing, and the maskable one keeps the
  box in the safe zone; the colours of the manifest, `index.html` and the icons are the token's.
- Two builds give the same `sw.js` byte for byte (checked when the step was built).

## More Information

Requirement: NF-04 (offline viewing; scanning and synchronising later). Builds on ADR-0038
(session in memory), ADR-0040 (steps from the server), ADR-0044 (dock mode).
