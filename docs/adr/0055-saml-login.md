---
status: accepted
date: 2026-12-27
---

# 0055 SAML 2.0 login: the API as service provider with signxml, a one-time code for the web app, one provider kind per tenant

## Context and Problem Statement

Plan step P2.24 adds SAML 2.0 next to OpenID Connect (ADR-0054), because many companies'
directories (ADFS, Shibboleth, older Entra ID and Okta set-ups) speak only SAML (IN-10, SE-02).
The account, role and session model of ADR-0054 should stay as it is. SAML raises its own
questions:

- **Flow.** The identity provider answers with an HTML form that the browser posts (HTTP-POST
  binding). The web app is a single-page app served as static files, and its session token
  lives in memory only (ADR-0038). It cannot receive a POST. Who receives the answer, and how
  is it bound to the browser that started the login (login CSRF)?
- **Trust in the assertion.** XML signatures are known for attacks that do not exist with JWS:
  signature wrapping (XSW), comments that cut a NameID, external entities (XXE) and entity
  expansion. Which checks make an assertion proof of who signed in, and nothing more?
- **Library.** Who checks XML signatures? We write no cryptography of our own.
- **Metadata.** How do both sides learn the other's entity ID, addresses and certificates, and
  how does a certificate rotation reach TLO?
- **API shape.** The OpenID Connect routes (`/v1/auth/oidc/...`) are published (ADR-0052). The
  sign-in page must know which kind of provider a company uses.

## Decision Drivers

- Safety first: a failed check refuses the login. There is no fallback to a weaker check, and
  an unsigned or partly signed answer is never used.
- Proven building blocks: SAML 2.0 Core, Bindings and Profiles (OASIS, 2005), Web Browser SSO
  profile; the published XSW attack catalogue (Somorovsky et al., "On Breaking SAML", USENIX
  Security 2012) as test input.
- Few moving parts: the same accounts, role rules, 403 `no_role` and session as ADR-0054.
- Reproducible development: no C library that must be installed by hand (Windows machines,
  the slim Docker image).
- The cheapest sound option: no paid service. Keycloak, already in CI, is also a SAML provider.
- Data minimisation (PD-01): no name and no e-mail address are stored.

## Considered Options

- **A.** The API is the SAML service provider; signatures are checked with **signxml**. The
  provider posts to an API route (ACS). The API checks the assertion, then sends the browser
  to the web app with a one-time code, which the web app exchanges for a session together with
  a verifier it kept since the start.
- **B.** As A, with **python3-saml** (OneLogin toolkit, `xmlsec` binding).
- **C.** As A, with **pysaml2**.
- **D.** The provider posts to a web app address and the web app forwards the `SAMLResponse`
  to the API.
- **E.** An identity broker that turns SAML into OpenID Connect (rejected in ADR-0054 already).

### Pros and cons of the rejected options

- **B.** Good, because it is a complete toolkit with many users. Bad, because the `xmlsec`
  binding needs `libxmlsec1` and must be built against the same `libxml2` as `lxml` (version
  mismatches fail at import); it is hard to install on Windows and adds C build tools to the
  image. Its settings model (one JSON per service provider) would sit beside our own.
- **C.** Good, because it covers almost all of SAML. Bad, because it calls the `xmlsec1`
  program through temporary files, which the image would have to ship. It is large and has
  had signature-verification flaws in that layer (CVE-2021-21239: a certificate taken from
  the message was trusted). We need a small part of it.
- **D.** Bad, because a static web server cannot take a POST and hand its body to a page
  without server code. Moving the `SAMLResponse` through the page also gives scripts on the
  page (T29) the whole assertion.
- **E.** As in ADR-0054: one more service per customer to run and secure.

## Decision Outcome

Chosen option: "A. The API is the SAML service provider with signxml". **signxml** (Apache 2.0)
is pure Python on **lxml** and **cryptography**. Both are already in the lock file (`lxml`
only for the tools until now; its wheels bundle `libxml2`, so nothing is built). signxml checks
the XML signature only. The SAML protocol checks below are our own code, kept small and
tested against the attack catalogue.

### Flow

1. The web app makes a verifier and keeps it, with the returned state, in `sessionStorage`
   (as in ADR-0054). It calls `POST /v1/auth/sso/start` with the tenant and the S256 challenge.
   For a SAML tenant, the API makes an AuthnRequest ID (`_` and 32 random bytes in hex) and a
   relay value (32 random bytes, base64url, 43 characters: SAML allows at most 80 bytes of
   `RelayState`). It stores only their SHA-256, the challenge and an expiry (10 minutes). It
   answers with the provider's sign-in URL (HTTP-Redirect binding: the deflated AuthnRequest
   and `RelayState`), `kind: "saml"` and the state `<tenant>.<relay>`. The web app shows the
   URL's host and leaves only on **Continue**, as for OpenID Connect (T34).
