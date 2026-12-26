---
status: accepted
date: 2026-12-26
---

# 0053 Signed webhooks: a transactional outbox, derived secrets, HMAC with timestamp, pinned public addresses

## Context and Problem Statement

Plan step P2.20 lets ERP, WMS and TMS systems learn about events without polling (IN-01).
They learn when a plan is ready (`plan.ready`) and, from P2.47, when a load is signed off
(`loading.finished`). A webhook is an HTTP POST from the API to an address that a tenant
chooses. This raises four questions:

- **Delivery.** An event must not be lost when the process stops, and must not be sent for a
  change that rolled back.
- **Authenticity.** The receiver must be able to prove that a request comes from TLO, that
  nobody changed it, and that it is not an old request played again.
- **SSRF.** The tenant chooses the address. Without care the API would send requests into its
  own network: the database, a cloud metadata service (`169.254.169.254`), an admin port on
  `localhost`. Checking the name when the webhook is saved is not enough, because DNS answers
  can change later (DNS rebinding).
- **Failures.** Receivers are down at times. Retries must not flood them, and a webhook that
  never answers must stop being tried.

## Decision Drivers

- No event lost or invented: the event commits or rolls back with its change.
- No secret readable from the database or a backup.
- No request to a private, loopback, link-local or otherwise special address, whatever the
  DNS says at delivery time.
- Use the standard library and PostgreSQL only: no queue server and no new dependency.
- The scheme must be easy to verify in any language (a few lines of HMAC code).
- The data sent is kept to the minimum (PD-01): identifiers and states only.

## Considered Options

1. **Outbox table, polled by a worker in the API process.** Each event is a row written in the
   transaction of the change. A loop every 5 seconds sends the rows that are due.
2. **Send in the request.** The API posts to the receiver right after the change commits.
3. **A message broker** (Redis, RabbitMQ) with a separate delivery service.

### Pros and cons of the rejected options

- **Send in the request.** Good, because it is simple. Bad, because a slow receiver slows the
  user's request. An event is lost if the process stops between the commit and the send, and
  there are no retries.
- **Message broker.** Good, because it scales. Bad, because it adds a service to run, secure
  and back up. The commit and the publish still need an outbox to be atomic. The volume
  (a few events per plan) does not need it.

## Decision Outcome

Chosen option: "1. Outbox table, polled by a worker in the API process". It keeps events
transactional and adds nothing to operate. Secrets, signatures and address checks follow the
rules below.

### Subscriptions and events

- `webhook_subscriptions` holds one row per webhook: a label (a system name), an HTTPS URL, its
  events, a secret version and an active flag. The table is tenant-scoped under row-level
  security and audited.
- Only tenant-wide administrators manage webhooks (`/v1/webhooks`), as with API keys: a webhook
  sends events of every site of the tenant. API keys cannot reach these routes (the scope map
  is pinned by a test).
- A tenant has at most 20 active webhooks and 200 in all, disabled ones included. Creations are
  serialised per tenant by an advisory lock, so the limits hold under parallel requests. A
  webhook is disabled, never deleted, so its delivery log keeps a reference. Disabling marks
  its pending deliveries dead at once; one attempt already being sent may still arrive.
- The API role may change only `secret_version` and `active`. A trigger refuses a lower
  version (an old, perhaps leaked secret coming back) and a disabled webhook becoming active.
- The URL is stored in canonical form (lower-case host, default port left out). Its query
  string is shown as `?...` in answers, because some receivers carry a token there. The full
  URL is still in the audit trail: the documentation asks for no credentials in the URL.
- The two lists are not paged, an exception to ADR-0052: the webhooks are at most 200 per
  tenant (active ones first), and the delivery log is a diagnostic view of the latest 100.
- `emit()` writes one `webhook_deliveries` row per active subscription that listens to the
  event. It runs in the session of the change (`plans._store` for `plan.ready`), so the event
  commits or rolls back with it.
