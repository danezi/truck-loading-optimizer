---
status: accepted
date: 2026-12-06
---

# 0026 API conventions: errors, versioning, settings and logs

## Context and Problem Statement

Plan step P1.25 lays the foundation of the public REST API (IN-01): structure, settings, typed
errors, health, OpenAPI, validation, timeouts and logs. Every later endpoint (database,
authentication, fleet, plans) builds on these choices, and clients will depend on the error
shape, so it is a public interface.

## Decision Drivers

- Robustness: validate at the boundary, no silent fallback, timeouts everywhere (CLAUDE.md 2.5).
- Privacy by design: logs without personal data (CLAUDE.md 2.7, GDPR minimisation).
- The cheapest sound option: no new dependency when the standard library or Pydantic suffices.
- A reproducible, reviewable API description.

## Considered Options

- FastAPI with own error handlers, Pydantic settings model, standard-library JSON logging
- RFC 9457 problem details (`application/problem+json`)
- pydantic-settings and structlog

### Pros and cons of the rejected options

- **Problem details.** Good, because a standard. Bad, because field-level details are an
  extension anyway and the media type complicates generated clients; the chosen shape can map
  to it later without losing information.
- **pydantic-settings and structlog.** Good, because featureful. Bad, because two more
  dependencies for what a small Pydantic model and a 20-line formatter do.

## Decision Outcome

Chosen option: "own error handlers, Pydantic settings model, standard-library JSON logging".

- **Errors.** One body for every error: `{"error": {"code", "message", "request_id",
  "details": [{"path", "message", "type"}]}}`. `validation_error` (422) lists every problem
  with its field path (domain rule breaches included); HTTP errors use their phrase as code
  (`not_found`, `method_not_allowed`); `payload_too_large` (413), `timeout` (504);
  `internal_error` (500) never shows internals, the exception is logged with the request id.
- **Versioning.** Business routes live under `/v1`; `/health` stays unversioned.
- **Settings.** `TLO_*` environment variables into a frozen Pydantic model; an unknown or
  invalid variable stops the start-up. The app is built by a factory (`create_app`), run with
  `uvicorn --factory`.
- **Logs.** JSON lines on standard error. Request logs: method, path without query string,
  status, duration, request id. Never bodies, query strings, client addresses or header values.
- **Request guard.** One pure ASGI middleware sets the request id on every response (errors
  included), refuses a declared body above `TLO_MAX_BODY_BYTES` before reading and counts a
  body sent without length (chunked) while reading it, serves at most
  `TLO_MAX_CONCURRENT_REQUESTS` at once (503 with `Retry-After` beyond), answers 504 after
  `TLO_REQUEST_TIMEOUT_S` (asynchronous work is cancelled; a synchronous endpoint's thread ends
  first, which the concurrency cap bounds; long computations become background jobs in P1.30),
  and answers unexpected errors itself so that they are logged once, without their message.
- **Production.** `TLO_ENV=production` turns off `/docs`, `/redoc` and `/openapi.json`; the
  schema is published with the documentation instead. uvicorn runs with `--no-access-log`.
- **OpenAPI.** `tools/api/export_openapi.py` writes `docs/api/openapi.json` and `docs/api.md`
  deterministically; `make api-check` (in `make check` and CI) fails when they are stale.

### Consequences

- Good, because clients handle one error shape and see exactly which field is wrong.
- Good, because logs can be shipped anywhere without leaking personal data.
- Bad, because a synchronous endpoint cannot be cancelled at the timeout; per-client rate
  limiting waits for identities (P1.27) or the reverse proxy (deployment step).
- Neutral: the security review asked for base images pinned by digest (T06); it is done with
  the deployment step, where the images are built for production.

## More Information

Requirement IN-01 (webhooks follow with plan computation). Modules `tlo_api.settings`,
`tlo_api.errors`, `tlo_api.observability`, `tlo_api.main`.
