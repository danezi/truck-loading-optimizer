---
status: accepted
date: 2026-12-26
---

# 0052 Public API v1 contract: cursor pages, idempotency keys, rate limits per key, additive changes only

## Context and Problem Statement

Plan step P2.19 freezes the public v1 contract (IN-01). Since P2.18, ERP, WMS and TMS systems
call the API with keys (ADR-0051). Until now the API served one client, the web app. Four
things were still missing for machine clients:

- **Lists** were paged with `limit` and `offset`. An offset skips or repeats records when
  records are added or removed between two pages. A sync job then misses vehicles or plans.
- **Retries** were unsafe. A client that lost the answer to `POST /v1/plans` (timeout, broken
  connection) could not know whether the plan exists. Sending again created a second one.
- **Load** from keys had no limit apart from the global concurrency cap. One faulty
  integration could take every request slot (threat T17).
- **The contract** was implicit. Nothing stopped the web app from using a route that machine
  clients cannot reach, and nothing said which changes v1 still allows.

## Decision Drivers

- Machine clients need the same features as the web app, through the same documented routes.
- No breaking change for the web app or for existing clients during v1.
- A retry must never act twice and must never return another caller's answer.
- Use standards where they exist: RFC 8288 (`Link`), RFC 9745 (`Deprecation`), RFC 8594
  (`Sunset`), the IETF draft `Idempotency-Key` header.
- Stay in the current deployment: one API process, PostgreSQL, no new service.

## Considered Options

1. **Pages:** (a) keep `offset`; (b) a cursor with an envelope `{items, next_cursor}`; (c) a
   cursor in a `Link` header, with the body still a list.
2. **Idempotency:** (a) none, clients deduplicate with their own references; (b) keys held in
   memory; (c) keys and first answers stored in PostgreSQL, per tenant and caller.
3. **Rate limits:** (a) only at the reverse proxy; (b) a token bucket per key in the API
   process; (c) a shared counter in the database or Redis.
4. **Contract check:** (a) review only; (b) a test that compares the web app's typed calls
   with the committed OpenAPI schema.

### Pros and cons of the rejected options

- **1a** keeps the skip-and-repeat problem. **1b** changes every list body: a break for the
  web app and for v1 clients.
- **2a** pushes the problem to every integration. **2b** loses its keys on every restart,
  which is exactly when clients retry.
- **3a** cannot tell keys apart: they all arrive through the same proxy. **3c** costs a write
  on every request and needs a new service.
- **4a** misses gaps: P2.18 opened the routes to keys by hand, and nothing checked them since.

## Decision Outcome

Chosen option: "1c, 2c, 3b and 4b", because together they close the four gaps without a
breaking change and without a new service.

### Pagination (`tlo_api.paging`)

- The five lists (`/v1/sites`, `/v1/vehicles`, `/v1/articles`, `/v1/load-lists`, `/v1/plans`)
  stay ordered by name (articles by reference), then identifier. They take `cursor` and
  answer `Link: </v1/...?limit=..&cursor=...>; rel="next"` when more records follow. The API
  fetches `limit + 1` records to know whether more follow.
- The cursor is base64url JSON `[name, id]`. The query uses a row-value comparison
  `(name, id) > (:name, :id)`, so new or removed records never move the others between two
  pages. The cursor is opaque but not secret: a forged one only moves the start inside the
  caller's own records (row-level security, site filters). An invalid cursor gets 422.
- `offset` keeps working but is deprecated (`deprecated: true` in the schema). An answer to a
  request that uses it carries `Deprecation: @1798243200` (2026-12-26). `cursor` together with
  `offset` gets 422.
- The key list (`/v1/api-keys`, at most 50 active keys) and the small reference lists
  (`/v1/catalogue`, `/v1/items`) are not paged.
- The cursor is at most 1,024 characters: a 120-character name at 4 UTF-8 bytes per
  character fits with room to spare (tested with three- and four-byte characters).

### Idempotency (`tlo_api.idempotency`, migration 0005)

