---
status: accepted
date: 2026-12-28
---

# 0062 Movable bulkheads: a multi-temperature layout on the vehicle, positions chosen by the engine from a grid, compartments derived independently by engine and validator

## Context and Problem Statement

Plan step P2.36 implements TE-02 (S): "compartiments multi-température avec cloisons mobiles".
FL-07 (M) already lists movable bulkheads and multi-temperature among the forbidden or reduced
zones. Today a multi-temperature body can only be described with **fixed** zones: a
`TEMPERATURE_COMPARTMENT` zone per compartment with its band, and optionally a forbidden
`BULKHEAD` or `MOVABLE_BULKHEAD` zone at a given place. Engine (`Hold._temperature`) and
validator (`cargo._band_of`, `_check_temperature`) then require a unit with a temperature range
to lie wholly inside exactly one compartment whose band lies within its range (TE-01,
ADR-0016).

What is missing is the *movable* part: the user knows the bands of the trip (for example frozen
in front, chilled behind) but not where the bulkhead should stand; that depends on the load. The
questions are:

- how a vehicle describes its movable bulkheads and the band of each compartment;
- who chooses the positions (the user, the engine from discrete positions, or a continuous
  optimisation) and where the chosen positions are recorded;
- how engine and validator derive the compartments without sharing rule code (ADR-0004);
- how a bulkhead interacts with the loading sequence and the ways in and out of ADR-0061: it is
  set after the units in front of it are loaded (rear loading), and it closes the way to them;
- what the API returns.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): no plan may put a unit in the wrong band, inside a bulkhead, or
  in front of a bulkhead it can no longer reach. When in doubt, the bulkhead is an obstacle.
- Independent validation (ADR-0004): the validator derives the compartments from the vehicle
  and the recorded positions itself; it never trusts engine-derived zones.
- No forgotten step: a caller of the validator (API, golden tool, tests) must not be able to
  check a plan *without* its compartments. A plan checked without them could fall back to the
  body band and pass a frozen unit in the chilled compartment.
- Pure and deterministic packages (ADR-0005); additive public changes only (ADR-0052); stored
  vehicles and plans stay valid.
- Explainability (OP-06): a unit left out because of a bulkhead gets a precise reason; the
  loader is told when to set each bulkhead.
- Smallest change an S requirement allows; the rest is deferred explicitly.

## Considered Options

Who chooses the positions:

- **L1.** The user fixes the positions per plan request; the engine only checks them.
- **L2.** The engine chooses from the discrete positions of the vehicle (a grid per bulkhead):
  candidates ranked by an estimate of the floor length each band needs, the best K built, the
  best plan kept.
- **L3.** Continuous optimisation: the positions are search variables of the ALNS (ADR-0021)
  or found by bisection on the unplaced units.

Domain model:

- **D1.** Two new vehicle fields, `movable_bulkheads` and `compartment_bands`.
- **D2.** One optional object `Vehicle.multi_temperature: MultiTemperatureLayout | None` that
  holds the bulkheads and the bands together.
- **D3.** Reuse `Zone` (kind `MOVABLE_BULKHEAD`) with an added position range.

Admissible positions:

- **P1.** A grid per bulkhead: `min_x_cm`, `max_x_cm`, `step_cm`.
- **P2.** An explicit list of positions per bulkhead.

Deriving the compartments:

- **M1.** Each package derives the compartment and bulkhead zones itself, from one written
  definition in `docs/algorithms.md` (as the corridors of ADR-0061).
- **M2.** One helper in `tlo_domain` used by both packages.
- **M3.** The engine writes the derived zones into `plan.vehicle`; the validator reads them.

Bulkhead and the ways in and out:

- **S1.** A bulkhead is a conditional obstacle: it joins an obstacle set as soon as that set
  holds a unit lying behind it (one rule for the way in, LI-04 and AD-04).
- **S2.** A bulkhead is never an obstacle (the loader opens it when needed).
- **S3.** A bulkhead is always an obstacle.

### Pros and cons of the rejected options

- **L1.** Good, because it is the smallest engine change and matches a dispatcher who has
  already set the bulkheads. Bad, because TE-02 asks the system to *plan* multi-temperature
  loads: a user who guesses the positions loses floor in one band and leaves units out of the
  other, and private or small users cannot judge it. L2 keeps L1 as an internal hook (pinned
  positions, section 4) for recompute and tests; exposing it in the request is deferred.
