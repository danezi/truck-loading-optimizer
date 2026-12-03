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
ignores the engine's `supported_by` claims (ADR-0004).

| Check | Rule | Violation |
| --- | --- | --- |
| Support (ST-01) | a unit not on the floor rests on the units whose top is at its bottom (within t) with an overlapping footprint; their overlap must cover at least `stowage.min_support_ratio` of its base; without that value every such unit is reported (blocking gap) | `support`, with the measured ratio |
| Four corners (ST-01) | a rigid load (pallet, machine, IBC, roll cage, wooden crate, plastic container) not on the floor has all four bottom corners on a supporting top face | `support` |
| Loading order (ST-03) | every supporting unit has a lower loading rank than the unit it carries | `support` |
| Orientation (MA-04) | the placed permutation is admitted by the shape and allowed by the shipper; units that must stay upright (declared, by shape, or by content handling) are upright, never lying or upside down | `rotation` |
| Nothing on top (MA-05) | no unit is above a unit that takes nothing on top (declared, high fragility, or content handling such as glass) | `nothing_on_top` |
| Levels (MA-05) | the number of units above a unit does not exceed its level limit minus one (declared, or 2 levels for unknown fragility) | `stack_levels` |
| Rest on others (MA-05) | a unit that may not rest on others is on the floor | `stack_levels` |

"Above" is the shared definition below: at any height, with an overlapping footprint. Content
handling defaults are checked when the compatibility data are given.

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
