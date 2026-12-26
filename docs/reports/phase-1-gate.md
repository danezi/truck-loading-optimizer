# Phase 1 gate report

| | |
| --- | --- |
| Phase | 1 - MVP pilot |
| Gate step | P1.49 |
| Report date | 2026-12-24 |
| Verified on | `main` at `54bb770`, plus this gate branch |
| Owner decision | **Approved** on 2026-12-24, with ADR-0048 and the recommendations of D1 to D4; the release (D5) waits for a separate yes |

## Summary

Phase 1 turned the Phase 0 skeleton into a working product for a pilot:

- a domain model with units, vehicles, articles, load lists, stops, versioned rule sets and data
  quality checks;
- an optimizer (extreme points, wall and layer builder, multi-start and ALNS improvement) and an
  independent validator. The validator re-checks geometry, support, stacking, packaging strength,
  axle loads after every stop, delivery order, dangerous goods, food, temperature, tipping and
  gaps;
- free-space analysis, fill suggestions and a rental mode ("which van do I need?");
- an API with tenants, row-level security, an audit trail, roles, fleet, articles, load lists with
  CSV and Excel import, plan computation and the PDF load plan and load distribution plan;
- a web app with a design system and an application shell, the fleet, article and list screens,
  computing a plan, the 3D scene with step-by-step loading, overlays, the control view, free
  spaces, the tablet dock mode, the mobile rental flow and offline basics;
- user guides in English, French and German, with a usability test script.

All 49 build steps of the phase are done, each as one pull request (#21 to #70; #23 was not a
step) with green CI. One step (P1.50, phone performance) was split off on purpose and waits for
the owner's decision.

**Checked plans, slow on large loads.** No plan of the 1,000 random instances (up to 48 units
each) had a validator error, and neither had the large benchmark plans. This shows that the
engine and the independent validator agree; the rule values themselves remain unverified (R1).
The computation time targets for 300 and 1,000 units (OP-01, OP-02) are missed by a factor of
about 6 and 11. Decision **D1** comes first.

## Gate criteria

| Criterion | Evidence | Result |
| --- | --- | --- |
| Every M requirement of Phase 1 has a passing test | `make trace-check`: 110 requirements with tests, 88 due, 0 due without a test; CI green on `54bb770`. The gate counts a marked test, not a met target: OP-01 and OP-02 (D1), ER-02 (D3) and NF-03 on a real tablet (R13) have tests but are not met | ✅ with the limits named |
| Zero validator violations on 1,000 random instances | New test `test_a_thousand_random_instances_pass_the_validator_without_errors` (`packages/engine/tests/test_construct.py`): the same 1,000 instances each run (the test checks the count), up to 48 units each, 15,216 units in all, 0 validator errors (warnings such as gaps are allowed), 31 s locally | ✅ |
| Benchmarks made blocking (step description) | Partly, by [ADR-0048](../adr/0048-benchmark-gate-after-phase-1.md): the job now blocks on a validator error and on OP-03; OP-01 and OP-02 are reported only, as they are missed (D1) | ⚠️ |
| The owner approved the gate | Approved on 2026-12-24 | ✅ |

## Steps and acceptance criteria

Each criterion was re-checked for this report against the repository and CI. ✅ met, ⚠️ met with
a limit named in the evidence, ☐ not started.

