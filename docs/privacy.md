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
| Single sign-on account | A pseudonymous key (SHA-256 of the identity provider's issuer and the person's `sub`, or of the SAML entity ID and the persistent NameID), the login `sso.<key prefix>` and roles; no name, e-mail or other claim or attribute | Signing in with the company's identity provider (IN-10, ADR-0054, ADR-0055) | Until the account is deleted; the key never enters the audit trail; roles are replaced at every sign-in | P2.23, P2.24 |
| Sign-in sessions | Token hash, account, expiry | Keeping a user signed in | Until logout or expiry; expired sessions are purged at the next login | P1.27 |
| Single sign-on requests | SHA-256 of state and nonce (SAML: of state, request ID and one-time code), PKCE challenge, expiry; for SAML, between the provider's answer and the callback, the account key and the mapped roles | Completing one sign-in with the identity provider | Used once, at most 10 minutes (a SAML code 2 minutes); expired requests are purged at the next start | P2.23, P2.24 |
| Used SAML assertion IDs | SHA-256 of the assertion ID, expiry | An answer of the provider works once (replay) | Until the assertion could no longer be accepted (minutes); purged at the next answer | P2.24 |
| Login attempts | Failed logins in a row, lock time | Protection against guessing | Reset at the next successful login | P1.27 |
| Customer | The name of a customer of the tenant and an optional ERP reference; no address, contact or person. Use a company name or a pseudonymous reference, never a private person's name: earlier names stay in the audit trail | Limiting rights to customers and grouping load lists and plans (SE-02, LI-04, ADR-0056) | Never deleted, only archived: lists, plans and the audit trail name it; its row images stay in the audit trail (ADR-0027 retention) | P2.25 |
| Audit trail | User, time and reason of a plan change | Traceability of safety-relevant changes | Configurable per customer | P1.26 |
| Signatures | Driver and dock supervisor signature on a plan | Proof of handover | Configurable per customer | P2.07 |
| Photos | Measurement photos and depth scans of items; proof photos of finished loads (faces and plates blurred) | Measurement, proof in disputes | Measurement photos and scans: in memory only, never stored or sent to a provider, measured by our own vision worker (ADR-0073); proof photos: configurable per customer | P2.05 |
| Reference-set photos (internal) | Photos and scans of the 200 reference parcels, EXIF removed, people measuring under pseudonyms | Vision acceptance (§11.1) | Until the Phase 3 acceptance plus 12 months, owner's encrypted EU storage ([protocol](vision-reference-parcels.md)) | P2.13 |
| Vehicle registration | Registration number of a vehicle; personal data where it belongs to a person, e.g. a sole trader | Telling vehicles apart on the screen | Until somebody empties the field; an archived vehicle keeps it for the plans that used it | P1.38 |
| Free text in load lists | Names of stops, groups and lists (also from a file's name), remarks; may name a customer | Planning the tour and loading in the right order | As long as the list exists: the app cannot delete a list yet, configurable periods come with P2.09; the forms ask for no private names or addresses | P1.38 |
| Technical logs | Request metadata without request bodies | Operation and security | Short, configurable | P1.25 |
| API keys | A key's label (a system name such as "SAP ERP production", never a person's), scopes, expiry and last use; the key itself only as a hash | Authenticating machine clients (IN-01); keys belong to systems, never to a person or a hand-held device of one worker (IA-01: the request log and last use would track that person) | Kept after revocation or expiry, so that audit entries keep naming a record; deleted with the tenant | P2.18 |
| Idempotent answers | The first answer to a POST that creates or changes records, sent with an `Idempotency-Key` (it may contain names and lines of load lists, plans or signatures), the caller (`user:<id>` or `key:<id>`) and the SHA-256 of the key and of the request | Letting a client retry a POST safely without acting twice (IN-01, ADR-0052) | 24 hours; a purge across tenants deletes expired answers every 10 minutes; only successful answers, at most 1 MB each; never for account or key routes; never audited or logged | P2.19 |
| Webhooks | A webhook's label (a system name, never a person's), its address (no credentials in it: it is audited) and events; per delivery the event body (identifiers and states only: plan, vehicle and load-list identifiers, plan status), attempts, HTTP status and an error code | Telling the tenant's own systems that a plan is ready (IN-01, ADR-0053) | Subscriptions until the tenant is deleted (disabled, never deleted, audited); deliveries 30 days after creation once delivered or dead, deleted by an hourly purge across tenants; secrets never stored | P2.20 |
| Assistant sentences | What a user types to the assistant and the model's answers in the same conversation; may hold what a user types | Turning a request into proposed actions (AS-01 to AS-03) | In memory for at most 30 minutes after the last turn, bound to the account and never logged; provider: zero retention under the DPA (ADR-0072) | P2.56 |
| Voice clips and transcripts | A spoken command at the dock (at most 15 s); may capture other voices | Voice input (AS-05) | Audio kept in memory only and dropped after transcription; provider: zero retention under the DPA (ADR-0072) | P2.58 |