- **L3.** Good, because it can find positions between grid points. Bad, because real
  bulkheads lock at discrete positions (rail holes or locking bars; assumption, unverified), so
  a continuous optimum must be rounded anyway, and every position change invalidates every
  placement: as a search variable it multiplies the run time without bound (OP-01, OP-02).
- **D1.** Bad, because the count rule "n bulkheads give n + 1 bands" spans two fields and every
  consumer must read both; an object makes the pair optional as a whole.
- **D3.** Bad, because a `Zone` has one region; a range of positions is a different concept,
  and every consumer of `zones` (free space, floor, food partitions, the 3D scene) would read a
  movable zone as a fixed one at its declared region, silently.
- **P2.** Good, because it describes irregular rails. Bad, because a 13.6 m rail with a 10 cm
  pitch needs 130 numbers per bulkhead in every vehicle document and form; the grid covers the
  usual rail (assumption, unverified). An explicit list can be added later as an alternative.
- **M2.** Good, because there is one implementation. Bad, because a bug in it would hit engine
  and validator alike and the N-version check would not see it (ADR-0004); the definition is
  about 30 lines per package.
- **M3.** Bad, because the validator would trust engine output, and the plan's vehicle would no
  longer be the vehicle given (QL-03 recompute and re-check need the original).
- **S2.** Bad, because a plan could ask to load a frozen unit through the rear doors after the
  chilled compartment behind the bulkhead is full: unrealisable (ST-03).
- **S3.** Bad, because nothing in front of a bulkhead could ever come in through the rear
  doors: a rear-loaded multi-temperature body could not be planned at all.

## Decision Outcome

Chosen option: "L2. engine chooses from a grid of positions" with "D2. one multi-temperature
layout object", "P1. a grid per bulkhead", "M1. compartments derived by each package from one
written definition" and "S1. the bulkhead as a conditional obstacle", because it lets the
engine plan the split between bands as TE-02 asks, keeps the search bounded and deterministic,
keeps the validator independent of the engine, and makes every unrealisable sequence an error
with one rule that also covers the delivery order and accessibility.

### 1. Domain (`tlo_domain.vehicle`)

`MovableBulkhead`:

| Field | Type | Meaning |
| --- | --- | --- |
| `label` | label | name shown to the loader, e.g. `B1` |
| `min_x_cm` | non-negative cm | foremost admissible position of the front face |
| `max_x_cm` | non-negative cm | rearmost admissible position of the front face |
| `step_cm` | cm, at least 1 | pitch of the locking positions: `min_x_cm + k * step_cm` |
| `thickness_cm` | positive cm | extent along x |
| `rigid` | flag, default `false` | a rigid insulated panel; only it counts as a partition for ADR 7.5.4 (a) (section 2) |

`CompartmentBand`: `label`, `temperature_min_c`, `temperature_max_c` (both required, the band
kept on this trip, as for `Zone`).

`MultiTemperatureLayout`: `bulkheads: tuple[MovableBulkhead, ...]` (1 to 3, front to back) and
`bands: tuple[CompartmentBand, ...]` (front to back, exactly one more than the bulkheads).

`Vehicle.multi_temperature: MultiTemperatureLayout | None = None`. The default keeps every
stored vehicle and JSON document valid.

Every bulkhead is transverse: it spans the full interior width and height. Model validation:

- `min_x_cm <= max_x_cm`, `max_x_cm + thickness_cm < interior length`, `max_x_cm` on the grid
  of `min_x_cm` and `step_cm` (within the tolerance);
- labels unique across bulkheads and across bands; bulkheads listed front to back
  (`min_x_cm` and `max_x_cm` non-decreasing); ranges may overlap (two bulkheads on one rail);
- at least one admissible layout exists: placing each bulkhead at its foremost grid position
  strictly behind the previous one or the headboard (`x_k > x_(k-1) + thickness_(k-1)`,
  `x_1 > 0`) stays within every range, so that every compartment has a positive length;
- each band has `temperature_min_c <= temperature_max_c` and lies within the body band when the
  body band is given (as for compartment zones);