- **Routes.** Only the POST routes that create or change records are idempotent: they declare
  `Requires(..., idempotent=True)` and a test pins the list. These are the vehicle and
  article routes (create, copy, archive), saving a load list, computing, recomputing and
  extending a plan.
  - The account and key routes are never idempotent: their answers hold secrets (a new API
    key) and their bodies credentials (a password). Storing either would break "the key is
    stored only as a hash" (ADR-0051).
  - Computations that store nothing (check, complete, import, rental, suggestions, minimal
    changes, the assistant) are safe to repeat and keep no copies. They ignore the header.
- **The header.** `Idempotency-Key` holds 1 to 255 visible ASCII characters. Any other value,
  or the header sent twice, gets 400 on any POST.
- **The claim.** A pure ASGI middleware reads the body and puts a fingerprint in the request
  state: the SHA-256 of the method, path, query, body type and body, each part
  length-prefixed. The claim happens in `Requires`, after the role and scope check, so a
  replay never bypasses a role or scope that was withdrawn in the meantime. Record-level
  rights (the site of one vehicle) are checked by the route; a replay within the 24 hours
  does not repeat them, but it only returns the caller's own earlier answer.
- **Storage.** Table `idempotency_records` holds one row per tenant, caller (`user:<id>` or
  `key:<id>`) and key. A row keeps:
  - the SHA-256 of the key (the key itself is never stored) and the fingerprint;
  - a claim token, new at every claim, so a late request never settles a newer claim;
  - the status, the `Content-Type`, `Location` and `Content-Disposition` headers, and the
    body of a successful answer.

  The table is under tenant row-level security like the other tenant tables. It is not
  audited: the rows are short-lived copies of answers, not business changes.
- **Outcomes:**

  | Case | Answer |
  | --- | --- |
  | New or expired key | The route runs |
  | Same key, same request, answered | The first answer again, `Idempotent-Replayed: true` |
  | Same key, other request | 422 `idempotency_key_reused` |
  | First request still running | 409 `idempotency_key_in_use`, `Retry-After: 1` |
  | First request ended without a known outcome | 409 `idempotency_outcome_unknown` |
  | First answer larger than 1 MB | 409 `idempotency_result_unavailable` |
  | Caller holds 10,000 live keys | 429, `Retry-After: 3600` |

- **Settling.** When the route ends, the middleware settles the claim in a shielded scope, so
  a timeout cannot skip it:
  - a 2xx answer is stored for 24 hours;
  - a refusal (4xx, or 503 when the plan queue is full) deletes the claim, because the
    request had no effect: the idempotent routes raise every refusal before their change is
    committed, and the tenant session rolls back on any error;
  - anything else (500, a timeout, an exception) marks the outcome unknown. The route may
    have committed its change before it failed; a synchronous route cannot even be
    interrupted. Running the request again could act twice, so it never runs again for that
    key: the client checks with a GET and uses a new key (the conservative choice,
    CLAUDE.md 2.1).

  A claim still without an answer after the request timeout plus 30 s belongs to a process
  that stopped. Its outcome is unknown too.
- **Replayed 202 answers.** A plan computation may answer 202 with a job that lives in memory
  for 15 minutes (ADR-0030). A replay after that names a job that is gone: the client lists
  the plans to find the result.
- **Retention.** An expired row is taken over by the next request with its key. The API also
  runs `tlo_purge_idempotency()` every 10 minutes and at start-up, whatever the traffic. It is
  a `SECURITY DEFINER` function of the migration role, with a policy for that role that reaches
  only expired rows. The API role runs it without ever seeing another tenant's rows. This
  assumes migrations run as the owner of the tables (or a superuser); a change of the
  migration role must recreate the policy, or the purge stops deleting.
- **Bounds.** At most 1 MB of body per answer and 10,000 live keys per caller. Plans, the
  largest answers, come from a bounded worker pool.

### Rate limits per key (`tlo_api.auth.rate_limit`)

