---
status: accepted
date: 2026-12-21
---

# 0047 Frontend quality gates: axe on every key screen, Lighthouse CI on the production build

## Context and Problem Statement

Plan step P1.47 turns the frontend standard of CLAUDE.md §8c into gates that CI enforces:

- visual regression of the key screens and 3D views in both themes;
- axe with zero serious issues on all key screens (ER-04, WCAG 2.2 AA);
- Lighthouse performance ≥ 90, accessibility ≥ 95 and best practices ≥ 95 (NF-02).

Visual regression already exists (`e2e/visual.spec.ts`, Linux only). axe ran on every Storybook
story and on the dock and rental flows, but not on the other screens. Nothing measured Lighthouse.

Lighthouse needs a server that behaves like production. Vite's preview server does not compress,
sends no cache or security headers, and has no API. The real production web server is a later
deployment step.

The first measurement of the sign-in page gave 51 (desktop) and 37 (phone) for performance:

- The measuring server compressed one megabyte with Brotli on every request.
- One JavaScript file of 1 MB held every screen of the app.

## Decision Drivers

- `make check` is what CI runs (CLAUDE.md §4): the gates run in `check-web`.
- Free tools only, no data leaves the runner: Lighthouse CI never uploads to its public
  temporary storage.
- The measured server must behave like production (compression, caching, headers), or the score
  says nothing.
- A gate that fails at random gets ignored: the measurement must be stable enough on a shared CI
  runner.

## Considered Options

1. Lighthouse CI (`@lhci/cli`, Apache-2.0) on a small Node server for the build, desktop profile
   as the gate at 90, phone profile with a floor, the rest of the phone target split into its own
   plan step.
2. The same with the phone profile as the gate.
3. Lighthouse on Vite's preview server.
4. No Lighthouse in CI, a manual check before each release.

### Pros and cons of the rejected options

