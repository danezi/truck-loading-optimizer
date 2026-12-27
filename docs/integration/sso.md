# Single sign-on (OpenID Connect and SAML 2.0)

Your people can sign in to TLO with your company's identity provider, for example Keycloak,
Microsoft Entra ID, Okta, Google Workspace or AD FS. They then need no TLO password, and their
roles come from your directory. Local accounts with a password keep working.

A company uses **one** provider, of one kind:

- **OpenID Connect** (ADR-0054): the authorization code flow with PKCE (RFC 7636), following
  the OAuth 2.0 security best current practice (RFC 9700). Prefer it when your provider
  offers both.
- **SAML 2.0** (ADR-0055): the Web Browser SSO profile, for providers that speak only SAML.
  See [SAML 2.0](#saml-20) below.

To switch kinds, remove the current provider first (`DELETE` on its `config`); saving the
other kind while one exists is refused with `409`.

## OpenID Connect: what you need

- An administrator of **all sites** of your company in TLO.
- A client (an "app registration") in your identity provider:
    - flow: authorization code, with PKCE (`S256`);
    - redirect address: the one TLO shows as `redirect_uri` (below), for example
      `https://tlo.example.com/auth/callback`;
    - either a **public client** (PKCE only), or a **confidential client** with a client
      secret, if the operator has set `TLO_OIDC_SECRET_KEY`;
    - a claim in the **ID token** that lists the person's groups or roles, for example
      `groups` (Keycloak: a "Group Membership" mapper with "Full group path" off; Entra ID:
      the `groups` or `roles` claim).

## OpenID Connect: setting it up

In TLO, an administrator of all sites opens **Settings** → **Set up single sign-on**, chooses
**OpenID Connect**, fills in the fields below, adds the rules and saves. The screen then shows
the redirect URI to register at your provider (with a copy button) and whether a client secret
is stored; the secret itself is never shown again. A provider set up on the screen is saved
switched off: turn it on once the redirect URI is registered. The user guide walks through it.

The same settings can be set with the API and the session token of such an administrator, for
example from a deployment script:

```http
PUT /v1/auth/oidc/config
Authorization: Bearer <session token of an administrator of all sites>
Content-Type: application/json

{
  "issuer": "https://login.example.com/realms/acme",
  "client_id": "tlo",
  "client_secret": null,
  "scopes": [],
  "role_claim": "groups",
  "rules": [
    {"value": "tlo-planners", "role": "planner"},
    {"value": "tlo-dock-hamburg", "role": "dock_manager", "site_id": "<site id>"},
    {"value": "tlo-admins", "role": "admin"}
  ],
  "enabled": true
}
```

- `issuer` is your provider's issuer, exactly as its discovery document
  (`<issuer>/.well-known/openid-configuration`) states it. TLO reads that document when you
  save: a wrong issuer is refused with `422` and the reason.
- `client_secret`: `null` for a public client; a value to store a secret (encrypted, never
  shown again); leave the field out to keep the stored one.
- `scopes`: extra scopes besides `openid`, if your provider needs one to put the groups
  into the token.
- `role_claim`: the claim that holds the groups. A dotted path reaches nested claims, for
  example `realm_access.roles`. A claim name that itself contains dots, for example
  `https://example.com/roles`, is found first.
- `rules`: each claim value grants one role, on one site (`site_id`) or on every site
  (no `site_id`), for one customer (`customer_id`, ADR-0056) or for every customer (no
  `customer_id`). Roles: `loader`, `dock_manager`, `planner`, `qhse`, `data_manager`,
  `admin`, `driver`.

The answer, and `GET /v1/auth/oidc/config` later, show the settings without the secret
(`has_client_secret`) and the `redirect_uri` to register in your provider.
`DELETE /v1/auth/oidc/config` turns single sign-on off for your company.

## SAML 2.0

### What you need

- An administrator of **all sites** of your company in TLO.
- The operator has set `TLO_SAML_BASE_URL` (see [For operators](#for-operators)).
- In your identity provider, a SAML service provider (Keycloak: a client with protocol
  `saml`; Entra ID: an enterprise application; AD FS: a relying party trust) with:
    - **entity ID** (Keycloak: client ID): TLO's entity ID for your company,
      `<TLO_SAML_BASE_URL>/v1/auth/saml/metadata/<company number>`. That address also
      serves TLO's metadata, which most providers can import;
    - **assertion consumer service** (HTTP-POST): `<TLO_SAML_BASE_URL>/v1/auth/saml/acs/<company number>`;
    - **signed assertions** (Keycloak: "Sign assertions" on). TLO refuses an assertion
      without its own signature, even inside a signed response. SHA-256 or stronger, RSA
      keys of 2048 bits or more, or EC P-256/384/521;
    - **unsigned requests accepted** (Keycloak: "Client signature required" off). TLO does
      not sign its requests yet; a provider that insists refuses the sign-in at its end;
    - **no encryption** of the assertion (TLS protects it on the way);
    - **NameID format persistent** (Keycloak: "Name ID format" `persistent` and "Force name
      ID format" on). An e-mail address or a transient NameID is refused: a person must keep
      the same key, and an e-mail address is personal data TLO does not want;
    - an **attribute** with the person's groups or roles (Keycloak: a "Group list" mapper,
      attribute name for example `tlo-roles`, "Full group path" off, "Single group
      attribute" off).

### Setting it up

In TLO: **Settings** → **Set up single sign-on**, choose **SAML 2.0**, give the metadata
address or paste the metadata document, the attribute with the groups and the rules, and
save. The screen then shows the entity ID and the answer address (ACS) to register, the
signing certificates with their end dates, and a warning when the metadata could not be read
again. With the API:

```http
PUT /v1/auth/saml/config
Authorization: Bearer <session token of an administrator of all sites>
Content-Type: application/json

{
  "metadata_url": "https://login.example.com/realms/acme/protocol/saml/descriptor",
  "role_attribute": "tlo-roles",
  "rules": [
    {"value": "tlo-planners", "role": "planner"},
    {"value": "tlo-dock-hamburg", "role": "dock_manager", "site_id": "<site id>"}
  ],
  "enabled": true
}
```

- Give your provider's metadata either as `metadata_url` (TLO reads it now and again at a
  sign-in when it is older than 24 hours, so a new signing certificate is picked up) or
  pasted as `metadata_xml`. Leave both out to keep the stored metadata and change only the
  rules. TLO takes from it the entity ID, the HTTP-Redirect sign-in address (`https://`) and
  up to 10 signing certificates. A federation file with many providers is refused: give the
  metadata of your provider only.
- `role_attribute`: the exact name of the attribute; every value of it is matched against the
  `rules` (same roles as for OpenID Connect).

The answer, and `GET /v1/auth/saml/config` later, show the stored provider, the certificates
(SHA-256 fingerprint, subject, end date) with `refresh_error` if the last refresh failed, and
the `sp_entity_id` and `acs_url` to register. `DELETE /v1/auth/saml/config` turns SAML sign-in
off for your company.

**Certificates.** TLO trusts exactly the stored certificates, not the certificate an answer
carries, and does not check their dates: the provider's key is pinned. To rotate a key,
publish the new certificate next to the old one in your metadata before you switch (with a
`metadata_url` TLO reads it within 24 hours; with pasted metadata, save it again). Remove the
old certificate after the switch.

## How a sign-in works

1. On the sign-in page, the person enters the company number and chooses **Sign in with
   your company account**.
2. TLO shows your provider's address ("You will continue at login.example.com"). The person
   checks it and chooses **Continue**. Their browser goes to your provider, where they sign
   in as usual (with your MFA, if any).
3. The provider sends them back to TLO, which checks the answer:
    - OpenID Connect: the state, the PKCE verifier, the ID token's signature, issuer,
      audience, age and nonce; then it reads the role claim;
    - SAML: the provider's browser form posts the answer to the API, which checks the
      signature with the stored certificates, the issuer, audience, recipient, the request
      it answers, the times (one minute of clock difference allowed) and that the assertion
      was not used before. The browser then gets a one-time code (2 minutes) that only the
      tab that started the sign-in can redeem (PKCE).
4. The person's roles are **replaced at every sign-in** by what the rules give for their
   claim or attribute values. Your directory decides.

A person whose values match **no rule** gets no access: TLO creates no account and shows
"Your account has no access to TLO yet". If that person had an account before, its roles and
open sessions are removed at that moment.

## What TLO stores about a person

Nothing but a pseudonymous key: the SHA-256 of your issuer and the person's `sub`
(OpenID Connect), or of your entity ID and the person's persistent NameID (SAML). TLO stores
no name, no e-mail address and no other claim or attribute. The audit trail records role
changes under that account's identifier, without the key.

## Good practice

- Keep **one local administrator account** (with a password) as a break-glass account: if
  your provider is down, single sign-on is down too.
- Sessions last `TLO_SESSION_TTL_S` (8 hours by default). Someone you disable in your
  directory loses access at their next sign-in, or when their session ends. TLO does not
  support single logout with the provider yet.
- Grant `admin` through a rule only to a small, well-guarded group.
- Map roles only from a claim or attribute your directory controls, never from one people can edit
  themselves (for example user attributes in a self-service profile).
- If your issuer is shared by many organisations (such as `https://accounts.google.com`),
  anyone with an account there can sign in at that provider. Your rules must then match a
  value only your organisation has (for Google, a group or the `hd` domain claim), never a
  value any account can get.
- Anyone who knows your company number can see your issuer and client id (that is normal for
  single sign-on) and can use up the sign-in starts per minute. Ask your operator to limit
  requests per client at the reverse proxy.

## For operators

| Variable | Meaning |
| --- | --- |
| `TLO_OIDC_REDIRECT_URI` | The web app's `/auth/callback` address. Without it single sign-on (both kinds) is off. |
| `TLO_SAML_BASE_URL` | The API's public address as identity providers and browsers reach it, for example `https://api.tlo.example.com` (no trailing slash, query or fragment; `https://` unless `TLO_OIDC_ALLOW_HTTP`). It becomes part of every company's entity ID: changing it means registering TLO again at every SAML provider. Without it SAML sign-in is off. |
| `TLO_OIDC_SECRET_KEY` | At least 32 characters. Encrypts stored client secrets (AES-256-GCM). Keep it in your secret store; if it is lost, administrators enter their secrets again. |
| `TLO_OIDC_TIMEOUT_S` | Longest wait per provider request (default 5 s). All requests of one sign-in step take at most 12 s together. |
| `TLO_OIDC_PRIVATE_HOSTS` | Host names (comma-separated) of a self-hosted provider (OpenID Connect or SAML metadata) in your own network: only these may have private addresses. Metadata addresses stay refused. For single-tenant deployments: every company may name a listed host. |
| `TLO_OIDC_ALLOW_HTTP` | Allow `http://` providers. Development only; refused in production. |

Requests to providers (OpenID Connect discovery, keys and tokens; SAML metadata) go only to
public `https://` addresses by default. The address is
resolved once and pinned, redirects are not followed, and every request has a deadline
(threat T32). A provider that uses a private certificate authority needs that authority in
the API container's trust store (`SSL_CERT_FILE`).

The provider sends the code and state to `/auth/callback` in the query string. The code is
useless without the verifier kept in the browser, but configure the web server not to log
query strings for that path. Limit requests per client to `/v1/auth/sso/start`,
`/v1/auth/saml/acs/` and `/v1/auth/login` at the reverse proxy: the built-in limit counts per
company. The SAML answer address accepts form posts of up to 512 KiB.

The web app uses `/v1/auth/sso/start` and `/v1/auth/sso/callback` for both kinds. The older
`/v1/auth/oidc/start` and `/v1/auth/oidc/callback` still work until 2027-12-27; their answers
carry `Deprecation`, `Sunset` and `Link` headers (RFC 9745, RFC 8594).
