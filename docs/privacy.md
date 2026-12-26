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
| Vehicle registration | Registration number of a vehicle; personal data where it belongs to a person, e.g. a sole trader | Telling vehicles apart on the screen | Until somebody empties the field; an archived vehicle keeps it for the plans that used it | P1.38 |
| Free text in load lists | Names of stops, groups and lists (also from a file's name), remarks; may name a customer | Planning the tour and loading in the right order | As long as the list exists: the app cannot delete a list yet, configurable periods come with P2.09; the forms ask for no private names or addresses | P1.38 |
| Technical logs | Request metadata without request bodies | Operation and security | Short, configurable | P1.25 |
| API keys | A key's label (a system name such as "SAP ERP production", never a person's), scopes, expiry and last use; the key itself only as a hash | Authenticating machine clients (IN-01); keys belong to systems, never to a person or a hand-held device of one worker (IA-01: the request log and last use would track that person) | Kept after revocation or expiry, so that audit entries keep naming a record; deleted with the tenant | P2.18 |
| Assistant sentences | What a user types to the assistant and the model's answers in the same conversation; may hold what a user types | Turning a request into proposed actions (AS-01 to AS-03) | None on our side beyond the conversation; provider: zero retention under the DPA (ADR-0052) | P2.56 |
| Voice clips and transcripts | A spoken command at the dock (at most 15 s); may capture other voices | Voice input (AS-05) | Audio kept in memory only and dropped after transcription; provider: zero retention under the DPA (ADR-0052) | P2.58 |

Processors for AI (proposed in ADR-0052, used only after the owner's approval): Mistral, on its EU
endpoint, for the assistant and for speech. It is a sub-processor of our customers and is named in
their data processing agreements before AI is turned on for a tenant (PD-03).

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
held in memory only, never in local or session storage. The server marks every answer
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
