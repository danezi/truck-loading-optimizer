---
status: accepted
date: 2026-12-26
---

# 0051 API keys for machine clients: tenant keys with route scopes, hashed, expiring, revocable

## Context and Problem Statement

Plan step P2.18 lets ERP, WMS and TMS systems call the API without a person signing in
(IN-01). Today the only credential is a session of a local account (ADR-0028). It is valid for
8 hours, belongs to a person and carries that person's roles. A machine client needs a
credential that:

- belongs to the tenant, not to a person, and never reaches another tenant's data (SE-05);
- is shown once, stored only as a hash, expires, can be rotated and revoked;
- is limited to scopes per resource, read or write (SE-02);
- is audited on every use, without flooding the hash-chained audit trail (ADR-0027).

The existing rules stay: every route declares `Requires(...)` or is public, and a test walks
every route (deny by default, threat T21). Row-level security selects the tenant (T11).

## Decision Drivers

- Deny by default for keys too. A route that nobody opened to keys must refuse them.
- No new way around the existing role and site checks inside the handlers.
- A key can never manage accounts or keys (no escalation from a leaked key).
- The smallest change: same hashing, same tenant session, same audit trigger as sessions.
- Leaked keys must be found by secret scanners and be easy to trace to one record.
- The audit trail must not take a per-tenant lock on every read request.

## Considered Options

1. **Route scopes.** Each route declares a `resource:action` scope next to its roles
   (`Requires(*READ_ROLES, scope=Scope.PLANS_READ)`). A key holds a set of scopes and a fixed
   set of non-admin roles.
2. **Key with roles.** A key holds roles like an account, plus a read-only flag.
3. **Key with roles and scopes.** A key holds both roles and scopes, chosen per key.

### Pros and cons of the rejected options

- **Key with roles.** Good, because every route and handler check works unchanged. Bad,
  because roles are human functions (loader, driver), not resources, so the plan's "scopes per
  resource" is not met. The read-only flag must know which routes write. The HTTP method does
  not tell this: some POST routes only compute. And a forgotten route stays open to keys.
- **Roles and scopes per key.** Good, because it allows the narrowest key. Bad, because an
  integrator must pick two things that interact (a `plans:write` key with the loader role
  still gets 403). It needs a second roles table. Site-scoped keys are better done with
  P2.25 (rights per site and customer).

## Decision Outcome

Chosen option: "1. Route scopes", because a key can then reach only the routes that were opened
to keys on purpose. The handler checks stay as they are, and the integrator chooses only
scopes.

### Scopes

- `Scope` is a closed `StrEnum` in `tlo_api.auth.principal`. There are four resources, each
  with `read` and `write`:
  - `fleet`: sites, catalogue, vehicles;
  - `articles`;
  - `load_lists`: also items, completion, import, export and the check route;
  - `plans`: also plan jobs, documents, fill routes and rental. A plan contains its load list
    and vehicle, so `plans:read` returns their data inside the plan, and `plans:write` can
    compute from a stored list and vehicle given by id. The `load_lists` and `fleet` scopes
    are needed to list or change those records themselves.
- `Requires` gets an optional `scope`. The action follows the route's role group: a `Reader`
  route gets `<resource>:read`, a `Writer` route gets `<resource>:write`. When in doubt, a route
  gets the write scope (the conservative choice).
- These routes get no scope, so keys never reach them:
  - account and key management (`/v1/users`, `/v1/api-keys…`);
  - `/v1/auth/*` (a key has no session and no profile);
  - the AI routes: AI proposals need a person to confirm them (CLAUDE.md 2.6).
- The check is one pure function, `allows(principal, roles, tenant_wide, scope)`, which
  `Requires.__call__` calls:
  - for an account: unchanged (`principal.has(roles, tenant_wide=...)`); the scope is ignored;
  - for a key: the route must declare a scope, the key must hold it, and `principal.has(...)`
    must also pass. Otherwise the answer is 403 "this API key does not allow this".

### Principal

- `Principal` becomes `(subject_id, tenant_id, roles, kind, scopes)`:
  - `kind` is `user` or `key`;
  - `user_id` is renamed `subject_id`, so that mypy finds every use; there are 3 in
    `plans.py` and 1 in `routes.py`;
  - `scopes` is empty for accounts.
- `actor` is `user:<id>` or `key:<id>`. Changes made with a key are recorded in the audit trail
  under the key, never under the person who created it.
- The roles of a key are a constant: `KEY_ROLES`, planner and data manager, on every site.
  These office functions cover every route a scope opens.
  - The checks inside handlers (site filters, `has(..., site_id)`) then treat a key as
    tenant-wide. The scope is what limits it.
  - Without `ADMIN`, a key fails every administrator-only check even if a scope were added
    there by mistake (a test forbids that too).
  - Without the people's functions at the dock (loader, driver, dock manager, QHSE), a key can
    never sign or approve in their place (threat T09). The route walk requires every scoped
    route to accept a planner or a data manager.
  - Keys are tenant-wide until P2.25 adds site and customer scopes.