- The body is `{"id", "type", "created_at", "data"}`. `data` holds identifiers and states only
  (`plan_id`, `status`, `vehicle_id`, `load_list_id`). The receiver reads anything else with
  its API key, under its scopes.

### Secrets

No secret is stored. The secret of a subscription is derived when it is needed:
`whsec_` + base64url(HMAC-SHA256(`TLO_WEBHOOK_SIGNING_KEY`,
"tlo-webhook-secret-v1:<subscription id>:<version>")). The label keeps this use of the key
apart from any other (domain separation).

- The secret is shown when the webhook is created and when it is rotated, never otherwise.
  Creation and rotation answers are therefore never stored for idempotency (ADR-0052).
- Rotation raises the version. The old secret stops working at once. Failed deliveries are
  retried for about 21 hours, which gives time to update the receiver.
- Changing the server key changes every secret of every tenant. This is the emergency switch
  if the key leaks. It is documented, not automated.
- Without the key (at least 32 characters) the routes answer 503 and no worker runs.
- The `whsec_` prefix lets gitleaks find a leaked secret (rule `tlo-webhook-secret`).

### Signature

Each delivery carries `TLO-Signature: t=<unix seconds>,v1=<hex>`. Here
`v1 = HMAC-SHA256(secret, "<t>." + raw body)`, the widely used "timestamp.body" scheme. The
receiver recomputes it over the raw body, compares it in constant time and refuses a `t` more
than 5 minutes from its clock. `TLO-Event-Id` stays the same across retries and manual
resends, so the receiver can deduplicate (delivery is at least once). The tests check every
delivery with a reference verifier written from this description, without importing the
API's signing code.

### SSRF protection

- **When saved:** only `https://` URLs, with no user name, password or fragment, in printable
  ASCII (international names as `xn--` A-labels, other characters percent-encoded), and at
  most 2,048 characters. The port is 443 or from 1024 up. Names without a dot (`db`, which
  resolvers complete with their search domains) are refused. `http://` is accepted only with `TLO_WEBHOOK_ALLOW_HTTP`, which production
  refuses. `localhost`, `*.localhost`, `*.local`, `*.internal` and `*.home.arpa` are refused.
  IP literals that are not public are refused too, including the short and numeric IPv4 forms
  (`127.1`, `2130706433`) that resolvers accept.
- **At each delivery:** the name is resolved once, within the attempt's deadline. If any
  address is not public, or the name does not resolve, the attempt is refused with the single
  code `address_refused`, so the log does not tell which names resolve to private addresses.
  "Public" means `is_global`, not multicast, not reserved and not site-local. IPv6 addresses
  that embed an IPv4 address (mapped, translated, IPv4-compatible, 6to4, Teredo, NAT64) are
  judged by that address too. The explicit checks keep the result the same across Python
  patch releases.
- The connection then goes to the first IPv4 address, else the first address (pinned), while the host name is used
  for TLS (SNI and certificate check) and the `Host` header. A DNS answer that changes between
  the check and the connection cannot redirect it.
- Redirects are never followed. At most 64 KiB of the answer is read, then dropped.

### Delivery worker

Every 5 seconds the API calls `tlo_due_webhooks(20)`. This `SECURITY DEFINER` function, owned
by the migrator, returns only `(tenant, delivery)` pairs, at most 5 per tenant and turn, so a
busy tenant cannot starve the others. Each delivery is then handled in its own tenant
session in three steps, and a failure of one is logged by type without stopping the turn:

1. **Lease:** `SELECT ... FOR UPDATE SKIP LOCKED`, count the attempt and push the next attempt
   2 minutes ahead.
2. **Send:** outside any transaction, within one deadline for the whole attempt
   (`TLO_WEBHOOK_TIMEOUT_S`, default 10 s, at most 30 s, well below the lease). The name
   lookup runs on a small pool of its own with that deadline, one lookup per tenant at a
   time; when no thread is free the delivery waits 30 s without counting an attempt. A
   watchdog shuts the socket down when the deadline passes, the TLS socket included (it is
   wrapped before the handshake, which then runs under the watchdog too), so a receiver
   answering one byte at a time cannot hold the worker.
