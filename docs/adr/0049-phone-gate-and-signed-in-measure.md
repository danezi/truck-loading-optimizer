---
status: accepted
date: 2026-12-24
---

# 0049 Phone performance gate at 90, languages loaded on demand, the signed-in plan screen measured inside the page

## Context and Problem Statement

Plan step P1.50 was split from P1.47 ([ADR-0047](0047-frontend-quality-gates.md)). It has two
goals: phone performance ≥ 90 on the sign-in page, and a measure of a signed-in plan screen
with desktop performance ≥ 90.

On CI, the phone profile gave 96 on `/` and 89 on `/settings` (one run, `main` at `54bb770`). The
start file parses for about 0.4 s on the simulated phone processor. It carried all three
translations (170 kB of text), although a user needs one.

Lighthouse scores a page that it loads itself. The session lives only in memory
([ADR-0038](0038-sign-in-and-forms.md)), so every page Lighthouse loads shows the
sign-in form. A Lighthouse score of a signed-in screen is therefore impossible without keeping the
token where a reload finds it. That would undo a security decision.

## Decision Drivers

- The phone is the private user's device (rental flow): its first screen must be fast.
- The session stays in memory (security first, threat T29).
- The gates must not flap: a measure that is noisy on one run needs a median.
- CI has no graphics card: a measure of the 3D view there measures the software rasteriser.

## Considered Options

1. Phone gate at 90 (median of 3 runs); only the user's language in the start path; the plan
   screen measured inside one page by Playwright, against the thresholds behind a Lighthouse
   desktop score of 90.
2. Keep the token in session storage for a "measure mode" build, so that Lighthouse can load the
   plan screen.
3. A Lighthouse user flow (timespan from the sign-in to the plan).

### Pros and cons of the rejected options

- **Measure mode build.** It measures a different app from the one users get, and a token in
  storage is one configuration mistake away from production.
- **Lighthouse timespan.** It gives no 0 to 100 score either, only some metrics. It also needs
  Lighthouse and Puppeteer as direct dependencies for the same result as option 1.

## Decision Outcome

Chosen option: "1. Phone gate at 90, languages on demand, plan screen measured in the page",
because it measures the real app and keeps the session in memory.

- **Languages:** the start file holds English, the reference language. German and French are
  files of their own (`loadTranslations` in `src/i18n/index.ts`), fetched before the first
  render. A switch in the settings fetches them too.
  - If the fetch fails at start (no network before the app is cached), the app starts in English
    and the browser reports the error. The stored choice is left alone, so one bad connection
    does not turn it into English for good; the app tries the language again once it runs, and a
    reload tries again.
  - If it fails in the settings, the screen keeps its language.
  - Only the latest choice switches: a slower fetch for an earlier choice keeps its file for later
    but does not change the screen.
  - A lint rule (`no-restricted-imports`) rejects a static import of the German or French file,
    or of the test module with all three, from app code.
  - The service worker caches both files like any other file of the build (ADR-0046), so they
    open offline.
- **Start file:** 845 kB → 726 kB (gzip 271 → 231 kB). The settings screen is loaded when first
  opened, like the feature screens (ADR-0047).
- **First render as a transition:** `main.tsx` renders the first screen inside `startTransition`.
  React then builds it in slices of a few milliseconds instead of one long task. The page's own
  HTML is painted meanwhile.
- **Phone gate:** `lighthouserc.mobile.json` measures `/` and `/settings` three times each and
  fails below 90 / 95 / 95 (median), like the desktop gate.
- **Signed-in plan screen:** `e2e/perf.spec.ts` opens a plan, signs in through the stub API and
  measures from the click on "Sign in" until the plan is on screen and the page is quiet.
  - It fails above 150 ms of total blocking time, 0.1 of layout shift, or 1.2 s until the plan's
    heading shows. These are the points at which Lighthouse's desktop scoring gives 90 or more
    for the matching metric.
  - Layout shift follows the CLS definition: shifts within 500 ms of the click count as caused by
    the user. The swap from the form to the plan screen is therefore not scored, only the plan
    screen moving after that.
  - "On screen" is the frame after the next one once the heading is in the page, so style, layout
    and paint are included.
  - The test runs in a Playwright project of its own (`perf`), after all other tests, so a 3D test
    drawing with the processor next to it does not decide a wall-clock budget.
  - WebGL is turned off, so the 3D view draws its plain drawing. The app's own code is measured,
    not the processor drawing 3D on a machine without a graphics card. The 3D frame rate keeps
    its own benchmark (P1.39, P1.44).
- The second acceptance criterion of P1.50 is reworded in the plan to say what is measured.

### Consequences

- Good, because a slower phone start or a heavier plan screen fails the build.
- Good, because German and French users fetch about 18 kB (gzip) more before the first render,
  and English users nothing.
- Bad, because German and French users wait one more request before the first screen (one round
  trip on a cold start; from the cache afterwards).
- Bad, because the plan screen measure is not a Lighthouse score, and it leaves out the 3D drawing
  cost.
- Bad, because the phone gate runs with an English browser: the extra request of German and French
  users is not in its score.

### Confirmation

- `scripts/lighthouse-config.test.ts` checks the phone thresholds and the three runs.
- `src/i18n/i18n.test.ts` checks that German and French stay out of the start file, load on
  demand and that a stale choice does not switch.
- `e2e/smoke.spec.ts` blocks the German file for a German browser and checks that the app starts
  in English without storing English as the choice.
- `e2e/perf.spec.ts` runs in every CI build.

## More Information

- Requirements: NF-02, ER-03. Plan step P1.50.
- Supersedes the phone floor of 60 in [ADR-0047](0047-frontend-quality-gates.md).
