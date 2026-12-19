# Threat model

This is the first threat model of TLO (plan step P0.15). It covers the target architecture of
the [architecture page](architecture.md), not only the code that exists today, so that the
mitigations are built into the plan steps from the start. It is reviewed at every phase gate and
whenever an ADR changes the architecture.

!!! note "Safety is part of security"
    For TLO, the worst outcome is not a data leak but a load plan shown as valid that violates a
    hard constraint: it can overload an axle, crush goods or put dangerous goods next to food.
    Threats to the integrity of plans therefore get the highest priority.

## Method

[STRIDE](https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats)
per element of the data flow diagram: **S**poofing, **T**ampering, **R**epudiation,
**I**nformation disclosure, **D**enial of service, **E**levation of privilege. Every threat has a
mitigation with its status, or an accepted risk with its reason. Every mitigation references a
requirement ID of the [requirements index](requirements.md) or a plan step that delivers it; a
test checks that these references exist.

## Data flow and trust boundaries

```mermaid
flowchart LR
    subgraph client [Untrusted: user devices]
        web[Web app / PWA<br/>browser, tablet, phone]
    end
    subgraph partners [Semi-trusted: customer and partner systems]
        erp[ERP / WMS / TMS / EDI]
        files[CSV / Excel files]
    end
    subgraph external [External services]
        ai[AI providers<br/>vision, language model]
        idp[Identity provider<br/>SSO]
    end
    subgraph trusted [Trusted: TLO server, EU hosting]
        api[API<br/>authentication, validation]
        engine[Engine]
        validator[Validator]
        db[(PostgreSQL)]
    end
    subgraph build [Build and delivery]
        ci[GitHub, CI, registry]
    end

    web -- "HTTPS, session" --> api
    files -- "upload" --> api
    erp -- "API token, webhooks" --> api
    api -- "data proposals only" --> ai
    idp -- "SAML / OIDC" --> api
    api --> engine
    api --> validator
    api --> db
    ci -- "signed image" --> trusted
```

Every arrow that crosses a boundary is an entry point: input is validated at the boundary
(Pydantic, Zod) and nothing from outside the trusted zone is trusted, including the web app.

## Assets

| Asset | Why it matters |
| --- | --- |
| Integrity of load plans and rule sets | A wrong plan can cause accidents, damage and fines |
| Customer data (articles, orders, fleets, plans) | Business secrets; isolated per customer |
| Personal data (accounts, signatures, logs, photos) | GDPR; kept to a minimum |
| Availability at the loading dock | Trucks wait when plans are unavailable |
| Source code, build pipeline, release images | A compromise reaches every customer |

## Threats and mitigations

Status: **in place** (implemented and checked today), **planned** (delivered by the referenced
plan step), **accepted** (risk accepted, reason given).