- Background jobs are keyed by `subject_id`. A key's job is readable only by that key. Account
  and key ids are random UUIDs from different tables.

### Token format and hashing

- Format: `tlo_key_<tenant id, 32 hex>_<key id, 32 hex>_<secret, 43 base64url>`. The secret is
  32 random bytes (`secrets.token_urlsafe(32)`), 117 characters in all. It is parsed with one
  anchored regular expression, and anything else is a refusal.
  - The prefix tells keys from sessions. A session token starts with a UUID, which is hex, and
    `t` is not a hex digit.
  - The prefix also lets secret scanners find leaked keys. A gitleaks rule for this pattern is
    added (`.gitleaks.toml`, which extends the default rules).
  - The tenant part opens the tenant session, so row-level security applies to the lookup, as
    for sessions.
  - The key id is not secret. It finds the record by primary key, and logs and the admin list
    can name a leaked key without its secret.
- Only the SHA-256 of the whole token is stored, in the column `token_hash`. The existing
  audit function already drops a column with this name, so the hash never reaches the audit
  trail.
  - A slow hash (scrypt) is not needed: 256 random bits cannot be guessed. A slow hash would
    also cost CPU on every request.
- Lookup and comparison:
  - The record is read by `(tenant_id, id)`. Both are public, so the database lookup does not
    depend on the secret.
  - The stored hash is compared with `hmac.compare_digest`.
  - Unknown tenant, unknown id, wrong secret, revoked and expired all give the same 401.
  - No other constant-time measure is needed: the only timing difference tells whether a key
    id exists, and key ids are not secret.

### Life cycle and routes

All four routes need a tenant-wide administrator (`TENANT_ADMIN`) and have no scope. So only
accounts can manage keys, never keys, and never a site administrator, since keys are
tenant-wide.

| Route | Effect |
| --- | --- |
| `POST /v1/api-keys` (201) | Body: `name`, `scopes` (1 to 8, no duplicates) and `expires_in_days` (1 to 365, default 90). The answer holds the token once, and it is never shown again. At most 50 active keys per tenant (409 beyond). |
| `GET /v1/api-keys` | Paginated. Gives id, name, scopes, created, expires, revoked, last used and rotated from. Never the token or its hash. |
| `POST /v1/api-keys/{id}/rotate` (201) | Creates a new key with the same name, scopes and lifetime (at most 365 days). The answer holds the new token once, and `rotated_from` points to the old key. The old key now expires after `overlap_hours` (0 to 168, default 24); 0 revokes it at once. A revoked, expired or already rotated key cannot be rotated (409). The key being replaced does not count against the limit of 50. |
| `POST /v1/api-keys/{id}/revoke` (204) | Sets `revoked_at`. Repeating it changes nothing. |

- Keys are never deleted. A revoked or expired row stays, so that `key:<id>` in the audit
  trail always names a record. The API role has no `DELETE` on `api_keys`.
- `name` is a system label (`[A-Za-z0-9 ._-]{1,60}`, e.g. "SAP ERP production"). It is
  audited, so the form and the docs say it must not name a person.
- Every key expires. There is no key without an end date.
- All times of a key (creation, expiry, revocation, last use) come from one clock, the API's,
  so that the database checks compare like with like.
- Key changes of a tenant are serialised by an advisory lock, so that parallel requests cannot
  pass the limit of 50 together.

### Last use and auditing

- **Last use.** `last_used_at` lives in its own table, `api_key_usage`, which is not audited.
  This is the same pattern as `login_attempts` next to `users` (ADR-0028). Authentication
  updates it at most once per hour per key, with a conditional
  `UPDATE … WHERE last_used_at IS NULL OR last_used_at < now - 1 h`. An active integration
  therefore writes once an hour, not on every request.
- **"Every use is audited"** means three things:
  1. Every change made with a key goes into the hash-chained audit trail with the actor
     `key:<id>`. The trigger does this, no code path can skip it.
  2. Every key's creation, rotation and revocation goes into the audit trail, because
     `api_keys` is audited. The actor is the administrator, and the token hash is stripped.
  3. Every request made with a key writes one line to the request log, with `actor: key:<id>`,
     method, path, status and request id. `current_principal` puts the actor into the request
     state, and `RequestGuard` adds it to the line it already writes. It does this only for
     keys: request lines of accounts stay without an actor, so the logs cannot become a
     record of a person's work (CLAUDE.md 2.7). A refused key whose id could be parsed is
     logged with that id only.
- Reads are not written to the audit trail. Each audit entry takes a per-tenant advisory lock
  (ADR-0027), so one entry per GET would make every request of a tenant wait for the others.
  The audit trail records changes, and the request log records use.

### Migration 0004