- a layout cannot coexist with `TEMPERATURE_COMPARTMENT` or `MOVABLE_BULKHEAD` zones (one
  description of the compartments, never two).

`LoadPlan.bulkhead_positions_cm: tuple[float, ...] = ()` (finite cm, at most 3): the front face
x of each bulkhead, front to back. `LoadPlan` checks the bookkeeping only (like the ranks):
empty when the vehicle has no layout, else one position per bulkhead, in order, every
compartment of positive length (`x_1 > 0`, `x_k > x_(k-1) + t_(k-1)`, `x_n + t_n < L`). These
invariants make the derivation of section 2 always well-formed: a zero-length compartment would
be an invalid zone (domain-expert review). Range, grid and zone clashes are rules: the engine and the validator check them
(section 3). `plan.vehicle` stays the vehicle as given.

### 2. Derived compartments (shared written definition, `docs/algorithms.md`)

For positions `x_1 < ... < x_n` with thicknesses `t_k` in a body of `L x W x H`:

- bulkhead `k` is a forbidden zone labelled `bulkhead {label}`, region
  `[x_k, x_k + t_k] x [0, W] x [0, H]`, of kind `MOVABLE_BULKHEAD` when it is `rigid` and
  `OTHER` when it is not (a thermal curtain or strip curtain is no partition under ADR 7.5.4
  (a), so it must get no food-separation credit, AD-02);
- compartment `j` (0-based) is a `TEMPERATURE_COMPARTMENT` zone with the band of `bands[j]`,
  region `[a_j, b_j] x [0, W] x [0, H]` with `a_0 = 0`, `a_j = x_j + t_j`, `b_j = x_(j+1)`,
  `b_n = L`;
- the bulkhead's mass is not modelled (section 6).

Each package builds an *effective vehicle*: the vehicle with these zones appended and
`multi_temperature` kept. Every existing rule then applies unchanged: overlap with a
bulkhead is `ZONE` (FL-07), the band check is `TEMPERATURE` (TE-01) per derived compartment, the
ATP check applies to each band, the free-space and floor reports exclude the bulkheads, and a
rigid bulkhead counts as a solid partition for ADR 7.5.4 (a) (`MOVABLE_BULKHEAD` is in
`_PARTITIONS`; a curtain is not). A bulkhead gives no blocking capacity to load securing: it has
no rated strength (EN 12642 does not cover it; `securing` reads no zones), so the units in each
compartment need their own securing for 0.8 g forward and 0.5 g rearward and sideways
(EN 12195-1).

"A unit lies behind bulkhead `k`" means its `low x >= x_k + t_k - tolerance`; "in front" means
`high x <= x_k + tolerance`. Since a bulkhead spans the full cross-section and units may not
overlap it, every placed unit is either in front of or behind each bulkhead.

Engine (`tlo_engine.compartments`) and validator (`tlo_validator.compartments`) each implement
this definition on their own (M1). The validator's derivation runs inside **every public check
function** (`check_geometry`, `check_stacking`, `check_loads`, `check_floor`,
`check_ergonomics`, `check_axles`, `check_cargo`, `check_securing`, `check_free_spaces`,
`ways_in`, `propagate_loads`, `load_states`), so that no caller can forget it. It is idempotent
and cheap; it is a no-op without a layout.

### 3. Validator rules (hard, TE-02, FL-07)

New `ViolationCode.BULKHEAD_POSITION`, severity error, in `HARD_CONSTRAINT_CODES`, requirements
`("TE-02", "FL-07")`, reported by `check_geometry`, one violation per faulty bulkhead (no unit
ids; the message names the bulkhead label and the values in cm):

- the number of positions matches the bulkheads (re-checked though the domain enforces it):
  a mismatch, or derived zones on the vehicle that differ from the ones its positions define,
  raises the typed `BulkheadDataError` (fail closed: the plan is not checked, never shown as
  valid). A plan that records no positions and places nothing is the engine's answer when no
  layout is admissible: it gets no bulkhead finding (its units carry `ZONE`);
