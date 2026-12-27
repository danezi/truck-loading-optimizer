# Single sign-on (OpenID Connect)

Your people can sign in to TLO with your company's identity provider, for example Keycloak,
Microsoft Entra ID, Okta or Google Workspace. They then need no TLO password, and their roles
come from your directory. Local accounts with a password keep working (ADR-0054).

TLO uses the OpenID Connect authorization code flow with PKCE (RFC 7636) and follows the OAuth
2.0 security best current practice (RFC 9700).

## What you need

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

## Setting it up

Until the settings screen arrives (plan step P2.72), an administrator uses the API with
their session token:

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
  (no `site_id`). Roles: `loader`, `dock_manager`, `planner`, `qhse`, `data_manager`,
  `admin`, `driver`.

The answer, and `GET /v1/auth/oidc/config` later, show the settings without the secret
(`has_client_secret`) and the `redirect_uri` to register in your provider.
`DELETE /v1/auth/oidc/config` turns single sign-on off for your company.

## How a sign-in works

1. On the sign-in page, the person enters the company number and chooses **Sign in with
   your company account**.
2. TLO shows your provider's address ("You will continue at login.example.com"). The person
   checks it and chooses **Continue**. Their browser goes to your provider, where they sign
   in as usual (with your MFA, if any).
3. The provider sends them back to TLO. TLO checks the answer: the state, the PKCE
   verifier, the ID token's signature, issuer, audience, age and nonce. It then reads the
   role claim.
4. The person's roles are **replaced at every sign-in** by what the rules give for their
   claim values. Your directory decides.

A person whose claim matches **no rule** gets no access: TLO creates no account and shows
"Your account has no access to TLO yet". If that person had an account before, its roles and
open sessions are removed at that moment.

## What TLO stores about a person

Nothing but a pseudonymous key: the SHA-256 of your issuer and the person's `sub`. TLO
stores no name, no e-mail address and no other claim. The audit trail records role changes
under that account's identifier, without the key.

## Good practice

- Keep **one local administrator account** (with a password) as a break-glass account: if
  your provider is down, single sign-on is down too.
- Sessions last `TLO_SESSION_TTL_S` (8 hours by default). Someone you disable in your
  directory loses access at their next sign-in, or when their session ends. TLO does not
  support single logout with the provider yet.
- Grant `admin` through a rule only to a small, well-guarded group.
- Map roles only from a claim your directory controls, never from one people can edit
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
| `TLO_OIDC_REDIRECT_URI` | The web app's `/auth/callback` address. Without it single sign-on is off. |
| `TLO_OIDC_SECRET_KEY` | At least 32 characters. Encrypts stored client secrets (AES-256-GCM). Keep it in your secret store; if it is lost, administrators enter their secrets again. |
| `TLO_OIDC_TIMEOUT_S` | Longest wait per provider request (default 5 s). All requests of one sign-in step take at most 12 s together. |
| `TLO_OIDC_PRIVATE_HOSTS` | Host names (comma-separated) of a self-hosted provider in your own network: only these may have private addresses. Metadata addresses stay refused. For single-tenant deployments: every company may name a listed host. |
| `TLO_OIDC_ALLOW_HTTP` | Allow `http://` providers. Development only; refused in production. |

Requests to providers go only to public `https://` addresses by default. The address is
resolved once and pinned, redirects are not followed, and every request has a deadline
(threat T32). A provider that uses a private certificate authority needs that authority in
the API container's trust store (`SSL_CERT_FILE`).

The provider sends the code and state to `/auth/callback` in the query string. The code is
useless without the verifier kept in the browser, but configure the web server not to log
query strings for that path. Limit requests per client to `/v1/auth/oidc/start` and
`/v1/auth/login` at the reverse proxy: the built-in limit counts per company.
