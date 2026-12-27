---
status: accepted
date: 2026-12-27
---

# 0054 OpenID Connect login: code flow with PKCE through the API, roles mapped from claims, local accounts kept

## Context and Problem Statement

Plan step P2.23 lets the people of a tenant sign in with their company's identity provider
(Keycloak, Microsoft Entra ID, Okta, Google Workspace ...) instead of a TLO password (IN-10,
SE-02). Their roles must come from the directory, so that joiners and leavers are handled
there. Local accounts (ADR-0028) stay for small firms and private users. This raises five
questions:

- **Flow.** The web app is a single-page app and keeps its session token in memory only
  (ADR-0038). Who talks to the identity provider, and how is the answer bound to the browser
  that started the login (login CSRF, code injection, mix-up)?
- **Trust in the ID token.** Which checks make a token from the provider proof of who signed
  in, and nothing more?
- **Roles.** How do directory groups become TLO roles, and what happens to a person the
  mapping does not cover?
- **Secrets and data.** Where does a client secret live; what is stored about the person
  (PD-01)?
- **SSRF.** A tenant administrator chooses the issuer address, and the API then sends
  requests there, as for webhooks (ADR-0053).

## Decision Drivers

- Safety first: a failed check refuses the login. There is no fallback to a weaker check.
- Proven building blocks: OpenID Connect Core 1.0, RFC 7636 (PKCE), RFC 9700 (OAuth 2.0
  security best current practice), RFC 9207 (`iss` in the authorization response). JOSE
  signatures come from a maintained library; we write no cryptography of our own.
- Few moving parts: the same opaque session token as a local login, so that every route,
  every role check and logout work unchanged.
- The cheapest sound option: no paid service. Keycloak runs in a container for tests.
- Data minimisation (PD-01): no name and no e-mail address are stored.

## Considered Options

- **A.** The API is the OpenID client (code flow with PKCE): the browser holds the PKCE
  verifier, the API holds state and nonce, exchanges the code and opens a TLO session.
- **B.** The web app is the OpenID client (public client in the browser) and sends the ID
  token to the API.
- **C.** A separate identity broker (Keycloak, Dex, oauth2-proxy) in front of TLO for every
  tenant.

### Pros and cons of the rejected options

- **B.** Good, because the API makes no outbound call at login. Bad, because tokens of the
  provider then pass through the browser and its history. Each provider's browser
  registration (CORS on the token endpoint) differs. A confidential client is impossible, so
  many enterprise providers would refuse the setup.
- **C.** Good, because it supports every protocol. Bad, because it is one more service to run,
  secure and update for each customer, and small firms do not need it. SAML (P2.24) can still
  be added to the API itself.

## Decision Outcome

Chosen option: "A. The API is the OpenID client". The library is **PyJWT** with
**cryptography** (both widely used and maintained; MIT and Apache/BSD licences). PyJWT checks
the JWS signatures of ID tokens. `cryptography` also gives AES-GCM for the client secret.

### Flow

1. The web app makes a PKCE verifier (32 random bytes, base64url) and keeps it in
   `sessionStorage`, with the state the API returns. It calls `POST /v1/auth/oidc/start` with
   the tenant and the S256 challenge. The API refuses a provider whose discovery document
   lists `code_challenge_methods_supported` without `S256`; a document that lists no methods
   is accepted, because many providers support S256 without saying so.
2. The API makes `state = <tenant>.<32 random bytes>` and a nonce. It stores only their
   SHA-256, the challenge and an expiry (10 minutes) in `oidc_login_requests`. It answers with
   the provider's authorization URL (`response_type=code`, `scope=openid ...`, `state`,
   `nonce`, `code_challenge`, `code_challenge_method=S256`, the fixed `redirect_uri`) and the
   state. The web app shows the URL's host and leaves only when the person chooses
   **Continue**: a tenant administrator chooses the provider, so a link with another
   company's number must not take anyone to a look-alike login page unseen (T34).
