---
status: accepted
date: 2026-12-06
---

# 0028 Authentication and roles: local accounts, scrypt, opaque bearer tokens

## Context and Problem Statement

Plan step P1.27 adds local accounts with roles per site and function (loader, dock manager,
planner, QHSE, data manager, administrator, driver), prepared for OIDC and SAML in Phase 2
(SE-02, PD-01). Every endpoint must require an explicit role; passwords must be hashed with a
modern algorithm; no secret may reach the logs.

## Decision Drivers

- Security with the fewest moving parts: proven primitives, no custom cryptography.
- The cheapest sound option: the Python standard library where it suffices, no paid service.
- Deny by default, checked by a test that walks every route.
- Data minimisation (PD-01): an account holds a login identifier, nothing about the person.

## Considered Options

- Local accounts with scrypt (standard library) and opaque, revocable bearer tokens stored as
  hashes
- Argon2id (argon2-cffi) and signed JWT access tokens (PyJWT)
- An external identity provider from the start

### Pros and cons of the rejected options

- **Argon2id and JWT.** Good, because Argon2id is the first OWASP choice and JWTs need no
  lookup. Bad, because two more dependencies, and a JWT cannot be revoked before it expires
  without a deny list, which brings back the lookup; scrypt is an OWASP-listed alternative.
- **External identity provider now.** Good, because MFA and lifecycle come for free. Bad,
  because private users and small firms need accounts without one; it is Phase 2 (P2.03).

## Decision Outcome

Chosen option: "local accounts with scrypt and opaque bearer tokens".

- **Passwords.** `hashlib.scrypt` with N = 2^14, r = 8, p = 5 (16 MiB; an OWASP equivalent
  minimum, secondary source, risk R1) and a 16-byte random salt; the stored form names its
  parameters so they can be raised later. 12 to 1024 characters. Constant-time comparison.
- **Login.** Tenant, login and password. Unknown account, wrong password, inactive or locked
  account give the same 401; an unknown account pays one hash too (the hash dominates the time).
  `TLO_LOGIN_MAX_FAILURES` wrong passwords in a row lock the account for `TLO_LOGIN_LOCK_S`; the
  count lives in `login_attempts`, locked with `FOR UPDATE` during the check so that parallel
  guesses are counted one by one, starts again when a lock expires, and is not audited (guessing
  must not flood the audit trail). An inactive account counts nothing.
- **Throttling.** At most `TLO_MAX_CONCURRENT_LOGINS` logins are checked at once (503 beyond),
  at most `TLO_LOGIN_RATE_PER_MIN` attempts per tenant and minute (429). Per-client limits
  belong to the reverse proxy, since the API keeps no client address. An attacker who knows a
  login can still lock that account on purpose for the lock time (accepted, recorded in T01).
- **Tokens.** `<tenant id>.<32 random bytes>`; only the SHA-256 is stored, with an expiry
  (`TLO_SESSION_TTL_S`, default 8 h); logout deletes it and a login purges the account's
  expired sessions. The tenant part selects the tenant session, so row-level security applies
  to the lookup itself.
- **Roles.** Seven roles, each on one site or on every site of the tenant (database check on
  the role). A `Principal` (account, tenant, roles) is what every route sees; an OIDC or SAML
  authenticator will produce the same in Phase 2. Account management (`POST /v1/users`) needs an
  administrator of every site (`Requires(..., tenant_wide=True)`), so that a site administrator
  cannot grant itself or anyone wider rights; roles may only name the tenant's own sites.
- **Deny by default.** Every route declares `Requires(<roles>)` or is listed in
  `PUBLIC_ROUTES` (health check, login); a test walks every route, included routers too, and
  a counter-test shows it finds an unguarded one.
- **Secrets and erasure.** Password and token hashes and the login identifier never reach the
  audit trail (the audit function drops those columns; the login may be an e-mail address and
  must stay erasable), the logs carry account identifiers only (no login name, password or token),
  and passwords are `SecretStr` in the request models.
- **Provisioning.** `python -m tlo_api.auth.admin create-tenant` creates a tenant and its first
  administrator as the schema owner; administrators create further accounts (`POST /v1/users`).

### Consequences

- Good, because no new dependency, and every session can be revoked at once.
- Good, because a forgotten role check fails the build.
- Bad, because each request looks its token up in the database (one indexed query).
- Bad, because there is no MFA or password reset yet: SSO with the customer's identity provider
  and its MFA come in Phase 2; until then administrators reset passwords by creating accounts.

Reviewed by the security-reviewer and code-reviewer agents; their findings (site administrator
escalation, lockout race, audit flooding, throttling, error mapping, scrypt bounds, retention,
route-walker fail-closed) are applied.

## More Information

Requirements SE-02, PD-01; threats T01, T13, T21. Modules `tlo_api.auth.*`, migration 0002.
