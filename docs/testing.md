# Testing

Tests are the main safety net of a system whose plans people act on. `make check` runs every
gate locally exactly as CI does.

## Strategy

| Level | Tool | What it covers |
| --- | --- | --- |
| Unit | pytest, Vitest | Pure functions of domain, engine, validator; React components |
| Property-based | Hypothesis | Every hard constraint: no overlap, inside bounds, payload, support area, load-bearing, delivery order, compatibility |
| Golden scenarios | pytest | Reference loads in `tests/scenarios/` with expected metrics; a lower fill rate or a new violation fails the build |
| Architecture | import-linter | The validator never imports the engine; pure packages stay pure |
| End-to-end | Playwright | The production build of the web app in Chromium |
| Visual | Playwright screenshots | Main screens and the views of the 3D scene in both themes, compared on Linux |
| Accessibility | Playwright with axe | Every Storybook story and every key screen of the app (`e2e/a11y.spec.ts`): WCAG 2.2 A and AA in both themes, no serious finding; touch targets of at least 44 px |
| Performance and good practice | Lighthouse CI, `e2e/perf.spec.ts` | The production build through `scripts/serve-dist.ts`: desktop and phone performance ≥ 90, accessibility and best practices ≥ 95 (ADR-0047, ADR-0049); the signed-in plan screen measured inside the page |
| Repository | pytest | Workflows pinned and least-privilege, hygiene files, plan generator, authorship checks |

## Coverage gates

- 85 % for `packages/domain`, `packages/engine` and `packages/validator`.
- 70 % for the API, the tools and the web app.

## How to run

```sh
make test       # Python and web tests with coverage
make test-py    # Python only
make test-web   # Vitest only
make e2e        # Playwright against the production build
make storybook-test  # axe on every Storybook story, light and dark
make lighthouse # Lighthouse CI on the build (run make build first); reports in apps/web/.lighthouseci
make check      # everything CI runs
```

Run a single Python test with `uv run pytest path/to/test_file.py -k name`.

## Golden scenarios

Reference loads live in `tests/scenarios/<name>.json`: vehicle (and tractor), load list, rule
sets, seed and engine parameters, validated at the boundary like any input. `make test-py`
replays every case (`tests/scenarios/test_golden.py`, QL-01) and compares it with the metrics
accepted in `tests/scenarios/expected.json`. The build fails when:

- the independent validator finds an error in the plan;
- a violation code appears that the accepted run did not have (a validator warning, or a
  violation the plan carries itself, such as a mandatory unit left out);
- the fill rate drops, or fewer units or fewer mandatory units are loaded.

| Scenario | What it exercises |
| --- | --- |
| `van-parcels` | Cartons of four sizes in a 3.5 t van; carton strength (EM-01) |
| `truck-7t5-mixed` | Euro pallets, crates and cartons in a 7.5 t truck; axle loads |
| `semi-trailer-pallets` | A full load of euro pallets and desired industrial pallets on a semi-trailer with tractor |
| `mixed-adr` | Dangerous goods of classes 3, 8 and 6.1 with food (AD-01, AD-02) |
| `multi-stop` | Three stops on a rigid truck: later stops load deeper (LI-04) |
| `removal` | A household removal: appliances, furniture, moving cartons, glassware |
| `private-move-van` | The web rental removal in a large van: units carried by hand reach their place through a free lane (ST-03, ADR-0068) |
| `multi-temperature` | A reefer semi-trailer with one movable bulkhead: frozen in front, chilled behind (TE-02, ADR-0062) |
| `multi-temperature-declared` | The same reefer with its evaporators, return-air gap and an ATP class per compartment declared: no cooling warning (TE-02, TE-03, ADR-0069) |

Fleet cases (P2.26, CA-03) live in `tests/scenarios/fleet/<name>.json` with their own
`expected.json`: a `fleet` array (identifier, vehicle, optional tractor, cost and count) replaces
the vehicle, and the load is split with `split_load`. The build fails when a vehicle plan has a
validator error, a unit is lost, carried twice or mapped to another item (checked by the
harness, independently of the engine), the plan budget is reached, a new violation appears, or more vehicles, a higher cost, fewer loaded units, more
mandatory units unassigned or more cut blocks result.

