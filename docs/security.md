# Security

How the project protects its code, its supply chain and its users. To report a vulnerability,
use [GitHub private vulnerability reporting](https://github.com/danezi/truck-loading-optimizer/security/advisories/new);
never open a public issue. The full policy is in
[SECURITY.md](https://github.com/danezi/truck-loading-optimizer/blob/main/SECURITY.md).

The [threat model](threat-model.md) lists the threats per element of the architecture (STRIDE)
with their mitigations and the plan steps that deliver them.

## Safety is a security property

A plan shown as valid that violates a hard constraint can hurt people. The engine and an
independent validator implement the rules twice, and a plan that fails validation is never shown
as valid.

## Supply chain

| Control | Where |
| --- | --- |
| Locked dependencies (`uv.lock`, `pnpm-lock.yaml`), pinned tool versions | repository |
| Every GitHub Action pinned to a full commit SHA, minimal `permissions` | `.github/workflows`, tested |
| Dependency review on every pull request, with a licence allow-list | `security.yml`, required check |
| Install scripts of web dependencies blocked | `pnpm-workspace.yaml` (`allowBuilds`) |
| CodeQL analysis (Python, TypeScript, workflows) | `security.yml` |
| Secret scanning with gitleaks (pre-commit and CI) | `.pre-commit-config.yaml`, `security.yml` |
| CycloneDX SBOM for every build; provenance and SBOM attestations on release images | `security.yml`, `release.yml` |
| Dependabot security alerts (no automatic update pull requests) | repository settings |
| Weekly report of outdated dependencies | `deps-check.yml` |

## Repository and authorship

- `main` is protected: pull request and green required checks, no force pushes, rules apply to
  administrators.
- Only the owner's identity may author or commit; CI rejects anything else.
- No secrets in the repository: configuration comes from `.env` (see `.env.example`).

## Runtime (from Phase 1)

- Input validated at the boundary (Pydantic, Zod); explicit error types, no silent fallback.
- The API container runs as a non-root user.
- Machine clients authenticate with API keys (P2.18,
  [ADR-0051](adr/0051-api-keys-for-machine-clients.md)): tenant-bound, limited to scopes, stored
  as a SHA-256 only, expiring after at most 365 days, revocable, and found by the secret scanner
  through their `tlo_key_` prefix. A key never manages accounts or keys.
- The public v1 contract (P2.19, [ADR-0052](adr/0052-public-api-v1-contract.md)) holds each
  API key to a request rate (429 with `Retry-After`) and makes the POSTs that create or change
  records safe to retry with an `Idempotency-Key`: answers are kept 24 hours per tenant and
  caller, claimed only after the role and scope check, never for account or key routes; a
  request with an unknown outcome is never run twice.
- Webhooks (P2.20, [ADR-0053](adr/0053-signed-webhooks.md)) are signed with HMAC-SHA256 over a
  timestamp and the body; their secrets are derived from `TLO_WEBHOOK_SIGNING_KEY` and never
  stored. Targets must be public `https://` addresses: the name is resolved once per delivery,
  every address must be public, and the connection is pinned to it (no DNS rebinding, no
  redirects), and each attempt has one deadline, TLS handshake included. Only tenant-wide
  administrators manage webhooks. A webhook's URL is kept in the audit trail for good: it must
  carry no credentials (receivers check the signature instead).
- The web app's integration screen (P2.22) is shown only to tenant-wide administrators; the API
  decides all the same. A new key or webhook secret is shown once, in a dialog: it is held in that
  dialog's memory only (never in the query cache, the browser's storage or the service worker's
  cache) and forgotten when the dialog closes. Server refusals are shown as plain text, never as
  HTML (T29).
- Single sign-on (P2.23, [ADR-0054](adr/0054-openid-connect-login.md)) uses the OpenID Connect
  code flow with PKCE, with the API as the client. The browser keeps the PKCE verifier and the
  state in its tab only; the API stores hashes of state and nonce, uses each login request once
  within 10 minutes, and accepts an ID token only with a valid asymmetric signature (key chosen
  by `kid`, never `none` or `HS*`), the exact issuer, its client as audience (`azp` when there
  are several), a fresh `iat`, an unexpired `exp` and the nonce. Roles come from tenant rules at
  every sign-in; a person without a mapped role gets no account and no session. Client secrets
  are sealed with AES-256-GCM (key from `TLO_OIDC_SECRET_KEY`, tenant as associated data).
  Provider requests are pinned like webhooks (public `https://` addresses unless the operator
  allows otherwise). Only tenant-wide administrators configure the provider. Local accounts stay
  as a break-glass path.
- SAML 2.0 sign-in (P2.24, [ADR-0055](adr/0055-saml-login.md)) makes the API the service
  provider. Its XML reader refuses DOCTYPEs, entities, comments and processing instructions,
  and answers over 256 KiB. The assertion needs its own enveloped signature (signxml), checked
  with the stored certificates only (never one from the answer), SHA-256 or stronger, RSA ≥ 2048
  or EC; every value is read from the signed element, never from the document around it
  (signature wrapping). Issuer, audience, recipient, the request it answers, times and a
  persistent NameID are checked, and each assertion ID works once. The browser gets a one-time
  code (2 minutes) bound to the PKCE challenge of the tab that started the sign-in, never the
  assertion. A company has one provider kind (a database trigger).
- Rights per site and per customer (P2.25, [ADR-0056](adr/0056-customer-scoped-roles-and-audit-check.md)):
  each role is granted on one site or every site, and for one customer or every customer. A
  person limited to a customer sees and changes only that customer's load lists and plans,
  never another customer's nor those without a customer; site and customer must be covered by
  the same grant. Lists are filtered in SQL with the same rule, checked against it by a
  property test. Vehicles and articles stay the company's own data: only grants on every
  customer change them, and only tenant-wide data managers and administrators manage the
  customer register. API keys keep access to every customer.
- The audit trail is append-only and hash-chained per tenant (ADR-0027). `make audit-check`
  (P2.25) recomputes every tenant's chain with the read-only role `tlo_audit_reader` and prints
  each chain head; keeping that output outside the database and passing it back with
  `ANCHORS=file` also reveals a chain rewritten as a whole or cut at its end. The check
  fails closed: a login with more rights than the reader, a missing reader policy or a run that
  reads nothing is an error, and only a full intact run writes new anchors (`NEW_ANCHORS=file`).
- Penetration testing (SE-03, [ADR-0077](adr/0077-penetration-test-provider.md)): before the
  customer IT acceptance, a free self-test (OWASP ZAP baseline, ASVS level 2 and API Top 10
  checklists) and then a time-boxed grey-box test of the staging environment by an EU firm with
  certified testers, on synthetic data only, with a retest (P2.70). The full report stays outside
  this public repository; only a redacted attestation is published. The test is repeated every
  year and after major changes under the vulnerability management policy (P2.67).
- Specification requirements SE-01 to SE-05 (TLS, roles and audit log, vulnerability management,
  tenant isolation) are implemented and traced as the API grows; the
  [threat model](threat-model.md) maps each of them to a plan step.