2. The AuthnRequest names our entity ID as `Issuer`, our ACS URL with the HTTP-POST binding
   and a `NameIDPolicy` with the persistent format. It is not signed (see below).
3. The provider posts `SAMLResponse` and `RelayState` to the API at
   `POST /v1/auth/saml/acs/{tenant}`. The API finds the open request by tenant and relay
   value **before** it parses any XML and before it takes one of the shared sign-in slots, so a
   post without a live request costs one database lookup (only a cheap base64 check comes
   first). It runs every check below, records the assertion ID against replay, and
   stores a one-time code (32 random bytes, hash only, valid 2 minutes) with the person's
   `sso_key` and mapped roles on the request. It answers `303 See Other` to the web app's
   `/auth/callback?code=...&state=<tenant>.<relay>`. Any refused answer deletes the request (a
   malformed or busy post leaves it to expire) and
   answers `303` to `/auth/callback?error=...` (`denied` when the provider answers with a
   failure status, `invalid` for every failed check, `busy` when too many
   logins run). The ACS never renders a page and never puts a session token in a URL.
4. The web app checks that the returned state is the one it kept, removes code and state from
   the address, and calls `POST /v1/auth/sso/callback` with state, code and verifier. The API
   deletes the request (one use only), checks the code, its expiry and `S256(verifier)`, and
   that the provider is still enabled with the same entity ID (its hash is stored with the code;
   saving new metadata also deletes the logins in progress). Only then does it replace the
   person's roles and open the session, or answer 403 `no_role`, exactly as in ADR-0054.

No cookie is involved, so the cross-site POST from the provider carries nothing a forger could
use (SameSite does not matter here). A valid answer posted into a victim's browser (login
CSRF) stops at step 4: the victim's tab holds no matching state and no verifier. A captured
`SAMLResponse` is useless without the verifier, and is refused anyway once its request is used.
Answers the browser did not ask for (provider-initiated SSO, no `InResponseTo`) are refused.

### Assertion checks

The ACS reads the form itself (`application/x-www-form-urlencoded`, at most 512 KiB, the two
fields only), so no multipart library is added. Every check below must pass, or the login is
refused (one `invalid` for all reasons; the log gets a short reason code, never XML content).

- **Parsing.** UTF-8 only, at most 256 KiB once decoded. lxml with entity resolution, DTD
  loading and network access off and huge trees refused. A document with a `DOCTYPE`, a
  comment or a processing instruction is refused (this also closes the NameID comment trick,
  CVE-2017-11427 and its relatives).
- **Structure.** One `Response` root with status `Success`; exactly one `Assertion` element in
  the whole document, as a direct child of the root; no `EncryptedAssertion`; no two elements
  with the same `ID`.
- **Signature.** The assertion must carry its own enveloped signature (a signature on the
  `Response` alone is not enough, and is not relied on when present). signxml checks it with
  exactly one reference, whose URI must be `#` and the assertion's `ID`, and only the
  enveloped-signature and exclusive canonicalisation transforms. Allowed: RSA (at least 2,048
  bits) and ECDSA with SHA-256, SHA-384 or SHA-512, for signature and digest; SHA-1 and
  everything else are refused.
- **Key.** Only the certificates stored for the tenant's provider are tried. `KeyInfo` in the
  message is ignored. Certificate dates are not checked: the certificate is a pinned key that
  the administrator chose (common SAML practice); the configuration view shows its expiry.
- **Signed data only.** Every value below is read from the element signxml returns as signed.
  The original tree is never read again after the signature check. That element must be the
  assertion found in the structure check (same `ID`). This is the core rule against signature
  wrapping.
- **Issuer** of the assertion equals the stored entity ID of the provider (and the response's
  `Issuer`, when present).
- **Audience.** Every `AudienceRestriction` contains our entity ID for the tenant.
- **Recipient and request.** A bearer `SubjectConfirmation` whose data has `Recipient` equal to
  our ACS URL, `InResponseTo` equal to the stored request ID (compared by hash) and
  `NotOnOrAfter` in the future (with the same 60 s leeway as the conditions). The unsigned `Destination` and `InResponseTo` of the response
  must match too when present.
