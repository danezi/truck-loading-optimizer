# Development guide

Everything a developer needs to work on TLO: setup, daily commands, conventions, the Git
workflow, releases and the documentation site. The project rules themselves are in `CLAUDE.md`
at the root of the repository.

## Setup

Prerequisites: Git, make, [uv](https://docs.astral.sh/uv/), Node.js 24 and Docker. All tool
versions are pinned (`.python-version`, `.nvmrc`, `packageManager` in `package.json`, uv
`required-version`) and the lock files are committed.

```sh
git clone https://github.com/danezi/truck-loading-optimizer.git
cd truck-loading-optimizer
corepack enable pnpm
make setup
make check
```

- **VS Code devcontainer (recommended):** open the folder and choose *Reopen in Container*; the
  container runs `make setup` itself. On Windows, clone inside WSL2 for fast file access.
- **Linux and WSL2:** `make setup` installs the system libraries Chromium needs for the
  end-to-end tests once, with `sudo`, and says so before asking for a password.
- **Windows without WSL2:** use Git Bash for `make`; run `corepack enable pnpm` from an
  administrator shell, or with `--install-directory` pointing to your npm prefix.
- `make setup` creates `.env` from `.env.example`. `.env` holds local configuration and secrets
  and is never committed.

## Make targets

`make` is the single entry point (`make help` lists every target).

| Target | What it does |
| --- | --- |
| `make setup` | Install locked Python and web dependencies, Playwright Chromium, pre-commit hooks |
| `make dev` | PostgreSQL (port 5433), API on :8000 and web app on :5173 with reload |
| `make check` | Everything CI runs: `check-py`, `check-web`, `trace-check`, `api-check` and `docs` |
| `make test` | Python and web tests with coverage gates |
| `make lint` / `make format` | Check / apply formatting and safe lint fixes |
| `make typecheck` | mypy `--strict` and `tsc` |
| `make lint-imports` | Architecture contracts (the validator never imports the engine) |
| `make e2e` | Playwright end-to-end tests against the production build |
| `make lighthouse` | Lighthouse CI on the production build (run `make build` first): desktop performance ≥ 90, accessibility and best practices ≥ 95 (ADR-0047) |
| `make storybook` / `make storybook-test` | Show the design system on :6006 / check every story with axe and for 44 px touch targets |
| `make hooks` | Every pre-commit hook on all files, including the secret scan |
| `make plan` | Render `docs/plan/plan.yaml` to `docs/plan/PROJECT_PLAN.docx` |
| `make traceability` / `make trace-check` | Write the traceability matrix / check that every due must-have requirement has a test |
| `make golden` | Accept the current metrics of the golden scenarios (after an improvement), see [Testing](testing.md#golden-scenarios) |
| `make bench` | Time the engine on 300 and 1000 units and a minor change (OP-01 to OP-03), see [Testing](testing.md#benchmarks) |
| `make api-docs` / `make api-check` | Regenerate / check `docs/api.md` and `docs/api/openapi.json` from the API (ADR-0026) |
| `make requirements` | Check the requirements index against the specification and the plan, render `docs/requirements.md` |
| `make docs` / `make docs-serve` | Build the documentation site in strict mode / preview it on :8001 |
| `make docker-build` | Build the API container image |
| `make release-dry` / `release-prepare` / `release` | Release steps, see [Releases](#releases) |

## Web build settings

The web app reads two variables at build time: `VITE_API_URL` (the API's base address, `/api`
when unset) and `VITE_LASHING_MODE`. Only `VITE_LASHING_MODE=pilot` offers the lashing mode
(ADR-0079 section 4) in a production build; development builds and tests always offer it. A release
build leaves it unset until the EN 12195-1 values are compared with the standard: a load list that
already has the mode on still shows it, and it can only be turned off.

The web flag only hides the switch; the API is the boundary. It accepts the mode only with
`TLO_LASHING_MODE=pilot` (default `off`, P2.90): otherwise it refuses with 422 to store a load
list that has the mode on, and to compute or change a plan from one. A pilot deployment sets
both flags; local development sets `TLO_LASHING_MODE=pilot` to try the mode end to end.

## API settings

The API reads `TLO_*` environment variables at start-up and refuses unknown or invalid ones
(ADR-0026): `TLO_ENV` (`development`, `test`, `production`), `TLO_LOG_LEVEL`,
`TLO_REQUEST_TIMEOUT_S` (default 30), `TLO_MAX_BODY_BYTES` (default 5 MB) and
`TLO_MAX_CONCURRENT_REQUESTS` (default 32), `TLO_DATABASE_URL` (a secret), `TLO_SESSION_TTL_S`
(default 8 h), `TLO_LOGIN_MAX_FAILURES` (default 5) and `TLO_LOGIN_LOCK_S` (default 15 min);
`TLO_API_KEY_RATE_PER_MIN` (default 600 requests per API key and minute, ADR-0052);
for webhooks (ADR-0053) `TLO_WEBHOOK_SIGNING_KEY` (a secret of at least 32 characters; unset:
webhooks are off and their routes answer 503), `TLO_WEBHOOK_TIMEOUT_S` (default 10) and
`TLO_WEBHOOK_ALLOW_HTTP` (default false; for a local receiver in development, refused in
production);
for single sign-on (ADR-0054) `TLO_OIDC_REDIRECT_URI` (the web app's `/auth/callback` address;
unset: single sign-on is off), `TLO_OIDC_SECRET_KEY` (a secret of at least 32 characters that
encrypts stored client secrets; unset: only public clients), `TLO_OIDC_TIMEOUT_S` (default 5, at
most 12 or half of the request timeout: all requests of one sign-in step share that budget),
`TLO_OIDC_PRIVATE_HOSTS` (default none; comma-separated host names of a self-hosted provider
on the internal network, metadata addresses stay refused), `TLO_OIDC_ALLOW_HTTP` (default false; development only,
refused in production) and, for SAML (ADR-0055), `TLO_SAML_BASE_URL` (the API's public address,
no trailing slash; unset: SAML sign-in is off). The single sign-on integration tests
(`test_oidc_keycloak.py`, `test_saml_keycloak.py`) need a Keycloak container:
`TEST_KEYCLOAK_URL` and `TEST_KEYCLOAK_ADMIN_PASSWORD`, as CI starts it in the `python` job;
without them they are skipped;
for plan computations `TLO_PLAN_WORKERS` (default 2), `TLO_PLAN_MAX_PENDING` (default 8),
`TLO_PLAN_WAIT_S` (default 10, below the web app's 15 s request timeout, or two thirds of a shorter request timeout; a set value must be
below the timeout), `TLO_PLAN_SEARCH_BUDGET_S` (default 30) and `TLO_PLAN_SPLIT_LIMIT_S`
(default 120, the longest time of a split over several vehicles); for AI `TLO_AI_ENABLED`
(default false: forms only), `TLO_AI_TIMEOUT_S` (default 15, below the request timeout) and
`TLO_AI_MAX_CONCURRENT` (default 4); for the top-over lashing mode `TLO_LASHING_MODE` (default
`off`; `pilot` accepts it, see [Web build settings](#web-build-settings)). Logs are JSON lines without bodies, query strings or client addresses.

## Database

PostgreSQL holds the API data (ADR-0027). `make db-up` starts the local container and
`make db-migrate` applies the migrations as the schema owner (`TLO_DATABASE_URL`). The API
itself must log in with its own role, never the owner or a superuser (tenant sessions refuse
it):

```sql
CREATE ROLE tlo_api LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
GRANT tlo_app TO tlo_api;
```

Row-level security then limits every query to the session's tenant, and the audit trail is
written by a trigger.

The audit chain check (`make audit-check`, ADR-0056) logs in with a role of its own that may
read the audit entries of every tenant and nothing else:

```sql
CREATE ROLE tlo_auditor LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
GRANT tlo_audit_reader TO tlo_auditor;
```

```sh
export TLO_AUDIT_DATABASE_URL=postgresql+psycopg://tlo_auditor:...@localhost:5432/tlo
make audit-check                                       # one JSON line per tenant
make audit-check ANCHORS=heads-2026-12-20.jsonl NEW_ANCHORS=heads-2026-12-27.jsonl
```

The second form compares with an earlier run and, only if everything is intact, writes this
run's heads to a new file (never over an existing one). Keep those files in write-once storage
outside the database: they are the anchors of the next runs. Scheduled jobs should call
`uv run python -m tlo_api.db.audit_check` directly, whose exit code is 0 when every chain is
intact, 1 when an entry was changed, removed or inserted, an earlier head is missing or nothing
was readable (`status` and `first_broken_id` say where), 2 for a usage or configuration error
(for example a login with more rights than `tlo_audit_reader`) and 3 for a database error;
`make` turns every failure into its own exit code 2.

The database tests need a disposable database whose login owns it (they create their own API
login), for example:

```sh
docker run -d --name tlo-test-pg -e POSTGRES_USER=tlo -e POSTGRES_DB=tlo_test \
  -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55432:5432 postgres:17-bookworm
export TEST_DATABASE_URL=postgresql+psycopg://tlo@127.0.0.1:55432/tlo_test
make test-py
```

Without `TEST_DATABASE_URL` they are skipped locally; CI runs them against a PostgreSQL
service and fails if they cannot run.

## Accounts

`python -m tlo_api.auth.admin create-tenant "<name>" --admin-login <login>` creates a tenant and
its first administrator as the schema owner (`ADMIN_DATABASE_URL`; the password comes from
`ADMIN_PASSWORD` or a prompt). It prints the tenant identifier, which signing in needs
(`POST /v1/auth/login`). Administrators create further accounts with `POST /v1/users`. Every
route requires a role (ADR-0028).

Machine clients use API keys (`/v1/api-keys`, ADR-0051). A new route is closed to keys unless
its `Requires(...)` declares a `scope`; give it one only when machine clients need it, then
update `SCOPE_MAP` in `services/api/tests/test_api_keys.py`, which pins the routes open to keys.
Copying a module's `Reader` or `Writer` alias opens the route to keys of that resource.

The public v1 contract (ADR-0052) adds four rules for new routes:

- **Lists** take `limit`, `cursor` and the deprecated `offset` from `tlo_api.paging`, ask the
  repository for `limit + 1` records after the cursor's `(name, id)`, and return
  `page(...)`, which sets the `Link` and `Deprecation` headers.
- **POST routes that create or change records** declare `Requires(..., idempotent=True)`
  (the module's `Creator` alias) and are added to `IDEMPOTENT` in
  `services/api/tests/test_public_contract.py`. Never for routes whose answers hold secrets
  or whose bodies hold credentials; computations that store nothing stay without it.
- **The web app** calls the API only through the typed client (`api.GET("/v1/...")`).
  `tools/api/web_contract.py` (run by the tools tests) fails when it calls a route the
  committed schema lacks, or one API keys cannot reach without a reason in `NOT_FOR_KEYS`.
- **Events for webhooks** are written with `tlo_api.webhooks.events.emit(session, ...)` inside
  the session of the change (transactional outbox, ADR-0053). A new event type is added to
  `EventType`, to `WEBHOOK_EVENTS`, to the check constraint (`cardinality(events) BETWEEN 1
  AND n`) in a migration and to `NewSubscription.events` (`max_length`); its `data` holds
  identifiers and states only, never a person or a per-worker time (IA-01).
- **Changes inside v1 are additive only**; anything else needs `/v2` and a deprecation
  (`deprecated=True` on the parameter or route, then the `Deprecation` header).

Fleet and articles (`/v1/vehicles`, `/v1/articles`, `/v1/catalogue`): planners, dock
managers, QHSE, data managers and administrators read; data managers and administrators write.
A role on one site reaches that site's vehicles; vehicles for every site and articles need the
role on every site. Archived records leave the lists (so planning never picks them) and stay
readable by identifier.

## Load lists and import

`POST /v1/load-lists/import` takes a CSV (`text/csv`) or `.xlsx` body; the first row names the
columns (`designation` required; English, German or French names). Typed lines go to
`POST /v1/load-lists/complete`; both give the same result: weights estimated and flagged, lines
without dimensions excluded, data-quality findings. Saving is a separate `POST /v1/load-lists`.
`GET /v1/items` lists common objects with typical (estimated) sizes. Optional columns
`stop_sequence`, `dimensions_source` and `mass_source` keep the unloading order and where values
come from; `GET /v1/load-lists/{id}/export.csv` writes the same format and answers 409 for a
list it cannot carry without loss (ADR-0029).

## Plans

`POST /v1/plans` computes a plan for a stored load list in a fleet vehicle; the independent
validator re-checks it before it is stored and answered as `validated`, `incomplete` (the
validator accepts it but a mandatory unit is left out) or `refused` (never shown as valid). The
answer's `figures` hold the units, mass, share of space and the axle loads with their limits, as the
validator judged them (ADR-0037). A
computation longer than `TLO_PLAN_WAIT_S` answers 202 with a job to poll at
`GET /v1/plan-jobs/{id}` (by the account that started it). After the list changed,
`POST /v1/plans/{id}/recompute` keeps what still holds (`incremental`) or computes anew
(`full`), always in the current fleet data of the vehicle. `suggestions`, `items`, `what-fits` and
`minimal-changes` under a plan, and `POST /v1/rental`, show only what the validator accepted
(ADR-0030). Tests inject a faulty engine with `create_app(planner=...)`.

`GET /v1/plans/{id}/document.pdf?language=en|de|fr` prints a plan (DO-01, ADR-0032): two views,
the loading steps with position, orientation and support, the securing hints, the estimated
data and the decision-support notice on every page. The validator checks the plan first; a
refused plan gives 409, never a document. The same plan always gives the same bytes. To add a
text, add its key in all three languages in `tlo_api.documents.texts` (a test compares them).

## Web app

`apps/web` is React 19 + TypeScript (strict) on Vite (ADR-0034):

| Concern | Tool | Where |
| --- | --- | --- |
| Styles | Tailwind CSS 4 with design tokens | `src/styles/tokens.css` (the only place for colours, radius, shadows, motion), mapped in `src/styles/index.css` |
| Components | shadcn/ui pattern (Radix, class-variance-authority), documented in Storybook (ADR-0035) | `src/components/ui/` |
| Routing | React Router | `src/app/routes.tsx` (one table for the app and the tests) |
| Server state | TanStack Query | `src/app/AppProviders.tsx` |
| Shell | Top bar, plan workspace, command palette (ADR-0037) | `src/app/` |
| Session | Sign-in, token in memory, sign-out (ADR-0038) | `src/stores/session.ts`, `src/app/SessionGate.tsx`, `src/app/SignIn.tsx` |
| Fleet, articles, load lists | Pages, forms and the models they edit | `src/features/fleet/`, `src/features/articles/`, `src/features/lists/` |
| Forms | Zod 4 schemas, `useForm`, form fields | `src/lib/fields.ts`, `src/lib/useForm.ts`, `src/components/form.tsx` |
| Plan screens | Reading model, load list, details, drawings | `src/features/plan/` |
| 3D scene | react-three-fiber, loaded when a plan is opened (ADR-0039) | `src/features/plan/scene/` |
| Loading steps | Playback reducer, keys, instruction card from the server's `instructions` (ADR-0040) | `src/features/plan/playback.ts`, `steps.ts`, `StepPlayer.tsx` |
| Overlays and colour modes | Axle loads and centre of gravity per step, colour modes with legends (ADR-0041) | `src/features/plan/colour-modes.ts`, `ColourLegend.tsx`, `scene/CentreOfGravity.tsx` |
| Control view | Unit list with filters, unit card, selection marks, slice, what is left (ADR-0042) | `src/features/plan/control.ts`, `UnitList.tsx`, `PlanDetails.tsx` |
| Free space | Ranked free spaces, gaps to fill, one more item at a checked place (ADR-0043) | `src/features/plan/fill.ts`, `FreeSpacePanel.tsx`, `scene/Volumes.tsx` |
| Dock mode | One step at a time for the loading bay tablet, 64 px buttons, `/plans/{id}/dock` (ADR-0044) | `src/features/plan/DockPage.tsx`, `StepPlayer.tsx` (`size="dock"`) |
| Rental flow | Which van takes my things, on a phone: list, vehicles, answer at `/rent`; plain steps at `/rent/plans/{id}` (ADR-0045) | `src/features/rental/`, `DockPage.tsx` (`mode="rental"`) |
| Offline and install | Service worker caching the app's own files (never the API), manifest and icons, "No network" badge (ADR-0046) | `src/pwa/`, `pwa/plugin.ts`, `public/manifest.webmanifest`, `src/app/online.ts` |
| UI state | Zustand (preferences: language, units, theme; workspace panels) | `src/stores/` |
| API | `openapi-fetch` with types generated from `docs/api/openapi.json` | `src/api/` |
| Languages | i18next, English, German and French | `src/i18n/locales/*.json` |

- **Design system:** `make storybook` shows every token and component on port 6006, with a light
  and dark switch in the toolbar. Colours come from tokens only (`bg-surface`, `var(--danger)`);
  the lint rule `tlo/no-raw-colour` rejects any other colour.
- **Add a component:** create it in `src/components/ui/` with its texts as props, and a story for
  each state (normal, error, disabled, loading). `make storybook-test` (part of `make check-web`)
  checks every story with axe in both themes and measures its touch targets (ER-01); a component
  without a story fails the unit tests.
- **Add a text:** add the key to `en.json`, `de.json` and `fr.json`. `t()` keys are typed against
  English, so an unknown key fails `pnpm typecheck`. `src/i18n/i18n.test.ts` fails when a
  language misses a key, adds one or changes a `{{placeholder}}`.
- **Add a command or shortcut:** call `useCommands` with a memoised list in the page that offers it
  (`src/app/commands.tsx`). It appears in the palette (Ctrl+K) while the page is open. A shortcut
  always needs Ctrl or Cmd.
- **Plan figures:** show `figures` of the plan answer. Never compute an axle load in the browser.
- **Change the 3D scene:** stay in the coordinates of the plan (cm, x to the doors, z up); the outermost
  group turns them for three.js. `vehicle-parts.ts` says what a vehicle consists of and has no
  three.js in it. Goods with the same surface must stay one draw call. Pass geometry and material of an
  instanced mesh as props, never in `args`: new `args` replace the mesh and lose its places. Colours are
  the `--scene-*` tokens. Whatever throws a shadow belongs in the list of `StillShadows`. Afterwards
  measure with `pnpm bench:scene` on a computer with a graphics card and update the
  [benchmark](reports/3d-scene-benchmark.md).
- **Change the loading steps:** what a step says about support, voids and findings comes from
  `instructions` in the plan answer (`services/api/src/tlo_api/instructions.py`, shared with the PDF).
  Never work it out in the browser. A new key for the playback goes into `keyAction`, which leaves
  keys to fields, dialogs and controls that use them. The motion must end exactly at the plan's
  position (`arrivalShift`).
- **Add a colour mode:** add it to `COLOUR_MODES` in `colour-modes.ts` with a class for every unit.
  Each class needs a colour token, an icon and a text in every language. A mode that shows a
  physical figure takes it from the plan answer (`load`, `capacity` of a step, from
  `tlo_validator.axles.loading_progress` and `tlo_validator.loads.load_capacities`), never from the
  browser (ADR-0041).
- **Add a filter to the control view:** extend `ControlFilter` and `matches` in `control.ts`,
  then add its control to `UnitList.tsx` and a sentence to `view.filtered` if it needs one. The
  picture fades what the filters leave out through `marksOf`; never hide a unit silently. A
  figure of the card (supports, neighbours, loads) comes from the plan answer, never from the
  browser (ADR-0042).
- **Change the fill fixtures:** `tools/web/plan_fixture.py` writes `plan.json` and `fill.json`
  (free spaces, checked places, the plan with one more piece) with the real engine and validator;
  run it, then format the fixtures. `services/api/tests/test_figures.py` fails when they are out
  of date. Never edit a fixture by hand (ADR-0043).
- **Add a form:** keep the text the user types (`NumberValue` for numbers) and let a Zod schema turn it
  into cm and kg when the form is sent (`src/lib/fields.ts`). Error messages are codes under
  `form.error`. Carry along what the form does not show. Use `useUnsavedGuard`, so that nobody leaves
  unsaved entries by accident. Read the record with `useRecord` (`src/api/useLoaded.ts`): a refresh in
  the background then never replaces what the user is typing. Import Zod from `src/lib/zod.ts`, which
  works under the content security policy; the linter rejects the direct import.
- **Words for private users (LO-06):** the rental flow never shows a term of the trade. Add new
  words to `JARGON` in `src/features/rental/rental.ts`; the tests read every rental text in the
  three languages and every screen of the flow for them.
- **Who may do what:** `may()` in `src/lib/permissions.ts` hides what the API would refuse. Keep its
  role lists like those of the API.
- **Test data:** `src/test/fixtures/plan.json` is a real plan answer, `master-data.json` holds answers
  about vehicles, articles, lists and sample files. After a change of these API formats run
  `uv run python tools/web/plan_fixture.py`, `uv run python tools/web/master_data_fixture.py`,
  `uv run python tools/web/rental_fixture.py` (`rental.json`: a removal, three rental vehicles, the
  answer and the stored plan) and `make format`; a test fails when a file is out of date. Whole screens in every state are in Storybook under "Screens".
- **Service worker (NF-04, ADR-0046):** only the production build has one (`pnpm build`, then
  `pnpm preview`); `pnpm dev` runs without it. It must never answer for `/api/`: change the rules in
  `src/pwa/policy.ts` with their tests, not in the worker. The worker has its own TypeScript program
  (`tsconfig.sw.json`, worker types instead of the DOM). Playwright blocks it except in
  `e2e/offline.spec.ts`. The icons are drawn by `uv run python tools/web/pwa_icons.py`.
- **Units (ER-03):** keep cm and kg everywhere; format for display with `formatLength` and
  `formatMass` in `src/lib/units.ts`, which follow the user's metric or imperial choice.
- **API changes:** `make api-docs` regenerates the OpenAPI document and
  `apps/web/src/api/schema.d.ts`. `make check-web` (CI) fails when the generated types are out of
  date (`pnpm --filter @tlo/web api:check`).
- **Development:** `make dev-web` serves the app on port 5173 and passes `/api` to the API on
  port 8000. Signing in needs an account, see [Accounts](#accounts). Without the API the app shows
  "server unavailable" and keeps working.

## Conventions

- **Units:** lengths in cm (float), masses in kg, forces in N internally; convert only at the
  boundary; name the unit when ambiguous (`height_cm`).
- **Coordinates:** x from the headboard toward the doors, y from the left wall in driving
  direction, z from the floor.
- **Purity:** engine and validator are pure functions: no I/O, no global state, randomness only
  through an injected, seeded RNG.
- **Errors:** explicit exception types, never a bare `except`, never swallowed.
- **Docstrings:** Google style in Python, TSDoc in TypeScript, on every public symbol, with
  units, errors and requirement IDs. The linters fail without them.
- **Comments:** explain why; every non-trivial formula cites its source and requirement ID.
- **Language:** English in code, comments, docs and commits; the UI is translated (fr, de, en).
- **Bugs:** write the failing test first.

## How to add a loading rule

A loading rule is a safety rule, so it is added with more care than ordinary code:

1. **Find the requirement** in the [requirements index](requirements.md) and its full text in
   the [specification](SPECIFICATION_FR.md) (e.g. `EM-03`). If it is missing or ambiguous, ask
   the owner or open a *Requirement* issue first.
2. **Check the logic** against the specification and its sources (VDI 2700, EN 12195-1, ADR,
   packaging strength) and write down the formula with its source.
3. **Record an [ADR](adr/index.md)** in `docs/adr/` if the rule changes a public interface or an existing safety
   rule.
4. **Write the tests first**, marked with `@pytest.mark.req("EM-03")`: property-based tests with
   Hypothesis for the invariant, plus examples at the limits.
5. **Implement the rule twice, independently:** in `packages/engine` (so plans respect it) and in
   `packages/validator` (so every plan is re-checked). The validator must not reuse engine code;
   only the models of `packages/domain` are shared.
   A validator check of axle loads or weights goes into `_check_state` in
   `tlo_validator/axles.py`: the load distribution plan (ADR-0033) runs the same function, so
   its curve follows the new rule without further code. A rule that is not linear in the
   payload needs a conservative linear form for the curve (see the coupling cap in ADR-0033).
6. **Explain refusals:** an item the rule blocks gets a precise reason that names the rule.
7. **Add or update a golden scenario** in `tests/scenarios/` and document the rule in
   [algorithms](algorithms.md).

## Requirements index

`docs/requirements/requirements.yaml` gives every requirement of the French specification a
short English title, its MoSCoW priority and the plan phase that delivers it;
`make requirements` renders it to [requirements.md](requirements.md). Tests fail when the three
sources disagree, so:

- when the **specification** gains, loses or re-prioritises a requirement, update the index;
- when a **plan step** starts or stops referencing a requirement, update its `phase` (the first
  phase from 1 to 3 whose steps reference it; phase 0 steps only prepare and do not count);
- then run `make requirements` and commit the YAML and the page together.

OP and NF requirements have a measurable target instead of a priority in the specification;
their priority is derived and the reason is recorded in `priority_basis`.

## Project agents

Specialised reviewer and helper agents are defined in `.claude/agents/`. Each has a focused
prompt and the minimum tools; the four reviewers can only read files.

| Agent | Role | Tools |
| --- | --- | --- |
| `architect` | Designs structural changes, drafts ADRs | read, write in `docs/` |
| `domain-expert` | Checks every loading rule against the specification and standards | read-only |
| `test-engineer` | Designs and writes property-based, golden and end-to-end tests | read, write, run |
| `code-reviewer` | Reviews every pull request before merge | read-only |
| `security-reviewer` | Reviews security- and privacy-relevant changes against the threat model | read-only |
| `docs-writer` | Keeps README, docs and user guides accurate | read, write, run `make docs` |
| `ui-designer` | Reviews every UI change against the design standard | read-only |

Their findings are fixed or answered in the pull request before merging.

## Git workflow

- One plan step = one branch `feat/<step-id>-<slug>` (or `fix/…`, `docs/…`, `chore/…`) = one pull
  request. Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/) in
  English.
- The repository owner is the only author. Commit hooks and the CI `authorship` job reject any
  other identity, co-author trailers and AI attribution (see `CLAUDE.md`, section 6.0).
- Pull requests are merged with **squash** only; the branch is deleted after the merge.

## Branch protection of `main`

`main` cannot be changed except through a pull request whose checks are green. The rules apply to
administrators too, so nobody can bypass them by accident.

| Rule | Setting |
| --- | --- |
| Pull request required before merging | yes (0 approvals: single-owner project) |
| Required status checks | `python`, `web`, `docker`, `authorship` (`ci.yml`); `dependency review`, `gitleaks` (`security.yml`); `docs` (`docs.yml`) |
| Branch must be up to date with `main` before merging | yes |
| Conversations must be resolved | yes |
| Linear history | yes (squash merges only; merge commits and rebase merges disabled) |
| Force pushes | forbidden |
| Deletion of `main` | forbidden |
| Applies to administrators | yes |

A direct `git push origin HEAD:main` is rejected with
`GH006: Protected branch update failed`.

### Inspect or re-apply the rules

```sh
# Show the current protection
gh api repos/danezi/truck-loading-optimizer/branches/main/protection

# Re-apply it (body as in the table above)
gh api -X PUT repos/danezi/truck-loading-optimizer/branches/main/protection --input protection.json
```

`protection.json`:

```json
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["python", "web", "docker", "authorship", "dependency review", "gitleaks", "docs"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": { "required_approving_review_count": 0 },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
```

Without the GitHub CLI: *Settings → Branches → Add branch protection rule* for `main`, with the
same options. When a CI job is renamed or added, update the required checks in the same pull
request.

CodeQL (`security.yml`) runs on every pull request too but is advisory: its findings appear under
*Security → Code scanning*.

## Releases

Releases are created by the owner on their own machine, never by a bot (CLAUDE.md, section 6.0).
Because `main` is protected, a release takes two steps. Versions follow
[Semantic Versioning](https://semver.org/) and tags are `vX.Y.Z`.

```sh
make release-dry VERSION=0.1.0      # 1. preview the changelog section, changes nothing
make release-prepare VERSION=0.1.0  # 2. branch chore/release-v0.1.0 + CHANGELOG.md + pull request
#    ... merge that pull request when CI is green, then on main:
git switch main && git pull
make release VERSION=0.1.0          # 3. annotated tag v0.1.0 + GitHub release
```

- `CHANGELOG.md` is generated by [git-cliff](https://git-cliff.org/) (`cliff.toml`) from the
  Conventional Commit subjects on `main` (the squash-merged pull request titles).
- `release-prepare` and `release` refuse to run unless the current branch is `main`, the working
  tree is clean, local `main` equals `origin/main` and the tag does not exist yet. `release` also
  refuses when `CHANGELOG.md` has no section for the version.
- Pushing the tag starts `.github/workflows/release.yml`. It checks that the tag is annotated and
  on `main`, then builds the API image and pushes it to
  `ghcr.io/danezi/truck-loading-optimizer/api` with the tags `X.Y.Z` and `sha-<commit>`, plus
  provenance and SBOM attestations. The workflow has read-only access to the repository; it never
  commits.
- The release commands push with your normal git credentials. If `git push` asks for a password
  or SSH key, run `gh auth setup-git` once.

## Documentation site

The site is built with [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) from
`mkdocs.yml` and the pages under `docs/`.

- `make docs` builds it in **strict** mode: a broken link, a missing anchor, a page missing from
  the navigation or any other warning fails the build. CI runs the same build
  (`.github/workflows/docs.yml`, required check `docs`) on every pull request.
- Every push to `main` publishes the site to GitHub Pages:
  <https://danezi.github.io/truck-loading-optimizer/>. Publishing is switched on by the
  repository variable `DOCS_PAGES=true` (Pages source: GitHub Actions); remove the variable to
  stop it.
- `make docs-serve` previews it with live reload on `http://127.0.0.1:8001`.
- A new page must be added to `nav` in `mkdocs.yml`. Link to files outside `docs/` with their
  full GitHub URL.
- Privacy: the theme uses system fonts, and the privacy plugin downloads external assets
  (Mermaid) at build time so readers' browsers contact no third party. The build therefore needs
  network access the first time; the downloads are cached in `.cache/`.
- **Known end of support:** Material for MkDocs receives critical fixes until 2027-05-05. Its
  successor, [Zensical](https://zensical.org/), is built by the same team and reads the same
  `mkdocs.yml`. The migration is planned before that date
  ([ADR-0007](adr/0007-documentation-site.md)).