Hosting processor (ADR-0076): none yet. The recommended provider is Scaleway (an EU company),
region Paris, with a backup copy in another EU region. It becomes a processor only once the
owner opens the account and signs its data processing agreement; it is then named as a
sub-processor in the customers' agreements (PD-03). It will hold every category in the table
above, the technical logs (30 days by default, no query strings and no full client addresses)
and the backups (30 days by default). Data erased on request stays in the backups until they
expire.

Processors for AI (ADR-0072): none by default. AI is off unless the owner switches it on;
development and the corpus evaluation use a self-hosted open-weight model, so no data leaves our
machines. In production the owner chooses Mistral on its EU endpoint or self-hosting in the EU
(the processor is then the hosting provider of P2.16, ADR-0076); either is a sub-processor of
our customers and is named in their data processing agreements before AI is turned on for a
tenant (PD-03).
Voice input at the dock is push-to-talk only; in Germany a device with a microphone at the
workplace can need the works council's co-determination (BetrVG §87(1) no. 6), which the
customer settles before turning it on.

Not collected: individual loading times or performance per worker (IA-01), location of people. No
field asks for private contact data, but the free texts above can hold what a user types or imports:
tell your staff to use a customer number or a town. Indicators stay aggregated per dock or site.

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
necessary preference storage they need no consent banner. The same holds for the arrangement of the
plan screen (widths, open panels, 3D view or drawing) under `tlo.workspace`. After signing in, the number of the
company is kept under `tlo.company` so that nobody has to type it again; it stays after signing out
and says which company uses the device, not which person. It can also come with a link
(`?company=`). The user name and the password are never stored; when a session ends, the form still
knows the name from memory until the page is closed or the entries are discarded. The session token is
held in memory only, never in local or session storage. A company sign-in (single sign-on) keeps,
in this tab's session storage under `tlo.sso.pending`, the state and the PKCE verifier of the sign-in
in progress and the page to return to: no personal data, deleted when the identity provider sends
the person back, and ignored after 10 minutes (ADR-0054). The server marks every answer
`Cache-Control: no-store`, so the browser keeps no copy of the data. Fonts and icons are bundled with the app, so the browser
makes no request to a third party (see [assets](assets.md)). The service worker keeps the app's own
files (page, scripts, styles, fonts, icons) in the browser's Cache Storage (`tlo-shell-*`) so that the
installed app opens without a network; it never stores an answer of the API, so no plan, list or
account and no personal data (ADR-0046). This storage is strictly necessary for a service the user
asks for (opening the app offline, ePrivacy Directive Art. 5(3)), like the local preferences, and
goes with the site's data.

## Development

- Never put production data (customer names, addresses, shipment contents) in issues, tests or
  fixtures; use synthetic data.
- Secrets and personal configuration stay in `.env`, which is never committed.
- Storybook telemetry and its version check are off. Its development interface may still fetch
  the public news feed of storybook.js.org, without project data.
