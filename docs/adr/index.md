# Architecture decisions

Architecture Decision Records (ADRs) explain why TLO is built the way it is. They follow the
[MADR](https://adr.github.io/madr/) format; the rules and the template are in
[ADR-0001](0001-record-architecture-decisions.md). A change of stack, of a public interface or of
a safety rule needs a new ADR.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | accepted |
| [0002](0002-technology-stack.md) | Technology stack | accepted |
| [0003](0003-monorepo.md) | Monorepo with uv and pnpm workspaces | accepted |
| [0004](0004-independent-validator.md) | Independent validator (N-version principle) | accepted |
| [0005](0005-determinism-policy.md) | Determinism and reproducibility policy | accepted |
| [0006](0006-pure-python-engine.md) | Pure Python engine first, native code only when measurements require it | accepted |
| [0007](0007-documentation-site.md) | Documentation site with MkDocs and Material | accepted |
| [0008](0008-vehicle-model.md) | Vehicle model: technical limits, supports and combinations | accepted |
| [0009](0009-placement-rotations.md) | Placement rotations: 24 signed axis permutations | accepted |
| [0010](0010-rule-set-resolution-in-domain.md) | Rule-set resolution lives in the shared domain package | accepted |
| [0011](0011-shared-data-preparation.md) | Shared data preparation and conservative defaults in the domain | accepted |
| [0012](0012-content-handling-in-domain.md) | Content handling defaults and compatibility data in the domain | accepted |
| [0013](0013-packaging-strength-rule.md) | Packaging strength rule | accepted |
| [0014](0014-load-propagation-and-crush-check.md) | Load propagation and crush check | accepted |
| [0015](0015-axle-load-model.md) | Axle-load model: worst case, states and limits | accepted |
| [0016](0016-cargo-rules.md) | Delivery order, ADR, food and temperature rules | accepted |
| [0017](0017-tipping-blocking-voids.md) | Tipping, wall blocking, voids and the decision-support notice | accepted |
| [0018](0018-conservative-constructive-engine.md) | A conservative constructive engine | accepted |
| [0019](0019-objectives-and-priorities.md) | Objectives, priority classes and unit value | accepted |
| [0020](0020-wall-and-layer-builder.md) | Wall and layer builder | accepted |
| [0021](0021-multi-start-alns.md) | Multi-start ALNS improvement | accepted |
| [0022](0022-free-space-analysis.md) | Free-space analysis | accepted |
| [0023](0023-fill-suggestions.md) | Fill suggestions and minimal changes | accepted |
| [0024](0024-vehicle-catalogue.md) | Vehicle catalogue with a source per value | accepted |
| [0025](0025-rental-mode.md) | Rental mode: smallest vehicle, two trips, doors, licence | accepted |
| [0026](0026-api-conventions.md) | API conventions: errors, versioning, settings and logs | accepted |
| [0027](0027-database-tenancy-audit.md) | Database: tenant isolation with row-level security, trigger-written audit trail | accepted |
| [0028](0028-authentication-and-roles.md) | Authentication and roles: local accounts, scrypt, opaque bearer tokens | accepted |
| [0029](0029-load-list-import.md) | Load list import: one path for files and manual entry, strict limits | accepted |
| [0030](0030-plan-api-and-recalculation.md) | Plan API: validation before anything is shown, background jobs, incremental recalculation | accepted |
| [0031](0031-ai-ports.md) | AI behind ports: proposals only, a strict function schema, forms always available | accepted |
| [0032](0032-pdf-load-plan.md) | PDF load plan: reportlab in invariant mode, built from a checked plan only | accepted |
| [0033](0033-load-distribution-plan.md) | Load distribution plan from the validator's own axle model | accepted |
| [0034](0034-web-app-foundation.md) | Web app foundation: React Router, i18next, openapi-fetch with generated types, Tailwind tokens | accepted |
| [0035](0035-design-system-storybook.md) | Design system: token-only colours, Radix components and axe on every story | accepted |
| [0036](0036-visual-direction.md) | Visual direction: Studio, with the dock tablet of B and the dimensioned views of A | accepted |
| [0037](0037-application-shell.md) | Application shell: plan workspace, commands and the server's key figures | accepted |
| [0038](0038-sign-in-and-forms.md) | Sign-in, forms and load list editor: token in memory, Zod, checks by the server | accepted |
| [0039](0039-3d-scene.md) | 3D scene: instanced goods with their own shader, shadows on change, drawing as fallback | accepted |
| [0040](0040-step-by-step-simulation.md) | Step-by-step simulation: structured steps from the server, playback keys, illustrative motion | accepted |
| [0041](0041-live-overlays-and-colour-modes.md) | Live overlays and colour modes: per-step axle loads, centre of gravity and load versus capacity from the validator | accepted |
| [0042](0042-final-control-view.md) | Final control view: unit list, selection in both directions, filters, slice and the final indicators confirmed by the validator | accepted |
| [0043](0043-free-spaces-and-fill.md) | Free spaces, gaps to fill and one more item: spaces confirmed by the validator, loads as an estimate, every added item checked in full | accepted |
| [0044](0044-dock-mode.md) | Dock mode for the loading bay tablet: a screen of its own with a large step card and 64 px buttons, a reference tablet profile for the 30 fps benchmark | accepted |
| [0045](0045-mobile-rental-flow.md) | Mobile rental flow for private users: list, vehicles and answer on one page, the chosen plan stored and shown in the dock screen with plain words | accepted |
| [0046](0046-pwa-offline-basics.md) | PWA offline basics: a hand-written service worker caches the app's own files only, the plan stays in memory, a "No network" badge | accepted |
| [0047](0047-frontend-quality-gates.md) | Frontend quality gates: axe on every key screen in both themes, Lighthouse CI on the production build (desktop gate, phone reported), feature screens loaded on demand | accepted |
| [0048](0048-benchmark-gate-after-phase-1.md) | Benchmark gate after Phase 1: block on validator errors and OP-03, report OP-01 and OP-02 until a performance step meets them | accepted |
| [0049](0049-phone-gate-and-signed-in-measure.md) | Phone performance gate at 90, languages loaded on demand, the signed-in plan screen measured inside the page | accepted |
| [0050](0050-engine-speed-load-path-graph.md) | Engine speed: a load path graph and reused refusals in pure Python, no native kernel yet | accepted |
| [0051](0051-api-keys-for-machine-clients.md) | API keys for machine clients: route scopes per resource, a `tlo_key_` prefix with the tenant inside, SHA-256 only, mandatory expiry, rotation with overlap | accepted |
| [0052](0052-public-api-v1-contract.md) | Public API v1 contract: cursor pages in `Link`, stored idempotency keys per caller, a rate limit per key, additive changes only, a web-vs-spec contract test | accepted |
| [0053](0053-signed-webhooks.md) | Signed webhooks: a transactional outbox, derived secrets, HMAC with timestamp, pinned public addresses, retries then dead letter | accepted |
| [0054](0054-openid-connect-login.md) | OpenID Connect login: code flow with PKCE through the API, roles mapped from claims, local accounts kept | accepted |
| [0055](0055-saml-login.md) | SAML 2.0 login: the API as service provider with signxml, a one-time code for the web app, one provider kind per tenant | accepted |
| [0056](0056-customer-scoped-roles-and-audit-check.md) | Customer-scoped roles and an audit chain check: a customer register, grants of role, site and customer, a read-only auditor role for the check command | accepted |
| [0057](0057-multi-vehicle-split.md) | Multi-vehicle split: whole stop and group blocks assigned vehicle by vehicle with the single-vehicle engine, splitting only as a last resort | accepted |
| [0058](0058-plan-variants.md) | Plan variants: fixed engine presets composed by the API, every variant validated and stored on its own, one common indicator set computed from the checked plans | accepted |
| [0059](0059-floor-load-and-forklift-point-load.md) | Floor load and forklift point load: per-unit floor pressure as a hard constraint, the forklift axle load as a warning, missing ratings flagged | accepted |
| [0060](0060-ergonomic-placing-height.md) | Ergonomic placing height: a soft rule with fixed mass bands, tunable site-wide thresholds and no worker data | accepted |
| [0061](0061-side-and-top-loading.md) | Side and top loading: roof openings as a separate model and a hard loading-access rule shared by engine and validator | accepted |
| [0062](0062-movable-bulkheads.md) | Movable bulkheads: a multi-temperature layout on the vehicle, positions chosen by the engine from a grid, compartments derived independently by engine and validator | accepted |
| [0063](0063-airflow-clearances.md) | Air-flow clearances: declared or flagged conservative default gaps on reefers, a hard rule derived independently by engine and validator | accepted |
| [0064](0064-load-sharing-axle-groups.md) | Load-sharing axle groups: declared ratios turn three or four supports into two lever points, every band end and lift state checked by engine and validator independently | accepted |
| [0065](0065-customer-requirements.md) | Customer requirements: loading direction and accessibility as hard rules checked independently by engine and validator, declared value for reporting only | accepted |
| [0066](0066-dismountable-objects.md) | Dismountable objects: taken apart only when the assembled form can never be loaded, every part or none | accepted |
| [0067](0067-openings-in-use.md) | Openings in use: declared per plan and per stop, the rear only by default | accepted |
| [0068](0068-hand-reach-and-loading-sequence.md) | Hand reach and loading sequence: a lane model for units carried by hand | accepted |
| [0069](0069-cooling-and-bulkhead-mass-per-compartment.md) | Cooling and bulkhead mass per compartment: an evaporator and an ATP class per band, the bulkhead mass in both axle checks, the bulkhead face as a void and return-air boundary | accepted |
| [0070](0070-pinned-bulkhead-positions-in-the-plan-request.md) | Pinned bulkhead positions in the plan request | accepted |
| [0071](0071-bulkhead-mass-with-unknown-tare-inclusion.md) | Bulkhead mass with unknown tare inclusion and position | accepted |
| [0072](0072-language-model-and-speech-providers.md) | Mistral models behind an open adapter: self-hosted for development, EU endpoint or self-hosting in production | accepted |
| [0073](0073-vision-measurement-approach.md) | Vision: classical geometry on our own server, ArUco reference (N1), depth from file import or WebXR (N2) | accepted |
| [0074](0074-integration-test-systems.md) | Integration test systems: our own contract simulators in CI, then the SAP sandbox, Odoo Community and Fleetbase; paid systems only with the owner | accepted |
| [0075](0075-en-12195-1-source.md) | EN 12195-1 values from the European Commission's guidelines and the CTU Code, flagged unverified; the standard is bought by the owner before a paid pilot | accepted |
| [0076](0076-eu-hosting-provider.md) | EU hosting: Scaleway in Paris behind portable infrastructure as code, STACKIT for customers who need a German C5 provider; nothing is booked without the owner | accepted |
| [0077](0077-penetration-test-provider.md) | Penetration test: a time-boxed grey-box test by an EU firm with certified testers, chosen from three quotes, after a free self-test; a bug bounty only after launch | accepted |
| [0078](0078-indicative-strap-count.md) | Indicative strap count: top-over lashing per stack from EN 12195-1, the larger of two formula readings, shown as a validator warning | accepted |
| [0079](0079-top-over-lashing-credit.md) | Top-over lashing credit: an opt-in mode in the load list, straps listed in the plan, sideways tipping only, the validator judges | accepted |
| [0080](0080-centred-strap-slot-placement.md) | Placement for top-over straps: a centred strap slot as a fallback candidate in the lashing mode; row blocks rejected | accepted |
| [0081](0081-strap-placement-tolerance.md) | Placement tolerance for top-over straps: credit a strap set only if it holds the column shifted by plus or minus a rule-set tolerance, in the engine and the validator | accepted |
| [0082](0082-securing-equipment-and-anti-slip-mats.md) | Securing equipment list and anti-slip mats: the user confirms mats are on hand, the plan lists each mat it relies on, the validator credits mat friction to listed floor units only | accepted |
| [0083](0083-edge-protectors.md) | Edge protectors: the plan lists one per unit a top-over strap bears on, with the strap numbers, and the validator derives the required set on its own | accepted |
| [0084](0084-locking-bars.md) | Locking bars: the plan lists one bar per flush rear face above the void threshold on a vehicle with rails, the validator derives the set, the rail band and the force on its own, and no bar capacity is claimed | accepted |