| Step | PR | Acceptance criteria (short) | Evidence | Result |
| --- | --- | --- | --- | --- |
| P1.01 Units, geometry, value types | #21 | Orientations without duplicates; unit round-trip | Property tests in `packages/domain/tests` | ✅ |
| P1.02 Vehicles | #22 | Inconsistent vehicles rejected; units in names | `test_vehicle.py` | ✅ |
| P1.03 Articles and load units | #24 | Bounding boxes per shape; ADR data rules | `test_article.py` | ✅ |
| P1.04 Load lists, stops, priorities | #25 | Deterministic expansion; stops valid | `test_load_list.py` | ✅ |
| P1.05 Plans, violations, reasons | #26 | Byte-identical JSON; every type maps to a requirement | `test_plan.py` | ✅ |
| P1.06 Rule sets | #27 | Strictest limit across countries; sources cited | `test_rules.py`; unverified values flagged (R1) | ✅ |
| P1.07 Data quality | #28 | Missing size never placed; estimates flagged; cautious stacking | `test_data_quality.py` | ✅ |
| P1.08 Categories and compatibility | #29 | Defaults per category; symmetric matrix | `test_compatibility.py` | ✅ |
| P1.09 Validator: geometry, zones, doors | #30 | Overlaps and out-of-bounds always detected | Property tests in `packages/validator/tests` | ✅ |
| P1.10 Validator: support, stacking, orientation | #31 | Low support, "nothing on top", sequence | `test_stacking.py` | ✅ |
| P1.11 Packaging strength | #32 | Data priority; McKee worked example within 1 % | `test_strength.py`; measured reference boxes deferred (R1) | ⚠️ |
| P1.12 Load propagation, crush | #33 | Floor load equals total weight; overload reported | `test_loads.py` | ✅ |
| P1.13 Payload, axles, centre of gravity | #34 | Lever model matches hand cases; overload after any stop | `test_axles.py` | ✅ |
| P1.14 Delivery order, ADR, food, temperature | #35 | Blocked units, ADR table, 0.8 m rule, temperature | `test_cargo.py` | ✅ |
| P1.15 Tipping, blocking, gaps | #36 | VDI reference cases; every gap gets a hint; notice | `test_securing.py` | ✅ |
| P1.16 Extreme-point heuristic | #37 | Byte-identical plans; zero violations on random instances | `test_construct.py` | ✅ |
| P1.17 Objectives and unplaced reasons | #38 | Typed reasons; mandatory never dropped | `test_objectives.py`, `test_construct.py` | ✅ |
| P1.18 Wall and layer builder | #39 | Fill rate ≥ extreme points on homogeneous goldens | `test_walls.py`; golden replay in CI | ✅ |
| P1.19 Multi-start and ALNS | #40 | Never worse; deterministic | `test_search.py` | ✅ |
| P1.20 Golden scenarios and benchmarks | #41 | Regressions fail the build; benchmark times reported | Golden replay in `make test-py`; `benchmark` job reports times (OP-01 and OP-02 missed, D1; ADR-0048) | ✅ |
| P1.21 Free spaces | #42 | Maximal, never intersecting; volume balance | `test_free_space.py` | ✅ |
| P1.22 Fill suggestions | #43 | Suggestions pass the validator; nothing moves | `test_fill.py` | ✅ |
| P1.23 Vehicle catalogue | #44 | Every value sourced or flagged; copyable | `test_catalog.py`; most models have no figures (R11) | ⚠️ |
| P1.24 Rental mode | #45 | Smallest feasible vehicle; licence B warning | `test_rental.py` | ✅ |
| P1.25 API foundation | #46 | Typed 4xx with fields; OpenAPI published | `services/api/tests`; `make api-check` | ✅ |
| P1.26 Database and audit trail | #47 | Migrations up and down; tenant isolation; audit | DB tests on PostgreSQL in CI | ✅ |
| P1.27 Authentication and roles | #48 | Every route has a role; modern hashing | Route enumeration test | ✅ |
| P1.28 Fleet and articles API | #49 | Archived hidden but kept; field paths | `services/api/tests/test_fleet.py` | ✅ |
| P1.29 Load lists and import | #50 | Malformed files rejected per line (fuzzing); same quality checks | `test_imports.py` | ✅ |
| P1.30 Plan computation API | #51 | Invalid plan never returned as valid; re-check; minor change < 3 s | Faulty-engine test; benchmark "minor change" 0.5 s on CI | ✅ |
| P1.31 Assistant and vision ports | #52 | Everything works with AI off | API test with AI off | ✅ |
| P1.32 PDF load plan | #53 | Every unit in order; estimates and notice | `test_documents.py` | ✅ |
| P1.33 Load distribution plan | #54 | Curve matches references; CoG flagged | `test_distribution.py` | ✅ |
| P1.34 Web foundation | #55 | Missing translations fail; API client in sync | `i18n.test.ts`; `api:check` in CI | ✅ |
| P1.35 Design system | #56 | No hard-coded colours; axe clean in both themes | Lint rule; Storybook axe (249 passed in CI) | ✅ |
| P1.36 Visual directions | #57 | Owner chose; ADR | ADR-0036 | ✅ |
| P1.37 Application shell | #58 | Keyboard, Ctrl+K; 44 px targets | e2e `shell.spec.ts` | ✅ |
| P1.38 Fleet, article, list screens | #59 | Sign-in, list and CSV import e2e; findings before computing | e2e `master-data.spec.ts` | ✅ |
| P1.39 3D scene | #60 | 500 units at 60 fps; axles in place | 85 fps at 1440 × 900 on a mid-range laptop (Iris Xe, [3D scene benchmark](3d-scene-benchmark.md)); test | ✅ |
| P1.40 Step-by-step simulation | #61 | Space and arrows; instruction texts | e2e `scene.spec.ts` | ✅ |
| P1.41 Overlays and colour modes | #62 | Axle loads equal the API; legends | Tests in `apps/web` | ✅ |
| P1.42 Control view | #63 | Selection both ways; filters | e2e `control.spec.ts` | ✅ |
| P1.43 Free spaces and suggestions | #64 | Adding keeps the plan valid; securing proposals | e2e `fill.spec.ts` | ✅ |
| P1.44 Tablet dock mode | #65 | 56 px buttons, AA contrast; 30 fps with 500 units | e2e `dock.spec.ts`; 31–37 fps on an emulated tablet (95 % of frames under 73 ms), no real tablet measured (R13) | ⚠️ |
| P1.45 Mobile rental flow | #66 | Recommendation and two trips; no jargon | e2e `rental.spec.ts` | ✅ |
| P1.46 PWA offline basics | #67 | Plan viewable offline step by step | e2e `offline.spec.ts` | ✅ |
| P1.47 Frontend quality gates | #68 | Lighthouse desktop ≥ 90/95/95; axe on key screens | Lighthouse CI in the `web` job; e2e axe | ✅ |
| P1.51 Compute a plan in the web app | #69 | Planner computes and lands on it; recompute; roles | e2e `compute.spec.ts`; `new-plan.test.tsx` | ✅ |
| P1.48 User guides | #70 | Usability test script; strict docs build | `docs/user-guide/usability-test.md`; `test_user_guide.py`; the sessions with five users have not been run (D3) | ⚠️ |
| P1.50 Lighten the first screen for phones | #72 | Phone performance ≥ 90 | Done after the gate (D4): phone median 99 on `/`, 97 on `/settings`; e2e `perf.spec.ts` | ✅ |