- **Phone profile as the gate.** It simulates a 4× slower processor and a slow 4G network. The
  sign-in page scores 73 to 79 there: about one second of script work blocks the page (first React
  render, Radix measuring the checkbox, tailwind-merge's setup, router). Reaching 90 needs a
  lighter shell (no Radix on the first screen, fewer components at start). That is a redesign of
  the shell, not a quality gate. The criterion of P1.47 named no profile, so the step is split as
  CLAUDE.md §5 asks: P1.47 gates the desktop profile, and the new step P1.50 "Lighten the first
  screen for phones" carries phone performance ≥ 90 and the measure of a signed-in plan screen.
  The owner decides at the Phase 1 gate whether P1.50 comes before or after it.
- **Vite preview.** It has no compression and no headers: it would measure a server that never
  goes to production, and its best-practices score would not see the security headers.
- **Manual check.** It is forgotten, and a slower first screen would get merged without notice.

## Decision Outcome

Chosen option: "1. Lighthouse CI on a small Node server for the build, desktop profile as the
gate", because it measures what production will serve, runs free in `make check`, and gates the
screens the product is used on today, while the phone target gets its own step (P1.50).

### axe

`e2e/a11y.spec.ts` audits every key screen in light and dark with the WCAG 2.0/2.1/2.2 A and AA
rules. Any serious or critical finding fails the test. The key screens are:

- sign-in, settings, page not found;
- list of plans, a screen without connection;
- the plan screen: overview, loading step, control view, free spaces, command palette, and the
  tablet layout;
- load lists, an import with findings, a saved list;
- fleet, a new vehicle with the catalogue, a saved vehicle;
- articles, a new article, a saved article.

The dock mode and the rental flow keep their audits at each step (`dock.spec.ts`,
`rental.spec.ts`). Storybook keeps auditing every component on its own. One helper, `e2e/axe.ts`,
holds the rules for all three.

### Lighthouse

`pnpm lighthouse` (`make lighthouse`, in `check-web` right after the build) runs `lhci autorun`
twice with the Chromium that Playwright installed:

| Config | Profile | Performance | Accessibility | Best practices |
| --- | --- | --- | --- | --- |
| `lighthouserc.json` | desktop, median of 5 runs | ≥ 90, error | ≥ 95, error | ≥ 95, error |
| `lighthouserc.mobile.json` | phone, 1 run | ≥ 60, error (target 90: P1.50; raised to 90 with three runs by [ADR-0049](0049-phone-gate-and-signed-in-measure.md)) | ≥ 95, error | ≥ 95, error |

- It measures `/` and `/settings`: without a session every address of the app shows the sign-in
  page (ADR-0038), and settings is the one page that needs none.
- The phone floor of 60 sits below today's 73 to 79, so that a real regression fails and the noise
  of one run does not; P1.50 raises it.
- Reports go to `apps/web/.lighthouseci/` and become a CI artifact. Upload target: `filesystem`.

### The measuring server

`apps/web/scripts/serve-dist.ts` is the reference for the production server of the deployment
step:

- **Compression:** text files compressed with Brotli and gzip before the server reports ready.
- **Caching:** `/assets/` (content-named) immutable for a year; everything else `no-cache`
  (index.html, `sw.js`, ADR-0046).
- **Security headers:**
  - Content-Security-Policy: own origin only, no inline script, no eval, `worker-src` and
    `manifest-src 'self'`, `frame-ancestors 'none'`;
  - `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`,
    `Permissions-Policy`.
- **Missing files:** a 404 for `/assets/…` and any name with an extension; the page (status 200)
  only for a screen's address, so a stale chunk name never gets HTML (T31).
- **One reference:** the headers, the cache rule and the page rule live in
  `scripts/web-headers.ts`, a module without side effects pinned by `web-headers.test.ts`. `sw.js`
  gets its own policy `default-src 'self'` (T29). Production adds `Strict-Transport-Security`
  over HTTPS.
- **Not there:**
  - The style nonce of the Radix dialog (T29). The measured pages open no dialog; the deployment
    step adds it.
  - The API: `/api/health` answers "ok" and any other `/api` address answers 503.

### Faster first screen

The feature screens are now loaded when first opened (React Router `lazy`). Each one becomes a
file of its own:

- plan
- dock
- rental
- lists
- fleet
- articles

The start file shrinks from 1,026 kB to 831 kB. On the same machine and load, the desktop score
rose from about 82 to about 90. Unloaded, it was 99.

The service worker caches every file of the build, so these screens open offline too
(ADR-0046).

Loading on demand needs states of its own (CLAUDE.md §8c), in `src/app/ScreenStatus.tsx`:

- **Opening at such a screen** (a bookmark, the dock tablet's start page): the router waits for the
  code; meanwhile `ScreenLoading` shows the frame as skeletons, announced as loading.
- **Going to such a screen:** after 200 ms without the code, a thin bar at the top of the window
  (static without motion).
- **The code does not arrive** (no network before the worker is installed, a tab left open
  across a deploy) **or the screen fails:** `ScreenProblem`, translated, inside the frame, with
  "Try again" (asks for the code again without reloading the page, which would end the session,
  ADR-0038) and a link to the load plans.

Tests and stories use `loadedRoutes()`, the same table with every screen loaded, so their first
render shows the screen.

### Consequences

- Good: a slower first screen or a serious accessibility finding on a key screen fails the
  build; a weaker header fails `web-headers.test.ts`.
- Good: the measuring server documents what the production server must do.
- Licence: `@lhci/cli` brings `argparse` 3 (through `js-yaml`) under PSF-2.0, the Python
  Software Foundation licence. It is permissive, OSI-approved and of the same family as
  Python-2.0, already allowed; PSF-2.0 joins the allow-list of the dependency review.
- Bad: about four more minutes for the web job, so its timeout goes from 20 to 30 minutes.
- Bad: Lighthouse scores vary with the machine. Mitigations:
  - the median of five runs on the desktop profile;
  - a floor well below today's phone score.

  A busy developer machine can score below 90 on the desktop profile while CI passes.
- Open: the phone profile at 73 to 79 and the signed-in screens not yet measured: plan step
  P1.50, and a risk in the P1.49 report. The private user's phone flow (ADR-0045) would profit
  from a lighter shell.

### Confirmation

- `make check-web` runs `pnpm lighthouse` and `e2e/a11y.spec.ts`. The CI artifact `lighthouse`
  holds the reports of both profiles (`desktop/`, `mobile/`).
- `screen-status.test.tsx` covers the loading frame, the bar and the error with "Try again";
  `e2e/a11y.spec.ts` audits the error screen of a screen whose code was blocked.
- `e2e/visual.spec.ts` keeps its snapshots of the key screens and 3D views in both themes.
- Traceability: the axe suite carries `[ER-04]`.

## More Information

- CLAUDE.md §8c "Quality gates for the frontend".
- ADR-0038 (session in memory), ADR-0044 (dock mode), ADR-0045 (rental flow), ADR-0046
  (service worker).
- Threat model T29 and T31 for the headers.
