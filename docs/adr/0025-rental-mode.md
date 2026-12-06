---
status: accepted
date: 2026-12-06
---

# 0025 Rental mode: smallest vehicle, two trips, doors, licence

## Context and Problem Statement

Plan step P1.24 asks, for private users and small firms renting a vehicle, which vehicle
everything fits into, with its fill rate and the "smaller vehicle in two trips" alternative
(LO-02), a door and ceiling check (LO-04) and a warning when a category B licence does not
allow the vehicle (LO-05). The same question serves a planner choosing from the fleet (CA-02).

## Decision Drivers

- Safety first: a recommendation is a plan of the engine, so every hard constraint holds, and
  it is re-checked by the validator before it is shown (ADR-0004).
- The cheapest computation that answers the question: plan only what can matter.
- Advice the user can act on, never advice that could cause harm (tilting a fridge).

## Considered Options

- Try candidates smallest first with the engine, a two-trip greedy split, rule-based door and
  licence checks
- One optimisation over all vehicles at once (vehicle selection inside the engine)
- Volume and mass comparisons only

### Pros and cons of the rejected options

- **Joint optimisation.** Good, because it could find better splits. Bad, because it is a new
  engine (CA-03 multi-vehicle splitting is Phase 2) and much slower.
- **Volume and mass only.** Good, because instant. Bad, because a load that fits by volume
  often does not fit by geometry, stacking or axle loads: the answer would be wrong.

## Decision Outcome

Chosen option: "candidates smallest first with the engine", because each answer is a real,
checked plan and the cost is one plan per candidate at most.

- **Order.** Cargo volume, then payload, then identifier. A candidate whose cargo volume or
  payload is below the load's total is skipped without planning.
- **Recommended.** The first candidate whose plan loads every unit without an error-level
  violation, with its fill rate (loaded volume over cargo volume). When the user's licences do
  not cover it, the answer also gives the smallest feasible candidate they may drive
  (`drivable`), so that a B licence holder always sees a legal option when one exists.
- **Two trips.** The smallest candidate before the recommended one (any candidate when none
  fits at once) where the units left out of the first plan all fit in a second plan. The split
  is greedy (first trip as full as the engine makes it); it may miss a feasible split, which
  errs on the cautious side. The second plan numbers its units from 1 again per line, and stop
  order across the trips is not considered.
- **Doors and ceiling.** Per unit and candidate: too large for the body, too large for every
  door (two smallest dimensions against the opening, both ways round, no diagonal), or tilting
  needed: only a tilted orientation passes the door, the item is not upright-only, and its
  diagonal in the tilt plane (placed height, thinner side) stays under the ceiling so that it
  can be stood up again. "Upright-only" uses the shape's up axis (`L` for a drum described
  lying, ADR-0009). Room along the cargo length to stand it up is not checked. The engine never
  plans a unit that only passes tilted (after the domain-expert review).
- **Licence.** From the catalogue entry when known, else from the maximum authorised mass
  (Directive 2006/126/EC, Article 4: up to 3,500 kg B, up to 7,500 kg C1, above C; a
  semi-trailer combination CE). Drawbar and centre-axle trailers depend on the towing vehicle:
  "verify the licence". The user declares the categories held; covering follows Article 6
  (C covers C1, CE covers every category here); national acquired rights and the
  alternative-fuel extension are not inferred. Secondary reading of the directive (risk R1).
- **Validation.** The engine may not import the validator; the service that answers the user
  (API, P1.30) re-checks every plan and never shows a refused one; this is an acceptance
  criterion of P1.30. Tests already do.

### Consequences

- Good, because every recommended plan is a full engine plan.
- Good, because the user is told why a vehicle was not chosen (door checks per candidate).
- Bad, because a candidate is only as good as its data: catalogue entries without doors,
  weights or axle data cannot be candidates until completed (ADR-0024).
- Bad, because each candidate costs one plan (or two for two trips).

## More Information

Requirements: LO-02, LO-04, LO-05, CA-02. Module `tlo_engine.rental`. Reviewed with the
domain-expert agent. Decision support, not certification (AR-07).