## Quality

| Measure | Value |
| --- | --- |
| Python tests | 2,000 passed on CI (`main`, `54bb770`), plus the 1,000-instance gate test added here |
| Python coverage (gate 85 % core, 70 % others) | domain 99 %, engine 97 %, validator 98 %, API 96 %, tools 95 % |
| Web unit tests | Vitest, 91.4 % statement coverage (gate 70 %) |
| End-to-end and accessibility | Playwright 82 passed (both themes, axe on key screens); Storybook axe 249 passed |
| Lighthouse (desktop, CI) | performance, accessibility, best practices ≥ 90 / 95 / 95 (P1.47) |
| Traceability | 110 requirements with tests; 88 due in Phase 1; 0 due without a test |
| Validator on random instances | 1,000 instances, 15,216 units, 0 errors |
| Benchmarks (CI, `54bb770`) | 300 units 58.2 s (target 10 s, OP-01) ✗; 1,000 units 636 s, 600 placed (target 60 s, OP-02) ✗; minor change 0.5 s (target 3 s, OP-03) ✓; 0 validator errors |
| CI on `main` | `ci`, `security`, `docs` green on `54bb770` |
| Architecture decisions | 48 ADRs (ADR-0048 accepted with this gate); threat model with 31 threats (new in Phase 1: API, tenants, imports, AI ports, PWA) |

## Demo (about five minutes)

