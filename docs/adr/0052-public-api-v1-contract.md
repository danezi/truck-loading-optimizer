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

### Idempotency (`tlo_api.idempotency`, migration 0005)

- Any POST that needs an account or a key accepts `Idempotency-Key`: 1 to 255 visible ASCII
  characters. Any other value, or the header sent twice, gets 400. The login route ignores it.
- A pure ASGI middleware reads the body and puts a fingerprint in the request state. The
  fingerprint is the SHA-256 of the method, path, query, body type and body, each part
  length-prefixed. The claim happens in `Requires`, after the role and scope check, so a
  replay never bypasses an authorisation that was withdrawn in the meantime.
- Table `idempotency_records`: one row per tenant, caller (`user:<id>` or `key:<id>`) and key.
  It holds the SHA-256 of the key (the key itself is never stored), the fingerprint, the
  status, the `Content-Type`, `Location` and `Content-Disposition` headers, and the body. The
  table is under tenant row-level security like the other tenant tables. It is not audited:
  the rows are short-lived copies of answers, not business changes.
- Outcomes:

  | Case | Answer |
  | --- | --- |
  | New key | The route runs |
  | Same key, same request, answered | The first answer again, `Idempotent-Replayed: true` |
  | Same key, other request | 422 `idempotency_key_reused` |
  | First request still running | 409 `idempotency_key_in_use`, `Retry-After: 1` |
  | First answer larger than 5 MB | 409 `idempotency_result_unavailable` |

- Only successful (2xx) answers are kept, for 24 hours. A failure deletes the claim, so the
  client can retry. Error answers are not results, and a refused request is refused again.
- A claim with no answer after the request timeout plus 30 s belongs to a process that
  stopped: the next request with the key takes it over. Expired rows of the tenant are
  deleted at each claim.
- The middleware settles the claim in a shielded scope, so a timeout that cancels the route
  still deletes or completes the claim.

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
  signatures in plans), always of the same tenant and caller (`docs/privacy.md`).
- Bad: the rate limit is per process (see above). Behind several processes or replicas, the
  reverse proxy must add a global limit until a shared store exists.
- Bad: names are mutable. A record renamed between two pages can appear twice or not at all.
  This is the usual keyset trade-off, and it stays better than an offset.

## More Information

- Plan step P2.19; requirement IN-01; threats T02, T11, T13, T17, T21 (`docs/threat-model.md`).
- Related: ADR-0026 (API conventions), ADR-0028 (authentication), ADR-0030 (plan jobs),
  ADR-0051 (API keys). Webhooks follow in P2.20.
- References: RFC 8288 (Web Linking), RFC 9745 (Deprecation header), RFC 8594 (Sunset header),
  draft-ietf-httpapi-idempotency-key-header, draft-ietf-httpapi-ratelimit-headers.
