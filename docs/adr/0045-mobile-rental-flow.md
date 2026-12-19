---
status: accepted
date: 2026-12-18
---

# 0045 Mobile rental flow for private users

## Context and Problem Statement

Plan step P1.45 brings rental mode (ADR-0025) to private users: somebody moving house wants to
know, on their phone, which van takes their things (LO-02), whether their doors let everything in
(LO-04), whether their car licence allows the vehicle (LO-05), and how to load it themselves,
step by step and without trade terms (LO-06). The API already answers the question
(`POST /v1/rental`, ADR-0030). The web app has a list editor with common items, a fleet, and
the loading steps of a stored plan (workspace and dock mode, ADR-0044).

Two points shape the design. The rental answer holds checked plans that are not stored, while the
loading steps are read from a stored plan (`GET /v1/plans/{id}`). The step card of the planner
speaks the trade: measures by name (dunnage bag, direct lashing), the EN 12195-1 strap note,
stops and rotation codes.

## Decision Drivers

- No technical jargon in the flow (acceptance criterion, checked by a test on every screen).
- One source of truth for every safety statement: the plan the user loads is a plan the engine
  built and the validator accepted, never a second computation in the browser.
- No change of the API in this step: the endpoints exist and are reviewed.
- A phone first: one column, large targets, the step-by-step screen usable with one thumb.
- The decision-support notice stays on every screen (AR-07).

## Considered Options

1. A page `/rent` in three stages (list, vehicles, answer); "Show me how to load it" stores the
   plan of the chosen vehicle with `POST /v1/plans` (same list, vehicle, seed and engine
   settings) and opens the dock screen in a `rental` mode with a plain step card.
2. A new endpoint that stores the plans of a rental answer, two trips included.
3. Steps drawn in the browser from the unstored plan of the answer.

### Pros and cons of the rejected options

- **Store the answer's plans.** Good, because two trips would get steps too. Bad, because it is a
  new public interface (ADR, security review) and a trip of two trips is an `incomplete` plan by
  definition: the step screen would have to learn that this is fine for a trip and not for a
  plan. Left for later.
- **Steps in the browser.** Good, because no second request. Bad, because the steps, their voids
  and the plan's figures come from the server's check (SI-03); computing them again in the browser
  would be a second, unchecked implementation.

## Decision Outcome

Chosen option: "1. A page in three stages and the dock screen in a rental mode", because every
plan shown is stored and checked by the server, no interface changes, and the step screen is the
one already built and measured for touch.

- **Stages.** 1, the list (`?list=` keeps it on a reload; a new list is made in the list editor,
  whose common items have typical sizes). 2, the vehicles of the fleet, all ticked, at most 20
  (the server's limit), and one tick "I may also drive trucks up to 7.5 t" (licences B and C1;
  B alone by default). 3, the answer: the smallest vehicle for everything with the share of space
  it fills, the smallest one the user may drive when that differs, two trips in a smaller one
  with what goes in each trip, what does not pass the doors of the vehicles not chosen, and the
  vehicles the validator left out.
- **Licence (LO-05).** A licence warning is a warning alert on the vehicle's card, with the
  licence named in words and its category; an unknown licence asks to check. The vehicle is still
  shown: the user decides.
- **Same plan again.** The stored plan uses seed 0, the volume objective and no search, as the
  rental question; the engine is deterministic (OP-05), so it is the plan of the answer, checked
  once more. The fixture test asserts that the placements are equal.
- **Plain step card (LO-06).** `PlainStep` shows the item, its rough weight, where it goes (the
  same position sentence as the planner's card), how it stands, what it stands on, and short
  to-dos: fill the gap next to it (whenever the server found one, whatever the measure), keep this
  side up, nothing on top, fragile, heavy (25 kg and more: two people), typical values to check.
  Nothing is ever called secured. The end screen lists six tips for holding the load and driving;
  the notice stays.
- **Two trips.** Shown with their contents; step-by-step help is offered for vehicles that take
  everything at once, and the card says so.
- **Words of the trade.** `JARGON` in `features/rental/rental.ts` lists them in the three
  languages (axle, ADR, BCT, ECT, payload, tare, centre of gravity, lashing, dunnage, standards).
  "Load securing" (Ladungssicherung, arrimage) is everyday language and stays: the notice names
  it.

### Consequences

- Good, because a private user goes from a list to loading steps on a phone without meeting a
  term of the trade, and every plan they see passed the validator.
- Good, because the step screen, its wake lock, keys and 3D picture are shared with the dock.
- Bad, because the plan is computed twice (answer and stored plan): the cost of one plan.
- Bad, because two trips have no step-by-step help yet.
- Bad, because common moving boxes have unknown packaging: the strength rule (EM-01) assumes the
  weakest carton and stacks nothing on them, so a removal needs a larger vehicle than a person
  would choose. Typical strengths for common boxes, confirmed by the domain expert, are an open
  point for the Phase 1 gate.
- Neutral: the vehicles come from the fleet, as the user or the company entered them; the rental
  catalogue entries without figures cannot be candidates (LO-09, ADR-0024).

### Confirmation

- `apps/web/src/features/rental/rental.test.tsx`: the flow with the real answer, the licence
  warning, two trips, the request bodies, nothing fits, no vehicle ticked, the stored plan and its
  plain steps to the end, no trade word on any screen or in any text of the three languages.
- `apps/web/e2e/rental.spec.ts`: on a 390 × 844 phone with touch, light and dark: recommendation,
  licence warning, two trips, the steps and the tips, no trade word and no serious axe finding on
  every screen.
- `apps/web/e2e/visual.spec.ts`: the answer and one step on a phone, light and dark.
- `services/api/tests/test_rental_fixture.py`: the fixture is what the API answers, and the stored
  plan is the recommended one.

## More Information

Requirements: LO-02, LO-04, LO-05, LO-06. Builds on ADR-0025 (rental mode), ADR-0030 (API),
ADR-0044 (dock mode). Decision support, not certification (AR-07).