1. Install and start the database: `make setup`, then `make db-up`. Create the API login and
   apply the migrations as described in [Database](../development.md#database)
   (`CREATE ROLE tlo_api ...`, then `make db-migrate` with the owner's `TLO_DATABASE_URL`).
2. Create a company and its administrator with the owner's connection:
   `ADMIN_DATABASE_URL=... ADMIN_PASSWORD=... uv run python -m tlo_api.auth.admin create-tenant
   "Demo" --admin-login admin`. Keep the printed company number.
3. Start the API and the web app with the `tlo_api` login in `TLO_DATABASE_URL`: `make dev`.
4. Open <http://localhost:5173>, sign in, and follow the
   [user guide's quick start](../user-guide/en.md#your-first-plan-in-ten-minutes). For the vehicle,
   use the sheet of the [usability test](../user-guide/usability-test.md) (7.5 t truck, 4 pallets
   and 20 cartons). The plan opens with **Rules met** and all 24 units.
5. In the plan:
   - press the Space bar to play the loading steps;
   - open **Dock mode** for the tablet view;
   - switch to **Free space** to see what still fits.
6. **Rent a van** in the menu shows the private-user flow.

## Open risks and decisions for the owner

### Decisions

| # | Decision | Impact | Recommendation |
| --- | --- | --- | --- |
| D1 | **Computation time.** OP-01 (300 units in < 10 s) and OP-02 (1,000 units in < 60 s) are missed by a factor of about 6 and 11 (58 s and 636 s on CI); OP-03 (minor change < 3 s) is met. The pure-Python engine (ADR-0006, R2 of Phase 0) is the cause. | Large tours wait minutes: the web app waits 10 s, then the plan runs as a job and appears later. | Approve [ADR-0048](../adr/0048-benchmark-gate-after-phase-1.md): the benchmark blocks on validator errors and OP-03 now. Add a performance step at the start of Phase 2, following ADR-0006: first algorithmic work (fewer candidate positions, a spatial index), then the Rust kernel (PyO3, maturin) behind the same tests. OP-01 and OP-02 become blocking when they pass. |
| D2 | **Fill quality in greedy mode.** The web app computes with the improvement search off. On a 7.5 t truck with little front-axle reserve, it placed 2 of 4 pallets that all fit when moved rearward; the search places them. | Plans leave goods behind that would fit: safe, but they cost trust. | Turn on a short improvement search (a few seconds) for plans below a size limit, after D1. |
| D3 | **Usability test (ER-02).** The script exists; no session with new users has been run. | ER-02 is prepared, not met. | Run five sessions with the script before a pilot customer sees the product, then fix what they find. |
| D4 | **P1.50 phone performance** (≥ 90 on phones; desktop passes). | Private users on phones wait longer on the first screen. | Do P1.50 right after approval, before Phase 2 work starts. |
| D5 | **Release.** `v0.1.0` has never been published (R3 of Phase 0). | The release pipeline is unproven. | After approval, the owner runs `make release-prepare VERSION=0.1.0`, merges its pull request, then runs `make release`; and decides whether the GHCR image is public or private. |

### Risks

| # | Risk | Impact | Recommendation |
| --- | --- | --- | --- |
| R1 | Values from paid standards (VDI 2700, EN 12195-1, EN 12642, ADR) come from secondary sources, all flagged "unverified"; packaging strength is not checked against measured boxes; the steering-axle share of 20 % may be optimistic for vans | Safety rules rest on unverified numbers | Buy access to the standards or have a load-securing expert confirm the defaults before a paid pilot |
| R7 | No real loading cases yet (golden scenarios are synthetic; OP-04 only partly covered) | Quality not proven on real data | Collect 10 to 50 anonymised real loads from the first pilot |
| R9 | The engine plans no straps: tall goods that can tip (fridge, tall cabinet) are refused or laid down | Private moves and some loads look worse than reality | Phase 2 step "Extended physics and rules" (P2.08): strap planning |
| R10 | Computation jobs run in the API process: lost on restart, results kept 15 minutes; "Stop waiting" stops only the browser | A restart loses running plans | Move jobs to a queue during the Phase 2 performance work |
| R11 | Vehicle catalogue: only the containers have figures; trucks, vans and rental categories need user values. The vehicle form lets "Load when empty" stay empty, and then the engine places nothing | Slow first use; a confusing empty plan | Fill the catalogue from manufacturer sheets; require or derive the load when empty in the form (small step) |
| R12 | No CSP and security headers on a production server yet; the audit chain is not anchored outside the database; no MFA or SSO | Not ready for an internet-facing deployment | Phase 2 P2.03 (SSO) and P2.09 (security hardening) |
| R13 | Performance on a real tablet was not measured (emulated 31–37 fps with 500 units); the 3D bundle is about 400 kB gzip | Dock mode may stutter on old tablets | Measure on the pilot's tablet; reduce detail there if needed |
| R14 | The PDF uses the cp1252 encoding: letters such as ł, ą, č and ř, and Asian scripts, print as "?" | Wrong documents in those markets | Embed a Unicode font before those markets |
| R15 | Load lists are company-wide, not per site; dock prefixes are not checked against axle limits during loading (shown as information) | Larger companies may want separation | Phase 2 field operations (P2.07) |
| R16 | Material for MkDocs reaches end of support on 2027-05-05 (R5 of Phase 0) | Documentation tool unmaintained | Migrate to Zensical with an ADR in the first half of 2027 |

## Next phase

Phase 2 (Integrations and AI, 10 steps) starts with:

1. **P1.50** (phone performance, D4), then the performance step **P2.11** (D1), then **P2.01**
   Public API and webhooks;
2. **P2.03** Single sign-on and **P2.09** Security hardening and GDPR documentation, before any
   internet-facing pilot;
3. **P2.06** Multi-vehicle planning and **P2.08** Extended physics (straps, R9).

To prepare as the owner:

- the decisions D1 to D5;
- a pilot partner with real loads (R7) and its tablet (R13);
- the decision on paid standards (R1).

## Approval

- [x] The owner approves the Phase 1 gate (date: 2026-12-24), with ADR-0048 and the
  recommendations of D1 to D4. P1.49 is marked done with this pull request's number. The
  performance step of D1 is in the plan as P2.11, before P2.01; P1.50 comes first (D4). The
  release `v0.1.0` (D5) waits for the owner's separate yes.