- A token bucket per API key: `TLO_API_KEY_RATE_PER_MIN` requests a minute (600 by default,
  from 1 to 100,000). Bursts of up to one minute's worth are allowed. Beyond, 429
  `too_many_requests` with `Retry-After` in whole seconds.
- The check runs right after the key is authenticated, before the role check, so refused
  requests count too. Requests of people are not limited here: sign-ins already are
  (ADR-0028), and the concurrency cap covers the rest.
- Buckets live in process memory, bounded to 10,000 keys (full buckets are forgotten first).
  With several processes, each counts on its own, so the effective limit is the setting times
  the number of processes. A shared counter comes with horizontal scaling.

### Contract (`tlo_api.contract`, `tools/api/web_contract.py`)

- The OpenAPI schema states the whole contract:
  - `x-tlo-api-key-scope` on each operation open to keys;
  - the `Idempotency-Key` parameter on each guarded POST;
  - the `Link` and `Deprecation` headers on the paged lists;
  - the rules below in `info.description`, which `docs/api.md` renders.
- `tools/api/web_contract.py` reads the web app's sources (without tests, stories and the
  generated types) and the committed `docs/api/openapi.json`. It reports:
  - a typed call (`api.GET("/v1/...")`) to an operation the schema does not have;
  - a call to an operation without a key scope, unless it is listed with its reason in
    `NOT_FOR_KEYS` (sign-in, sign-out, the person's profile, the health check);
  - any `/v1/` string outside a typed call.

  A test runs it on every build, so a web feature without a public route fails CI.
- **Versioning.** Within `/v1`, changes are additive only: new routes, new optional
  parameters, new response fields. Clients must ignore unknown fields. Removing or renaming,
  or making an input required, needs `/v2`.
- **Deprecation.** A deprecated element is marked in the schema and in the changelog, and its
  answers carry `Deprecation`. It keeps working at least 12 months after that date. A removal
  is announced with `Sunset` at least 6 months ahead and happens only in a new major version.

### Consequences

- Good: machine clients can sync lists without gaps and retry safely, and one integration can
  no longer take the API down. The web app keeps working unchanged: list bodies are the same,
  and the new headers are optional.
- Good: the schema says which scope each operation needs, and CI fails when the web app and
  the public contract drift apart.
- Neutral: an idempotent POST costs two short transactions (claim and answer). POSTs without
  the header cost nothing more.
- Bad: answers are stored for 24 hours. They may hold personal data (names in load lists,
  signatures in plans), always of the same tenant and caller (`docs/privacy.md`). The
  fingerprint is a SHA-256 of the body; the idempotent routes carry no credentials, so it
  cannot be used to guess a password.
- Bad: a request whose outcome is unknown cannot be retried with its key; the client must
  check with a GET. This is the price of never acting twice.
- Bad: the cursor holds the name of the last record. Names of plans or load lists may be
  personal, so reverse proxies must not log query strings (the API's own logs never do,
  ADR-0026).
- Bad: the rate limit is per process and per key (see above). A tenant's 50 keys together
  may send 50 times the rate; behind several processes or replicas, the reverse proxy must add
  a global limit until a shared store exists.
- Neutral: the keyset queries use the existing indexes; a composite index on
  `(tenant_id, name, id)` can follow when large tenants need it.
- Bad: names are mutable. A record renamed between two pages can appear twice or not at all.
  This is the usual keyset trade-off, and it stays better than an offset.

## More Information

- Plan step P2.19; requirement IN-01; threats T02, T11, T13, T17, T21 (`docs/threat-model.md`).
- Related: ADR-0026 (API conventions), ADR-0028 (authentication), ADR-0030 (plan jobs),
  ADR-0051 (API keys). Webhooks follow in P2.20.
- References: RFC 8288 (Web Linking), RFC 9745 (Deprecation header), RFC 8594 (Sunset header),
  draft-ietf-httpapi-idempotency-key-header, draft-ietf-httpapi-ratelimit-headers.
