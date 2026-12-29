---
status: accepted
date: 2026-12-29
---

# 0068 Hand reach and loading sequence: a lane model for units carried by hand

## Context and Problem Statement

ADR-0061 (plan step P2.35) gives every unit a free way in at its loading rank: a straight
corridor from its place to an opening. For a forklift that is right; for a unit carried by hand
it is too strict and too lenient at once.

- Too strict: a loader does not need a straight corridor of the unit's own width. They walk in
  through a free lane, reach forward and shift the unit sideways. Since P2.35 the rental fixture
  (a private removal in a large van) loads its first trip to 0.249 instead of 0.290: units were
  refused although a person loads them every day.
- Too lenient: a straight corridor ignores how far a person reaches. Through a side door, a
  unit was placed 175 cm from the wall; with the rear doors, a unit was placed at the end of a
  corridor 30 cm wide, where nobody can walk.

The questions are: which reach, lane and shift a loader has; how a team lift differs; how far
forks set a unit from a side wall; and how the engine keeps a loading order in which every
unit has its way, without lowering the fill rate.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): every way the engine opens must exist for a real loader. When
  in doubt, the conservative figure.
- Acceptance of P2.74: property tests in engine and validator; the rental fixture fill rate is
  at least that before P2.35 (0.2900) without a loading-access error.
- Independent validation (ADR-0004): the validator implements the same definition on its own.
- Determinism (ADR-0005), explainability (OP-06), no silent assumption (DM-03).
- Additive public changes (ADR-0052).

## Considered Options

Sequence:

- **S1**: reorder the units after construction so that every unit has its way.
- **S2**: during construction, insert each new unit into the loading order at the latest rank
  where its way is free and every later unit keeps its own.
- **S3**: keep the order of construction (front to back, bottom up) and refuse what has no way.

Reach model:

- **R1**: the straight corridor of ADR-0061 for every unit (status quo).
- **R2**: a lane model for units carried by hand: a free lane, a reach and a sideways shift.
- **R3**: a full motion simulation of the loader (posture, walking path, lifting over).

### Pros and cons of the rejected options

- S1 gains nothing measurable: the construction already chooses positions for a fixed order,
  and a reordering after the fact cannot bring back a unit that was refused. Probes on the
  golden scenarios showed no extra unit placed.
- S3 is P2.35: it keeps the fill-rate loss.
- R1 keeps both faults described above.
- R3 needs data the load list does not have (the loader, the dock, the steps) and is not
  testable against an independent implementation in reasonable time.

## Decision Outcome

Chosen option: "S2" with "R2", because a unit then goes in where a person can carry it, the
order of loading is still one in which every unit has its way, and the rental first trip is
loaded as full as before P2.35 (0.2900 instead of 0.249).

### 1. Who carries a unit

- **Forks**: every unit that is not carried by hand (ADR-0060): pallets, crates, units above the
  hand-carry limit. Forks keep the corridors of ADR-0061: from the rear, a straight corridor from
  the floor; from the side, the unit lies within the fork reach of that wall.
- **One loader**: a unit carried by hand whose mass is at most the manual handling reference
  (`ergonomics.manual_handling_max_kg`, ADR-0060).
- **A team of two**: a unit carried by hand above that reference.

### 2. The rear lane (ST-03, ST-05)

A unit carried by hand goes in through a rear opening when all three hold:

1. **Lane.** A lane free from floor to roof runs from the doors to a standing line, inside the
   y-span of a rear opening. It is `max(60, unit width + 15)` cm wide for one loader (a 60 cm
   walkway, EN ISO 14122-2 minimum by analogy, 80 cm preferred; 7.5 cm for each hand, a project
   assumption), and `max(120, unit width + 15)` for a team of two, so a heavier unit never gets
   a narrower lane.
