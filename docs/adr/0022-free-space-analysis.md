---
status: accepted
date: 2026-12-05
---

# 0022 Free-space analysis

## Context and Problem Statement

Plan step P1.21 asks for the free spaces left after loading: each one with its usable
dimensions and the load it can take (CF-04), ranked by size and accessibility from the doors
(CF-05), and the final indicators: remaining volume, remaining weight and unusable voids, too
small or inaccessible (CF-06). The next step (P1.22) builds fill suggestions on top of them.
The specification gives no algorithm, no minimum usable size and no definition of
accessibility (§3.8 only says the aim is the last small items of a real load).

## Decision Drivers

- Safety first: a load figure shown next to a space reads like a promise, so it must never be
  above what the engine's own checks would accept.
- Independent validation (ADR-0004): the report is checked by code that does not import the
  engine.
- Determinism (OP-05): the same plan gives the same report, byte for byte.
- Explainability: every empty cubic centimetre is either usable, too small, inaccessible or in
  a forbidden zone.

## Considered Options

- Maximal empty boxes (difference process), with reachability through shared passages
- A voxel grid of the cargo space
- The engine's extreme points as free-space seeds

### Pros and cons of the rejected options

- **Voxel grid.** Good, because simple unions and flood fill. Bad, because results depend on
  the grid size (1 cm over a 13.6 m trailer is 90 million cells) and boxes are approximated.
- **Extreme points.** Good, because already computed. Bad, because they are candidate
  corners, not spaces: they carry no size and miss spaces between units.

## Decision Outcome

Chosen option: "maximal empty boxes with reachability", because it is exact, needs no
resolution parameter, and every space is a box a user can read as L × W × H.

- **Spaces.** Placed units and forbidden zones (FL-07) are obstacles. The difference process
  (Lai and Chan 1997; secondary source) splits every free box an obstacle cuts into the up to
  six boxes around it and drops boxes contained in another. The result is every maximal empty
  box; their union is the empty space. Pieces thinner than the tolerance are noise.
- **Large enough.** All sizes reach `min_usable_cm`, a project parameter (default 10 cm), not
  a specification value. Raising it only reduces the usable volume.
- **Reachable.** A large-enough space touches an opening when it reaches the opening's wall
  and shares at least `min_usable_cm` with the door frame across and in height (side openings
  count only when the vehicle has them). Another one is reachable when it shares at least
  `min_usable_cm` on every axis with a reachable one, so an item of the minimum size passes.
  `hops` counts the passes. Ranking: reachable first, by hops, then the largest volume.
- **Admissible load.** For a usable space: the remaining payload; the reduced zones under it;
  on top of units, the stacking limits and carton strength along the load path, each unit
  counting the full mass above it (the engine's stacking check, `Hold.capacity_on_top_kg`),
  and 0 unless the floor rests fully on boxes; and the axle loads in every state after each
  stop (RE-01) with the item at either end of the space along x, so that the figure holds
  anywhere in it (axle loads are linear in the position), solved by bisection with the
  engine's axle model (every limit is linear in the mass, so the passing masses form an
  interval). Figures are rounded down to 0.1 kg. A maximal
  space on top of units usually spans stacks of several heights and is never fully supported,
  so the figure is given for the best fully supported part, one unit's top face, reported as
  `load_area`. Unusable spaces take 0 kg. Without computable axle loads every figure is 0 and
  `axle_loads_checked` is false.
- **Indicators.** `remaining = body - loaded - unusable`, with
  `unusable = too_small + inaccessible + forbidden`. The remaining volume is the union of usable
  spaces, an upper bound, since filling one space can block another. Unions are exact (engine:
  a coordinate sweep; validator: disjoint pieces).
- **Validator.** `tlo_validator.free_space.check_free_spaces` checks that every space lies
  inside the body, meets no obstacle and is maximal (each face on a wall or against an
  obstacle face); that the spaces cover the empty space (volumes match); recomputes
  reachability, ranking, every volume and the remaining weight; and checks that each
  admissible load stays within the remaining payload and sits on a fully supported floor, on no
  unit that takes nothing on top.

### Consequences

- Good, because every figure is exact geometry or the engine's own conservative check.
- Good, because the user sees why space is lost (too small, inaccessible, forbidden).
- Bad, because the number of maximal boxes can grow fast with irregular loads; the golden
  scenarios take a few hundredths of a second, and very large plans are measured with P1.22.
- Bad, because the admissible load is not re-derived by the validator: the stacking limits and
  axle loads behind it are re-checked in full when an item is actually added (P1.22, where every
  suggestion must pass the validator with the plan). Until then the report reaches no user: no
  API route or screen shows it. A test places a probe of the stated mass at both ends of each
  load area and requires the engine's own checks to accept it.
  *Update (P1.42, ADR-0042):* the volumes and the remaining weight now reach the user, and only
  once `check_free_spaces` confirms them; the admissible loads still do not.
- Neutral: reach depth and handling height for manual loading (ST-04), floor load ratings
  (ST-02) and airflow rules of refrigerated bodies beyond declared zones (TE-03) are Phase 2
  requirements; airflow clearances declared as forbidden zones are already obstacles.

## More Information

Requirements: CF-04, CF-05, CF-06. Modules: `tlo_domain.free_space`,
`tlo_engine.free_space`, `tlo_validator.free_space`. Reviewed with the domain-expert agent;
its remarks are applied (minimum as a project parameter, minimum over the load path, fully
supported floors only, axle loads included, union never summed). This is decision support,
not certification (AR-07).
