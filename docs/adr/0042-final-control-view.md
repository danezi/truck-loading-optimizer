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

Chosen option: 1, because both figures then follow the same rules as the rest of the check, and
nothing the user reads is the browser's own geometry.

- **Neighbours.** `StepOut.neighbours` lists the steps whose units share a side face with the
  unit: a face across x or y on a face of the other within the validator's tolerance
  (`TOLERANCE_CM`), with an overlap above that tolerance on both other axes. Units above and
  below are supports, never neighbours. The same tolerance makes "rests on" and "neighbours"
  agree with the checks.
- **Final indicators.** `PlanOut.indicators` carries the remaining volume, the remaining weight,
  the unusable volume and its parts (too small, out of reach, forbidden zones), the cargo space
  and the loaded volume. They come from `analyse_free_space` (engine) and are shown only when
  `check_free_spaces` (validator) finds no problem; otherwise they are `null` and the error is
  logged. A refused plan, or one without a rule set, has none. The admissible load of each free
  space stays on the server until P1.43, which checks every proposal in full (ADR-0022).
- **Fragile only.** The filter keeps medium and high fragility and goods whose fragility is not
  declared, which the rules treat as fragile (DM-03). Low fragility counts as ordinary goods. The
  filter says this in words under its switch.
- **Selection.** The selection is a line or a unit. A click in the 3D view selects the unit under
  the pointer (ADR-0039 selected its line). The unit gets the strong outline, the units it rests
  on a thin one, and the rest of the load is faded. The detail card names what the unit rests
  on, what it carries and its neighbours as buttons that select them in turn. The description of
  the picture says what is outlined.
- **Filters** fade the units they leave out in the 3D view and in the drawing, and shorten the
  unit list. A note over the picture says how many units are shown and ends the filters.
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
