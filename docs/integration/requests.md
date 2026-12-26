# Requests

Every request to the public API v1 follows the rules on this page. The client samples at the
end apply all of them.

## Format and units

- Bodies are JSON (`Content-Type: application/json`), UTF-8. Unknown fields in a body are
  refused (`422`), so a typing error never goes unnoticed.
- Lengths are in **cm**, masses in **kg**, forces in **N**.
- Identifiers are UUIDs. Times are ISO 8601 with a time zone.

## Pages

Paged lists (the API page marks them with `limit` and `cursor`) return at most `limit` records (100 by default, 500 at most), ordered by name (or
reference), then identifier. When more records follow, the answer carries:

```http
Link: </v1/vehicles?limit=100&cursor=WyJCIiwiOGIwYy4uLiJd>; rel="next"
```

Request that URL to read the next page, and stop when an answer has no `rel="next"` link. The
cursor is opaque: do not build or change it. `offset` still works but is deprecated (answers
using it carry a `Deprecation` header).

!!! warning "Proxies and logs"
    A cursor carries the name of the last record of the page. Do not log full request URLs
    with their query strings in your systems.

## Idempotency: retry without acting twice

Networks fail. When a POST times out, you do not know whether TLO received it. Send an
`Idempotency-Key` header (1 to 255 visible ASCII characters, a UUID is best) with every POST
that creates or changes a record (the API page marks them), and **reuse the same key when you
retry the same request**:

- Within 24 hours, the same key with the same request returns the first successful answer
  again, with `Idempotent-Replayed: true`. Nothing is created twice.
- The same key with a different request gets `422 idempotency_key_reused`.
- While the first request still runs, a retry gets `409 idempotency_key_in_use` with
  `Retry-After`.
- A request refused with `4xx` or `503` frees its key: fix it and send it again.
- If the first request ended without a known result (`500`, `504` timeout), the key is not run
  again: `409 idempotency_outcome_unknown`. Check with a GET (for plans: list them) whether
  the record exists, and if not, send it again with a new key.
- If the first answer was too large to keep (over 1 MB), a retry gets
  `409 idempotency_result_unavailable`: the record exists, read it with a GET.

Use a new key for each new record. Other POSTs (computations that store nothing) ignore the
header and are safe to repeat.

## Errors

Every error answer has the same body:

```json
{"error": {"code": "not_found", "message": "no such vehicle", "request_id": "4b15b46b..."}}
```

Branch on `code`, never on `message` (it may change). Quote `request_id` when you ask for
support. The most common codes:

| Status | Code | What to do |
| --- | --- | --- |
| 400 | `bad_request` | Fix the header (e.g. `Idempotency-Key`) |
| 401 | `unauthorized` | Check the API key (expired, revoked, mistyped) |
| 403 | `forbidden` | The key lacks the scope of the operation |
| 404 | `not_found` | The record does not exist or is not visible to the key |
| 409 | `conflict`, `idempotency_*` | See the message; idempotency cases above |
| 422 | `validation_error` | Fix the field named in the message |
| 429 | `too_many_requests` | Wait `Retry-After` seconds, then retry |
| 503 | `service_unavailable` | Wait `Retry-After` (or a few seconds), then retry |
| 504 | `timeout` | Do not resend with the same key (it answers `409 idempotency_outcome_unknown`): check with a GET whether the record exists, then send again with a new key |

The [API page](../api.md#errors) lists every code.

## Rate limits and timeouts

- Each API key may send a number of requests a minute (600 by default, short bursts
  allowed). Beyond it the API answers `429` with `Retry-After`.
- A plan computation may take longer than the request's wait: the API then answers `202`
  with a job to poll at `GET /v1/plan-jobs/{job_id}`. Or subscribe to the `plan.ready`
  webhook.
- Set a client timeout (30 seconds is a good start). Retry `429`, `503`,
  `409 idempotency_key_in_use` and network errors with the same idempotency key, a few times
  at most, after `Retry-After` or a short wait. The client samples below do exactly this.
- Never follow redirects automatically: a redirect would carry your API key to another
  address. The samples refuse them, and refuse `Link` URLs on another host.

## Client samples

Both samples create three vehicles (the first one twice with the same idempotency key), list
them across pages of two, read an unknown vehicle to show the error format, and print a
summary. Run them with `TLO_API_URL` and `TLO_API_KEY` (scopes `fleet:read`, `fleet:write`);
the example vehicle is part of each sample.

=== "Python"

    ```python
    --8<-- "integration/samples/python/tlo_client.py"
    ```

=== "TypeScript"

    ```ts
    --8<-- "integration/samples/typescript/tlo-client.ts"
    ```
