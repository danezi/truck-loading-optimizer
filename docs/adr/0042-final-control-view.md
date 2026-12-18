---
status: accepted
date: 2026-12-18
---

# 0042 Final control view: unit list, selection, filters and what is left

## Context and Problem Statement

Plan step P1.42 builds the control view of the finished load:

- every unit with its position, orientation, loading rank, weight and supports (CF-01);
- a detail card for a unit selected in the 3D view or in the list: dimensions, weight, load
  received against what it may take, and its neighbours (CF-02);
- filters by stop, by type of goods and for fragile goods only, a section by a slice of the
  length, the top view and the view from the doors (CF-03);
- the final indicators: remaining volume, remaining weight and the voids that cannot be used
  because they are too small or out of reach (CF-06).

The top and door views already exist (ADR-0039), and so do supports and the load on each unit
(ADR-0040, ADR-0041). Three questions remain. Where do the neighbours and the final indicators
come from? What does "fragile" mean for the filter? How do the selection, the filters and the
section show in the picture?

## Decision Drivers

- The browser computes no physical figure (ADR-0037, CLAUDE.md 2.2). A figure that reads like a
  promise ("this much space is left") must be confirmed by the independent validator (ADR-0004).
- The free-space report of the engine (ADR-0022) already holds the final indicators. Its
  admissible loads are not re-derived by the validator.
- A plan read must stay fast enough for the worker pool (the plan read already runs a full
  check).
- Colour never carries meaning alone, and the picture must be described for screen readers
  (CLAUDE.md 8c).

## Considered Options

1. Neighbours and indicators from the server: neighbours with the validator's touch tolerance,
   indicators from the engine's report once the validator confirms it.
2. Neighbours and indicators computed in the web app from the placements.
3. A separate "free spaces" route that the control view calls when it opens.

## Decision Outcome

Chosen option: "1. Neighbours and indicators from the server", because both figures then follow
the same rules as the rest of the check, and nothing the user reads is the browser's own
geometry.

- **Neighbours.** `StepOut.neighbours` lists the steps whose units share a side face with the
  unit: a face across x or y on a face of the other within the validator's tolerance
  (`TOLERANCE_CM`), with an overlap above that tolerance on both other axes. Units above and
  below are supports, never neighbours. The same tolerance makes "rests on" and "neighbours"
  agree with the checks. `StepOut.walls` names the walls of the cargo space the unit touches
  (headboard, rear wall, left and right wall) with the same tolerance.
- **Load on a unit.** `CapacityOut` keeps the checked forces (`load_n`, `limit_n`) and adds
  their static masses (`load_kg`, `limit_kg`) and the vertical dynamic factor of the rule set:
  `limit_kg × factor × g = limit_n`. The card shows kg, which loaders and declared stacking
  limits use, and names the factor; the share is still computed from the forces. The load is
  rounded up and the limit down. With "nothing on top" or an unknown limit the card says so,
  and still shows a mass that rests on the unit.
- **Final indicators.** `PlanOut.indicators` carries the remaining volume, the remaining weight,
  the unusable volume and its parts (too small, out of reach, forbidden zones), the cargo space
  and the loaded volume. They come from `analyse_free_space` (engine) and are shown only when
  `check_free_spaces` (validator) finds no problem; otherwise they are `null` and the error is
  logged. A refused plan, or one without a rule set, has none. The plan read calls the analysis
  with `with_loads=False`: the admissible load of each free space is not computed there, and it
  stays out of the answer until P1.43 checks every proposal in full (ADR-0022). The remaining
  weight is the payload left: the card says that axle loads and supports still limit where it
  can go. Volumes and weights left are rounded down.
- **Fragile only.** The filter keeps medium and high fragility, glass (spec §4.3) and goods whose
  fragility is not declared, for which the rules assume limited stacking (DM-03). Low fragility
  counts as ordinary goods. The switch describes this in words (`aria-describedby`).
- **Selection.** The selection is a line or a unit. A click in the 3D view selects the unit under
  the pointer (ADR-0039 selected its line). The unit gets the strong outline, the units it rests
  on a thin one, and the rest of the load is faded. The detail card names what the unit rests
  on, what it carries and its neighbours as buttons that select them in turn; the focus moves
  to the new card's heading. The description of the picture says what is outlined. A refused
  plan shows positions only, with a notice: its supports and loads are not given.
- **Filters** fade the units they leave out in the 3D view and in the drawing, and shorten the
  unit list. With a selection the faded units are the union of both: what the filters leave out
  and what is neither selected nor its support. A filter that hides the selected unit ends the
  selection. A note over the picture (and under the drawing) says how many units are shown and
  clears the filters.
- **Slice.** The section gets a start next to its end. Every material clips at both planes; a
  frame marks each end. The note over the picture says when the selected unit is outside the
  slice.
- **Layout.** The left panel gets two tabs: the load list by article (as before) and the unit
  list with its filters. "What is left" follows the axle loads in the inspector.

### Consequences

- Good, because every figure of the control view is the validator's or confirmed by it.
- Good, because the unit list, the card and the picture say the same: the card's relations are
  the server's, and "carries" is the support relation read the other way round.
- Bad, because the free-space analysis now runs on every plan read. Measured on the benchmark
  crates (`tools/bench/benchmark.py`) on a semi-trailer: 0.35 s for 200 units and 0.72 s for 300
  units, with 0.01 s for the validator's check. The read already runs on the worker pool and
  answers 202 with a job when it takes longer (ADR-0030). Irregular loads can produce more
  maximal spaces: the cost of a plan read on such loads is an open risk for the Phase 1 gate.
- Neutral: the unit list renders every unit without virtualisation. 500 rows stay fast; a
  virtual list can follow if a plan with thousands of units needs it.

### Confirmation

- `services/api/tests/test_control.py`: the indicators equal the engine report and add up
  (`remaining = body - loaded - unusable`), the remaining weight equals the top bar, a report
  the validator does not confirm is never shown, and the neighbours are mutual and exactly the
  side cells (property-based).
- `apps/web/src/features/plan/control.test.tsx` and `e2e/control.spec.ts`: selection in both
  directions, filters by stop and for fragile goods on the reference round, the slice, and the
  card of a refused plan.

## More Information

- Specification §3.8 (CF-01 to CF-06), DM-03.
- ADR-0022 free-space analysis, ADR-0039 3D scene, ADR-0040 step-by-step simulation,
  ADR-0041 live overlays.