| ID | STRIDE | Element | Threat | Mitigation | References | Status |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | S | API | An attacker uses stolen or guessed credentials to act as a user. | Authentication with a proven library, hashed passwords, short-lived sessions, lockout; single sign-on with the customer's identity provider and its MFA. Since P1.27: scrypt (standard library) password hashes, identical refusals (the hash is paid for unknown accounts too), lockout counted under a row lock, concurrent-login cap and per-tenant attempt rate, 8-hour revocable tokens stored as SHA-256 (ADR-0028). Residual: password spraying across accounts is bounded only by the per-tenant rate until the reverse proxy adds per-client limits; someone who knows a login can lock that account on purpose; a reload, a closed tab or a sign-out without a connection leaves the session on the server until it ends by itself (8 hours at most), though its token is gone (ADR-0038). Since P1.38 the app ends a session it cannot use and repeats a sign-out once. Open: MFA and SSO (P2.03). | SE-02, IN-10, P1.27, P2.03 | planned |
| T02 | S | Integrations | A forged connector or webhook call injects orders or reads plans. | Per-customer API tokens with scopes, signed webhooks, TLS only. | IN-01, P2.01, P2.02 | planned |
| T03 | S | Repository | A commit with a foreign identity or an AI co-author lands on main. | Authorship check in the commit hook and in CI, protected main with required checks. | SE-03, P0.07, P0.08 | in place |
| T04 | T | Engine, validator | A plan that violates a hard constraint is shown as valid (engine bug or plan altered in the client). | The server re-checks every plan with the independent validator before returning or storing it; plans from the client are never trusted. | OP-07, QL-02, P1.30 | planned |
| T05 | T | Rule sets | Someone lowers a safety factor or edits a rule set to make a plan pass. | Versioned and dated rule sets, changes restricted by role and recorded in the audit trail, lower bounds on safety parameters. | RG-02, EM-02, SE-02, P1.06, P1.26 | planned |
| T06 | T | Supply chain | A malicious dependency or GitHub Action injects code. | Lock files, actions pinned to commit SHAs, dependency review, CodeQL, SBOM, Dependabot alerts; licence allow-list for new dependencies; install scripts of web dependencies blocked (`allowBuilds`); Storybook is development-only, bound to loopback and never deployed. `Zlib` is on the list since P1.39 (ADR-0039). | SE-03, P0.07, P0.09 | in place |
| T07 | T | Network, database | Data is modified in transit or directly in the database. | TLS 1.2+ everywhere, encryption at rest, least-privilege database user, no direct database access from outside. | SE-01, P2.09 | planned |
| T08 | T | File import | A spreadsheet carries formulas that run when exported data is opened (CSV injection), or malformed rows corrupt data. | Cells parsed as data only, strict schema validation with error report per row, formula prefixes neutralised on export. Since P1.29: every cell validated by the domain model, errors per row and column, a file with any error imports nothing; on export an apostrophe goes before every `= + - @`, tab or CR that starts the text or follows a separator or line break (a spreadsheet may split cells on another separator than the file), checked by a property test; a list the format cannot carry is refused, not exported with data lost (ADR-0029). | SA-02, IN-06, P1.29 | planned |
| T09 | R | Plans | A user denies having changed or approved a plan after damage or an accident. | Append-only audit trail of every change with user, time and reason; signatures of driver and dock supervisor. Since P1.26: a `SECURITY DEFINER` trigger writes one entry per changed row with actor and time (the API role cannot insert entries), hash-chained per tenant with length-prefixed fields, only in READ COMMITTED; update, delete and truncate are refused for every role. Open: anchoring each tenant's chain head outside the database (operations steps). | SE-02, DO-05, DO-04, P1.26, P2.07 | planned |
| T10 | R | Releases | Nobody can prove which source code a running image comes from. | Annotated tags created by the owner, provenance and SBOM attestations on every release image. | QL-03, P0.10 | in place |
| T11 | I | API, database | One customer sees another customer's data. | Tenant ID on every record and query, row-level security, tests that cross-tenant access fails. Since P1.26: the API logs in with its own role (member of `tlo_app`: not the owner, no superuser, no `BYPASSRLS`; tenant sessions refuse any other login); PostgreSQL row-level security forced and failing closed; composite foreign keys keep references inside the tenant; a tenant filter in every repository query. Residual: code inside a session could call `set_config` to switch tenant; the repository filter still reaches no data, and raw SQL stays inside `tlo_api.db`. | SE-05, P1.26, P2.09 | planned |
| T12 | I | Vision | Photos identify people (faces, licence plates). | Photos only for goods; automatic blurring of faces and plates; minimal retention. | PD-02, P2.05 | planned |
| T13 | I | Logs, accounts | More personal data is collected or logged than needed, or kept too long. | Data minimisation, no individual worker metrics, no personal data in logs, configurable retention. In place since P1.25: API and server logs carry no body, query string, client address, header value or exception message (uvicorn access log off, ADR-0026). Since P1.27: accounts hold a login identifier only; logs name accounts by UUID; password and token hashes and login identifiers never reach the audit trail; failed logins are not audited (no audit flooding). Since P1.38: registration numbers and the free texts of load lists are in the privacy inventory, and the forms ask for no private names or addresses. | PD-01, PD-03, IA-01, P1.25, P1.27, P2.09 | planned |
| T14 | I | AI ports | Customer or personal data is sent to an external AI provider. | AI behind ports that send only the data needed (goods descriptions, item photos), EU providers under a data processing agreement, AI can be switched off. Since P1.31: ports receive only the sentence and language, or the image, never tenant, user, site or stored records; AI is off by default (`TLO_AI_ENABLED`) and needs an adapter (ADR-0031). The sentence is still user text that may hold personal data: P2.04 adds a hint not to type personal data and a provider clause without retention or training. | IA-03, AS-06, PD-01, P1.31, P2.04 | planned |
| T15 | I | Repository | A secret (token, password) is committed and leaked. | gitleaks in pre-commit and CI, `.env` never committed, secrets only in GitHub secrets or the hosting vault. | SE-03, P0.06, P0.09 | in place |
| T16 | I | Shared links | A shared plan link is guessed or forwarded and exposes customer data. | Unguessable, expiring, read-only links without personal data; owner can revoke them. | LO-07, P2.07 | planned |
| T17 | D | Engine | A huge or adversarial load list exhausts CPU or memory. | Limits on items and values at the boundary, iteration and time budgets, per-request timeout, rate limiting. In place since P1.25: field and unit limits, body limit counted while reading (chunked bodies too), concurrency cap with 503, per-request timeout (cancels async work; a synchronous endpoint's thread ends first). Since P1.28: list routes are paginated (at most 500 records) and lists inside requests are bounded (at most 8 supports); the sites too since P1.38. Since P1.29: the load-list listing counts lines and units in SQL and never loads the stored lists. Since P1.30: plan computations run on a fixed pool of worker threads (`TLO_PLAN_WORKERS`) with at most `TLO_PLAN_MAX_PENDING` jobs and a quarter of them per tenant (503 beyond), the search has a time budget, requests wait at most `TLO_PLAN_WAIT_S` and then answer 202 with a job (ADR-0030); results answered in time are forgotten, others kept 15 minutes and at most 64; plan reads (which re-validate) and fill routes run on the same pool, database reads off the event loop; a constructive build cannot be interrupted, so the pool size bounds the CPU used. Residual: one tenant can still take a quarter of the pool. Open: per-client rate limiting (needs identities, P1.27, or the reverse proxy) and engine time budgets on the API (P1.30). Since P1.31: AI calls are bounded by `TLO_AI_MAX_CONCURRENT` on their own threads; P2.04 adds a rate limit per account and a quota per tenant against provider cost. Since P1.32: PDF documents render on the same worker pool and tenant quota; a document not ready in time answers 503 and its job is dropped when it ends (never kept for polling); a request that is cancelled (timeout, client gone) leaves its job counted against the quotas until it ends. Residual: retries do not share an identical running document job, and a plan too large to render within the wait cannot be printed. Since P1.39 the browser is affected too: the 3D scene draws goods with the same surface in one call, gives up effects on slow devices and can be replaced by the drawing; a vehicle has at most 20 openings and 100 zones. Residual: 500 units are measured, the limit of 10,000 is not. Since P1.43: `GET /plans/{id}/free-spaces` (read right) runs on the same worker pool and tenant quota as the other plan routes (`_answer`: a 202 job is readable only by its starter and counts against the quota), and answers at most 30 spaces; measured 0.06 s for 50 units. Residual: the free-space route with 500 units is to be measured before the Phase 1 gate. | OP-01, OP-02, P1.25, P1.27, P1.30, P1.43 | planned |
| T18 | D | File import | An oversized or malicious file (zip bomb, millions of rows) blocks the service. | File size and row limits, streaming parser, rejection before processing. Since P1.29: 2 MB, 2,000 lines, 30 columns, 1,000 characters per cell; `.xlsx` expansion and part count checked before opening, XML via defusedxml; the expansion check uses the declared sizes, which Python's zipfile enforces while reading; parsing off the event loop; fuzzed by property tests. | IN-06, P1.29 | planned |
| T19 | D | AI ports | An AI provider is down or slow and blocks users. | Timeouts on every external call; degraded mode where every action works through forms. Since P1.31: port calls run on threads of their own (never the pool of the form routes) with `TLO_AI_TIMEOUT_S` below the request timeout; at most `TLO_AI_MAX_CONCURRENT` at once, a timed-out call keeping its slot until the provider returns, further calls refused at once; a refusal, error, full guard or timeout answers 503 `ai_unavailable`, only its kind logged; tests run the whole workflow with AI off and with AI failing (ADR-0031). Residual: a hung provider holds the AI slots (not the forms) until it returns; adapters set their own network timeouts. | AS-06, P1.31 | planned |
| T20 | D | Hosting | An outage or data loss stops loading at the dock. | Availability target, backups with tested restore (RPO 1 h, RTO 4 h), offline mode at the dock. Since P1.34 the web app keeps working and says so when the server does not answer (no offline data yet). | NF-01, NF-06, NF-04, P1.34, P1.46, P2.09 | planned |
| T21 | E | API | A user acts on data of another site, customer or role (broken access control). | Deny by default, role and tenant checks on every endpoint, tests per role. Since P1.27: every route declares its roles or is listed as public, checked by a test that walks every route and fails on unknown route types; account management needs a tenant-wide administrator, so a site administrator cannot escalate. Since P1.28: fleet and article routes check the site of each record; lists filter by site in SQL; records for every site and articles need the role on every site; a record the caller cannot read answers 404. Since P1.29, accepted for now: load lists belong to the tenant, so a role on any site reaches every list (ADR-0029); site scoping follows in Phase 2. Since P1.30: plans are reached through their vehicle's site (404 when unreadable, 403 when readable but not changeable), jobs only by the account that started them; fill routes need the right to change the plan; proposals in a larger vehicle are matched to the fleet vehicle by its data, not its name. Since P1.31: `GET /v1/ai/status` (all roles) and `POST /v1/assistant/messages` (planner, data manager, administrator) are covered by the route-walk test. | SE-02, SE-05, P1.27 | planned |
| T22 | E | Assistant | Prompt injection makes the language model call functions the user may not use, or decide a plan. | Function calls on a strict schema, each one authorised and validated by the server and confirmed by the user; the AI never computes or approves a plan. Since P1.31: the function schema is closed (unknown functions, fields and types refused; names the model invented are replaced in refusals, so injected text never comes back as system text); the assistant can set but never remove "nothing on top" or "this side up"; values it gives are marked as AI estimates; the route only proposes actions with `requires_confirmation` and applies nothing; model text (message, questions, text arguments) is shown as plain text marked as AI output (ADR-0031). | AS-02, IA-03, P2.04 | planned |
| T23 | E | CI/CD | A compromised workflow uses a write token to change the repository or publish images. | Read-only default permissions, write scopes only where needed (pages, packages), no commits by CI, releases started by the owner. | SE-03, P0.07, P0.10 | in place |
| T24 | I | Documentation site | Very old browsers fetch a compatibility script from a third-party CDN. | Accepted: only browsers without ResizeObserver load it, and the site holds no personal or customer data. | PD-01, P0.12 | accepted |
| T25 | T | Loading at the dock | The plan is executed differently from what it says (wrong item, wrong place). | Accepted for Phase 1: the plan is decision support that a trained person validates; scan validation and the field check mode reduce it in Phase 2. | AR-07, SI-07, CF-07, P2.07 | accepted |
| T26 | I | API | The interactive documentation and the schema expose the API surface in production. | Served only outside production (`TLO_ENV=production` turns off `/docs`, `/redoc`, `/openapi.json`); the schema is published with the docs on purpose. | IN-01, P1.25 | planned |
| T27 | T | Database | A migration or administrator account disables triggers, rewrites the audit trail or runs a downgrade in production. | Separate credentials for the migrator and the API; downgrades refused when `TLO_ENV=production`; the audit chain shows partial edits; chain heads anchored outside the database and DDL alerts with the operations steps. | SE-02, DO-05, P1.26 | planned |
| T28 | T | Documents | User text (plan name, designations, stop names) injected into the PDF markup adds an image or file fetch, a link or styles to a printed load plan. | Every user string is converted to the font's character set and XML-escaped before it reaches reportlab's paragraph markup; no raw markup path; reportlab >= 4.2 (after CVE-2023-33733) locked; a test prints such text literally and checks that the PDF has no link or image; layout errors are answered without their message (it quotes customer text). | DO-01, P1.32 | planned |
| T29 | I | Web app | Injected script (XSS) in the web app reads the in-memory session token or changes a plan as it is shown. | React escaping only: translated text (i18next `escapeValue: false` on purpose) and server values reach React text and attributes, never an HTML sink; lint bans `dangerouslySetInnerHTML` (also spread), `innerHTML`, `outerHTML` and `insertAdjacentHTML`; no third-party scripts or fonts; the 3D libraries load nothing at run time (end-to-end test), as long as drei's `Environment` gets neither `preset` nor `files`, and they need no `unsafe-eval`, worker or other host in the policy (ADR-0039); the app itself now has a service worker (ADR-0046), so the deployment's headers add `worker-src 'self'` (no `blob:`), `manifest-src 'self'` and `img-src 'self'` for the icons; `sw.js` is served `Cache-Control: no-cache` with a JavaScript type and its own `Content-Security-Policy: default-src 'self'`; `/index.html` is served unchanged (no per-response nonce in the file: the worker checks its digest) with status 200 and no redirect; `X-Content-Type-Options: nosniff`; no `Service-Worker-Allowed` header anywhere; session token in memory only, never in web storage, forgotten on sign-out and when the server refuses it, and the cache is emptied for another user (ADR-0038); answers of the API are `no-store`; Zod runs without `new Function`, set up in one place that lint enforces; strict Content-Security-Policy and security headers from the production web server (deployment step); the Radix dialog adds a `<style>` element for its scroll lock, so that policy needs a style nonce (`get-nonce`), not `unsafe-inline`. | SE-01, SE-02, P1.34, P1.38 | planned |
| T30 | I | Web app | A device left signed in, or with an ended session, in a loading bay shows a company's data to someone passing by or hands them the session. | Sessions end after 8 hours: the app hides every page at that moment, also when nobody touches the device, and shows nothing of the one before to another user; the entries can be discarded from the sign-in form; API answers are never cached (`no-store`), and the service worker stores only the app's own files, never an API answer (end-to-end test reads the cache; ADR-0046); sign-out is on every screen (ADR-0038). Residual: until the session ends an unlocked device is open to anyone; the device's own screen lock is the operator's measure. Signing out without a network forgets the token on the device, but the server learns it only when the session ends. Code kept on the device by the service worker: T31. Open: a shorter idle time per company (P2.03). | SE-02, PD-01, P1.38, P2.03 | planned |
| T31 | T | Web app | An injected script (T29) writes its own code into the service worker's cache, or a wrong file is cached at installation (a deploy in between, a server that answers an unknown path with the page); cache-first then serves it on every later start, to every user of a shared device, until the next version. | The worker caches only the files listed in `sw.js` with their SHA-256 digests from the build: a file is cached only if its digest matches, the answer is 200 and not redirected, else the installation fails and the previous version stays; a cached file is checked again each time it is served and deleted if it changed; the page is network-first, the cache only its offline copy; `sw.js` is `no-cache` and registered with `updateViaCache: "none"`, so a fixed version reaches every device at its next start; no API answer is ever cached (end-to-end test reads the cache against a list of the app's files); emergency: deploy an `sw.js` that deletes the `tlo-shell-*` caches and unregisters itself, or send `Clear-Site-Data: "cache"` (never `"storage"`, which would also wipe the company number and the preferences); T29's controls stay the main defence. Residual: the previous version's files, kept for a page still open on it, are served as that version checked them at installation. | SE-01, NF-04, P1.46 | planned |

## Review

- Reviewed at every phase gate and when an ADR changes the architecture.
- New entry points (an integration, an AI feature, a file format) add their threats here in the
  same pull request.
- The `security-reviewer` subagent checks pull requests against this model.
