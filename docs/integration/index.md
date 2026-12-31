# Integration guide

This guide is for developers who connect an ERP, WMS, TMS or any other system to the
Truck Loading Optimizer (TLO) through its public API v1. It covers authentication, the rules
every request follows, and webhooks. The reference of every operation is the
[API page](../api.md) and its OpenAPI schema (`docs/api/openapi.json`).

!!! note "Decision support"
    A load plan computed by TLO is decision support. A trained person must check it before
    loading. Your integration must not present a plan as certified load securing.

## What you can do

| Task | Operations | API key scope |
| --- | --- | --- |
| Keep vehicles and articles in sync | `/v1/vehicles`, `/v1/articles`, `/v1/catalogue` | `fleet:read`, `fleet:write`, `articles:read`, `articles:write` |
| Keep customers in sync | `/v1/customers` | `customers:read`, `customers:write` |
| Send and read load lists (orders) | `/v1/load-lists` (`?customer_id=` for a customer's orders), `/v1/load-lists/import` | `load_lists:write`, `load_lists:read` |
| Compute and read plans | `/v1/plans` | `plans:write`, `plans:read` |
| Learn when a plan is ready | webhooks, event `plan.ready` | (set up by an administrator) |

## Quick start

1. **Get an API key.** An administrator of all sites of your company creates it in TLO under
   **Settings → Manage API keys and webhooks** (or with `POST /v1/api-keys`). They choose a name for your system, the scopes it needs and a
   lifetime of up to 365 days. The key (`tlo_key_...`) is shown once: store it in your
   secret store, never in code or in a repository.
2. **Call the API** with the key as a bearer token:

    ```bash
    # The header is read from standard input, so the key does not show in the process list.
    curl -H @- "$TLO_API_URL/v1/vehicles?limit=10" <<< "Authorization: Bearer $TLO_API_KEY"
    ```

3. **Follow the request rules** in [Requests](requests.md): idempotency keys on creating
   POSTs, pages through `Link`, retries after `Retry-After`, errors by their code.
4. **Receive webhooks** instead of polling for results: see [Webhooks](webhooks.md).

The samples in this guide (Python with its standard library, TypeScript with the built-in
`fetch` of Node.js 24) are complete programs. The project runs every one of them against a
real API server in CI (`services/api/tests/test_integration_samples.py`), so they match the
API you call.

## Authentication

- Send `Authorization: Bearer tlo_key_...` on every request, over HTTPS only.
- A key belongs to your company (tenant), never to a person. It reaches only the operations
  whose scope it holds (the API page lists the scope of each operation). Account management,
  sign-in, API keys and webhooks are never open to keys.
- A key expires. Ask your administrator to **rotate** it before then (the same screen shows how
  long a key has left once it ends within 14 days): the old key stays valid for an overlap
  (24 hours by default, never past its own expiry), so you can switch without downtime. A key
  is rotated once; later, rotate its successor. A **revoked** key stops at once.
- Answers `401` (missing, invalid, expired or revoked key) and `403` (the key lacks the scope)
  are not retried: fix the key or its scopes.
- Every change made with a key is recorded in the audit trail under the key, not under a
  person.

## Versioning

The API is versioned in the path (`/v1`). Inside v1, changes are additive only: new
operations, new optional fields, new values in lists your code should ignore if it does not
know them. A deprecated element keeps working for at least 12 months. A removal is announced
with `Deprecation` and `Sunset` headers at least 6 months ahead and happens only in a new
major version (`/v2`). Write your client to ignore unknown fields.

## Connectors and the systems we test them against

Ready-made connectors for SAP S/4HANA, a WMS and a TMS are being built in Phase 2 (plan steps
P2.52 to P2.54). Each one is tested in three layers
([ADR-0074](../adr/0074-integration-test-systems.md)):

1. on every change, against our own simulator of the interface (SAP OData V2 services, Odoo,
   Fleetbase), including errors, paging and timeouts;
2. against a real implementation: the SAP Business Accelerator Hub sandbox (read-only),
   Odoo Community for picking waves and Fleetbase for tours, in a separate manual or nightly run;
3. against your own quality-assurance system, during the integration acceptance with you.
   Please give us a system with test data, not a copy of production data; if that is not
   possible, a data processing agreement comes first. Nothing recorded from your system is
   stored in our repository.

If you plan a connector to your system, tell us which interface version you run; we add it to
the simulator first.