- Table `api_keys`, a tenant table with the common columns of migration 0002:
  - columns `name`, `scopes` (`varchar[]`), `token_hash` (unique), `expires_at`, `revoked_at`
    and `rotated_from`;
  - `rotated_from` is a composite foreign key `(tenant_id, rotated_from)` to `api_keys`;
  - checks: the scopes are a non-empty subset of the eight values (at most 8);
    `expires_at > created_at`; `expires_at <= created_at + 366 days`;
    `revoked_at >= created_at` when it is set.
- Table `api_key_usage`, a tenant table:
  - columns `key_id` (unique) and `last_used_at`;
  - composite foreign key to `api_keys`, `ON DELETE CASCADE`.
- Both tables get row-level security enabled and forced, the `tenant_isolation` policy and
  `touch_updated_at`, exactly like the loop in 0002.
- Grants to `tlo_app`:
  - `SELECT, INSERT` and column-level `UPDATE (expires_at, revoked_at)` on `api_keys`. The API
    cannot change a key's hash, scopes or tenant, and cannot delete a key.
  - `SELECT, INSERT` and column-level `UPDATE (last_used_at)` on `api_key_usage`.
- The `audit_changes` trigger is added on `api_keys` only. The audit function is not changed:
  `token_hash` is already stripped.
- A `BEFORE UPDATE` trigger (`tlo_api_key_guard`) refuses to undo a revocation or to push an
  expiry later, whoever runs the update. A revoked or expired key can never come back.
- The models add `ApiKeyRow` and `ApiKeyUsageRow`. Both tables join `TENANT_TABLES`; only
  `api_keys` joins `AUDITED_TABLES`.

### Consequences

- Good, because a key reaches only the routes opened to it with a scope. A new route is closed
  to keys until it declares one, and the route-walk test pins the list.
- Good, because a leaked key is limited:
  - to one tenant and its scopes;
  - to at most 365 days;
  - it can be revoked at once;
  - it is found by scanners through its prefix and traced to one record by its id.
- Good, because the tables, hashing, tenant session and audit trigger are the existing ones,
  with no new dependency.
- Bad, because a key is tenant-wide: an integration for one depot sees every site of the
  tenant until P2.25.
- Bad, because reads made with a key are only in the request log. That log is not
  tamper-evident like the audit trail.
- Bad, because a key outlives the administrator who created it, which is on purpose for
  machines. Administrators must review the key list. The list shows last use to help.
- Bad, because every request with a key costs one short transaction (privilege check, tenant
  settings, one lookup by primary key) plus one write per hour. A well-formed but wrong key
  costs the same and writes one log line. Until rate limits per client arrive (P2.19, or the
  reverse proxy), a flood of forged keys loads the database pool and the logs.
- Bad, because a leaked key works from any network until it expires or is revoked: there is no
  address allow-list.
- Rate limits per key and idempotency come with P2.19, the admin screen with P2.22.

### Confirmation

- **Property tests** (hypothesis) on `allows`:
  - a key passes only if the route declares a scope, the key holds it, and the role check
    passes;
  - adding scopes never takes access away, and removing one never adds access;
  - for accounts the result equals `principal.has(...)`, whatever the scope;
  - no key passes a route whose roles are only `ADMIN`, or a tenant-wide `ADMIN` route;
  - a `<resource>:read` key never passes a `write` route or another resource's route.
- **Route walk.**
  - The walker reads each route's scope and compares the map with a pinned table: opening a
    route to keys is a visible change in review.
  - A GET route never needs a `write` scope.
  - The `/v1/users`, `/v1/api-keys…`, `/v1/auth/*` and AI routes have no scope.
  - No route has a scope with only `ADMIN` roles.
- **Token parser** (hypothesis): generated keys round-trip; session tokens never parse as keys
  and keys never as sessions; any other text is refused with `AuthError` only.
- **Database tests** (PostgreSQL):
  - a key reads and writes only its own tenant;
  - a token whose tenant part was changed to another tenant gives 401;
  - revoked, expired and rotated-after-overlap keys give 401, using an injected clock;
  - changes made with a key carry `key:<id>` in the audit trail;
  - neither the `api_keys` rows nor the audit entries contain the token or its hash;
  - `last_used_at` is written at most once per hour;
  - keys and site administrators get 403 on the key routes;
  - the 51st active key gives 409.
- **Logs.** A test captures the logs over create, use, refusal, rotation and revocation and
  checks that no token or secret appears in them.
- **Leak detection.** A test checks that the gitleaks rule matches a generated key. Test keys
  are generated at run time; none is written in the repository.

## More Information

- Requirements: IN-01, SE-02, SE-05. Plan step P2.18; follow-ups P2.19 (rate limits per key),
  P2.22 (admin screen), P2.25 (site and customer scopes).
- Builds on [ADR-0027](0027-database-tenancy-audit.md) (row-level security, audit trigger)
  and [ADR-0028](0028-authentication-and-roles.md) (sessions, roles, deny by default).
- Threats: T02, T09, T11, T13, T15, T17, T21.