| Fleet scenario | What it exercises |
| --- | --- |
| `fleet-distribution` | The `multi-stop` round over an 18 t truck, a 7.5 t truck and two vans: stops stay whole |
| `fleet-mixed-adr` | The `mixed-adr` load over five vans: goods to keep apart travel in different vans (AD-01, AD-02) |
| `fleet-parcels-cost` | The `van-parcels` load over costed vans and a 7.5 t truck: the cheapest set wins |

An improvement is reported but does not fail. Accept it with `make golden`, which rewrites
`expected.json`, and commit that file with the change that caused it, so that the review shows
the new metrics. A golden case never uses a time budget, so a replay does not depend on the
machine (OP-05).

The accepted metrics also record known limits of the engine, which the cases make visible on
purpose: tall units (a fridge, a washing machine, pallets over about 1.4 m) are refused for
tipping because the engine does not plan securing yet, and cartons stack little because the
strength factors of the specification are conservative (about 3 % of the BCT; ADR-0013).

### Golden PDF text

`services/api/tests/test_documents.py` renders the PDF of `truck-7t5-mixed` and compares its
extracted text (pypdf) with `services/api/tests/golden/truck-7t5-mixed-en.txt`. The same tests
render every language twice and compare bytes. They check that each placed unit appears once,
in loading order, with its position and orientation, and that the estimated marks and the
notice are on every page. Accept a deliberate change of the document (or a new engine version,
which is printed in the summary) with
`UPDATE_GOLDEN=1 uv run pytest services/api/tests/test_documents.py`, and review the diff of the
golden file.

The golden text also holds the load distribution plan (P1.33): the axis labels, the state of
the load and the limiting spans. `packages/validator/tests/test_distribution.py` compares the
curve with hand-calculated lever cases and checks, with Hypothesis, that the curve accepts a
mass exactly when the plan check does.

## Integration samples

The code samples of the [integration guide](integration/index.md) are tested programs, not
copies: the guide includes them from `docs/integration/samples`. Since P2.21,
`services/api/tests/test_integration_samples.py` starts a real API server (uvicorn on a free
local port, PostgreSQL behind it), creates an API key and runs each sample as an integrator
would: the Python ones with the current interpreter in isolated mode, the TypeScript ones with
Node.js 24. The webhook verifiers check real signed deliveries of the API and must refuse a
changed body, another secret and an old timestamp. Without Node.js the TypeScript cases are
skipped locally; CI sets `REQUIRE_SAMPLE_RUNTIMES=1`, so they always run there.
`make typecheck-web` also type-checks and format-checks the TypeScript samples.

## Benchmarks

`make bench` (`tools/bench/benchmark.py`) times the engine on a semi-trailer:

| Case | Requirement | Target |
| --- | --- | --- |
| 300 units | OP-01 | under 10 s |
| 1000 units | OP-02 | under 60 s |
| Minor change: the 300-unit plan recalculated for one unit less, and validated | OP-03 | under 3 s |

The load lists come from a fixed recipe (five crate sizes with declared stacking limits). Each
result shows the fill rate and the validator errors next to the time, so that a faster but worse
engine shows. The CI job `benchmark` writes the table to the job summary and uploads
`bench.json`. Since the Phase 1 gate the job blocks the merge on a validator error in a
benchmark plan and on any missed target (`make bench` passes `--require` for OP-01, OP-02 and
OP-03; [ADR-0048](adr/0048-benchmark-gate-after-phase-1.md),
[ADR-0050](adr/0050-engine-speed-load-path-graph.md)).
The engine tests also run the same 1,000 random instances (up to 48 units each) on every build
and expect zero validator errors. A minor change times the
incremental recalculation (ADR-0030) and the validator's re-check together, from the plan of
the 300-unit case. It does not time the API's database read and write of the plan (tens of
milliseconds on a local database), so the target keeps a margin for them.

## Requirement traceability

A test that covers a requirement of the specification carries its ID:

```python
@pytest.mark.req("EM-03")
def test_stacking_load_never_exceeds_box_compression_strength() -> None: ...
```

In TypeScript: `describe("[EM-03] stacking load", ...)` (also `it` and `test`). Malformed IDs
stop the test run.

`make traceability` scans these markers and writes the [traceability matrix](traceability.md);
`make trace-check` (CI job `python`) fails when:

- a marker names a requirement ID that is not in the [requirements index](requirements.md);
- a must-have (M) requirement is **due** but has no test. A requirement is due as soon as a plan
  step that delivers it is done, and at the latest when its phase is over. At the gate of a
  phase, every must-have requirement of the phase is therefore due;
- `docs/traceability.md` is out of date: run `make traceability` and commit it with the tests.

## End-to-end tests of the web app

`apps/web/e2e/server.ts` answers the app's requests from the fixtures, which the API's own code wrote
and the Python tests check. The token lives in memory, so every `page.goto` and `page.reload` needs a
new sign-in: use `open(page, path)`.

## 3D scene

Three kinds of tests share the work:

- `scene.test.tsx` builds the scene without drawing it and compares axles, wheels and goods with the
  plan, for every kind of vehicle with wheels. It also counts the draw calls for 50 and 500 units.
- The end-to-end tests draw it in Chromium. Without a graphics card the processor does that, which
  takes several seconds: wait with `pictureReady(page)`.
- `pnpm bench:scene` measures the frame rate by hand, also of the dock mode on the reference tablet
  profile (ADR-0044), and fails below 30 frames per second there; see the
  [benchmark](reports/3d-scene-benchmark.md). It needs a graphics card, so it is not part of CI.

The dock mode (ER-01, SI-02, SI-03) is tested in `dock.test.tsx` (steps, large type, buttons, end,
refused plan, wake lock), in `e2e/dock.spec.ts` on a touch tablet in light and dark (every control at
least 56 px, no serious axe finding with WCAG 2.2 A and AA rules, which include contrast) and by the
dock snapshots in `e2e/visual.spec.ts`. The movable bulkheads (TE-02, P2.76) use the reefer fixture
(`reefer.json`, from the golden scenario `multi-temperature-declared`): `bulkheads.test.ts`,
`steps.test.tsx` and `dock.test.tsx` check the note before step 13 and after the last step,
`e2e/dock.spec.ts` checks it on the tablet with axe, and `dock-bulkhead-{light,dark}.png` keeps
its picture.

The rental flow (LO-02, LO-04, LO-05, LO-06) is tested in `rental.test.tsx` with the real answer of
`rental.json` (licence warning, two trips, the request bodies, nothing fits, the stored plan and its
plain steps, no word of the trade in any of the three languages), in `e2e/rental.spec.ts` on a
390 × 844 phone with touch in light and dark (recommendation and two trips, no trade word and no
serious axe finding on every screen) and by the rental snapshots in `e2e/visual.spec.ts`.
`services/api/tests/test_rental_fixture.py` keeps the fixture what the API answers.

Offline use (NF-04) is tested in `src/pwa/pwa.test.ts` (what the service worker answers from its
cache, never the API; registration), `pwa/plugin.test.ts` (the cached files and a version that
changes with any of them), `src/app/app.test.tsx` (the "No network" badge) and
`e2e/offline.spec.ts`, the only end-to-end spec with the service worker on: a dock loaded, the
network cut, steps with the 3D picture, the plan and back, a reload that opens the app from the
cache, no API answer in the cache, and every step to the end without WebGL (the drawing is fast
enough to walk all of them).

The loading steps (SI-02, SI-03) are tested in three places:

- `services/api/tests/test_documents.py` checks that the steps on screen give the same support as
  the PDF, that every hint appears once on the step where both sides of the void are loaded, and
  that no finding is lost. It also checks that a refused plan has no steps.
- `steps.test.tsx` covers the playback reducer, which keys belong to fields and controls, and the
  motion ending in place. It also checks that the card says position, orientation, support and
  securing, and never says "safe".
- `e2e/scene.spec.ts` presses Space and the arrow keys in a real browser.

