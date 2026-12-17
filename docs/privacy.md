# Privacy

TLO is designed to process as little personal data as possible (GDPR, specification §9.3) and to
stay out of the high-risk category of the EU AI Act (specification §9.4).

## Principles

- **Minimisation (PD-01):** the system mainly processes data about goods. Personal data is
  limited to user accounts, signatures and logs.
- **Photos (PD-02):** photos are not used to identify people; faces and licence plates are
  blurred when needed.
- **Records and contracts (PD-03):** record of processing activities, data processing agreement
  (GDPR art. 28) and configurable retention periods.
- **No worker monitoring (IA-01, IA-02):** the product optimises the load, not the people.
  Indicators stay aggregated per dock or site; there is no individual ranking or performance
  tracking of workers.
- **Transparency (IA-03):** users know when they talk to an AI and which data comes from an AI
  estimate.

## Personal data inventory

The first inventory of the personal data TLO will process (record of processing, PD-03). It is
updated by every step that adds personal data.

| Data | Examples | Purpose | Retention | Introduced by |
| --- | --- | --- | --- | --- |
| User account | Login identifier (may be a work e-mail), password hash, roles per site; no name | Authentication and access control | Until the account is deleted; the login never enters the audit trail, so it stays erasable | P1.27 |
| Sign-in sessions | Token hash, account, expiry | Keeping a user signed in | Until logout or expiry; expired sessions are purged at the next login | P1.27 |
| Login attempts | Failed logins in a row, lock time | Protection against guessing | Reset at the next successful login | P1.27 |
| Audit trail | User, time and reason of a plan change | Traceability of safety-relevant changes | Configurable per customer | P1.26 |
| Signatures | Driver and dock supervisor signature on a plan | Proof of handover | Configurable per customer | P2.07 |
| Photos | Items and finished loads (faces and plates blurred) | Measurement, proof in disputes | Configurable per customer | P2.05 |
| Technical logs | Request metadata without request bodies | Operation and security | Short, configurable | P1.25 |

Not collected: individual loading times or performance per worker (IA-01), location of people,
private contact data. Indicators stay aggregated per dock or site.

The [threat model](threat-model.md) covers the information-disclosure threats to these data.

## This documentation site

The site loads no external fonts and no third-party scripts: the theme uses system fonts, and
external assets (such as the Mermaid diagram library) are downloaded at build time by the
Material privacy plugin and served from the site itself. The only exception is a compatibility
script (ResizeObserver polyfill) that the theme fetches from unpkg.com on very old browsers that
lack this standard feature; current browsers never load it.

## Web app

The web app keeps three display preferences in the browser's local storage under
`tlo.preferences`: language, unit system (metric or imperial) and theme. They are not personal
data, are never sent to the server and disappear with the browser's site data; as strictly
necessary preference storage they need no consent banner. After signing in, the number of the company
is kept under `tlo.company` so that nobody has to type it again; it identifies no person. The user
name and the password are never stored. The session token is held in memory
only, never in local or session storage. Fonts and icons are bundled with the app, so the browser
makes no request to a third party (see [assets](assets.md)).

## Development

- Never put production data (customer names, addresses, shipment contents) in issues, tests or
  fixtures; use synthetic data.
- Secrets and personal configuration stay in `.env`, which is never committed.
- Storybook telemetry and its version check are off. Its development interface may still fetch
  the public news feed of storybook.js.org, without project data.
