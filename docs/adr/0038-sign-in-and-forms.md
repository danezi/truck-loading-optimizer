---
status: accepted
date: 2026-12-17
---

# 0038 Sign-in, forms and load list editor of the web app

## Context and Problem Statement

Plan step P1.38 adds the first screens that need an account and the first forms: sign-in, vehicles
with the catalogue, articles, and load lists with the file import (FL-01, FL-08, MA-01, LI-01, LI-02,
SA-02, SA-05). Three questions needed a decision: where the session token lives and what happens when
a session ends in the middle of the work, how forms check what is typed, and who decides whether the
data of a load list is complete and plausible.

## Decision Drivers

- A script injected into the page must find as little as possible (threat T29).
- Nobody may lose an hour of typing because a session ended.
- One set of rules for typed and imported data (SA-02), and nothing guessed silently (CLAUDE.md 2.5).
- Units are converted at the boundary only (CLAUDE.md section 8).

## Considered Options

- Token in memory, in web storage, or in an `HttpOnly` cookie.
- Zod with a small hook of our own, or React Hook Form.
- Data checks repeated in the browser, or asked from the server.

## Decision Outcome

Chosen option: "token in memory, Zod with our own hook, checks by the server".

- **Session.** The token is kept in memory: a reload asks for the password again. Only the company's
  number stays in local storage, because it is long and no secret. A cookie would survive a reload,
  but needs protection against forged requests and one origin for app and API, and is better decided
  with single sign-on (P2.03).
  The company's number may also come with the address (`?company=`), so that an administrator can
  send a link. It is remembered beyond signing out.
- **End of a session.** When the server refuses the token, or its time is over (a timer in the app,
  so that an unattended tablet shows no data), the sign-in form appears at the same address and the
  page behind it is hidden with React's `Activity`, not removed. The same user goes on with
  everything they typed; their name is filled in from memory. Another user, or whoever discards the
  entries, gets a fresh page and an empty cache. Leaving the page from the sign-in form asks first
  when there are unsaved entries.
- **Signing out** forgets everything on the device first and then tells the server, twice if there is
  no answer. A reload, a closed tab or a sign-out without a connection leaves the session on the
  server until it ends by itself after eight hours; nobody has its token any more.
- **Editing a stored record** starts from an answer asked for at that moment, never from an older copy
  in the cache, and goes on whatever happens to the query behind it. While a record is being saved
  its fields take no input, so that no change misses the request.
- **Buttons follow the role**, so that nobody fills in a form the server will refuse. The server
  decides; the role lists of the app are a convenience and no protection.
- **Forms.** A field keeps the text that was typed. A Zod schema reads it once, when the form is sent:
  decimal point or comma, no thousands separators (`1.234` is refused, as in the import), converted to
  cm and kg. A stored value that was not edited goes back exactly as it was, whatever unit it was
  shown in. What the server refuses appears at its field. Zod runs without `new Function`, which a
  strict content security policy forbids.
- **What a form does not show is kept.** Zones, lashing points, dangerous goods and similar data of a
  record go back to the server unchanged. Dangerous goods cannot be entered yet, and the form says so.
  A choice in the form may narrow such data, never widen it: "this side up" keeps only the upright ones
  of the allowed orientations, and a side door keeps its place and size when the body changes. If the
  two contradict each other, the form says so instead of choosing.
- **Catalogue.** Every value is shown with its status and its source. Copying a model needs the
  user's confirmation as long as one of its unverified values is still used (FL-08, LO-09).
- **Load lists.** The editor holds lines with gaps. After each change it asks the server to estimate
  missing weights (`/v1/load-lists/complete`) and to check the list (`/v1/load-lists/check`). Each
  finding has a button that opens the line at the right field. The browser adds one rule of its own: a
  tour with stops needs a stop for every line. A list with a blocking finding is not saved.
- **Estimated weights** stay with their line as stored, with their lowest and highest value. The
  server estimates a line again when its size or contents change or its weight is cleared, not when a
  list is opened: the estimate may come from an article and be better than one from the size.
- **Order of the stops.** The stops of an imported file join those of the list. Whenever the order the
  file gives is not the order that results, or is a guess, the editor says so and asks for a
  confirmation (LI-04).
- **Import.** Lines without a size come into the editor with everything the file said about them. An
  error in the file imports nothing and is shown with its row and column.

### Consequences

- Good, because estimates and findings are the same for typed lines, imported lines and the plan.
- Good, because unsaved work survives the end of a session, though not a reload.
- Bad, because a reload signs the user out.
- Bad, because a load list cannot be checked or saved without a connection.
- Bad, because the last one to save wins when two people edit a record at the same time: the API has
  no version check yet.
- Bad, because the precise messages about a file's errors are in English; they are marked as such.

## More Information

Spec FL-01, FL-08, LO-09, MA-01, LI-01, LI-02, LI-06, SA-02, SA-05, SE-02. Related: ADR-0028,
ADR-0034, ADR-0037.