3. The provider sends the browser back to `TLO_OIDC_REDIRECT_URI` (the web app's
   `/auth/callback`). The web app compares the returned `state` with the one it kept. It sends
   `POST /v1/auth/oidc/callback` with state, code, verifier and the `iss` parameter when there
   is one, then deletes what it kept.
4. The API deletes the login request (one use only, success or not) and checks the expiry,
   that `S256(verifier)` equals the stored challenge and, when given, that `iss` equals the
   issuer (RFC 9207). When the discovery document says
   `authorization_response_iss_parameter_supported`, `iss` is required. It then exchanges the code at the token endpoint with the verifier and
   the client's credentials, checks the ID token, maps the roles and opens a TLO session (the
   same opaque token, hash and lifetime as ADR-0028).

The verifier never leaves the browser before step 3, and the state the browser checks comes
from its own storage. So a code or state planted by somebody else (login CSRF, code
injection) cannot complete in another browser. A stolen code alone is useless without the
verifier.

### ID token checks

Every check below must pass, or the login is refused (401, one message for all reasons):

- the signature, with a key of the provider's JWKS chosen by `kid`;
- the algorithm: only the asymmetric ones (`RS256/384/512`, `PS256/384/512`,
  `ES256/384/512`) matching the key type, never `none` or `HS*`;
- `iss` equals the configured issuer exactly, which is also the discovery document's
  `issuer`;
- `aud` contains the client id; with several audiences, `azp` equals the client id;
- `exp` in the future and `iat` not in the future (60 s leeway), `iat` at most 10 minutes
  old;
- `nonce` equals the stored nonce (compared by hash);
- `sub` present, at most 255 characters.

The JWKS is cached for an hour. The key type, curve and `alg` checks read the provider's own
JWK, kept next to each parsed key. A token with an unknown `kid` makes the API fetch the keys
again, at most once a minute per key set address (`jwks_uri`), so that key rotation works and an unknown `kid`
cannot be used to flood the provider. The access token is not used.

### Roles

Each tenant configures a claim (a dotted path, e.g. `groups` or `realm_access.roles`) and
rules `value → (role, site or every site)`. The claim may hold a string or a list of strings;
other types are ignored. At **every** login the roles of the person are replaced by the
mapped ones, because the directory decides. A person with **no** mapped role gets no
account and no session (403 `no_role`). If such a person had an account, its roles and
sessions are deleted at that moment. Rules may only name the tenant's own sites (checked at
save; a foreign key enforces it too). A rule may grant `admin` on every site: the directory is
then trusted with that, which is the tenant's decision.

### Accounts and data

An SSO account is a `users` row without a password hash. It has an `sso_key`, the SHA-256
of `issuer`, a line break and `sub`, unique per tenant, and a pseudonymous login
`sso.<first 40 hex digits of sso_key>`. Name, e-mail and other claims are not stored. A
database check allows either a password or an `sso_key`, never both, and never neither. A
local login with an SSO account's login is refused like any wrong password. The audit trigger
drops `sso_key` along with the login and the hashes. Accounts are created on the first login
with a mapped role ("just in time"). Local logins starting with `sso.` are refused when an
account is created, and a clash made otherwise refuses the sign-in (never a server error).

### Configuration per tenant

One provider per tenant in `oidc_providers`: issuer, client id, an optional client secret,
extra scopes, the role claim, the rules and an enabled flag. It is audited, without the
secret. A tenant-wide administrator manages it (`GET`/`PUT`/`DELETE /v1/auth/oidc/config`).
These routes are not open to API keys. Saving fetches the discovery document once, so a wrong
issuer is reported at once.

- **Client secret.** Encrypted with AES-256-GCM. The key is derived with HKDF-SHA256 from
  `TLO_OIDC_SECRET_KEY` (at least 32 characters, from the environment, never in the
  database). The tenant id is bound as associated data, so a ciphertext copied to another
  tenant does not decrypt. The secret is never returned; `GET` says only whether one is set.
  Without `TLO_OIDC_SECRET_KEY`, only public clients (PKCE without a secret) can be saved.
