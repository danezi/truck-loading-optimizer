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

- **Order of the answer.** The vehicles the user may drive come first; a vehicle that needs
  another licence follows, with its warning. Each card names what does not pass its own doors.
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
  once more. The fixture test asserts that the placements are equal. Steps are shown only for a
  stored plan the validator gave as `validated`: a `refused` or `incomplete` one shows an alert
  and stays on the answer, and the step screen opened by its address shows no step either.
- **Plain step card (LO-06).** `PlainStep` shows the item and its rough weight, then what to
  watch and do, then where it goes (the planner's position sentence with plain wall names, e.g.
  "front wall (towards the cab)"), how it stands and what it stands on. Warnings: something
  dangerous inside, every finding of the check in plain words (a code without its own sentence
  gets a general one, never nothing), fragile or "handle with care", heavy (25 kg: two people,
  ISO 11228-1) or very heavy (50 kg: a hand truck and two people), typical values that may not
  fit. To-dos follow the server's hints, in everyday means and with the side: a gap up to 30 cm
  is filled with full boxes, a rolled mattress or blankets; a wider gap, direct lashing, a bar or
  timber becomes a strap hooked to the rings; a thing that rolls gets wedges. When the plan's gaps
  were not checked, the card says so. Notes on the whole load follow. Nothing is ever called
  secured.
- **End and notice.** The end screen lists checks before driving off: close together against the
  front wall, gaps filled, straps tight, the instructions of a fridge or washing machine laid
  down, doors locked, straps checked after a few kilometres, gentle driving. The notice on the
  rental screens speaks to the driver: these are tips, not a guarantee, and the driver is
  responsible for a safe load (AR-07). Private users have no trained person to approve a plan.
- **Two trips.** Shown with their contents; step-by-step help is offered for vehicles that take
  everything at once, and the card says so.
- **Words of the trade.** `JARGON` in `features/rental/rental.ts` lists them in the three
  languages (axle, ADR, BCT, ECT, payload, tare, centre of gravity, lashing, dunnage, standards).
  "Load securing" (Ladungssicherung, arrimage) is everyday language and stays. German
  "Stirnwand" is a trade word too: the rental card says "vordere Wand (zum Fahrerhaus hin)".
  Word edges are Unicode letters, so accented words are matched whole.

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
- Bad, because the engine plans no straps yet: a tall appliance standing upright would tip
  (AR-04), so the plan lays a fridge or a washing machine down. Marking them "this side up" in the
  common items made them unplaceable; the end screen asks the user to read their instructions
  instead. Planning straps for tall items is an open point for the Phase 1 gate.
- Neutral: the vehicles come from the fleet, as the user or the company entered them; the rental
  catalogue entries without figures cannot be candidates (LO-09, ADR-0024).

### Confirmation

- `apps/web/src/features/rental/rental.test.tsx`: the flow with the real answer, the licence
  warning, two trips, the request bodies, nothing fits, no vehicle ticked, a door problem on its
  card, an unknown licence, a refused or incomplete stored plan, the stored plan and its plain
  steps to the end, the hints in everyday means, no trade word on any screen or in any text of
  the three languages, and the word list itself in each language.
- `apps/web/e2e/rental.spec.ts`: on a 390 × 844 phone with touch, light and dark: recommendation,
  licence warning, two trips, the steps and the tips, no trade word and no serious axe finding on
  every screen.
- `apps/web/e2e/visual.spec.ts`: the answer and one step on a phone, light and dark.
- `services/api/tests/test_rental_fixture.py`: the fixture is what the API answers, and the stored
  plan is the recommended one.

## More Information

Requirements: LO-02, LO-04, LO-05, LO-06. Builds on ADR-0025 (rental mode), ADR-0030 (API),
ADR-0044 (dock mode). Decision support, not certification (AR-07).