The overlays and colour modes (SI-04, SI-05) are tested like this:

- `packages/validator/tests/test_axles.py` checks, with Hypothesis, that each step of
  `loading_progress` equals the validator's own figures for the plan cut after that unit.
- `test_loads.py` checks that a unit is over its capacity in `load_capacities` exactly when
  `check_loads` reports it.
- `test_documents.py` checks that the last step equals the full-load figures of the top bar.
- `overlays.test.tsx` steps through the whole plan. At every step it compares the displayed axle
  loads, the mass and the centre of gravity with the API values. It also checks that every colour
  mode puts each unit into exactly one class, with a legend that has icons and texts.

The final control view (CF-01 to CF-03, CF-06) is tested like this:

- `services/api/tests/test_control.py` checks that the final indicators equal the engine's report
  and add up, that a report the validator does not confirm is never shown, and, with Hypothesis,
  that the neighbours are mutual and exactly the units that share a side face. It also checks the
  walls a unit touches, and that the static masses on the card give back the checked forces.
- `control.test.tsx` checks the unit rows against the API's steps, the filters on the reference
  round (15 units for stop 2, 3 fragile pallets of drinks, glass always fragile), the marks of a
  selection with and without filters, the slice, the focus after a step is picked, and the card
  of a refused plan.
- `e2e/control.spec.ts` selects a unit in the list and in the 3D view in a real browser, and
  filters by stop and for fragile goods. The reference round is the multi-stop golden scenario's
  vehicle with the sample load (`tools/web/plan_fixture.py`). `e2e/visual.spec.ts` keeps a
  snapshot of the control view in both themes.

The free-space view (CF-04, CF-05, RP-01, RP-04) is tested like this:

- `services/api/tests/test_control.py` checks that the route answers the usable spaces of the
  engine's report in rank order, and none for a refused plan or a report the validator does not
  confirm; `test_plans.py` reads them through the API, as a reader and from another tenant, and
  checks that an added item moves no loaded unit; an engine whose added plan moves a unit or
  misplaces the item gets 409, with nothing stored.
- `services/api/tests/test_figures.py` checks that `fill.json` is what the engine and the
  validator answer, and that its new plan is valid with every earlier placement unchanged.
- `fill.test.tsx` checks the gap list against the steps' void hints, the item choices, the
  space list (spaces that may take a load first, the others as volume only) with its glowing
  volume and load area, the place preview, the move to the new plan with its confirmation, and
  a refused result that stays on the plan.
- `e2e/fill.spec.ts` adds one more piece at a checked place in a real browser (acceptance of
  P1.43); `e2e/visual.spec.ts` keeps a snapshot of the free-space view in both themes.

### Computing a plan in the web app (P1.51)

- `compute.test.ts` checks the request of a new plan (list, vehicle, objective, seed 0), the
  wait for the job of a large plan, the request to compute a plan again, and the name the form
  proposes.
- `new-plan.test.tsx` computes a plan from the form and lands on it, takes the list from a load
  list's screen (not while the list has unsaved changes), warns when a link names a list that is
  not offered, names every failure with the server's details, says after "Stop waiting" that the
  plan may still appear, shows the empty states, offers "Compute again" on an outdated plan only,
  opens the new plan or names why it was not computed again (403, 409, 503), and shows no way to
  compute to a role without the right.
- `services/api/tests/test_plans.py` checks that data the engine refuses give 409 on a new plan
  as on a recomputation, and that the server's default wait (10 s) stays below the web app's
  15 s request timeout, so that a stored plan is never lost to a client that gave up.
- `e2e/compute.spec.ts` computes a plan in a real browser in both themes with an axe audit of
  the form (acceptance of P1.51); `e2e/visual.spec.ts` keeps a snapshot of the form.
- `services/api/tests/test_splits.py` splits a list over stored vehicles and opens each stored
  plan, and checks that a split whose units are lost or mixed up is refused and stores nothing.
  `e2e/split.spec.ts` splits a list in both themes with axe audits and opens each vehicle's plan
  (acceptance of P2.27); `e2e/visual.spec.ts` keeps a snapshot of the result.
