# Algorithms

This page explains how the engine builds a plan and how the validator re-checks it, with the
physical formulas and their sources. It is written together with the code in Phase 1; each
section below names the plan steps and requirement IDs that fill it.

## Pipeline

```mermaid
flowchart LR
    input[Validated input<br/>items, vehicle, rules, seed] --> engine[Engine<br/>construct + improve]
    engine --> plan[Candidate plan]
    plan --> validator[Validator<br/>independent re-check]
    validator -->|all hard constraints hold| ok[Plan shown as valid]
    validator -->|a violation| ko[Plan rejected,<br/>reason reported]
```

## Engine

- **Construction:** extreme-point heuristics (Crainic, Perboli and Tadei, 2008) place items one
  by one at candidate positions generated from the corners of items already placed.
- **Improvement:** adaptive large neighbourhood search (ALNS) under a time budget.
- **Determinism** ([ADR-0005](adr/0005-determinism-policy.md)): all randomness comes from an
  injected, seeded random number generator; the same input, parameters and seed give a
  byte-identical plan.
- **Language** ([ADR-0006](adr/0006-pure-python-engine.md)): pure Python first; measured hot
  spots move to native code only if the time targets OP-01 to OP-03 are missed.
- **Explainability:** an item that cannot be placed gets the precise reason (the constraint that
  blocked every candidate position).

## Hard constraints

Each hard constraint is implemented twice (engine and validator) and covered by property-based
tests. The list follows the specification §6.2:

| Constraint | Specification |
| --- | --- |
| Inside the cargo space, no overlap | §6.2 |
| Payload and gross vehicle weight | §5.1 |
| Axle loads, minimum steering axle load | §5.2 |
| Orientation and "nothing on top" | §4.3 |
| Support area (static stability) | §5.5 |
| Packaging strength (stacking load) | §4.2 |
| Delivery order (last in, first out per stop) | §6.2 |
| Dangerous-goods segregation (ADR) | §5.4 |
| Temperature compatibility | §4.4 |

## Validator: geometry, zones and doors (P1.09)

`tlo_validator.check_geometry(plan)` re-checks every placement with its own code (ADR-0004). It
derives each placed size from the rotation matrix itself (|R| applied to the item's own
dimensions, ADR-0009) instead of the domain helpers, so that a shared bug cannot hide a
violation. All comparisons use the tolerance t = 0.0001 cm; touching faces never count.

