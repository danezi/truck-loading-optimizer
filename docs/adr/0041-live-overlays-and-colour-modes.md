---
status: accepted
date: 2026-12-18
---

# 0041 Live overlays and colour modes with figures from the validator

## Context and Problem Statement

Plan step P1.41 adds two things to the loading guide (ADR-0040):

- the centre of gravity and the axle loads, updated at every step (SI-05, RE-01, RE-02);
- colour modes: by stop, by type of goods, by fragility, and by load versus capacity (SI-04).

The axle loads and the load each unit carries are physical figures. ADR-0037 says the browser never
computes loads. The question is where the figures per step come from, and how to keep them fast
enough for a 500-unit plan.

## Decision Drivers

- The browser computes no load (ADR-0037, CLAUDE.md 2.2). What is shown must equal what the
  validator judges.
- The validator stays independent of the engine (ADR-0004).
- A plan answer for 500 units must stay well below a second.
- Colour never carries meaning alone (CLAUDE.md 8c).

## Considered Options

- Compute axle loads per step in the web app from the placements.
- Run the validator's `support_loads` on the plan cut after each step.
- Add a running sum to the validator, `loading_progress`, and send its figures per step.

## Decision Outcome

Chosen option: "a running sum in the validator".

### Validator

- `tlo_validator.axles.loading_progress(plan, rules)` gives, for each unit in loading order:
  - the mass on board (high masses);
  - the centre of gravity of the load on board;
  - the highest load on every support, against its limit.
- The loads are linear in the masses, and each unit's share of a support does not depend on the
  other units (lever rule, spec §5.2). So the worst case over the mass ranges is a running sum. Each
  unit adds its coefficient times its low or high mass, whichever is larger.
- A property test checks that every step equals `load_states` and `support_loads` on the plan cut
  after that unit.
- A first version that re-ran `support_loads` on every cut took 6.9 s for 540 units. The running sum
  takes 0.03 s.
- `tlo_validator.loads.load_capacities(plan, rules, compatibility)` gives the load on top of each
  unit, times the vertical dynamic factor, against the lowest limit that `check_loads` applies:
  - the mass limit on top;
  - for a carton, its admissible load.
  The limit is 0 for "nothing on top" and `None` when it cannot be determined. A property test
  checks that a unit is over its limit exactly when `check_loads` reports it.

### Plan answer

Each `StepOut` gets:

- `load`: `mass_kg`, `centre_of_gravity` (a point in cm) and `axles` (the `AxleFigure` of the top
  bar). The last step equals the full-load figures (tested).
- `capacity`: `load_n`, `limit_n` and `nothing_on_top`, with the full load. The full load is the
  worst case: loading only adds load on top. It is `null` without a rule set.

A load above its limit during loading is information only. The validator judges the full load and
the load left after each stop. The inspector says so.

### Screen

- The inspector shows "Axles after step *n*", the load on board and the centre of gravity in words,
  with the same gauges as the full load.
- The 3D view marks the centre of gravity with a ball, its plumb line and its foot. It is drawn over
  the goods, in ink with a light ring. It can be switched off under **Display**.
- **Display → Colours** offers:
  - packaging (default: the natural look with the stop numbers);
  - by stop;
  - by type of goods;
  - by fragility;
  - load versus capacity, in bands up to 50 %, 50–80 %, 80–100 %, above the limit, and unknown.
  The last mode is disabled for a refused plan, which has no steps.
- Each mode has a legend that gives, for every class that occurs, its colour, an icon (or the stop
  number) and a text, with the number of items.
- Stop numbers are hidden in the modes they would contradict.
- New tokens `--heat-1` to `--heat-4` (calm to alarming) serve the ordered classes. The type classes
  use the categorical stop colours.

### Consequences

- Good: every figure on screen is the validator's. The last step and the top bar always agree.
- Good: a limit that cannot be determined is shown as unknown, never as light.
- Bad: the plan answer grows by about 150 bytes per unit and axle.
- Bad: the type and stop modes share colours. The legend and the stop numbers tell them apart.