- `services/api/tests/test_variants.py` compares the variants of a list and checks that every
  variant passes the validator with the same indicator fields, that a variant the validator
  refuses stores nothing while the others are kept, that a split failing its bookkeeping refuses
  its variant, that identical variants are stored once and that the time limit skips the variants
  not started; `test_figures.py` checks `handling_runs` (with a Hypothesis property over loading
  orders) and `floor_share`. `e2e/variants.spec.ts` compares the variants in both themes with axe
  audits and opens a variant's plan (acceptance of P2.28); `e2e/visual.spec.ts` keeps a snapshot.

### User guides (P1.48)

- `tools/tests/test_user_guide.py` keeps the [user guides](user-guide/en.md) in step with the
  screens: every button and field a guide names in bold must exist with that exact text in the
  web app's translations of the same language (ER-02). It also checks the five steps of the quick
  start and their pictures, the decision-support notice at the start and end of each guide and
  the absence of safety claims such as "is safe" (AR-07), and the section on estimated values and
  AI (IA-03).
- The [usability test script](user-guide/usability-test.md) measures what a test cannot: whether
  five new users make a first plan with the guide in under ten minutes (ER-02). Until those
  sessions have been run and recorded, ER-02 is prepared, not met: the tests above only show that
  the guide matches the screens.
- The pictures in `docs/user-guide/img/` are copies of the visual snapshots. The test fails when a
  snapshot changes and its copy does not: copy the new snapshot over the picture.

## Visual snapshots

`apps/web/e2e/visual.spec.ts` compares the main screens with the pictures in
`apps/web/e2e/snapshots/`. Fonts are drawn differently on each system, so the test runs on Linux only
(CI and the devcontainer) and is skipped elsewhere.

After a wanted change of the look, update the pictures in the devcontainer:

```sh
pnpm --filter @tlo/web exec playwright test visual --update-snapshots
```

Without a devcontainer, take the `*-actual.png` files from the `playwright-report` artifact of the
failed CI run. Look at every picture before committing it.

## Accessibility and Lighthouse gates

`apps/web/e2e/a11y.spec.ts` opens every key screen in light and dark with the stub API and runs
axe with the WCAG 2.0, 2.1 and 2.2 A and AA rules (`e2e/axe.ts`); one serious or critical finding
fails the test and names the rule and the elements (ER-04). The dock mode and the rental flow are
audited at each step in their own specs, every component in Storybook. The suite also blocks the
fleet screen's file and audits the error screen that replaces it, then checks that "Try again"
opens the screen once the file arrives.

The headers of the web server are pinned by `apps/web/scripts/web-headers.test.ts`: a weaker
Content-Security-Policy, another cache rule or the page served for a missing file fails there.

`make lighthouse` (part of `make check-web`, after the build) starts `scripts/serve-dist.ts`,
which serves the build compressed and with the cache and security headers the production server
must send, and runs Lighthouse CI on `/` and `/settings` (ADR-0047):

- desktop profile (`lighthouserc.json`), median of five runs: performance ≥ 90, accessibility
  ≥ 95, best practices ≥ 95, else the build fails;
- phone profile (`lighthouserc.mobile.json`), median of three runs: the same 90 / 95 / 95
  (ADR-0049).

Lighthouse cannot load a signed-in screen, because the session lives in memory (ADR-0038).
`e2e/perf.spec.ts` therefore measures the plan screen inside one page, from the click on "Sign in"
until the plan shows, with WebGL off. It fails above 150 ms of total blocking time, 0.1 of layout
shift or 1.2 s until the plan's heading shows (ADR-0049). It is the Playwright project `perf`,
which runs after all other tests so that nothing else competes for the processor. To run it
alone: `pnpm exec playwright test perf --no-deps`.

The reports (HTML and JSON) stay in `apps/web/.lighthouseci/` and are the `lighthouse` artifact
of each CI run; nothing is uploaded elsewhere. Scores depend on the machine: a busy laptop can
score below 90 where CI passes. Close other programs before judging a local result.