- **Client authentication** at the token endpoint: `client_secret_basic` with a secret, else
  `none` (public client with PKCE).

### Outbound requests (SSRF)

Discovery, JWKS and token requests use the pinned-address connection of the webhooks
(ADR-0053), moved to `tlo_api.outbound`. The address is resolved once and pinned, redirects
are not followed, and answers are capped at 1 MiB. Each request waits at most
`TLO_OIDC_TIMEOUT_S`, and all requests of one start or callback together at most 12 s (or half
of a shorter request timeout), so the web app, which waits 15 s, gets the answer. Name lookups
run on their own small pool, apart from the webhooks', with two lookups per tenant at once,
and a provider's addresses are reused for 60 s (checked again at every use): people of one
company signing in at a shift start do not block each other, and a slow webhook receiver
cannot block sign-ins (T33). A provider that cannot be reached now (busy lookup, timeout,
network, HTTP 5xx) gives 503, not a refusal; the browser then starts a new sign-in.

The issuer and every endpoint must be `https://` and must resolve to public addresses. An
address that does not resolve and one that is not public give the same message, so an
administrator cannot use the settings to learn internal names (T32). Two settings relax this:

- `TLO_OIDC_PRIVATE_HOSTS`: host names, comma-separated, of a self-hosted provider on the
  internal network. Only these may be local names or private addresses; link-local and cloud
  metadata addresses (`169.254.0.0/16`, `fe80::/10`, `fd00:ec2::254`, `100.100.100.200`) stay
  refused even then. Every tenant of the deployment may name a listed host, so it suits
  single-tenant (self-hosted) deployments. The operator decides it; tenants do not.
- `TLO_OIDC_ALLOW_HTTP` for development and tests only (refused in production).

### Abuse limits

`start` is public and writes a row, so:

- it is limited per tenant and minute (`TLO_LOGIN_RATE_PER_MIN`, 429);
- a tenant may have at most 1,000 open login requests (429);
- expired requests are purged at each start.

`callback` makes outbound calls, so at most `TLO_MAX_CONCURRENT_LOGINS` callbacks run at
once (503 beyond).

### What this step does not do

- Single logout with the provider (RP-initiated or back-channel logout) is not done. A person
  disabled in the directory loses access at their next login attempt, or when the TLO session
  ends (`TLO_SESSION_TTL_S`, 8 h by default).
- Rotating `TLO_OIDC_SECRET_KEY` is not automated. The sealed secret starts with a version
  byte, so a later step can add a second key; until then a new key means administrators enter
  their client secrets again.
- The administration screen for the provider is a separate step (P2.72). Until then
  administrators use the API (`docs/integration/sso.md`).

### Consequences

- Good, because every route, role check and logout work unchanged: an SSO login ends in the
  same session as a local one.
- Good, because the directory decides roles at every login, and an unmapped person gets
  nothing.
- Good, because no personal data of the person is stored, only a pseudonymous key.
- Bad, because three new dependencies (`pyjwt`, `cryptography`, `cffi`) need updates and
  scans (`cryptography` is already the de-facto standard and gets security fixes quickly).
- Bad, because a provider outage blocks SSO logins. Local accounts still work, and an
  administrator should keep one local tenant-wide admin account as a break-glass account
  (documented).
- Bad, because losing `TLO_OIDC_SECRET_KEY` makes the stored client secrets unreadable:
  administrators then enter them again.

## More Information

Requirements IN-10, SE-02, PD-01. Threats T01, T21, T32 (SSRF), T34 (new: identity provider
trust, token substitution and login CSRF). Modules `tlo_api.auth.oidc`, `tlo_api.auth.oidc_service`,
`tlo_api.auth.oidc_routes`, `tlo_api.outbound`; migration 0007. Web: `app/SignIn.tsx`,
`app/SsoCallback.tsx`. Integration test against Keycloak:
`services/api/tests/test_oidc_keycloak.py`.