| Check | Rule | Violation |
| --- | --- | --- |
| Bounds (FL-02) | every placed box lies inside the usable interior | `out_of_bounds` |
| Overlap (CA-01) | no two placed boxes share a volume; a sweep along x compares only boxes whose x ranges meet, which is exact | `overlap` |
| Forbidden zone (FL-07) | no placed box overlaps it | `zone` |
| Reduced zone (FL-07) | every unit pressing on it (footprint overlapping the zone's footprint, at or above its bottom), counted in full with its high mass, stays within its load limit | `zone`, with measured and limit in kg |
| Doors (LO-04) | each placed unit passes at least one opening in its placed pose, turned only about the vertical axis: its placed height fits the opening height and one of its horizontal sides fits the opening width; whether the placed pose itself is allowed is checked with the orientation rules (MA-04, P1.10); tilting is never assumed | `door` |

Every violation is an error and carries its requirement IDs. The result is ordered (bounds,
overlaps, zones, doors) and does not depend on the order of the placements.

Not covered yet: whether a unit can reach its position past the units loaded before it (path
and door offset), and passages that need tilting (reported as not passing, the conservative
side).

## Validator: support, loading order, orientation and stacking (P1.10)

`tlo_validator.check_stacking(plan, rules, compatibility)` derives supports from the geometry and
ignores the engine's `supported_by` claims (ADR-0004). The content handling data are required,
so that category and legal restrictions can never be skipped.

| Check | Rule | Violation |
| --- | --- | --- |
| Support (ST-01) | a unit not on the floor rests on the units whose top is at its bottom (within t); the union of their **bearing faces** must cover at least `stowage.min_support_ratio` of its **bearing base** (100 % for bags); without that value every such unit is reported (blocking gap) | `support`, with the measured ratio |
| Bearing faces | a lying cylinder bears nothing (line contact); a standing cylinder bears its inscribed square; a pallet bears its load only above its base | |
| Bearing base | a pallet's base (EUR 120 × 80 etc., centred); a standing cylinder's disc (sampled on a grid) | |
| Four corners (ST-01) | a rigid load (pallet, machine, IBC, roll cage, wooden crate, plastic container) has all four base corners on a bearing face | `support` |
| Long goods (ST-01) | unless fully supported, at least `min_supports` supports (2 by default) | `support` |
| Lying cylinder on other units | needs a cradle or chocks, not modelled yet | `support` |
| Loading order (ST-03) | every unit is loaded after every unit below it (any unit it is above, not only those it touches) | `support` |
| Orientation (MA-04) | the placed permutation is admitted by the shape and allowed by the shipper; an item that must stay upright (declared, by shape, or by content handling such as glass or liquids) stands on its up axis (`H`, or `L` for a cylinder described lying, ADR-0009) | `rotation` |
| Nothing on top (MA-05) | a unit that takes nothing on top carries nothing: no unit above it by footprint and none resting on it through other units (the load path) | `nothing_on_top` |
| Levels (MA-05) | the tiers it carries (longest chain of units stacked above one another in its load path) stay within its level limit minus one | `stack_levels` |
| Rest on others (MA-05) | a unit that may not rest on others (roll cage, IBC unless declared) is on the floor | `stack_levels` |

Stacking limits come from `conservative_stacking` (ADR-0011): roll cages are never stacked,
machines take nothing on top and IBCs stay on the floor unless declared otherwise, and items
without declared limits and without a packaging-strength model get two levels at most.

Not covered here: the mass carried on top (see below, P1.12), tipping and chocks for cylinders on the floor
(P1.15), nested stacking of cylinders and double-deck beams (both reported as unsupported, the
conservative side), hollow coils standing eye to sky (the inscribed square may lie over the eye),
long-goods overhang, fork entry direction.

## Validator: load propagation and crush check (P1.12, ADR-0014)

`tlo_validator.propagate_loads(plan)` gives the static load on top of each unit, every transfer
between units, the load reaching the floor and the load of units without contact;
`check_loads(plan, rules, compatibility)` reports the breaches. Loads are in N: high mass ×
9.80665 m/s².

| Step | Rule | Violation |
| --- | --- | --- |
| Propagation (EM-03) | top down, each unit passes its weight plus what it received to the units it rests on, in proportion to the contact (bearing base over their footprint; a standing cylinder's disc; a lying cylinder's bottom line); `floor + unsupported = total` | |
| Crush (EM-01, EM-03 to EM-05) | for a carton with a strength model, `L × f_dyn ≤ F_adm` (ADR-0013) | `crush`, measured and limit in N |
| Mass on top (MA-05, DM-03) | `L × f_dyn ≤ max_load_on_top_kg × g`; with only a level limit and no strength model, `(max_levels − 1) × own low mass`; the message says when the limit is a default or derived | `load_on_top` |
| Overhang (EM-04) | not on the floor and the base not fully on bearing faces: `k_overhang` | |
| Misaligned (EM-04) | a unit that is not a box or a bag (pallet, cylinder, IBC, machine, roll cage: blocks, discs, lines, feet or castors) or that does not cover exactly its top rests on it, or it rests on anything but the floor, one coincident carton or flush rigid tops: `k_stacking` | |
| Humid (EM-02) | every body except a plain box body without temperature control, and every temperature-controlled unit: `k_humidity_reefer` | |
| Gaps | a missing rule-set value | `crush` (`load_on_top` for items without a strength model) "cannot be checked" |
| Range | a loaded McKee estimate outside its range | `estimated_data` warning |

The fully loaded state is the worst case when the loading order holds. The area split is exact
only when the resultant lies above the centroid of the contacts; it under-loads one support of
an eccentric load (ADR-0014).

## Shared geometric definitions

The engine and the validator implement the rules independently (ADR-0004), so the words the
rules use are defined once here:

All comparisons use the geometric tolerance t = 0.0001 cm.

- **inside**: a box lies inside the cargo space when, on every axis, its low corner is at least
  −t and its high corner at most the interior size + t.
- **overlap**: two boxes overlap when they share more than t along all three axes; touching
  faces never overlap.

- **a above b**: the bottom of a is at or above the top of b minus t, and their footprints
  overlap in x/y with a positive area (more than t along both x and y; touching edges do not
  count), at any height (a leak runs down), not only when a rests directly on b. Used by the
  "never above" rules (CO-02) and by "dangerous goods never under heavy loads" (AD-04).
- **a next to b**: their height ranges overlap and the horizontal gap between them is below a
  threshold that is not defined yet; until it is, compatibility data with a "never next to"
  rule are refused.
- **separated by d**: the shortest horizontal distance between the two boxes is at least d − t,
  or a partition at least as high as the goods stands between them when the rule allows it
  (AD-02 wording).

## Physics and formulas

Formulas are documented here with their source and requirement ID when they are implemented,
for example the simplified McKee formula for the box compression strength of corrugated
cardboard (§4.2) and the securing forces of EN 12195-1 (§5.3). The cited standards are paid
documents: values taken from secondary sources are checked against the official texts first.

### Packaging strength (P1.11, ADR-0013)

`tlo_validator.strength.admissible_load(...)` gives the admissible static load on top of a
carton, `F_adm = BCT × k_humidity × k_duration [× k_overhang] [× k_stacking] / S`; the static
load on top multiplied once by the vertical dynamic factor must not exceed it (EM-05).

- BCT: measured; else McKee `5.87 × ECT × √(Z × t)` (McKee, Gander and Wachuta 1963, secondary
  source) with the article's edge crush value, each other missing input replaced on its own
  (estimated); else McKee with the wall-class defaults (default) (EM-01). Every defaulted input
  is listed in the result. The constant is the same in N, N/cm and cm as in lbf, lbf/in and in.
- A carton lying on its side: `k_lying × min(McKee on the placed perimeter, upright BCT)`, each
  McKee input the smaller of the article's value and the class default.
- An estimate is flagged outside McKee's range when the base perimeter exceeds 400 cm or the
  height as placed exceeds twice the smaller side of the placed base.
- Humid (reefer, or temperature unknown): the smaller of the dry and the reefer humidity factor.
- Only boxes in corrugated cartons or of unknown packaging have a strength model; other items
  are limited by their stacking declarations or the conservative default.