2. **Reach.** The standing line lies beyond the unit's near face by the reach allowance:
   - 60 cm when the unit is pushed on the floor (to its near face; forward grip reach of the 5th
     percentile woman, DIN 33402-2 / ISO 7250-1);
   - 40 cm to its centre when it is held, so `40 - depth/2` (close to the body, UK HSE L23
     arm's-length zones, EN 1005-4);
   - zero when a team holds it, at any height: a team stands at the near face, it never holds
     a unit at reach;
   - 30 cm to its centre when the hands are above the shoulder: the shoulder band of ADR-0060,
     at most 130 cm (a client may raise its ergonomic threshold, not a person's shoulder).
   The allowance is never negative. It fixes the standing line exactly, without tolerance. A
   held unit deeper than 80 cm (60 cm above the shoulder) gets zero: it is set down by its
   front edge and slid, which is a push on top of a stack, not a hold.
3. **Shift.** Between the lane and its place the unit moves sideways by at most 25 cm (a
   project assumption, no standard gives it), through a band at its own height that is free:
   from its near face to the standing line, and at least its own depth, since the shift lasts
   while the unit travels that depth (an obstacle beside its last stretch closes the way).

There is no **lift over** low units: the lane is free from floor to roof (deferred, section 7).

### 3. Side openings (ST-05)

- **By hand**: the unit's near face lies within the reach allowance of section 2 from the wall.
  A loader on the floor level of the body (a dock or a platform) is assumed; loading from the
  ground is not checked, and the plan says so.
- **By forks**: the unit's far face lies within `LoadList.fork_side_reach_cm` of the wall
  (`0 < value <= 400`). Undeclared, 120 cm is assumed (a standard 1200 mm fork arm, ISO 2331 /
  ISO 2328) and the plan says so. 1150 mm forks are also common: 120 cm is kept with the
  warning, which asks for the declared value; a site with shorter forks declares it.

### 4. Loading sequence (S2)

The engine's hold places each unit, carried by hand or moved by forks, at the latest rank where
its own way is free and every unit loaded after it keeps its way. The rank is found by
bisection between the first unit above the new one (it must come before) and the last unit it
lies above (it must come after). Once built, `loading_rank` follows the order of the hold.
Rules that depend on rank keep their meaning:

- delivery order (spec §6.2, LI-04) reads the same lane model at each stop;
- accessibility (AD-04 dangerous goods, MA-08 customer access) is stricter: a unit carried by
  hand counts as reachable through the lane only when it rests on the floor (pushed); a unit
  held above the floor needs its straight corridor to the rear doors, at its own height, free.
  A leaking or damaged package is not held at arm's length and shifted over other cargo. That
  corridor does not limit the reach: the unit is pulled out along the top of the units under
  it, as in ADR-0061. The roof never counts (ADR-0061);
- re-planning keeps ranks of loaded units (RP-01): recompute and fill add units at the end.

Movable bulkheads keep the order of construction: a bulkhead is set between two ranks, so
insertion across it is not allowed.

### 5. Candidate positions

Extreme points come from the left wall and the front wall. With a right-side opening or with
the reach limit, the useful places lie against the right wall and toward the doors. The engine
adds:

- right points, when a right opening is open at loading: from that opening and from every
  placed unit, a candidate that puts a unit against the right wall;
- back points: the top-rear corner of every placed unit longer than 60 cm, so that a unit on top is aligned with
  the rear face, within reach from the lane.

### 6. Public interface and notices

- `LoadList.fork_side_reach_cm: float | None` (strict, `0 < value <= 400`), carried by the API,
  the fleet split and the rental search; a different value in a split is a
  `vehicle_list_changed` refusal.
- `ViolationCode.REACH_ASSUMED` (warning; ST-03, ST-05, DM-03) when a side opening of the
  vehicle is open at loading or at a stop: one notice when the fork reach is undeclared, one for
  the hand reach from the floor level of the body (loading or unloading from the ground, as at a
  customer's stop, is not checked). Web texts in fr, de and en; the list editor offers the
  fork reach as a choice of fixed values when a side is open at loading.

### 7. Deferred

- Lift over low units (a loader carrying a unit above others): needs a lift height model.
- A mass limit for a unit held at reach: not needed while a held unit stays within 40 cm of the
  body; to revisit with the occupational physician.
- Loading or unloading from the ground through a side opening.
- Walking inside a low body: the lane model assumes the loader walks in upright; in a van with
  an interior height below about 170 cm that means stooping. Not warned yet.
- Follow-up plan step P2.81 takes these items.

### Consequences

- Good: units carried by hand go where a person can reach them; the rental first trip is back to
  0.2900; a side door no longer gets units far from its wall.
- Good: the golden scenarios gain a private removal (`private-move-van`).
- Bad: some scenarios load fewer units, because their old plans were not loadable. Checked by
  validating the plans of the previous engine with the new validator: `multi-stop` (40 → 39;
  26 `loading_access` errors before), `curtainsider-side` declares a fork reach of 180 cm (11
  errors before with 120 cm). `mixed-adr` (6 errors before) keeps its 30 units in new places.
  The fleet scenarios keep their figures; several plans gain the `reach_assumed` notice and
  `removal-dismantled` no longer has a `centre_of_gravity` warning.
- Neutral: the design samples (`apps/web/design/data`) change; the mock-up texts read the new
  positions.
- Bad: every figure is a secondary source, flagged here; the owner and a domain reviewer must
  confirm them.
- Neutral: candidate counts in the refusal reasons grow (more candidate points).
- Neutral: back points are made only on units longer than 60 cm (a pushed reach): on shorter
  ones the front corner is within reach anyway. Offered on every unit, they cost about 45 %
  more candidate tries (the 300-unit benchmark took 17.9 s instead of 11.9 s on the development
  machine and missed OP-01 on a slow CI runner); with the length condition it takes 12.0 s and
  the golden scenarios load the same units. Trying them only when no other point fits was
  rejected: it loaded fewer units in three golden scenarios.
- Engine `test_hand_reach.py` and validator `test_reach_rules.py`: limits (60/40/30 reach,
  59/61 cm lane, 25 cm shift, team, fork reach declared and default), monotonicity (one more
  obstacle never opens a way) and mirror symmetry as property tests, a way the engine finds is
  one the validator finds, the counter-example of the band depth, insertion before units on
  board (and none with movable bulkheads), and engine plans (hand units, teams, side doors,
  forks, stops) always pass the validator.
- `test_rental_fixture.py`: the first trip's fill rate is at least 0.2900107 and no plan has a
  loading-access error.
- Golden scenarios updated with the explanation above.

## More Information

Requirements ST-03, ST-04, ST-05, LI-04, AD-04, RP-01, DM-03. Amends ADR-0060 (team lift) and
ADR-0061 (the rear corridor of units carried by hand). Builds on ADR-0004, ADR-0005, ADR-0052
and ADR-0067. Plan step P2.74. Reviewed with the domain expert (2026-12-29). Secondary sources
to verify: DIN 33402-2, ISO 7250-1, EN 1005-4, EN ISO 14122-2, UK HSE L23, ISO 2331. Decision
support, not certification (AR-07).