3. **Record:** under a row lock, and only if the row still holds this attempt (a stale
   worker's result is ignored). A 2xx answer is `delivered`. Anything else is retried after 1 min, 5 min,
   30 min, 2 h, 6 h and 12 h. After 7 attempts the delivery is `dead`. A dead delivery stays in
   the log and an administrator can resend it with the same event identifier.

A delivery of a disabled webhook is dead (`subscription_disabled`). A delivery leased 7 times
without a recorded result (the worker stopped during the send) is dead too
(`attempts_exhausted`). A manual resend is possible for delivered or dead deliveries only,
and refused while the webhook has 1,000 pending ones. Errors are kept as short codes
(`timeout`, `tls_failed`, `connection_failed`, `address_refused`, `request_invalid`,
`send_failed`), never as exception text. A finished delivery is deleted 30 days after its creation by `tlo_purge_webhook_deliveries()`,
called once an hour. The cross-tenant policies `owner_read` (SELECT) and `owner_purge` (DELETE)
are `TO CURRENT_USER`, so the function owner sees only due rows and old finished rows, and
deletes only the latter. Both functions run with `search_path = pg_catalog, pg_temp`. The API
role keeps tenant isolation and has UPDATE on the delivery state columns only, and no
DELETE. The worker runs on a thread of its own, never one the synchronous routes need.

### Consequences

- Good: no event lost or sent for a rolled-back change; no secret at rest; rebinding and
  private targets are refused by construction; standard library only.
- Good: receivers verify with a few lines of HMAC code in any language.
- Bad: delivery is at least once and ordered only roughly (by due time). Receivers must
  deduplicate by `TLO-Event-Id`.
- Bad: a leak of `TLO_WEBHOOK_SIGNING_KEY` lets an attacker sign for every webhook of every
  tenant. Changing it breaks every receiver at once, with no overlap.
- Bad: the API role can call `tlo_due_webhooks` and so list `(tenant, delivery)` identifier
  pairs of other tenants (identifiers only; row-level security still hides the rows).
- Bad: every API process runs a worker. They share the work through `SKIP LOCKED` and the
  lease, at the cost of one short query per process every 5 seconds.
- Bad: pinning to one address gives no fallback to the name's other addresses. A
  receiver with a down address is retried later.
- Neutral: a webhook to a host that is public now but private later is refused at delivery,
  not at save time. The delivery log shows `address_refused`.
- Assumed, as in ADR-0052: the database login that runs the migrations owns the functions and
  is not the API login.

### Confirmation

`services/api/tests/test_webhooks.py` covers:

- signatures checked by the reference verifier (property tests over bodies and times; changed
  body, secret or time refused);
- the retry schedule and the dead letter after 7 attempts, then a manual resend with the same
  event identifier;
- private literals, local names and short IPv4 forms refused when saved;
- names with any private address refused at delivery, and rebinding;
- the pinned transport against a local server (no DNS lookup, no redirect followed), the
  deadline against a server that answers byte by byte and one that sends its TLS handshake
  byte by byte, a slow name lookup, one lookup per tenant, and a busy pool costing no attempt;
- a failing delivery that neither stops the turn nor loops for ever, the lease and a stale
  result, the guard trigger, the worker loop surviving failures;
- rotation, disabling, the limits, roles and tenants, the purge, and 503 without a key.

`test_api_keys.py` pins the webhook routes as closed to API keys.

## More Information

- Requirements: IN-01, SE-02, SE-05, PD-01. Threats T02, T11, T13, T15, T17, T32 and T33
  ([threat model](../threat-model.md)).
- Related: ADR-0027 (tenancy and audit), ADR-0051 (API keys), ADR-0052 (public API v1).