- each position lies within `[min_x_cm, max_x_cm]` and on the grid (0.01 cm tolerance; the
  validator has its own grid test, independent of the domain's);
- slabs in order without overlap;
- no slab shares a volume with a solid forbidden zone of the vehicle (a wheel arch or the
  refrigeration unit leaves no room for a full-height bulkhead), with a `DOOR_CLEARANCE` zone,
  or with the x-range of a side opening (it would block the door and break the compartment's
  seal); it may cross an `AIRFLOW_CLEARANCE` zone, which it necessarily does at the ceiling.

Warnings (`ESTIMATED_DATA`, DM-02):

- one per plan with a layout: it says where and when to set each bulkhead ("set bulkhead B1
  at 560 cm before loading step 14", or "after loading" when nothing is behind it), until the
  web app shows the bulkheads (P2.76), and that "the cooling of each compartment at these
  positions and the shift of the bulkheads' mass are not verified" (sections 6 and 8);
- one listing the units without a declared temperature range that travel in a compartment
  whose band can go below 0 °C (lower limit below 0 °C): freezing can destroy goods (drinks, eggs, liquids) and TE-01
  expects every article to carry a range.

Units overlapping a bulkhead get `ZONE`, units outside their band get `TEMPERATURE`, from the
existing checks on the effective vehicle.

### 4. Loading sequence and ways in and out (S1, ST-03, LI-04, AD-04)

Shared rule, added to the corridor definition of ADR-0061 section 2:

> A bulkhead is an obstacle for a set of units when at least one unit of the set lies behind
> it. It then blocks every corridor that shares a volume with its slab.

Reading:

- **Way in** (set: units of lower rank). Bulkhead `k` is set just before the first unit behind
  it is loaded, and stays. From then on a unit in front of it can only come in through a side or
  roof opening, whose corridors never cross a transverse slab. Front-to-back rear loading
  therefore loads every compartment fully before the next one. Since the units behind bulkhead
  `k` include those behind `k + 1`, the bulkheads are always set front to back, which is
  physically required (they cannot pass each other on a rail).
- **Way out at a stop (LI-04)** (set: units of later stops and units without a stop). A unit in
  front of bulkhead `k` can be taken out through the rear only when nothing that stays on board
  lies behind `k`: the loader can then open or move the bulkhead. If something stays behind it,
  the bulkhead blocks, even when that unit is outside the unit's own corridor (conservative: a
  full-width bulkhead cannot be opened past units standing behind it).
- **Accessibility (AD-04)** (set: all other units): a dangerous-goods unit in front of a
  bulkhead with any unit behind it has no rear way out; it needs a side opening.
- Messages and `unit_ids`: a bulkhead is not a unit; `LOADING_ACCESS` and `DELIVERY_ORDER`
  messages name it by label ("... blocked by bulkhead B1 placed or set earlier"; the step at
  which it is set is in the warning of section 3 and in the steps), `unit_ids` keep the units
  only.

Consequence, stated in the user guide: a rear-loaded multi-temperature body serving several
stops needs side doors for the front compartment, or the front compartment holds the last
stops. The engine leaves the other units out with `DELIVERY_ORDER`. This matches practice for
multi-drop reefers (common practice, not universal, per the domain-expert review).

The steps get the moment of each bulkhead: `InstructionsOut.bulkheads: list[BulkheadStepOut]`
with `label`, `position_cm`, `thickness_cm` and `before_step` (the rank of the first unit behind
it, or `null` when nothing is behind it: set it after loading), computed by the API from the
plan with the shared definition above (no engine claim).

### 5. Engine (`tlo_engine`)

- `tlo_engine.compartments`: `admissible(vehicle, positions) -> str | None` (the engine's own
  version of section 3) and `effective_vehicle(vehicle, positions) -> Vehicle` (section 2).
- `build_plan(..., bulkhead_positions_cm: tuple[float, ...] | None = None)`. With a layout and
  no pinned positions the engine chooses them (below); pinned positions are checked
  (`ValueError` if not admissible) and used as the only candidate. `recompute` (RP-01) and the
  fill pass (`fill.py`) always reuse `plan.bulkhead_positions_cm`: a recompute never moves a
  bulkhead the crew may already have set. Every engine entry that reads `plan.vehicle`
  (`fill.py`, `free_space.py`, `hold.py` checks from a plan, `recompute.py`) uses the effective
  vehicle.
- **Demand estimate.** For each band `j`, the floor area `a_j` of the units it can hold: a unit
  with a temperature range adds its base area (bounding-box length times width) to each band
  that lies within its range, divided by the number of such bands; units without a range and
  units no band holds are not counted. Target lengths `l_j = a_j / W`, scaled so that their sum
  plus the thicknesses is the body length (an equal split when no unit has a range). The ideal
  front face of bulkhead `k` is the sum of the targets and thicknesses before it.
- **Candidates.** Per bulkhead, the grid positions within `R` steps of the one nearest its
  ideal; their product, keeping only admissible layouts; ranked by the sum of distances to the
  ideals, then by the positions (lowest first, lexicographic). The admissible layout nearest the
  ideals is always a candidate: a depth-first search, front to back, that tries each
  bulkhead's grid positions nearest its ideal and moves an earlier bulkhead when a later one has
  no room. The work is bounded (T17): at most 500 grid positions per bulkhead
  (`MAX_POSITION_TRIES`) and 3000 prefix checks in all (`MAX_LAYOUT_PROBES`); the domain caps
  each rail at 2000 grid positions. When the bounded search finds nothing, a complete scan
  places each bulkhead at its foremost admissible position behind the previous one; it is
  complete because a bulkhead's admissible positions depend on the others only through their
  order. The first `K` are built.
- **Choice.** Each candidate is built constructively on its effective vehicle; the best by the
  existing plan score (`_plan_score`: mandatory units, then the objective per priority class,
  then the secondary criteria) wins, ties by the lowest positions. The improvement search
  (ADR-0021) then runs on the chosen layout only. With a time budget the clock is read between
  candidate builds and the improvement search shares the same deadline (one budget for the
  whole call); at least one candidate is always built. Without a budget all `K` are built, so
  a call costs up to `K` constructive builds plus the search (and as many more for each split
  or variant the caller runs).
- **Parameters.** `EngineParameters.bulkhead_candidates` (`K`, default 4, 1 to 20) and
  `bulkhead_radius_steps` (`R`, default 2, 0 to 10), both tuning values to confirm on the golden
  scenario. They and `bulkhead_candidates_run` are recorded in the provenance **only** for a
  vehicle with a layout, so that every existing plan keeps its bytes.
- **Unit order.** With a layout, units are ordered by the index of the frontmost compartment
  whose band they fit (units without a range: the warmest compartment, the highest lower
  limit, ties to the rearmost; rearmost is not always warmest), then later stops first, then
  units that fit fewer bands first, then as today (objective, ties). With rear doors only this
  loads compartment by compartment; units whose stop order conflicts are left out by the
  delivery-order check. The demand estimate counts a unit without a range in the warmest band.
- **Freezing.** The engine keeps a unit without a range out of a compartment whose band can
  go below 0 °C whenever the layout has a band reaching 0 °C or more (stricter than the validator, which only
  warns).
- `Hold` applies section 4: the way-in check adds bulkheads behind which a placed unit lies;
  the delivery-order and accessibility checks add bulkheads behind which a unit of the relevant
  set lies. A candidate behind a bulkhead **activates** it: the engine re-checks the ways out of
  the earlier-stop units in front of that bulkhead before accepting the candidate.
- Engine checks are at least as strict as the validator's (tolerance not larger), so an engine
  plan never gets `BULKHEAD_POSITION`, `ZONE`, `TEMPERATURE` or `LOADING_ACCESS` from a
  bulkhead. No new `UnplacedReason`: `TEMPERATURE`, `ZONE`, `NO_WAY_IN` and `DELIVERY_ORDER`
  cover the cases; their `detail` names the compartment or bulkhead. If no admissible layout
  avoids the forbidden zones, every unit is unplaced with `ZONE` and the detail "no admissible
  bulkhead layout", and the plan records **no** positions (none is invented). A `Hold` on a
  vehicle with a layout and no positions refuses every unit with `ZONE`; `recompute` refuses
  such a plan (`ValueError`: compute a new plan); the steps list no bulkhead.

### 6. Bulkhead mass (axle loads, RE-01)

The registered tare of a reefer normally includes its fitted bulkheads, so a separate mass
would often be counted twice (domain-expert review): over-conservative for the maximum loads,
but not for the minimum steering-axle load. In this step the tare is taken to include the
bulkheads and the shift of their mass with the position is not modelled; every plan with a
layout carries the warning of section 3. A mass with its reference position (or a flag saying
whether the tare includes it) is deferred to plan step P2.75. Typical masses are about 40 to
100 kg per trailer-width insulated panel (secondary value, unverified). Done in P2.82, see ADR-0069
section 3.

### 7. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `MovableBulkhead`, `CompartmentBand`, `MultiTemperatureLayout`, `Vehicle.multi_temperature` | domain model, default `None` | TE-02, FL-07 |
| `LoadPlan.bulkhead_positions_cm` | domain field, default `()` | TE-02 |
| `ViolationCode.BULKHEAD_POSITION` | hard error | TE-02, FL-07 |
| `build_plan(bulkhead_positions_cm=...)`, `EngineParameters.bulkhead_candidates`, `bulkhead_radius_steps` | engine interface | TE-02, OP-05 |
| `InstructionsOut.bulkheads` (`BulkheadStepOut`) | API field | TE-02, SI-03 |

`PlanOut.plan` carries the positions, and the vehicle endpoints carry the layout, through the
embedded domain models. OpenAPI, the web schema (Zod) and the fr, de and en texts of the new
code are updated. The change is additive (ADR-0052).

### 8. In scope and deferred

In scope (P2.36):

- The domain models and fields of section 7, their validation, and old JSON still valid.
- Derived compartments, `BULKHEAD_POSITION`, the conditional-obstacle rule, the mass warning
  (validator); layout choice, pinned positions, unit order, conditional obstacles (engine).
- `InstructionsOut.bulkheads`; OpenAPI, Zod schema and translations of the new code.
- Golden scenario `tests/scenarios/multi-temperature.json`: a reefer semi-trailer (ATP `FRC`,
  rear doors only) with one bulkhead on a grid, a frozen band in front and a chilled band
  behind; EPAL pallets of both bands and some ambient-tolerant cartons, one stop. Expected:
  every unit loaded, no error, each ranged unit in its band, the bulkhead set before the first
  chilled pallet.
- Unit and property tests (Confirmation); `docs/algorithms.md` (section 2 and 4 definitions),
  `docs/domain-model.md`, the user guide (fr, de, en) and this ADR.

Deferred to later plan steps (each with its own step and, where it changes an interface, an
ADR):

- **Pinning in the API request** (option L1 exposed): `PlanRequest.bulkhead_positions_cm` for a
  dispatcher who has already set the bulkheads. Done in P2.76, see ADR-0070.
- **UI**: the vehicle form for the layout, the bulkheads and compartments in the 3D scene
  (`vehicle-parts.ts` already draws `movable_bulkhead` zones and can draw the derived ones),
  the step card "set bulkhead B1 at 640 cm before step 14" (`ui-designer` review).
- **Longitudinal bulkheads** (left and right compartments), partial-height bulkheads, and
  bulkheads with a door that stay passable at stops (a `passable` flag would relax section 4
  for LI-04 and AD-04).
- **Explicit position lists** (option P2) for irregular rails.
- **Positions in the search** (L3 light): a neighbourhood move that shifts a bulkhead by one
  step in the ALNS, if the golden scenarios show the grid choice leaves units out.
- **Airflow per compartment** (TE-03): ceiling and return-air clearances per compartment, an
  evaporator per compartment.
- **Catalogue data**: multi-temperature layouts of reefer models; documents (DO-xx) printing the
  bulkhead positions.
- **Cooling and mass per compartment** (plan step P2.75): the position of each remote
  evaporator (a compartment must contain its evaporator, no slab may cross it), the bulkhead
  mass with whether the tare includes it, and ATP certificates per compartment configuration.
  Until then every plan with a layout carries the warning of section 3.
- **Voids at the bulkhead face**: the void check (AR-03) does not yet measure gaps to a
  bulkhead face; a unit against a bulkhead gets no blocking credit either way.
- **Solid fixed zones in corridors**: today a fixed `BULKHEAD`, `WHEEL_ARCH` or
  `REFRIGERATION_UNIT` zone does not block the corridors of ADR-0061; only movable bulkheads do
  after this step. A separate fix step should make solid forbidden zones permanent obstacles
  (never `AIRFLOW_CLEARANCE` or `DOOR_CLEARANCE`, which are empty space).

### Consequences

- Good, because a multi-temperature load is planned end to end: the engine splits the floor
  between bands, every ranged unit is checked against its compartment's band, and the loader is
  told when to set each bulkhead.
- Good, because every existing rule (overlap, temperature, ATP, food partition, free space,
  axle loads) applies to the derived zones unchanged, and the validator derives them on its own
  in every check, so no caller can skip them.
- Good, because vehicles and plans without a layout keep their bytes and their results.
- Bad, because choosing a layout costs up to `K` constructive builds (watch OP-01, OP-02 on the
  golden scenario; reduce `K` if needed).
- Bad, because section 4 refuses multi-stop plans that a crew could carry out by opening a
  bulkhead past units that stay on board; it is conservative until a `passable` flag exists.
- Bad, because the grid choice may miss a better position between grid points or outside the
  demand neighbourhood; the plan stays valid, only fill may be lower.
- Neutral: the axle-load effect of the bulkhead position and the cooling of each
  compartment are flagged, not checked, until P2.75.

### Confirmation

- Domain tests: layout validation (ranges, grid, order, feasibility, bands within the body band,
  no coexistence with compartment zones); plan positions (count, inside the body, order); old
  vehicle and plan JSON without the new fields still valid.
- Validator unit tests with markers TE-02 and FL-07: off-grid, out-of-range, overlapping and
  zone-clashing positions give `BULKHEAD_POSITION`; a unit across a bulkhead gives `ZONE`; a
  frozen unit behind the bulkhead gives `TEMPERATURE`; a curtain gives no food-separation
  credit; an unranged unit below 0 °C gives the freezing warning. With
  ST-03, LI-04 and AD-04: a front unit loaded after a unit behind the bulkhead through the rear
  gives `LOADING_ACCESS`, through a side opening passes; a front unit of stop 1 with a stop-2
  unit behind the bulkhead gives `DELIVERY_ORDER`, with only stop-1 units behind passes.
- Engine unit tests: pinned positions reproduce the plan; inadmissible pinned positions raise;
  recompute keeps the positions; provenance unchanged without a layout.
- Property tests (Hypothesis) over random layouts (1 to 3 bulkheads, random grids and bands)
  and load lists:
  - every plan the engine returns passes the validator without `BULKHEAD_POSITION`, `ZONE`,
    `TEMPERATURE`, `LOADING_ACCESS` or `DELIVERY_ORDER`;
  - every placed unit lies wholly in exactly one derived compartment;
  - the chosen positions are admissible and the bulkheads' set steps are non-decreasing front
    to back;
  - same seed, same plan; pinning the chosen positions gives the same plan;
  - a layout whose bands are all equal to the body band loads at least as many mandatory units
    as the vehicle without a layout, minus those displaced by the bulkhead slabs (no hidden
    loss from the ordering).
- Golden scenario `multi-temperature.json` as in section 8; existing scenarios unchanged.
- OpenAPI and web schema tests include the new code and fields; fr, de and en texts present.

## More Information

Requirements TE-02, FL-07, TE-01, ST-03, ST-05, LI-04, AD-04, RE-01, SI-03, OP-05. Builds on
ADR-0004, ADR-0005, ADR-0016, ADR-0021, ADR-0052 and ADR-0061. Plan step P2.36. Reviewed by
the domain expert; values from secondary sources, unverified: locking positions on a regular
pitch (hole rails of a few cm up to about 25 cm; many systems clamp anywhere, so `step_cm = 1`
stays valid), bulkhead thickness about 5 to 10 cm with seals and rail hardware, mass about 40 to
100 kg, a rigid insulated full-height panel accepted as a solid partition under ADR 7.5.4 (a)
(read from the HSE summary cited in the specification), and side doors per compartment as
common practice on multi-drop reefers, not universal. Setting a bulkhead also needs its slab
volume and its travel path clear (a roof-stowed bulkhead swings down over the units in front);
the conditional-obstacle rule covers the slab, the travel path is an assumption. Decision support, not certification (AR-07).