- **Time.** `NotBefore` and `NotOnOrAfter` of the conditions with 60 s leeway; the assertion's
  `IssueInstant` not in the future and at most 10 minutes old.
- **Subject.** A `NameID` with the persistent format, 1 to 256 printable characters, text only.
  A `NameQualifier` or `SPNameQualifier`, when present, must name the provider and us.
- **Replay.** The assertion ID is stored (SHA-256) until its latest `NotOnOrAfter` plus the
  leeway; a second use is refused. The single-use request already stops replays; this table
  guards the same rule a second way.

### Accounts and roles

As in ADR-0054, with these differences:

- `sso_key` is the SHA-256 of `saml:`, the provider's entity ID, a line break and the NameID.
  The prefix keeps SAML keys apart from OpenID Connect keys, whose issuers start with
  `https://`. Transient and e-mail NameIDs are refused: an address can be given to someone else
  later, and a transient one would create a new account at every login.
- Roles come from one attribute, matched by its `Name` exactly (e.g. `groups`, or Entra's
  `http://schemas.microsoft.com/ws/2008/06/identity/claims/groups`). The text of each
  `AttributeValue` without child elements is one value. The same rules `value → (role, site)`
  are used, and roles are replaced at every login.

### One provider per tenant

A tenant has one identity provider: OpenID Connect **or** SAML. With both, one person would
have two accounts (two keys) and the sign-in page two buttons. Saving one kind while the other
exists answers 409; the database refuses it too (migration 0008), and both saves take the same
per-tenant lock. A company that moves from one kind to the other gets new accounts; the old
ones stay for the audit trail without a way to sign in.

### Routes

- `POST /v1/auth/sso/start` and `POST /v1/auth/sso/callback`: the public login steps for both
  kinds. The tenant's configured kind decides. The answer of `start` adds `kind`. The web app
  uses only these from now on.
- `POST /v1/auth/oidc/start` and `/callback` keep working unchanged, but are deprecated
  (schema and `Deprecation` header) and kept at least 12 months (ADR-0052).
- `POST /v1/auth/saml/acs/{tenant}`: the assertion consumer service (public).
- `GET /v1/auth/saml/metadata/{tenant}`: our service provider metadata (public,
  `application/samlmetadata+xml`). It is built from the settings and the UUID only, without a
  database lookup, so it does not tell whether a company exists. It holds the entity ID
  `<base>/v1/auth/saml/metadata/<tenant>` (one per tenant, so an assertion for one company is
  refused at another), the ACS URL (HTTP-POST), the persistent NameID format,
  `AuthnRequestsSigned="false"` and `WantAssertionsSigned="true"`.
- `GET`, `PUT` and `DELETE /v1/auth/saml/config`: the provider of the tenant, for tenant-wide
  administrators, closed to API keys, audited. The two kinds have separate configuration
  routes because their settings share only the role rules. The settings screen (P2.72) reads
  both.

### Provider metadata

The administrator gives either the provider's metadata XML or its metadata URL. From one
`EntityDescriptor` with an `IdPSSODescriptor` for SAML 2.0, the API stores the entity ID, the
HTTP-Redirect sign-in URL (`https://`) and up to 10 signing certificates (RSA at least 2,048
bits or EC P-256, P-384 or P-521). It refuses aggregates (`EntitiesDescriptor`) and metadata
without a usable certificate. `WantAuthnRequestsSigned="true"` is accepted (see the
implementation notes below). The parsing rules are those of the assertion; the size limit is 1 MiB.

- **URL.** Fetched through the pinned, SSRF-checked client of ADR-0054 (`tlo_api.outbound`,
  same `TLO_OIDC_PRIVATE_HOSTS` and `TLO_OIDC_ALLOW_HTTP` rules, same deadline). It is fetched
  at save, and again when a start finds it older than 24 hours. Only one request refreshes at a
  time, and at most once per 10 minutes after a failure. A failed refresh, or one whose entity
  ID changed, keeps the stored values; the configuration view shows why
  (`refresh_error`) next to the time of the last success (`metadata_refreshed_at`). This is how
  a provider's announced certificate rotation reaches TLO.
- **XML.** Stored once. On a rotation the administrator uploads the new metadata; providers
  usually publish the next certificate beside the current one ahead of time.

Metadata signatures are not checked: the administrator chooses the source, and HTTPS protects
the URL, as for the OpenID Connect discovery document.

### Settings and limits

