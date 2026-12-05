---
status: accepted
date: 2026-12-05
---

# 0020 Wall and layer builder

## Context and Problem Statement

Plan step P1.18 asks the engine to build walls or layers for homogeneous loads (pallets,
identical cartons): such loads are faster for the loader to execute, and on homogeneous loads
the fill rate must be at least that of the extreme-point heuristic (CA-01). The extreme-point
heuristic of ADR-0018 picks the first feasible rotation in canonical order at the best corner;
it does not look at how many identical units a rotation lets through the whole space.

## Decision Drivers

- Safety stays where it is: every position still passes `Hold.reason`, the engine's check of
  every hard constraint, and the validator re-checks the plan (ADR-0004, ADR-0018).
- The fill rate on homogeneous loads is never below the extreme-point result.
- Mandatory units still do not depend on the other lines (SA-06, ADR-0019).
- Same input, parameters and seed give the same plan (OP-05).

## Considered Options

- A wall builder for runs of identical units, chosen per priority class against the extreme
  points
- Walls only, with no comparison
- A new scoring function for the extreme points that prefers grid positions

### Pros and cons of the rejected options

- **Walls only.** Good, because simple and fast. Bad, because a grid behind everything on
  board wastes the space above and beside lower units, so a mixed load could get a lower fill
  rate than with extreme points, against the acceptance criterion.
- **Grid-friendly scoring.** Good, because one algorithm. Bad, because the rotation is still
  chosen unit by unit, which is exactly what loses a row of pallets in a semi-trailer.

## Decision Outcome

Chosen option: "a wall builder chosen per priority class against the extreme points", because
it guarantees the extreme-point result as a floor within each class while letting regular
grids win where they hold more.

- **Runs.** Within the ordered units of a class, consecutive units with the same article and
  the same stop form a run. A run of at least two units is built as walls.
- **Grid.** For each allowed rotation that fits the cargo space and a door, the grid behind the
  last unit on board holds walls along the length, rows across the width, and tiers up to the
  height and to the most units the engine expects in one stack (from the stacking limits, the
  mass limit and the carton strength of the bottom unit; one when the unit may carry nothing
  or may not rest on others). The grid holding the most units of the run wins; between
  equal grids the one using the shortest length, then the first rotation in canonical order.
  Positions come wall by wall from the front, tier by tier from the floor, row by row from the
  left. When a unit may carry nothing, a wall is a floor row and the walls form one layer.
- **Checks.** Every grid position passes `Hold.reason`. A refused position is skipped for the
  rest of the run, and a unit that finds no grid position falls back to the extreme points.
- **Selection.** The builder `best` (the default) builds each priority class twice from the
  same state, with extreme points and with walls, and keeps the better result: mandatory units
  loaded, then the objective (CA-04), then the volume loaded, then the shorter loading length;
  extreme points on a tie. Sums are exact (`math.fsum`), so equal results compare equal. Walls
  are not tried when a class has no run. `extreme_points` and `walls` force one builder.
- **Provenance.** The requested builder is a run parameter (`builder`); the builder kept for
  each class is recorded as `builders_used`. The engine version moves to 0.3.0.

### Consequences

- Good, because on homogeneous loads the plan is never worse than the extreme points for the
  objective, which a property test checks, and is better where grids fit, e.g. 34 instead of
  33 euro pallets in a 13.6 m semi-trailer.
- Good, because a class is chosen only from its own units, so later classes never change the
  choice for an earlier one.
- Bad, because a class with a run is built twice, about doubling the computing time; the
  choice per class is greedy and can leave a later class less room than the other builder
  would have. The improvement step (P1.19) can rearrange.
- Bad, because a grid starts behind the unit on board that reaches furthest toward the doors
  and covers the full width and height from the left floor corner: floor space left in front
  of a ragged back face, a temperature compartment or a forbidden zone is reached only by the
  extreme points, and then the walls attempt simply repeats the extreme-point result.
- Bad, because a grid uses one rotation per run; mixed-orientation walls (e.g. pallets turned
  in the last row) are left to the improvement step.

### Confirmation

`packages/engine/tests/test_walls.py`: the grid choice, homogeneous scenarios (pallets in a
semi-trailer, cartons in a van and a truck, crates in a truck) where the default builder fills
at least as much as the extreme points and the validator finds no error, and a property test
on random homogeneous loads.

## More Information

Specification CA-01, CA-04, OP-05. ADR-0018, ADR-0019. George, J. A. and Robinson, D. F.
(1980), "A heuristic for packing boxes into a container", Computers & Operations Research 7;
Bischoff, E. E. and Marriott, M. D. (1990), "A comparative evaluation of heuristics for
container loading", European Journal of Operational Research 44 (secondary sources).