- `TLO_SAML_BASE_URL`: the API's public address as browsers and providers reach it (e.g.
  `https://tlo.example.com/api`). The ACS URL and entity IDs are built from it, never from the
  request's own address (a reverse proxy changes that). SAML is on when it and
  `TLO_OIDC_REDIRECT_URI` (the web app's `/auth/callback`, shared by both kinds) are set.
- Starts share the per-tenant rate, the 1,000 open requests and the purge of ADR-0054. The ACS
  and the callback count against `TLO_MAX_CONCURRENT_LOGINS`. The ACS makes no outbound call,
  so a provider outage cannot block it.
- The web app's service worker must let the POST navigation to `/api/...` reach the network
  (checked by an end-to-end test).

### What this step does not do

- Signed AuthnRequests and encrypted assertions: both need a service provider key pair kept
  as a secret and rotated. HTTPS protects the transport, and the assertion holds a NameID and
  groups only. Keycloak's default "Client signature required" must be turned off and
  "Sign assertions" on (documented in `docs/integration/sso.md`).
- Provider-initiated SSO, the Artifact binding, single logout, federation aggregates, a
  subject taken from an attribute instead of the NameID.
- The administration screen (P2.72).

### Consequences

- Good, because a SAML login ends in the same account model, role rules and session as an
  OpenID Connect login, and the web app has one sign-in flow for both.
- Good, because no C library or external program is needed: development on Windows and the
  slim image stay as they are.
- Good, because the ACS works from stored certificates only: no outbound call at login.
- Bad, because the SAML protocol checks are our own code. The attack catalogue in the tests,
  a property test that mutates signed answers, and the `security-reviewer` mitigate it.
- Bad, because `signxml` and `lxml` (a C extension) become runtime dependencies of the API
  and need updates and scans.
- Bad, because providers that insist on signed AuthnRequests, encrypted assertions or
  non-persistent NameIDs cannot be used until a later step.
- Bad, because two published routes are deprecated and must be kept for 12 months.

### Owner decisions (2026-12-27)

The owner approved three points of this design:

- only persistent NameIDs in this step;
- no signed AuthnRequests and no encrypted assertions in this step;
- the web app moves to `/v1/auth/sso/start` and `/callback`, and `/v1/auth/oidc/start` and
  `/callback` are deprecated and kept at least 12 months.

### Implementation notes (2026-12-27)

- **`WantAuthnRequestsSigned` is not refused.** Keycloak publishes `"true"` in its realm
  metadata whatever each client needs (the per-client "Client signature required" decides),
  so refusing it would block the set-up of `docs/integration/sso.md`. TLO still sends
  unsigned requests; a provider that insists refuses the sign-in at its end, and the guide
  says how to turn the requirement off.
- **The XML reader is `tlo_api.auth.safe_xml`**, not `saml_xml`: it is not specific to SAML.
- **The mapped roles are computed at the answer** and stored with the one-time code (JSONB,
  not audited, gone at the callback), so the callback needs no XML; sites deleted in between
  are dropped at the callback as for OpenID Connect.
- **Refusal reasons reach the JSON log** (`reason` was not among the logged fields; this also
  fixes the OpenID Connect log lines of ADR-0054).
- **The one-kind trigger takes the advisory lock itself**, so the guard holds for any writer,
  not only for the service; the service recognises it by the constraint name the trigger sets.
- **One limit for both kinds.** OpenID Connect and SAML share one semaphore of
  `TLO_MAX_CONCURRENT_LOGINS`.
- **Unexpected errors of the signature library** (unknown algorithm URIs, an unreadable
  signature value) are refusals like any other, never a 500.
- **Dependencies.** signxml 5.6.1 brings tsp-client 1.3.0 and with it requests, urllib3,
  charset-normalizer, idna and certifi into the API's environment. The API never calls them:
  an import-linter contract forbids `requests`, `urllib3` and `tsp_client` in `tlo_api`, so
  every outbound call stays on the pinned client (T32). Both releases were a week old when
  adopted; they are pinned in `uv.lock` and scanned like every dependency.

## More Information

Requirements IN-10, SE-02, PD-01. Threats T32 (metadata URL), T34 (extended: SAML answers
bound to the browser, issuer, audience and recipient checks, replay) and T35 (new: XML
signature wrapping, XXE and entity expansion in SAML messages). Builds on ADR-0028, ADR-0038,
ADR-0052 and ADR-0054. Modules `tlo_api.auth.saml`, `tlo_api.auth.safe_xml`,
`tlo_api.auth.saml_service`, `tlo_api.auth.saml_routes`, `tlo_api.auth.sso_routes`,
`tlo_api.auth.sso_accounts`; migration 0008. Integration test against Keycloak:
`services/api/tests/test_saml_keycloak.py`.
