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
  by one at candidate positions generated from the corners of items already placed; runs of
  identical items can be built as walls and layers instead.
- **Improvement:** multi-start adaptive large neighbourhood search (ALNS) over the loading
  order and rotations, under an iteration budget and an optional time budget.
- **Determinism** ([ADR-0005](adr/0005-determinism-policy.md)): all randomness comes from an
  injected, seeded random number generator; the same input, parameters and seed give a
  byte-identical plan.
- **Language** ([ADR-0006](adr/0006-pure-python-engine.md)): pure Python first; measured hot
  spots move to native code only if the time targets OP-01 to OP-03 are missed.
- **Explainability:** an item that cannot be placed gets the precise reason (the rule that
  blocked most of its candidate positions).

### Constructive heuristic (P1.16, ADR-0018)

`tlo_engine.build_plan(load_list, vehicle, rules, compatibility, adr, seed=...)` loads the
mandatory units first, then the desired ones, then the optional ones (SA-06): a later class
never takes the place of an earlier one. Within each class the units come later stops first
(deep in the body, units without a stop deepest), then by the objective (CA-04), then by
identifier, or by a generator seeded per class when `shuffle_ties` is set. Each goes to the
best feasible extreme point.

| Objective | Order within a class | When the payload cannot carry the whole class |
| --- | --- | --- |
| `count` | smallest volume first | lightest first |
| `volume` (default) | largest volume first | most volume per kg first |
| `weight` | heaviest first | heaviest first |
| `value` | highest unit value first (none counts as 0) | most value per kg first |
| `priority` | as `volume` | as `volume` |

With such a payload bottleneck, a desired or optional unit heavier than the payload left is
not tried and is left out with `payload` and the kilograms left (payload-aware pre-selection).
Under `value`, units without a value (dismantled parts among them) rank last, and the
provenance records how many there were (`units_without_value`). The look-ahead of later stops
for a unit without a way out counts only the classes loaded so far.
Every unit left out carries a typed reason and a detail: the candidate positions refused per
rule, or why no position was possible (orientation, size, door, payload, missing data). Extreme points start
at the headboard corner and at the corners of temperature compartments and forbidden floor
zones; each placed unit adds the corners in front of, beside and above itself, each also
dropped onto the surface below. A pluggable scoring function orders the candidates (default:
from the headboard, low first, then from the left).

Every candidate passes the engine's own check of every hard constraint (`tlo_engine.hold`), in
its own code and, where a rule is costly or subtle, in a stricter form:

| Rule | Engine version |
| --- | --- |
| Geometry, doors, zones, orientation | as the shared definitions; every unit pressing on a reduced zone counted at any height |
| Support and stacking | a unit rests only on boxes, fully covered; limits from `conservative_stacking` and the content handling |
| Loads and crush | each carrying unit counts the full weight of everything above it (× `f_dyn`); cartons with every reduction factor and the smaller of the article's and the default inputs; nothing on a carton laid on its side |
| Floor load (ST-02) | every floor unit counts its own high mass and the full mass of every unit above it, over its contact area, against the floor rating (ADR-0059); a unit too heavy for the floor in every rotation is left out with `floor_load`; a free space on the floor takes at most the rating times its floor area |
| Payload and axles | the exact worst corner of the mass ranges, in every stop state; a vehicle that cannot be computed (no tare split, no legal limit, more than two supports without a declared load sharing, semi-trailer without tractor) gets no units at all; with load sharing every configuration must pass (ADR-0064) |
| Tipping | every unit stable by itself (no credit for blocking); every unit with everything resting on it (its stack) stands, or is held where it would tip by a rigid wall or a chain of units already on board, over a face reaching its centre of gravity (rigid bodies and a certified headboard only, never with movable bulkheads, half the validator's contact tolerance); lying cylinders are not loaded |
| Loading access (ST-03, ST-05) | a candidate needs a free way in against the units loaded before it; otherwise `no_way_in` (ADR-0061), checked after the physical rules so they keep their reason. A unit carried by hand uses the lane model; every unit is inserted into the loading order at the latest rank where its way is free and every later unit keeps its own (ADR-0068). The extreme points also start at the front edge of each side and roof opening, at the right wall (right points) and at the top-rear corner of each unit longer than 60 cm (back points), so a unit can sit within a span and within reach |
| Delivery order, accessibility | as the shared definitions; a unit without a way out is refused when any later unit is on board or still to come; a unit the customer requires accessible counts like accessible dangerous goods and carries nothing (MA-08) |
| Loading direction (MA-08) | only the rotations that turn the required face to the required side or lay the required axis along the direction of travel; none left: `loading_direction`; such a line is never dismantled (ADR-0065) |
| Dangerous goods | only cells marked X; class 1 only with the same compatibility group; limited quantities never with explosives |
| Separation | distances only, no credit for walls of units |
| Rounding | a relative margin inside every limit (tipping, mass limits, carton strength, axle loads) |
| Temperature | the band and the ATP class, as the shared definitions; with movable bulkheads a unit without a range is kept out of a compartment whose band can go below 0 °C when a band reaching 0 °C or more exists |
| Movable bulkheads (TE-02) | the compartments and slabs at the chosen positions, a bulkhead set in the way in once a unit on board lies behind it (ADR-0062) |
| Air flow (TE-03) | the air gaps of a reefer as forbidden zones; extreme points and wall grids start at the usable corner (ADR-0063); with movable bulkheads also the air under each evaporator and the return-air gap at each bulkhead face (ADR-0069) |

A unit with no feasible candidate is left out with the rule that blocked most candidates (any
rule before plain lack of space) and the count per rule. The plan carries its provenance (engine version, rule set,
compatibility data, seed, parameters) and the violations it must carry itself (estimated data,
mandatory units left out); the validator re-checks everything else.

**Dismountable objects (P2.40, LI-05, ADR-0066).** With `dismantle=True` (the API's plans),
`build_plan` takes a line apart when its assembled form can never be loaded in the vehicle
(larger than the cargo space in every allowed rotation, or passing no opening) while every
part can, and gives the line a `dismantling_needed` warning with the reason. It keeps the
object whole when the line has a loading direction (MA-08), when the parts weigh less than
the object beyond max(1 kg, 2 %), or when a part drops a safety attribute of the object
(dangerous goods, temperature range, content categories and flags, fragility, handling
restrictions; DM-03); the object is then left out as too large. An object travels with all
its parts or none: when only some are placed, the plan is built again without all the parts
of that object, which are left out with the reason of the first missing part. Only the
first round runs on the clock; later rounds replay its starts and iterations without a time
budget, so the result is reproducible, and the provenance records `dismantle_rounds`.
"This way up" is waived only when the object declares it for its shape. Running out of
space is no reason to take an object apart; that stays the minimal-change proposal (RP-03).
Recompute takes apart the lines added since that need it and keeps earlier dismantled lines
apart only while their parts are still safe; it keeps the user's placements, so a recomputed
plan may load an object in part. The validator's `check_objects` warns (`partial_object`)
for an object loaded only in part, and refuses (`dismantled_parts`, a hard error) a
dismantled line whose parts are too light or drop a safety attribute, with its own
comparison of the attributes.

### Walls and layers (P1.18, ADR-0020)

Within the ordered units of a class, consecutive units with the same article and stop form a
run. The wall builder (`tlo_engine.walls`) lays a run of at least two units as a regular grid
behind the last unit on board: walls along the length, in each wall tier by tier from the
floor, in each tier row by row from the left. A unit that may carry nothing gives one-tier
walls, which together form a floor layer. Of the rotations that fit the cargo space and a
door, the one whose grid holds most units of the run wins (stack height capped by the
engine's expected stack limit: stacking limits, mass limit and carton strength of the bottom
unit), then the shortest length, then canonical order. Every grid
position still passes the engine's check of every rule; a refused position is skipped and a
unit without a grid position falls back to the extreme points.

| `EngineParameters.builder` | Behaviour |
| --- | --- |
| `best` (default) | each class built with extreme points and with walls from the same state; the better result kept |
| `extreme_points` | extreme points only (the P1.17 behaviour) |
| `walls` | walls for every run, extreme points for the rest |

"Better" compares, in order: mandatory units loaded, the objective total (count, volume,
weight or value), the volume loaded, the shorter loading length; extreme points win a tie.
The provenance records the builder asked for (`builder`) and the one kept for each class
(`builders_used`). Example: 34 instead of 33 euro pallets (120 × 80 cm) in a 13.6 m
semi-trailer, because the grid turns them across.

### Improvement search (P1.19, ADR-0021)

The constructive builders are deterministic functions of the loading order of each class and
of a preferred rotation per unit. With `EngineParameters(starts=..., iterations=...)` the
engine searches that space (`tlo_engine.search`): `starts - 1` diversified starts (each block
of units of the same class and stop shuffled), then `iterations` iterations of an adaptive
large neighbourhood search (Ropke and Pisinger, 2006) from the best start. The operators move
units only inside their block, so later stops stay deeper:

| Operator | Change |
| --- | --- |
| `swap` | two units of a block exchange places |
| `relocate` | one unit moves elsewhere in its block |
| `reverse` | a segment of a block is reversed |
| `promote` | a unit left out moves to the front of its block |
| `turn` | a unit gets another preferred rotation (wins ties at one point) |

An operator is picked by roulette on adaptive weights (reaction 0.2; reward 3 for a new best,
2 for an improvement, 1 for an equal neighbour, 0 otherwise; never below 0.1). A neighbour is
accepted when it scores at least as well as the current candidate; the best is replaced only
by a strictly better one, and the constructive plan is the first best, so the result is never
worse. Every neighbour is rebuilt by the constructive builder, so it passes every hard check.

The score compares, in order: mandatory units loaded; the objective over the mandatory,
desired and optional units in turn; then the secondary criteria, rounded to the millimetre: a low centre of
gravity, a laterally centred one, a short loading length (few gaps), compact groups (the
sum of the length each group spans) and last the ergonomic excess: the sum over the units
placed by hand of `mass × max(0, H − limit)` in kg·cm, with the hand height `H = z + h / 2`
(`ergonomic_excess`, ST-04, ADR-0060); a unit above the manual handling reference takes the
heaviest band's limit. It only breaks the last ties of the search (the low centre of gravity
already pushes heavy units down), and the engine never refuses a position for the placing
height.

Randomness comes from a generator seeded with the run's seed. A time budget
(`time_budget_s`) needs a clock passed to `build_plan` (no hidden I/O); the plan records the
starts and iterations actually run (`starts_run`, `iterations_run`), and a run with those
budgets and no clock rebuilds the same placements and unplaced units (its provenance then
records those budgets instead of the time budget). The clock is read between rebuilds, so a
run can exceed its budget by one rebuild and the final rebuild of the best candidate. Without a search budget (the default) the plan
is the constructive one and records no search settings.

### Speed-ups with the same answers (P1.20, ADR-0006)

Profiling the benchmarks showed that a check scanned every unit on board for every candidate
position. Three changes keep each answer (up to correctly rounded sums, below) and cut that
work. `packages/engine/tests/test_speed.py` builds random and stacked loads with these fast
paths and with brute-force references (every unit for every query, every unit as a possible
carrier, the full point filter) and requires byte-identical plans.

- **Slab index.** The units on board are bucketed in slabs 50 cm long along x. Overlap,
  support and load paths need overlapping x ranges, so the checks scan only the units near a
  candidate (a superset, still tested exactly). `Hold.restore` rebuilds the index when the
  `best` builder goes back to a saved state.
- **Possible carriers.** The stacking check computed a load path for every unit on board. A
  unit carries the candidate only if one unit of the chain the candidate rests on (walked down,
  touching top to bottom) is above it; only those units get a load path, in loading order. The
  load on a unit is summed with `math.fsum`, so the order of the carried units cannot change it.
- **Extreme points.** The points kept lie inside no unit placed before, so after a placement
  only the new unit is checked against them; the new corners are checked against every unit.

### Load path graph and reused refusals (P2.11, ADR-0050)

After P1.20 the 300-unit benchmark still missed OP-01 by a factor of six. Profiling showed 85 %
of the time in the stacking check: for every candidate it searched again which units the
candidate rests on and what each of them carries. Two changes met OP-01 and OP-02 with
byte-identical plans:

- **Load path graph.** The hold keeps, for each unit on board, the units it stands above and
  rests on, and the reverse. Each placement adds its links; `Hold.restore` rebuilds them. The
  candidate's own links come from one scan of its neighbours. The possible carriers and the
  load paths are then walks in the graph.
- **Reused refusals.** The answer of the checks depends on the article, the stop and the load
  on board, not on the unit's id. When a unit is refused and nothing has been loaded since, the
  next identical unit (same article, stop, class and preferred rotation) gets the same refusal
  without a new search. A long list that does not fit
  spent most of its time there.

`test_speed.py` compares both with brute-force references: the plans must be byte-identical.

The stack tipping rule (ADR-0017 amendment of 2026-12-31) refuses many spots on top of units,
and every later unit tried them again: the 300-unit case went over OP-01 on CI. Three more
changes, again with byte-identical plans:

- **Contacts and held units kept up to date.** Each placement records its contacts and extends
  the sets of held units by search; the sums of each stack are kept until the next placement.
- **Remembered physical refusals.** A spot refused by the support, load, floor or tipping
  check stays refused for the same article and rotation until a placement links to the units
  that answer read (load path relations, transitively, and their contacts), touches them,
  makes one of them held or comes near the spot. Only refusals are remembered: a stale answer
  could only leave a unit out, never let one in. A property test builds random instances with
  and without the memo and compares the plans byte for byte.
- **Centre of gravity computed once** per placed unit.

### Free spaces and final indicators (P1.21, ADR-0022)

`tlo_engine.free_space.analyse_free_space(plan, rules, compatibility, adr)` returns a
`FreeSpaceReport` (CF-04 to CF-06); `tlo_validator.free_space.check_free_spaces` checks it
independently.

- **Maximal empty boxes.** Placed units and forbidden zones are obstacles. Each obstacle splits
  every free box it cuts into the up to six boxes around it; boxes inside another are dropped
  (difference process, Lai and Chan 1997, secondary source). The result is every box that is
  empty and cannot grow; together they cover the empty space.
- **Usable.** Large enough (every size at least `min_usable_cm`, a project parameter, default
  10 cm) and reachable: touching an opening's wall with at least the minimum size inside the
  door frame, or sharing at least the minimum size on every axis with a reachable box. `hops`
  counts the boxes an item passes; ranking is reachable first, fewest hops, largest volume.
- **Admissible load.** Remaining payload, reduced zones, the stacking limits and carton
  strength along the load path (`Hold.capacity_on_top_kg`: the engine's stacking check solved
  for the mass; 0 unless the floor rests fully on boxes), and the axle loads in every state
  after each stop with the item centred in the box, found by bisection (each limit is linear in
  the mass). On top of units the figure is for the best unit top face, the `load_area`.
- **Indicators.** `remaining = body - loaded - unusable`, where
  `unusable = too_small + inaccessible + forbidden`. The remaining volume is the union of usable
  boxes, an upper bound, since filling one box may block another. Union volumes are exact.
- **Shown to the user (P1.42, ADR-0042).** The plan answer carries the volumes and the remaining
  weight as `indicators` only when `check_free_spaces` finds no problem in the report. The plan
  read runs the analysis with `with_loads=False`, so no admissible load is computed there: the
  validator does not derive them again, and P1.43 checks every proposal in full.

### Neighbours in the control view (P1.42, ADR-0042)

`tlo_api.instructions.neighbour_ranks` names, for each step, the units that touch it at a side
(CF-02). A face across x or y of one unit must lie on a face of the other within the validator's
tolerance (`TOLERANCE_CM`, the same as for "rests on"), and the two faces must overlap by more
than that tolerance on both other axes. An edge or a corner in common is no neighbourhood. Units
above and below are supports. A Hypothesis test checks on random grids that the relation is
mutual and gives exactly the side cells. `touched_walls` names the walls of the cargo space a
unit touches with the same tolerance.

The card shows the load on a unit as static masses: `load_kg = load_n / (factor × g)` and
`limit_kg = limit_n / (factor × g)`, with the vertical dynamic factor of the rule set and
g = 9.806 65 m/s² (EM-03). The share stays the checked `load_n / limit_n`.

### Free spaces on screen (P1.43, ADR-0043)

`GET /plans/{id}/free-spaces` runs `analyse_free_space` with the admissible loads and answers only
when `check_free_spaces` confirms the report: at most 30 usable spaces, in the report's rank
order (fewest passes from an opening, then the largest volume). The admissible loads are the
engine's figures; the screen shows them as an estimate rounded down. A load holds on the
space's load area only (on top of the load, one top face) and assumes an item resting on the
whole area: a smaller item puts its weight on fewer units below. When the area is smaller than
the floor of the space, the screen names and draws it. An added item is checked against all
rules of the plan, and `POST /plans/{id}/items` refuses (409) a result in which a loaded unit
moved or the item is not where it was suggested. The gaps to secure are the validator's void
hints of the steps (AR-03, RP-04).

### Fill suggestions and minimal changes (P1.22, ADR-0023)

`tlo_engine.fill` answers three questions after a plan is computed (RP-01 to RP-03):

- `suggest_positions(plan, item, ...)`: ranked positions for one extra unit (a new line of
  quantity 1, or an unplaced unit of the plan). Candidates are the four floor corners of every
  reachable free space (ADR-0022) for each allowed rotation that fits; each passes
  `Hold.reason` with all units on board. Ranking: fewest hops, lowest, flush against what is in
  front, nearest the doors. `add_item` checks the position again and returns the plan with the
  item at the next loading rank; no other unit moves.
- `what_fits(plan, items, ...)`: the best position of each waiting (`pending_items`) or
  catalogue item, each asked alone.
- `minimal_changes(plan, item, ..., vehicles=...)`: when nothing fits, complete plans that move
  one unit that can be taken out, load the item dismantled (`dismantling_needed` warning), or
  plan everything again in the smallest larger vehicle given.

### Rental mode (P1.24, ADR-0025)

`tlo_engine.rental.recommend_vehicle(load_list, candidates, ...)` answers "which vehicle does
it all fit into?" (LO-02, CA-02): candidates are planned smallest first (cargo volume, then
payload); one whose volume or payload is below the load's total is skipped without planning.
The first plan that loads every unit is recommended, with its fill rate. The two-trip
alternative is the smallest candidate before it whose second plan takes the units the first
left out. `check_doors` reports per unit: too large for the body, too large for every door, or
tilting needed (only when the item may be tilted and can stand up again under the ceiling,
LO-04). `required_licence` derives the category from the maximum authorised mass (Directive
2006/126/EC) and the answer warns when the user's categories do not cover it (LO-05).

### Split over several vehicles (P2.26, ADR-0057)

`tlo_engine.fleet.split_load(load_list, fleet, ...)` spreads one load over the vehicles of a
fleet, using as few of them as it can, or the cheapest set when every fleet entry has a cost
(CA-03, CA-02). It plans nothing itself: every vehicle is planned with `build_plan`, so every
hard constraint is checked exactly as for one vehicle, and the validator re-checks each plan.

- **Blocks.** The units of one stop and group (LI-04; or one stop, or one line) form a block
  that should travel in one vehicle. Blocks are taken by priority (mandatory first), then
  largest first (volume, then upper mass, then list position).
- **Vehicles.** Each fleet entry gives `count` vehicles `<id>#1 ...`. For the vehicle count
  they are opened largest first; for the cost, lowest cost per cargo volume first. Every
  ordering ends on an identifier, so a different fleet order gives the same answer (OP-05).
- **Pass 1, whole blocks.** A vehicle plans all remaining units and keeps the blocks it loaded
  whole; the kept units are planned again until the plan loads all it holds (plans are not
  monotone: a unit that fits among many may not fit among fewer). When no block is kept whole,
  each block is tried alone. Then the vehicle is topped up with further whole blocks.
- **Pass 2, cut blocks.** Unused vehicles may take part of a block no vehicle took whole.
- **Pass 3, the room left.** Only when mandatory or desired units are still left, the used
  vehicles take parts of the remaining blocks in the room they have left.
- **Downsizing.** Each load moves to a smaller (or cheaper) unused vehicle whose plan still
  loads all of it.
- **Priorities (SA-06).** Only a block of the highest priority still to place may open a
  vehicle, so desired units never take the vehicle mandatory units need. Optional units never
  open a vehicle: they are added last, in the room the used vehicles left, their own block's
  vehicle first, and never at the cost of a unit already loaded.
- **Budget.** A split builds at most 2000 single-vehicle plans; when it stops early it says so
  (`budget_reached`) and keeps only complete vehicles.

Each vehicle's plan has its own load list, numbered from `line/1`; `source_unit_ids` gives the
original identifier of each unit. Every unit is in exactly one vehicle or reported unassigned:
`fleet_exhausted`, `refused_by_every_vehicle`, `left_out_of_its_block_vehicle`,
`optional_only` or `budget_reached`, with the reason of the last plan that refused it (OP-06).
Every block carried by more than one vehicle is listed in `splits`, so a customer delivered by
two vehicles is visible. Each vehicle plan is valid on its own even when mandatory units are
unassigned: a split is complete only when `complete` holds and every plan passes the
validator. The greedy split can use more vehicles than an optimal one; a joint search can replace
it later behind the same result.

`POST /v1/splits` (P2.27) runs the split for a stored list and fleet vehicles the user may plan
for. Before anything is stored, the API checks the answer itself: every unit of the list is in
exactly one vehicle or unassigned, each vehicle unit is the original item in all but its
identifier, each vehicle list keeps the stops (delivery order), every vehicle was offered and is
used once, the mandatory units left over are counted again, and each plan passes the validator.
When one of these fails the split is `refused` with the problem codes, no plan is stored and
nothing else of the engine's answer is returned. Otherwise each vehicle plan is stored as an
ordinary plan named "<split name> - <vehicle>": it is complete and valid for the units of its
vehicle, while the split's own status tells whether the whole list is carried. The web app's
comparison screen (`/plans/split`) shows the plans side by side with what is left over. The
whole split stops at `TLO_PLAN_SPLIT_LIMIT_S` (default 120 s) and then says so.

### Plan variants (P2.28, ADR-0058)

`POST /v1/variants` plans one stored list in up to three fixed ways and compares them (CA-05,
LO-03). No engine change: each variant is an ordinary engine call through the `Planner` port.

| Variant | Engine settings |
| --- | --- |
| `max_fill` | `build_plan`, objective volume, builder `best`, the request's search iterations |
| `fast_loading` | `build_plan`, objective volume, builder `walls` (runs of identical units as walls and layers, spec §6.1 item 4 and §6.3), no search |
| `fewest_vehicles` | `split_load` with objective vehicle count over the main and the further vehicles; each vehicle plan with the engine defaults (volume, `best`, no search). Only when a further vehicle is offered. |

Every variant is checked before any is stored: a single plan by the validator, the split by the
same bookkeeping check and validation as `POST /v1/splits`. A refused variant stores nothing and
shows only its problem codes; the other variants are still stored. Two variants with the same
vehicles, placements and unplaced units are stored once (`same_as`). The whole request stops at
`TLO_PLAN_SPLIT_LIMIT_S`; a variant not started is listed in `skipped`.

The indicators are computed by the API from the checked plans and are the same for every
variant: vehicles used, units loaded and total, mandatory units left over, mass and payload,
volume share, floor share (footprint of the units standing on the floor over the floor area),
the CF-06 remaining and unusable space (only when the validator confirms them for every
vehicle), remaining payload (upper ends of mass ranges), the highest axle load over its limit
with the full load, and `handling_runs`. Sums run over the vehicles used.

`handling_runs` (`tlo_api.figures.handling_runs`) is a proxy for the loading effort, never a
time: along each vehicle's loading sequence it counts the runs of consecutive steps with the same
article, stop and placed size, the key the walls builder groups by, and sums them over the
vehicles. Two rotations that give the same box are no change. The specification gives no time
model (estimated loading time is only a soft criterion, §6.2), so a time in minutes would need
a sourced model and an ADR of its own. The web app (`/plans/variants`) shows one column per
variant, marks the best value of a row only among variants that load every mandatory unit, and
never marks the axle row.

### Recalculation after a change (P1.30, ADR-0030)

`tlo_engine.recompute.recompute(previous, load_list, ...)` answers a change of the list
(CA-07, LI-06) without computing everything again (OP-03). The placements of units still in
the list with the same article, stop, priority and wishes are put back in their loading order,
each checked again by `Hold.reason` against the units already back: a unit whose support was
removed is set aside. Payload and axle loads are checked once for the whole kept set (and unit
by unit only if that fails), since the plan, not each step of a rebuild, must hold them. New,
changed and set-aside units are then placed at their best position in the free spaces, loaded
last: mandatory before desired and optional (spec §6.1, objective 2), then later stops first
(LI-04, §6.2 delivery order), larger first; each position needs a free way in from an opening,
as for a fill suggestion (ADR-0023). If a mandatory unit is left out while optional or desired
units were kept, both steps run again keeping only the mandatory units; that result is taken
when it loads more mandatory units. Violations about units are recomputed, the errors for
excluded lines rebuilt, notices about lines no longer in the list dropped; the provenance names
the engine, rule set and compatibility versions that recomputed the plan, and the parameter
`recomputations` counts the recalculations. The validator re-checks the result like any plan;
`mode=full` in the API computes anew.

The states while loading at the dock are not limits: RE-01 names the full plan and the state
after each stop, and both are checked. A kept unit is not checked against the axle loads of
the loading steps before it, so the step view may show a step over a limit that the full
plan respects (for example before a unit behind the rear axle relieves the front axle); it
shows such a step as information.

Speed-ups that keep every answer: the engine's separation check asks the compatibility rules
once per pair of tag sets (they read only the tags), and derives the rules of an article once
for all units of its line; the validator finds the units touching each unit's bottom once per
plan (grouped by top height), the units resting on each unit once per plan, and the securing
check's overlap lists once per axis through a coarse grid.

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
| Floor load per m² (added by ADR-0059, as the zone loads of FL-07) | §5.5 (ST-02) |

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

**Load versus capacity (P1.41, ADR-0041).** `load_capacities(plan, rules, compatibility)` gives,
for every placed unit, the design load `L × f_dyn` and the lowest limit that the crush check
applies: the mass limit on top times g and, for a carton, `F_adm`. The limit is 0 for "nothing
on top" (judged by the stacking check) and `None` when it cannot be determined. A known limit
that the load exceeds wins over a strength gap, so "unknown" never hides "over". The 3D view
colours the units by this ratio (SI-04).

## Validator: floor load and forklift point load (P2.33, ADR-0059)

`tlo_validator.floor` checks the cargo floor against the ratings of FL-05 (ST-02).

| Check | Rule | Violation |
| --- | --- | --- |
| Floor pressure | every unit on the floor: its own high mass plus the static load resting on it (the load paths above), over its contact area, at most `max_load_kg_per_m2`; no dynamic factor (the rating is for the payload in transport) | `floor_load` error, measured and limit in kg/m² |
| Contact area | footprint; the pallet base for pallets (not the overhanging load); the disc `π d² / 4` for a standing cylinder; lying cylinders, machines and roll cages on their footprint, a lower bound | `estimated_data` warning for the lower bound |
| Forklift | each pallet or IBC on board, stacked ones too: estimated laden front axle `2000 kg + 1.5 × mass` (estimate for trucks up to 2.5 t, to verify against VDI 2198 type sheets) above `max_forklift_axle_load_kg`; above 2500 kg always (outside the estimate's basis) | `forklift_floor_load` warning: load from the dock with a pallet truck or from the side |
| Missing ratings | no default value (DM-03) | one `floor_not_checked` warning with the highest unit pressure; one `forklift_floor_load` warning when pallets or IBCs are on board |

The pressure under each unit bounds the average over any window of the floor, so no window
average is computed: averaging could only dilute a concentrated load (property test).

## Validator: ergonomic placing height (P2.34, ADR-0060)

`tlo_validator.check_ergonomics(plan, rules)` reports units placed higher than is comfortable
for their weight (ST-04). It is a soft rule (spec §6.2): warnings only, never a refusal, and it
describes the load, never the worker (no personal data, CLAUDE.md §2.7).

| Check | Rule | Violation |
| --- | --- | --- |
| Units placed by hand | boxes, bags (not big bags), cylinders and long goods; pallets, IBCs, roll cages, machines and big bags are moved with equipment and not checked, a carton on top of a pallet is | |
| Hand height | `H = z + h / 2` from the cargo floor (the worker stands in the cargo space or on a dock level with it; loading from the ground comes with ST-05), with the placed height `h` of the rotation; the band from the high end of the mass (an estimated band takes its high value): up to 5, 10, 15 kg, else 25 kg, inclusive at the top | one `ergonomic_height` warning per band, with the highest hand height and the band's limit in cm |
| Manual handling reference | high mass above `manual_handling_max_kg` (25 kg) and at most twice it; heavier units are moved with equipment and not checked | one `ergonomic_height` warning in kg: handling aids, equipment or a team lift |
| Missing limits | no default value (DM-03); without the reference mass the bands up to 15 kg are still checked | one `ergonomics_not_checked` warning naming the units not checked |

The shipped limits (`TLO-DEFAULTS`) come from secondary sources (the UK HSE figures for men)
and are flagged unverified. A customer or site sets its own in a sourced rule set; a plan
override may only make them stricter.

## Validator: payload, axle loads, load curve and centre of gravity (P1.13, ADR-0015)

`tlo_validator.check_axles(plan, rules)` reports the breaches; `load_states(plan)` gives, for
the full load and for the load left after each stop, the units on board, their mass, their
centre of gravity and the nominal load on every support (RE-01, RE-02). Masses are in kg.

**Lever model (spec §5.2, VDI 2700 sheet 4).** A body on two supports A (front) and B (rear)
carries a mass m acting at x with

```text
F_B = m (x - x_A) / (x_B - x_A)        F_A = m - F_B
```

A mass behind B gives a negative share on A: it lifts the front axle. A semi-trailer rests on
its kingpin and one axle group; the kingpin load rests on the tractor's fifth wheel, and the
tractor's two axle groups carry it with the same formula. Each unit acts at its centre of
gravity: the article's declared point turned with the placement, else the centre of its box.

**Load sharing (P2.38, RE-04, ADR-0064).** Three or four axle groups under one body are
statically indeterminate: force and moment balance give two equations for more unknowns. The
vehicle declares, for each extra group, the neighbour it shares a lever point with and the
share r of the pair the front group carries (a band `first_share_min` … `first_share_max` for a
pair that does not equalise). The pair then acts as one support at its resultant

```text
x_P = r x_1 + (1 - r) x_2        F_1 = r F_P        F_2 = (1 - r) F_P
```

and the lever formula above holds exactly between the two lever points. Each group adds its
own weighed tare load (every support tare is required). Configurations, all checked:

- each end of a declared band (each load only rises or only falls with r, so the ends are the
  worst case);
- for a liftable group whose `lift_control` is `unknown` or `automatic`, the raised state: the
  other group carries the whole lever point, and the raised group's tare load still acts at its
  own x. With `automatic` control the overload of the group left down is not checked raised (the
  control lowers the axle first), every other check is;
- `manual` control: lowered only, with a warning (the driver keeps the group down).

The minimum steering share counts only driver-steered axles at or ahead of the first driven one
(a self-steering tag axle does not count). Weighed tare loads that split more than 5 points
outside the declared ratio give an `estimated_data` warning: weigh with every group lowered.

Every check of the table below runs in every configuration; its message names the
configuration, e.g. `full load (tag raised)`. The legal gross weight counts the axles on the
road (a raised tag axle makes a two-axle rigid: 18 t). Two single axles sharing a lever form a
tandem in Directive 96/53/EC (Annex I 3.2, 3.5): their sum is checked against the tandem limit
by spacing (none for a motor vehicle's axles 1.8 m or more apart); a pair of more than two axles
has no legal limit (a blocking gap). The tests check both implementations against an exact
fraction-based solver of the balance and ratio equations.

**Worst case.** Unit masses range from low to high (estimated masses, ADR-0011), operating
masses (fuel, driver) from minimum to maximum. Every load and every limit is linear in these
masses, so each check takes each mass at its high or low end by the sign of its coefficient:
the exact worst case. For the load curve and the centre of gravity, the range of the centre of
gravity is found by sorting the masses along the axis and trying every split.

| Check | Rule | Violation |
| --- | --- | --- |
| Payload (RG-01, FL-03) | full load ≤ payload; tare + operating masses + load ≤ gross vehicle weight; legal gross weight of a van or rigid truck above 3.5 t (2 or 3 axles) and of an articulated vehicle (4 axles with a semi-trailer tandem at least 1.3 m apart, 5 or 6 axles); gross combination weight; the tractor's gross weight with the kingpin load in every state | `payload` |
| Axle overload (RE-01) | each support ≤ the lower of its technical limit, the fifth-wheel rating for a kingpin, and the legal band of Directive 96/53/EC for vehicles above 3.5 t; a tare shortfall of the support tares is added to each support (and through the kingpin to the tractor), an excess is taken off for the underload checks | `axle_overload` |
| Axle underload (RE-01, FL-03) | each support ≥ 0 (no lift-off); ≥ its minimum load in kg and as a share; steering axles ≥ share of the motor vehicle's own mass (tractor: tare, operating masses, kingpin load); drive axles ≥ 25 % of the vehicle or combination above 3.5 t; a centre-axle trailer's coupling ≥ min(4 % of its mass, 25 kg) | `axle_underload` |
| Load curve (RE-03) | heaviest payload ≤ lowest point of the curve over the range of the load's centre of gravity, linear between points; a centre of gravity outside the curve is an error | `load_curve` |
| Centre of gravity (RE-02) | lateral offset ≤ 3 % of the width; height ≤ 50 % of the interior height; container or swap body: ≤ 60 % of the cargo mass in one half of the length | `centre_of_gravity` warning |
| States (RE-01) | axle loads, curve and centre of gravity on the full load and after each stop | message starts with the state |
| Gaps | missing tare split, legal limit or threshold; more than two supports without load sharing, a support tare missing with load sharing, a sharing pair of more than two axles (RE-04) | error "cannot be checked" (warning for the centre of gravity) |
| Not modelled | semi-trailer without tractor (error); towing vehicle of a drawbar or centre-axle trailer, carrier of a container, a liftable group without load sharing or with automatic or manual control checked lowered (warnings) | `combination_not_checked` |

Legal limits and thresholds come from the rule sets (`EU-96-53`, `TLO-DEFAULTS`); all are
secondary sources or project assumptions, flagged unverified (risk R1).

**Loads during loading (P1.41, ADR-0041).** `loading_progress(plan, rules)` gives, after each
unit in loading order, the mass on board, its centre of gravity and the highest and lowest load
on every support (SI-05). The lever rule makes each unit's share of a support depend only on its
own x and the support positions, also through the kingpin to the tractor. Tare shortfall or
excess and the operating masses do not change from step to step. So the highest load is

```text
F_high(k) = base_high + Σ_{i ≤ k} max(c_i · m_low,i , c_i · m_high,i)
```

and the lowest load (for lift-off) the same with `min` and the tare excess taken off. One pass
gives all steps: linear in the number of units. A property test compares every step with
`support_loads` and the lift-off evaluation of the plan cut after that unit. The figures during
loading are information; the checks judge the full load and the load after each stop (RE-01). A
semi-trailer is assumed coupled to its tractor.

## Load distribution plan (P1.33, ADR-0033)

`tlo_validator.distribution.LoadDistribution(vehicle, tractor, rules)` gives, for each position
`x` of the load's centre of gravity, the admissible payload (DO-02, VDI 2700 sheet 4). It
treats the payload as one mass `P` at `x` and runs the axle checks above on it. `P` is
admissible when they find no error. Every limit is linear in `P`, so the admissible masses at
`x` form an interval `[min_kg, max_kg]`, found by bisection to 0.5 kg on the admissible side.

For a rigid truck with front axle A, rear axle B and wheelbase `L = x_B - x_A`, the bounds
are the closed forms of the lever model:

```text
front axle:    tare_A + P (x_B - x) / L <= max_A
rear axle:     tare_B + P (x - x_A) / L <= max_B
steering axle: tare_A + P (x_B - x) / L >= share x (tare + P)
payload:       P <= payload
```

The minimum coupling load of a centre-axle trailer, `min(share x mass, cap)`, is the one limit
that is not linear: the curve requires the cap alone when the share can exceed it
(conservative; ADR-0033). The tests compare the curve with these formulas, and with the
tractor's drive axle for a semi-trailer. Property tests check two things:

- `admits(x, P)` equals "`check_axles` finds no error" for a plan with that mass as one unit;
- every mass between `min_kg` and `max_kg` is admitted, also between the samples of the
  drawn steps.

The PDF draws:

- the curve over the cargo space, in steps that never exceed it between samples;
- the axles as triangles;
- the load's centre of gravity in full and after each stop, flagged "OUTSIDE" (and "!") when
  it is not admissible;
- the spans of positions with the limit that applies there;
- what it does not cover (liftable axle, towing vehicle, container carrier, estimated tare)
  and the vehicle data it is built from.

## Validator: delivery order, dangerous goods, food and temperature (P1.14, ADR-0016)

`tlo_validator.check_cargo(plan, compatibility, adr)` uses the shared definitions below.

| Check | Rule | Violation |
| --- | --- | --- |
| Loading access (ST-03, ST-05) | at its loading rank, nothing loaded before a unit is above it or in every way in; a unit that passes no opening is left to `door`; `tlo_validator.cargo.ways_in` lists the free ways (rear, left, right, top) and feeds `StepOut.ways_in` (ADR-0061) | `loading_access` |
| Delivery order (LI-04) | no unit of a later stop above a unit or in every way out of it; units without a stop count as last | `delivery_order` |
| Mixed loading (AD-01) | every pair of labelled units against ADR 7.5.2.1 by label group (4.1 or 5.2 with the subsidiary label 1 form 4.1+1 and 5.2+1) and, between class 1, ADR 7.5.2.2 by compatibility group; a note is accepted when its condition is in the data (1.4S, life-saving appliances, UN 0503 with UN 3268, the same UN for groups L and N), otherwise left to the safety adviser; limited quantities only against 7.5.2.4; excepted quantities exempt | `dangerous_goods` |
| Accessible (AD-04) | dangerous goods and chemicals: nothing above and one way out empty, never the roof | `dangerous_goods` |
| Customer access (MA-08) | a unit the customer requires accessible, the same predicate; a unit that is also dangerous goods is reported once, under `dangerous_goods`, citing both (ADR-0065) | `customer_access` |
| Loading direction (MA-08) | from the recorded rotation's matrix: a required face points to the required side, a required travel axis lies along x (ADR-0065) | `loading_direction` |
| Food (AD-02) | toxic goods at least 0.8 m from food-like goods, or a wall of packages that are neither toxic nor food-like, or a forbidden bulkhead, in between; never stacked; reported once per pair | `food_separation` |
| Compatibility (CO-01, CO-02) | forbidden pairs anywhere; separated pairs at their distance or behind a wall the rule allows; "never above" pairs | `food_separation` |
| Temperature (TE-01) | the band where the unit travels lies within its range; the ATP class can reach the band (F: A 0, B −10, C −20, D +2, E −10, F −20 °C; R: A +7, B −10, C −20, D 0 °C; heated C: at least +12 °C; insulated only: no band); without an ATP class the band is flagged as not verified | `temperature`, `estimated_data` warning |
| Review (AD-05) | dangerous goods on board: validation by the safety adviser; table A, 7.5.5, 1.1.3.6 and tunnel codes are not checked | `adr_review_required` warning |

The ADR tables come from ADR 2025 (UNECE ECE/TRANS/352), read in the official Czech
publication of Part 7; a test compares them with an independent transcription.

## Air-flow clearances (P2.37, ADR-0063)

A cooled body keeps free slabs for the air of its refrigeration unit (TE-03): under the ceiling
(`ceiling_cm`), in front of the unit at the headboard (`front_cm`), in front of the doors
(`rear_cm`) and along each side wall (`walls_cm`). A body is cooled when it is a `reefer` or
has body temperature limits, a multi-temperature layout or a temperature compartment. Each
`airflow` value the vehicle declares applies; each one it leaves out takes the rule set's
default (22.5, 10 and 10 cm, unverified secondary sources; no wall gap, ribbed or ducted walls
assumed). Other bodies keep none. Each slab spans the body and is clipped to it. A space
touching a full-height gap that spans the whole rear or side wall reaches the door in that wall
(the loader reaches through the empty gap).

**Engine.** The hold adds the gaps as forbidden `airflow_clearance` zones, so a unit in a gap
is refused with `zone`; the extreme points and the wall grids start at the usable corner (behind
the front gap, beside the wall gap); the free-space analysis leaves the gaps out.

**Validator.** `check_airflow(plan, rules)` derives the gaps with its own code:

| Check | Rule | Violation |
| --- | --- | --- |
| Air gap (TE-03) | no unit enters a gap by more than the tolerance; one finding per gap with every unit in it | `airflow` (error) |
| Defaults used | a cooled body that leaves gaps undeclared | `estimated_data` warning |
| Below default | a declared gap smaller than the rule set's default | `estimated_data` warning |
| Defaults missing | a default the rule set lacks is not checked | `estimated_data` warning |

`check_free_spaces(plan, report, rules)` counts the gaps as obstacles. Load securing needs no
change: a unit behind a gap does not touch the wall, so it gets no blocking credit from it.

## Movable bulkheads (P2.36, ADR-0062)

A vehicle may carry a multi-temperature layout: one to three transverse bulkheads, each with a
grid of positions (`min_x_cm`, `max_x_cm`, `step_cm`), a thickness and a `rigid` flag, and the
band of each compartment front to back. The plan records the front face of each bulkhead in
`bulkhead_positions_cm`.

**Engine.** For the units to load, the floor area each band needs is estimated (a unit's base
split equally between the bands it accepts; a unit without a range counted in the warmest
band); the bands share the free length in proportion. Per bulkhead, the grid positions within
`bulkhead_radius_steps` (2) of the ideal are combined, the admissible layouts ranked by their
distance to the ideals, and the first `bulkhead_candidates` (4) built; the best plan score wins,
ties to the lowest positions, and the search then runs on that layout only, within the same
time budget. The admissible layout nearest the ideals always comes first: a bounded
depth-first search (at most 500 positions per bulkhead, 3000 checks in all), then, if it finds
nothing, a complete scan that sets each bulkhead at its foremost admissible position. Units are
ordered by compartment (the frontmost band they accept; without a range the warmest), then
later stops first, so a rear door loads one compartment after the other.
`build_plan(bulkhead_positions_cm=...)` pins the positions and records the parameter
`bulkhead_positions_pinned`; a recompute and the fill pass keep the plan's positions. The API
takes them in `POST /v1/plans` (`bulkhead_positions_cm`, front faces in cm, front to back,
ADR-0070)
for a dispatcher who has already set the bulkheads: it checks them with the engine's own rule
(`admissible` on the vehicle with its air gaps) before the computation and refuses them with
HTTP 422 and the reason ("bulkhead B1 at 605 cm is not one of its positions"). A full
recomputation of a plan with pinned positions keeps them, or answers 409 when the vehicle no
longer takes them. The web app draws each bulkhead from
the step it is set before (`InstructionsOut.bulkheads`) and puts the instruction at the top of
that step's card. With no admissible layout, every unit is left out with `zone` and "no
admissible bulkhead layout", and the plan records no positions (a recompute of it is refused).

**Validator.** Every public check runs on the plan with the derived zones
(`tlo_validator.compartments.with_compartments`), so the existing zone, temperature, food and
free-space rules apply to the compartments. `check_geometry` adds:

| Check | Rule | Violation |
| --- | --- | --- |
| Position (TE-02, FL-07, TE-03) | one position per bulkhead, in its range, on its grid, every compartment of positive length, no slab in a solid forbidden zone, an air-flow clearance other than the full ceiling layer or a wall channel, a door clearance or a side door (`check_airflow` adds a slab in the front or rear air gap) | `bulkhead_position` |
| Evaporator (TE-02, ADR-0069) | each compartment holds its declared evaporator: no slab crosses one or leaves it in the next compartment | `bulkhead_position` |
| Setting | where and before which step to set each bulkhead | `estimated_data` warning |
| Cooling not verified | a compartment without a declared evaporator or a bulkhead without a declared return-air gap | `estimated_data` warning |
| Mass not declared | a bulkhead without `mass`: it is counted nowhere, as if the tare included it where it stood at weighing | `estimated_data` warning |
| Tare inclusion unknown | `in_tare` not given: both cases are checked | `estimated_data` warning |
| Tare position unknown | a bulkhead that may be in the tare without `tare_cog_x_cm`: the worse end of the cargo space is used | `estimated_data` warning |

A wrong number of positions, or derived zones that do not match them, raise
`BulkheadDataError` (fail closed). A plan with no positions and no placements (no admissible
layout) gets no bulkhead finding. `check_cargo` adds an `estimated_data` warning for units
without a temperature range in a compartment whose band can go below 0 °C, and the conditional obstacle of the shared definitions to the way in,
the delivery order and AD-04. `InstructionsOut.bulkheads` tells the loader when to set each
bulkhead: before the first unit behind it.

**Securing at a bulkhead (P2.84, ADR-0069 section 4).** A bulkhead has no rated strength, so it
is never a blocking surface: no contact chain passes through or ends at it, and a tipping
message says "not against bulkhead B1: it holds nothing". The validator's `check_securing`
adds, per bulkhead face, a `blocking_capacity` warning for the units within `max_gap_cm` of it,
their contact chains and the units resting on them (closed together, within the compartment),
with the force `g x sum(m) x max(0, c - mu x f_mu x c_z)` of the wall check: `c` is the rule
set's `rearward_g` at the front face and `forward_g` at the back face; without it the warning
says the securing cannot be sized (DM-03). No warning is given when friction alone holds the
units. Without `max_gap_cm` the nearest units of the compartment count as resting against the
face. `find_gaps` bounds a void along the length by the nearest face ("to bulkhead B1",
`Gap.bulkhead`), with a `locking_bar` hint when the body has rails or locking bars, else
`lash_directly`; rows are summed per compartment. The API passes the label to the step card
(`StepHintOut.bulkhead`). The engine needs no change: it already keeps every unit stable by
itself.

## Cooling per compartment (P2.75, ADR-0069)

Each band of a multi-temperature layout may name the `evaporator` that cools it (`x_cm`,
`length_cm`, `drop_cm`; the host unit in the headboard has `x_cm` 0 and may have length 0) and
its own `atp_class`; each bulkhead may declare its `return_gap_cm`.

- **Containment.** Compartment `j` holds its evaporator: bulkhead `k` stands at or behind the
  end of the evaporator of compartment `k` and its back face at or in front of the start of the
  evaporator of compartment `k + 1`. The domain's foremost layout honours these bounds, so a
  layout admissible with respect to the ranges and the evaporators exists for every valid
  vehicle (zones and air gaps can still leave none: the plan then loads nothing and says why).
- **Air under an evaporator.** `[e, e + l] × [0, W] × [H − drop − ceiling gap, H]`, clipped to
  the body: no unit may enter it (`airflow`).
- **Return air.** At both faces of each bulkhead a full cross-section gap of its
  `return_gap_cm`, else the larger of the body's rear-door gap and the rule set's default,
  clipped to the compartment: no unit may enter it (`airflow`). A declared gap below the default is
  flagged.
- **Crossing clearances.** A slab may cross only a full ceiling layer (the whole length and
  width, up to the ceiling, above the floor) or a wall channel (the whole length along exactly
  one side wall, narrower than half the width); any other air-flow clearance is an obstacle (`bulkhead_position`), and so are the
  derived front and rear gaps (`check_airflow`).
- **ATP class per compartment.** A band's own class applies first; the vehicle's class covers
  only the front compartment, when the host unit cools it (no remote evaporator declared there). A compartment behind a bulkhead without
  its own class has none: a ranged unit there is unverified (warning), and refused
  (`temperature`) when the band goes below 0 °C, since a remote evaporator may only reach class
  A. Whenever a band class is used, a warning says that it is assumed valid for every position
  in the declared range.

The engine applies the same definitions with its own code (it adds the evaporator layers and the
return-air gaps as forbidden zones, judges a layout with the air gaps of the body, and keeps each
ideal position within the evaporator bounds); every plan it returns passes these checks. The
cooling warning disappears only when every band has an evaporator and every bulkhead a return-air
gap. The voids at a bulkhead face follow in P2.84.

## Bulkhead mass in the axle loads (P2.82, ADR-0069 section 3, ADR-0071)

Each movable bulkhead may declare its `mass` (`mass_kg`, `in_tare` true, false or unknown,
optional `tare_cog_x_cm`, the x of its centre at weighing). Set at front face `x` with thickness `t`, its centre is at
`s = x + t/2`; the lever rule of spec §5.2 applies to each term below.

- **In the tare, weighed at `r`.** `+m` at `s` and `-m` at `r`: a pure moment. The gross mass and
  the payload do not change; the load moves between the axles by
  `m (s - r) / (x_B - x_A)`, so setting a heavy bulkhead far back can unload the steering axle.
- **Position unknown.** The bulkhead may have been weighed anywhere in the cargo space (parked
  against the headboard, say): `+m` at `s`, `-m` at 0, and a variable `v` in `[0, m]` acting
  `+v` at 0 and `-v` at the length `L`. Every load is linear in `v`, so each check reaches its
  worst case at `v = 0` or `v = m`: the worse end. A warning says so.
- **Inclusion unknown.** The terms of "in the tare" plus a variable `o` in `[0, m]` acting `+o`
  at the weighing point (0 when unknown) and counted in the payload and the gross mass: `o = 0`
  is the bulkhead in the tare, `o = m` outside it. The box holds both cases, so each check is at
  least as strict as either (ADR-0071). A warning says so.
- **Outside the tare.** `m` at `s` like goods: in the payload, the gross mass, the axle loads and
  the load curve (its sum and centre of gravity).
- **Not declared.** Nothing is added; a warning says that it is counted nowhere. The engine's
  model without positions refuses every unit of a vehicle that declares a bulkhead mass (fail
  closed).

The bulkheads stay in every travel state (after each stop). The load states and their centre of
gravity (RE-02) keep the goods only: a bulkhead is centred and its height is not modelled. In the
loading progress (SI-05) a bulkhead counts from the unit it is set before (the first in loading
order whose front is at or behind its back face); one set after loading appears in no step, and
one outside the tare stands in the vehicle unset before then without being counted (no driving
at the dock). The load distribution plan (DO-02) includes the plan's bulkheads in every state,
so its curve holds for that layout. A container's CTU half check counts a bulkhead outside the
tare as cargo. **Figures (P2.85).** A bulkhead outside the tare, or of unknown inclusion (the
conservative case), takes payload whatever the layout: the engine
(`compartments.bulkhead_payload_kg`) and the validator (`compartments.bulkhead_masses`) each
take it off the remaining payload of the free-space report, and the validator refuses a report
that forgets it. The API's `PlanFigures` lists every declared bulkhead mass (`bulkheads`:
label, mass, `in_tare`, payload share) and gives `payload_used_kg`, the goods plus those
shares, which the top bar compares with the payload; a variant's remaining payload subtracts
it too. A bulkhead in the tare is listed with a payload share of 0: it only shifts the axle
loads.
The engine builds one `AxleModel` per candidate layout (`AxleModel.at_bulkheads`); a recompute, the
fill pass and the free-space analysis use the plan's positions. The validator computes the same
terms with its own code (named variables in its worst-corner evaluation, ADR-0004).

## Validator: tipping, wall blocking and voids (P1.15, ADR-0017)

`tlo_validator.check_securing(plan, rules)` returns a `SecuringReport`: violations, securing
hints and the decision-support notice (AR-07), which every report carries.

**Tipping criterion (spec §5.3, AR-04).** A unit is stable without securing in a direction
when

```text
b >= c x h        (with a centred centre of gravity: b_width / (2 h_G) >= c)
```

with `b` the horizontal distance from its centre of gravity to the edge of its support in that
direction, `h` the height of the centre of gravity above its bottom and `c` the coefficient:
`forward_g`, `rearward_g`, and sideways the larger of `sideways_g` and `sideways_tipping_g`
(EN 12195-1 road: 0.8, 0.5, 0.6; secondary source). Reference cases (VDI and EN 12195-1):
a 100 x 100 x 125 cm box is just stable forward (50 / 62.5 = 0.8), 126 cm high it tips; a
75 cm wide one is just stable sideways (37.5 / 62.5 = 0.6).

| Check | Rule | Violation |
| --- | --- | --- |
| Tipping (AR-04) | `b >= c x h` in each direction, or the unit is blocked there; a lying cylinder has `b = 0` across its axis | `tipping` error |
| Coefficients (AR-01) | a missing `forward_g`, `rearward_g` or `sideways_tipping_g` | `tipping` error "cannot be checked" |
| Wall force (AR-02) | `g x sum(m_high) x max(0, c - mu x f_mu x c_z)` of the units held by a wall and everything resting on them, against its capacity: declared strength, else EN 12642 L (front 0.4 P up to 5000 daN, rear 0.25 P up to 3100 daN, rigid sides 0.3 P), XL (0.5, 0.3, 0.4 P), ISO 1496 (0.4, 0.4, 0.6 P); friction only when the floor's coefficient, `f_mu` and `c_z` are known | `blocking_capacity` warning |
| Voids (AR-03, RP-04) | each void above `max_gap_cm` (10 cm); each row whose small voids (none above `max_gap_cm`) add up to more than `max_total_gap_cm` (15 cm) | `void` warning with a hint |

Hints: towards a curtain or an open side, direct lashing (there is nothing to brace against);
up to 30 cm a dunnage bag or wedges,
up to 60 cm bracing, empty pallets or fill material (blankets or soft bags for a private move),
beyond that repositioning; at the rear doors a locking bar when the body has rails or bars,
else a timber bracing; next to a lying cylinder wedges or chocks. Certified wall strengths
assume a load spread over the wall; a concentrated load is weaker (known limit).

**Stacks (AR-04).** Units that are each stable can tip together. Every unit is also checked
with everything resting on it, directly or through other units (its stack), about its own
support. The stack stands in a direction when `sum(m_i x (b_i - c x h_i)) >= 0`, with `b_i` and
`h_i` each unit's arm and height measured from that support. The sum is linear in each mass,
so the worst case of the mass bands (ADR-0011) takes a unit's high mass where its own margin is
negative and its low mass where it is positive; a unit on top that also rests on a unit outside
the stack counts as nothing where it would stabilise. A stack is also accepted when a unit of
the stack covers its highest centre of gravity (high mass on top, low mass below) across and
touches a rigid wall, or a held unit, over a face reaching that height: a wall touching only
the lower unit does not hold a stack whose centre lies above it. The error (`tipping`, naming
every unit of the stack) is checked only where the unit alone stands or is held. Two
100 x 100 x 70 cm crates are each stable (50 / 35), but stacked they tip forward
(50 / 70 = 0.71 < 0.8). The engine applies the same rule to every unit under a candidate, with
its own code, crediting only walls and units already on board: units are only ever added, so
the finished plan holds at least that blocking. A fill proposal that takes a unit out checks
again that every stack still stands. A unit bridging two lower units counts in each of their
stacks: stricter than checking them as one block (P2.86).

## Validator: indicative strap count (P2.29, ADR-0078)

`check_securing` also gives, for each unit on the floor and everything resting on it (its
stack), an indicative number of top-over straps (AR-05) as a `lashing` warning. It is decision
support: the warning says it must be checked by a trained person and is not a certification
(AR-07). EN 12195-1:2010 is a paid standard; the formulas come from the European Best Practice
Guidelines (2014) and the CTU Code, every value is flagged unverified (ADR-0075).

| Symbol | Meaning | Rule-set value |
|---|---|---|
| `c`, `c_t`, `c_z` | accelerations: sliding per direction, sideways tipping, vertical | `accelerations.*`, `securing.vertical_acceleration_g` |
| `mu` | friction factor of the surface pair | `friction.*` (EN 12195-1 Annex B) |
| `f_mu` | factor on `mu` | `securing.friction_safety_factor` |
| `fs` | safety factor of friction lashing (1.25 forward, 1.1 otherwise) | `lashing.fs_*` |
| `k` | tension transfer factor (2) | `lashing.tension_transfer_k` |
| `STF` | standard tension force of a strap (2500 N assumed) | `lashing.strap_stf_n` |
| `alpha` | vertical angle of the strap legs, at most 60 degrees | `lashing.max_vertical_angle_deg` |

- **Sliding**, per interface (the floor, and each unit resting on another) and direction, for
  the high mass above it: `n = (c - mu x c_z) x m x g x fs / (k x mu x sin(alpha) x STF)`. It is
  computed with `mu` (reading A) and with `f_mu x mu` (reading B); the larger counts, since the
  sources do not say whether `f_mu` applies to friction lashing.
- **Sideways tipping** of the stack: `n = 2 x (c_t x h - c_z x b) x m x g x fs / (k x STF x
  sin(alpha) x w)`, each unit at the worst end of its mass band (high where it overturns, low
  where it stabilises, nothing for a stabilising unit that also rests outside the stack).
  Forward and rearward tipping get no credit from straps: AR-04 stays an error.
- **Blocking.** A direction counts nothing at an interface where the unit above it is held
  against a rigid wall that holds the whole load against it (AR-02, capacity known and
  sufficient at the lashing coefficient); the same holds for sideways tipping.
- **The stack's count** is the largest, at least `min_top_over_lashings` (1) when some direction
  is free: one strap works in every direction. A strap over several stacks side by side counts
  for one of them only; the warning asks to add the counts.
- **Angle.** The flatter of the two legs from the floor at each side wall to the top edge of the
  unit on the floor, at most the cap.
- **Friction.** The pair of underside and floor; an unknown underside or floor takes the lowest
  value of the table and the warning says so. A unit on other units takes the lowest value for
  its underside on any floor. A declared floor coefficient counts only where it is lower.
- **Vans** of 3.5 t or less (or ISO 27956): EN 12195-1 may not apply, said in the warning;
  sideways counted with at least `lashing.light_vehicle_sideways_g` (0.8, an assumption pending
  VDI 2700 sheet 16), also when judging whether a side wall holds.
- **Message.** The governing direction and interface with its inputs (`mu`, assumed or not,
  `f_mu`, mass, `c`, `fs`), the angle, and the condition of `k` = 2: both legs tensioned
  (tension indicator, edge protectors).
- **Impractical.** More than one strap per 50 cm of the stack's length adds "block it or lash it
  directly".

`tlo_validator.lashing` holds the formulas, with direct lashing
(`direct_lashing_capacity_n`), which plans do not use yet. `tlo_engine.lashing` is the
engine's own implementation; a property test compares the two. The engine does not use the
counts to place units yet (plan step P2.86).

## Engine: top-over lashing credit (P2.87, ADR-0079)

With the lashing mode on (`LoadList.securing.top_over_lashing`, a vehicle over 3.5 t that is no
ISO 27956 body, every rule-set value present and declared lashing points of at least the strap
LC on both halves of the width), the engine may stand a column that would tip **sideways** and
lists the straps that hold it. Its own code (`tlo_engine.strapping`), stricter than the
validator's where that is cheap; the validator judges every plan again.

- **Relaxed hold.** The hold lets a candidate stand when the only directions it, or a stack it
  joins, tips in unheld are left and right, and the candidate tops a column: from the floor,
  each unit rests on exactly one unit and carries at most the next one, every unit box-like
  (box, pallet, IBC, machine; no roll cage, whose castors give the clamp no friction), in
  packaging that does not give way, taking load on top and not kept accessible. Forward and
  rearward tipping are never relaxed. A stack with a block let stand must stay a column: a
  unit that would rest on it beside that block is refused. Since P2.89 the column's floor unit
  must stand in a **strap slot** (next section); everywhere else the rule of the mode off
  applies.
- **Strap assignment, once a run is built.** Every floor stack that tips unheld in any
  direction is looked at. One that branches, or tips forward or rearward, is refused at once
  (never left without straps). For every column that tips only sideways, the
  engine pairs declared lashing points (left and right half, capacity at least the strap LC,
  at most half `strap_anchor_offset_cm` apart along x, in ascending x then y, never twice in a
  plan) whose swept range lies within every unit of the column. A pair is usable when no
  crossed unit lies outside the anchors, belongs to another stop or comes within
  `strap_min_top_clearance_cm` of the roof, no movable bulkhead is in range, no touched unit is
  a cylinder or takes nothing on top, and both top corners of the column's top unit lie on the
  path with both legs at least `min_top_over_angle_deg`.
- **Count.** With the flattest leg and the largest uneven-leg push of all usable pairs: the
  friction lashing count at every interface in every direction (no wall credit, the friction
  factor of the pair, the lowest of its row or column when unknown), the tipping count of every
  block for both sides (each unit at its worse mass, alone and with the units on it, the push
  taken off), the minimum, and for a column longer than `two_strap_block_length_cm` at least
  `min_straps_per_unblocked_block` straps straddling every centre of gravity. At most one strap
  per 50 cm of the floor unit. The straps are spread over the usable pairs, first and last
  included; each is applied after the last loading step of a unit in its swept range.
- **Clamp force.** Every touched unit and every unit under it counts the full clamp force of
  each strap (`2 x max(strap_pretension_max_n, rule STF)`) against its mass limit and carton
  strength with the dynamic factor and against the floor rating without it.
- **Rounds.** A column no strap set holds is not held that way in the next round: its units
  join the hold's banned set and the plan is built again (like the LI-05 rounds). After four
  lashing rounds, or when no new unit is banned, the plan is built with the rule of the mode
  off: it lists no strap (the provenance adds `lashing_fallback = mode_off`; objects left out
  in an earlier round stay out, as the LI-05 rounds reuse the first round's search work). The
  provenance records `lashing_rounds`. Each unit that ends up unplaced after a refusal says
  why in its detail ("top-over lashing refused: …", e.g. the clamp force overloading a named
  unit, uneven legs, the practical limit or no usable pair).
- **Later changes.** A recomputation follows the same rounds. Adding a unit to a stored plan
  never enters the swept range of a listed strap (the hold treats it as a forbidden zone), never
  rests on a unit reaching into that range or on any unit under it, and none of those units is
  taken out: the straps keep holding and pressing what they did. They are kept as listed; only
  `after_rank` follows its unit to its new loading rank. Moving units on a strapped plan is
  therefore mostly refused (conservative).
- **Result.** With the mode off, nothing changes. On the benchmark (1000 crates whose load
  limit cannot take a clamp force and which tip mostly forward) the mode credits no strap and
  places as many units as without it; the placed count is a baseline the benchmark checks.
  With the strap slots of P2.89 it still places 272 units, with no strap and no slot (the
  benchmark's columns also report the slots), and the placement tolerance of P2.91 leaves
  these figures unchanged.
  Crates with a declared load limit below the clamp force (about 1 t per strap with the
  dynamic factor) are refused. Placement against the walls, where the uneven-leg rule refuses
  straps, is solved by the strap slots of P2.89 (next section).

## Engine: strap slots (P2.89, ADR-0080)

The extreme points put units against the walls and against each other. There a top-over strap
gets uneven legs (its push uses up the restoring moment, ADR-0079 rule 5a) or flat ones (a
neighbour as high lifts the strap). A **strap slot** (`tlo_engine.slots`) is a floor position
where the strap can hold:

- **When.** Only in the lashing mode, for a strappable unit that every ordinary candidate
  refused, at least once for tipping, and that tips **sideways only** standing alone in the
  rotation tried. The slot candidates come after every ordinary candidate, so a unit a wall or a
  neighbour already holds keeps its ordinary position, and fill rates change only locally.
- **Where.** At the front x of each floor extreme point (at most 16 per rotation), centred in y
  on the midpoint of the anchor pair nearest the unit's centre along its length (not on the
  vehicle centreline), rounded to 0.1 cm towards the centreline. Example: body 248 cm, floor
  anchors at y 0 and 248, crate 80 cm wide and 200 cm high: y = 84, both legs
  atan(200 / 84) = 67.2 degrees.
- **Pre-checks.** At least the minimum number of anchor pairs of at least the strap LC within
  its length (two, one on each side of the centre of gravity, for a long unit); both legs at
  least `min_top_over_angle_deg`; the clamp force of that many straps within what the unit takes
  on top, with the dynamic factor (rules 13 and 14); and the space above the leg lines free.
  The candidate then passes every rule of the hold like any other.
- **Reserved space.** Over the slot unit's length, a unit beside it must have the same stop
  (rule 11), lie within the anchors (rule 9) and keep both top corners below the leg line on its
  side (from the slot unit's top corner to the anchor) by more than the touch band, so the strap
  never touches it. This holds with the slot unit at its position and moved by the placement
  tolerance to either side (P2.91), so a neighbour keeps more than the tolerance clear across.
  A unit on the slot unit joins its column: it must keep every unit of the column able to take
  the clamp force, else it is refused (`packaging_strength`).
- **Explained.** A unit that got no slot keeps the reason `tipping`; its detail adds
  "strap slot: …" with the furthest check it failed: it would also tip forward or rearward, no
  pair of lashing points of at least the strap LC, lashing points closer together than the unit
  is wide, fewer than N anchor pairs, no pair on each side of its centre of gravity, too little
  room to the roof, standing outside its lashing points if placed off position, legs flatter
  than the minimum, the clamp force, the space taken, or every
  slot position refused by the other rules.
- **Placement.** The slot is exact to 0.1 cm, and the pre-checks allow for the placement
  tolerance of P2.91 (next section): the anchors lie the tolerance further inside the unit's
  length, the pairs straddle its centre of gravity by more than it, each leg holds with the unit
  moved the tolerance away from its anchor, and the reasons of these checks say so. The step
  card shows the tolerance where it may be used (next section, P2.92).
- **Straps and checks.** The straps are still chosen by the strap assignment of P2.87, and the
  validator judges them unchanged. A recomputation keeps a strapped column in its slot (the
  slot is rebuilt from the straps the stored plan lists). Mode-on plans record the number of
  slot columns in the provenance parameter `lashing_slots`; with the mode off plans are
  byte-identical to before (a fixture of SHA-256 digests guards this).
- **Reach limits.** The friction lashing count at every interface in all four directions still
  rules out most bare plywood floors (an anti-slip floor lets straps hold); stacked columns
  rarely form; rows side by side are never strapped as one block (option B of ADR-0080,
  rejected: a straight strap presses only the outer corners of a row).

## Engine and validator: placement tolerance of top-over straps (P2.91, ADR-0081)

A crew places a unit only to a few centimetres. Off centre, the legs of its straps become
uneven and the hold falls (ADR-0079 rule 5a). Both packages therefore credit a strap set only
when it holds the strapped column at its planned position **and moved by the placement
tolerance** `t` (`lashing.placement_tolerance_cm`, 5 cm, a project assumption with no number in
EN 12195-1, VDI 2700, the European Best Practice Guidelines or the CTU Code, flagged unverified,
R1). Each package does it in its own code (ADR-0004).

- **What moves.** The credited column (the strap's floor unit and everything resting on it)
  moves rigidly across by `-t`, `0` and `+t`. The anchors, the vehicle and every other unit stay
  where they are. A shifted column that leaves the anchors gets no credit.
- **Worst case.** The strap must bear on the top unit at every shift. The flattest leg and the
  largest uneven-leg push over the shifts count, and every unit touched at any shift takes the
  strap's clamp force (and must take load on top). The tipping lever and the rise do not change
  under a rigid shift.
- **Why three positions.** While the column stays within the anchors, the left leg only gets
  flatter as the column moves right and the right leg only steeper, the push difference is
  monotone, and the set of shifts at which a neighbour is touched is a half-line: the ends of
  `[-t, +t]` carry the worst case. The centre is evaluated too, and a property test samples
  `±t/2`.
- **Along the length.** The swept range of each strap lies `t` inside every unit of the block,
  and the straps straddle each centre of gravity by more than `t`.
- **Reasons.** The engine refuses a column its straps hold only at the exact position with
  "its straps would hold it only if placed exactly; a placement error of up to 5 cm across or
  along could make them fail (…)"; a slot the tolerance rules out says "(checked with the unit
  up to 5 cm off its planned position, placement tolerance)". The validator judges the planned
  position first, then names the shifted position ("with L0/1 placed 5 cm further right
  (placement tolerance), strap 3 has uneven legs …") or the count taken with it; a unit that
  takes nothing on top and that a strap reaches only off position is an error that says so;
  its `lashing_required` warning says the check allowed for the floor unit standing off
  position and asks to place the units as the loading steps say.
- **Missing value.** Without the value the engine's lashing mode is off and the validator
  credits no strap, naming the value (DM-03).
- **Provenance.** Mode-on plans record the value used in the parameter
  `lashing_placement_tolerance_cm` (informational, never read back). With the mode off nothing
  changes: plans are byte-identical (the SHA-256 fixture).
- **Limits.** Neighbours are fixed: two strapped columns side by side may each stand off
  towards the other, and a column moved along the length may reach another column's strap; a
  unit placed off centre on the unit below it is not modelled, so the step card of P2.92 gives
  the tolerance for the floor unit only.
- **Correction to ADR-0080 section 8.** On an anti-slip floor the engine's friction factor for
  the stack count is the lowest table value for the unit's underside over all floor classes
  (about 0.2 for wood) before the minimum with the mat's 0.6, so the engine counts with about
  0.2 where the validator counts with 0.6. That is why the golden `curtainsider-strap-slot`
  listed 8 straps. Aligned in P2.30 (ADR-0082 rule 7): the engine now reads such a floor like
  the validator, and the golden lists 4.

## Securing equipment: anti-slip mats (P2.30, ADR-0082)

In the lashing mode the friction term of the strap count (ADR-0078) often decides how many straps
a column needs. An anti-slip mat under the floor unit raises the friction factor at the floor to
the mat's value, so fewer straps hold it (AR-06). A mat counts only where the crew is told to lay
it: the plan lists it, and the validator credits nothing else.

- **Input.** `securing.anti_slip_mats` on the load list: the user confirms mats are at hand.
  Accepted only with the lashing mode, otherwise a validation error.
- **Plan field.** `equipment`: one `anti_slip_mat` item per floor unit, with a short reason,
  sorted by loading rank, on placed units only, and only with the input on. Left out of the JSON
  when empty, so plans without mats keep their bytes.
- **Friction.** A floor unit on a listed mat, and a floor declared anti-slip, read
  `min(mat value, declared floor coefficient)`: 0.6 from `securing.anti_slip_mat_min_friction`
  (manufacturers' minimum, secondary source, not verified). A unit resting on another unit never
  gets mat friction.
- **Engine.** Each column is counted bare first. With the input on, a mat is used only when its
  friction exceeds the bare reading, the count with it is lower or the column holds only with
  it, and the column lifted by the mat's thickness (`securing.anti_slip_mat_thickness_cm`, 1 cm,
  the upper end of the 3 to 10 mm of data sheets) keeps the strap's top clearance. A missing
  value means no mat.
- **Validator.** Credits mat friction only to a listed unit on the floor with the input on. A
  column whose straps would hold with a mat the plan does not list stays a `tipping` error, with
  the advice "an anti-slip mat under L0/1 (friction at least 0.6) would let the straps hold it;
  the plan does not list one" (plus where to turn the input on when it is off). An `equipment`
  error refuses a mat under a unit that is not on the floor, a mat whose lift breaks the roof or
  the strap clearance, a mat without its rule values, and a mat in a cooled body, under a stack
  another stack shares or under another stack's strap (where the lift would change what the
  checks read at z = 0; the engine never uses one there). Every valid mat is an
  `anti_slip_required` warning: a condition of the plan, never filtered; a declared anti-slip
  floor under a strapped plan gets one such warning for the whole plan.
- **Lift, narrowed.** Only the height limits take the thickness. The strap angles are computed
  without it (the unlifted legs are the flatter, smaller credit) and the tipping lever is
  measured from the unit's own base. The door is passed before the unit is set on the mat.
- **Where it is said.** The plan page and the PDF list the equipment as required actions; the
  step, dock and rental cards say "First lay an anti-slip mat under the whole footprint" with
  the footprint, before the unit's place (`instructions.steps[].equipment`).
- **Tested.** Domain invariants, engine and validator examples, 300 random instances with mats
  that pass the validator with every mat warned, and the golden `curtainsider-anti-slip-mats`
  (400 kg crates that need more straps than their length allows without mats).

## Securing equipment: edge protectors (P2.93, ADR-0083)

A top-over strap bends over every top edge on its path. Without a protector it cuts into cartons,
film, unpacked or fragile goods and loses its pretension, or a crate's or steel frame's edge cuts
it: either way the credit the validator gave it is lost (AR-06; EN 12195-2 from memory, R1).

- **Plan field.** `equipment` items of kind `edge_protector`: one per unit, with `straps` (the
  1-based numbers of the straps bearing on it, in `LoadPlan.straps` order) and `purpose`
  (`packaging` or `strap`). Strap numbers lie within the listed straps; mats take neither field.
  `MAX_EQUIPMENT` is 20 000 (one mat and one protector item per unit at most).
- **Needed.** Every unit a listed strap touches (a top corner on its path at any shift of the
  placement tolerance), also of other stacks and a wider lower unit beside a narrower top, except
  a `CylinderShape`: the shape alone decides.
- **Purpose.** `packaging` for cartons, film, no, unknown or other packaging, or medium, high or
  undeclared fragility; `strap` otherwise. It changes only the text.
- **Engine.** `assign_straps` derives the items from the listed straps' paths (touched read
  leniently, so its list covers the validator's). A fill keeps them: no new unit enters a
  strap's swept range.
- **Validator.** `tlo_validator.edges` derives the required (unit, strap) set from its own
  `strap_paths`. A missing one is an `equipment` error of either purpose; one under a strap that
  does not cross its unit is an error; an extra one on a crossed unit, on a cylinder, or with
  another purpose is accepted. One `edge_protector_required` warning states the condition, with
  the minimum length (strap width plus the placement tolerance on each side).
- **Where it is said.** The plan page and the PDF list them with the straps and the purpose; the
  strap note of the step card names the units (`instructions.straps[].edge_protectors`).
- **Tested.** Domain invariants; validator examples (drum, narrower top, untouched, stray strap);
  engine property tests: the engine's items cover the validator's set with its purpose, and
  removing any required one fails the plan.

## Securing equipment: locking bars (P2.94, P2.95, ADR-0084)

A locking bar (Sperrbalken, barre de blocage; a bar that locks into the rails, not a clamping bar held by friction) is set across the body in the side-wall rails,
against the rear faces of a row, when a void towards the doors is too deep to fill. It blocks
the row rearwards (AR-03, AR-06). Nothing here claims a capacity: the crew compares the rated
blocking capacity (BC) on the bars' labels with the force the plan gives (AR-07).

- **Vehicle data.** `Equipment.has_rails` is the only condition. `rail_heights_cm` (optional,
  strictly ascending, at most 20, each inside the interior) names the rail heights; without it
  a bar is listed conditionally with its height band, flagged as unchecked data (DM-03).
- **Plan field.** `equipment` items of kind `locking_bar` name the units the bar bears on,
  sorted by loading rank. A bar is allowed only on a vehicle with rails. `MAX_EQUIPMENT` is
  30 000.
- **When.** A unit whose rearward void (to the rear wall, a bulkhead's front face or another
  unit) is deeper than the largest void filled without a measure plus the geometric tolerance,
  and at least the bar's section deep, and that does not roll along the length (chocks then).
- **Group.** From the rearmost rear face forwards: units whose rear faces lie within
  `max_gap_cm` of it, added from the floor up while the height band stays non-empty and, with
  declared rail heights, still holds a rail; at most 500 units per bar.
- **Height band.** With `s` half the section: `max(z_low + s, h_G) <= h <= z_top - s` for every
  unit, `h_G` its centre of gravity. Requiring the centre of gravity of every unit (not only of
  units that could tip) is conservative and keeps the engine and the validator in step. With
  declared heights the highest declared rail in the band is used; none in the band means no bar.
  An undeclared centre of gravity is taken at mid-height and the required action says so.
- **Section.** `securing.locking_bar_section_cm` (higher is stricter, no default until it has a
  source, R1). Without it the dunnage limit `stowage.void_dunnage_bag_max_cm` stands in: the void
  must exceed it and `s` is half of it.
- **Fit.** The full-width slab behind the row, over the band's heights and the section deep,
  must be free of units, bulkheads and forbidden zones (a wheel arch interrupts the rail).
- **Force.** `F = g x sum(m) x max(0, c_rear - mu x f_mu x c_z)` over the bar's units and everything whose
  rearward contact chain ends on them (with the units resting on those), in daN. Friction counts
  only when its values are declared. The force gives no credit to any other check. It is the
  total for the position and is printed rounded up; the band is printed rounded inwards.
- **Engine.** `tlo_engine.bars` derives the bars from the final placements, independently of the
  validator, after the construction, a recompute and a fill (a fill derives them again).
- **Validator.** `tlo_validator.bars` derives the required bars; a unit in one that no valid
  listed bar names is an `equipment` error, and so is a listed bar it cannot use (not flush, no
  common band, no rail, no room). Each listed bar gives a `locking_bar_required` warning with
  the rail, the force and, for cartons, film or fragile goods, a spreader board; a warning also
  says when the plan needs more bars at once than the vehicle declares on board. The void
  warnings stay; a void under a listed bar points to it, and on a vehicle with rails a void
  without one says why.
- **Where it is said.** The plan page and the PDF list each bar (position, rail or band rounded
  inwards, force rounded up); the step, dock and rental cards say to set it once its last unit
  is in (`instructions.locking_bars`, `steps[].locking_bars`).
- **After each stop (P2.95, ADR-0084 section 9).** The same rules run on the load left after
  each stop (units without a stop or with a later one; as the axle check builds its states,
  RE-01). The engine lists a bar for a stop only when it is new or changed against the state
  before (position, band or units), with `stop_id`. The validator asks, in every state, that
  each unit of a bar it derives is named by a valid bar in place then: listed for that state, or
  listed earlier with all its units still on board and not replaced by a later bar at the same
  position (removing units never narrows a valid bar's void, band or slab). The bars on board
  are compared with the most bars in place at once. A void in any direction that a stop opens or
  widens is a `void` warning "after stop S" on every vehicle, towards the doors with the bar or
  the fallback measure of that state. Each bar says its fate: put back before driving on, stowed
  after stop S, or replaced by bar N. A bar after a stop is no loading step: the plan page and
  the PDF say "after unloading at stop S" with the stop's name. The states are streamed; past
  200,000 units on board summed over the stop states (`MAX_STOP_STATE_UNITS`) the engine lists
  the loading bars only and the validator says so (an error with rails, a warning without).
- **Tested.** Domain invariants; validator examples at each rule (rails, band, rail, room,
  flush, force, count) and a property test; engine examples and a property test that the
  engine's bars pass the validator; for the stops, validator and engine property tests of the
  rear gap after each stop, of carried, replaced and stowed bars, and the golden scenario `box-body-locking-bars-stops`; API and PDF
  tests in three languages; web tests.

## API: how precisely a strapped unit stands (P2.92, ADR-0081 section 10)

The validator counts the straps with the floor unit of a strapped column up to the placement
tolerance `t` off its position (previous section), but it moves that column alone, with every
other unit and strap fixed. The loading instructions therefore tell the crew the tolerance only
where nothing held fixed can come near; `tlo_api.instructions.strap_placements` decides it per step,
without changing either package's check.

- **Column.** The floor unit the straps are credited to and every unit resting on it, directly or
  through others (the support rule of the step card).
- **Given.** The floor unit's distance from the nearer side wall, and `t`, when nothing the
  check held fixed can come near (with `reach = max(2t, t + 2.5 cm)`, 2.5 cm being half a strap):
  no unit of another strapped column within `2t` beside it (`across`); no strap range of another
  column, as the validator reads it (anchors' x widened by the edge margin), within `reach` of
  its length (`along`); no unit of no strapped column within `reach` of its own straps' range
  along the length or within `2t` beside it (`near`). Bounds include equality.
- **Exact.** Otherwise the card says to place the unit exactly, with the reason, and without a
  stated tolerance (or with 0) it says so (`unknown`, DM-03).
- **Upper units.** Placed on the unit below as shown, measured from it, not from the walls: the
  check moved them only with the floor unit.
- **Wording.** The side measured is named ("its right side 5 cm from the right wall"), at the
  unit's front and rear end (a slight turn stays within the margin), and the margin is shown
  rounded down in the shown unit, flagged as an unverified project assumption.
- **Where it is said.** Under the position on the planner card, above the strap note on the dock
  card, in the rental steps (fr, de, en); in the PDF a note in each step and, first in the strap
  list, the tolerance as an unverified project assumption. In the French and German PDFs the
  `lashing_required` warning opens with its counts translated, then the validator's English
  text in full.
- **Tested.** Example tests at every bound and a seeded random test of the guarantee itself
  (`services/api/tests/test_strap_placement.py`).

## Validator: top-over lashing credit (P2.86, ADR-0079)

In the lashing mode (`LoadList.securing.top_over_lashing`), a stack that would tip **sideways**
may be held by top-over straps the plan lists (`LoadPlan.straps`). The validator reads the
straps with its own code (`tlo_validator.strapping`) and never trusts a count from the engine.
Forward and rearward tipping are never credited. Every value is a project assumption flagged
unverified (R1), and the mode stays out of commercial releases until EN 12195-1 is compared.

- **Strap path.** A strap is defined by its two declared lashing points. Its swept range is the
  x range between them, widened by `strap_edge_margin_cm` on both sides; every unit overlapping
  it is crossed. The path is the upper convex hull, in the (y, z) cross-section, of the two
  anchors and the top corners of every crossed unit: a tensioned strap lies on it.
- **Strap problems.** No credit on a van (3.5 t or less, ISO 27956), with an anchor weaker than
  the strap LC, anchors more than `strap_anchor_offset_cm` apart along the length, a crossed
  unit outside the anchors, crossed units of several stops, a crossed unit loaded after the
  strap, or less than `strap_min_top_clearance_cm` to the roof. Each such listed strap is also
  a `strap_placement` error, credited or not: the user would apply it as listed.
- **Block.** A unit and everything resting on it, on a single floor stack, every unit box-like,
  taking load on top and not in film, unknown or "other" packaging; its top unit covers it
  across and its top must not overhang its support. A block in which a unit also rests on
  another floor stack gets no credit. A strap counts for the block when it is credited to its
  floor stack, its swept range lies inside the length of every unit of the block and both top
  corners of the top unit lie on the path. The leg angle is the slope of the path leaving each
  corner outwards, the smaller one, capped at `max_vertical_angle_deg`; below
  `min_top_over_angle_deg` (or a rising leg) it gives no credit.
- **Uneven legs (rule 5a).** Legs at different angles push the block sideways at its top by
  `T x |cos(alpha_left) - cos(alpha_right)|`. The tipping count takes the angle whose sine is
  `sin(alpha) - push x H / w` (H the top's height above the block's bottom); when nothing is
  left the strap pushes the block over and gives no credit. Sideways sliding takes the angle
  whose sine is `sin(alpha) - push / (k x f_mu x mu)`.
- **Counts.** The block needs `n_T` straps (ADR-0078 tipping formula) for the unit alone and for
  its stack at their worst masses, with `w` from the leeward support edge to the windward top
  corner; a block longer than `two_strap_block_length_cm` (the whole block) needs at least
  `min_straps_per_unblocked_block`, on both sides of the centre of gravity of every mass case.
  The whole stack needs its full ADR-0078 count (sliding at every interface, tipping, minimum)
  at the flattest credited angle, counting only straps shown to bear on a credited block; every
  unit of the stack lies under at least that many of them; at most one strap per 50 cm of its
  length; and no other sideways error of the stack may be left unheld. A user's declared STF
  counts only where lower.
- **Findings.** A stack whose sideways errors are all held gets one `lashing_required` warning
  (the disclaimer and the counts first, "valid only with these straps", not verified, trained
  person, then the straps with positions, anchors and steps, shortened to fit); otherwise the `tipping` error stays and names the failed rule.
- **Clamp force.** Each strap presses `2 x max(strap_pretension_max_n, strap_stf_n)` on every
  unit it touches, whatever the credit, and the forces of several straps add up. The load
  propagation passes the force down, so it counts in the crush, load-on-top and floor-pressure
  checks; the crush and load-on-top checks multiply it by the dynamic factor with the mass load
  (stricter, ADR-0079 rule 14); axle loads do not change (internal force). A strap on a unit that takes nothing on
  top or on a lying cylinder is a `strap_placement` error.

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
  or a wall stands between them when the rule allows it (AD-02 wording). Two units whose
  footprints overlap are never separated, whatever lies between them.
- **horizontal distance**: the Euclidean distance between the two footprints (rectangles in
  x/y), at any heights; 0 when they touch or overlap.
- **wall**: the units are apart along x or y; boxes lying wholly inside the gap along that axis
  (forbidden bulkhead zones, and other units when the rule allows them) must together cover
  the union of both units' extents on the other horizontal axis, from the lower bottom to the
  higher top, each box grown by t on every side (a wall short by at most t still counts).
  Staggered boxes that leave a diagonal line of sight are accepted (known limit). For ADR
  7.5.4 the wall units are packages not toxic for food and not food-like; for a compatibility
  rule that allows separator units, they share no tag with either unit.
- **way in or out (corridor)** (ADR-0061): the box swept from a unit to an opening. For a box
  `[x0, x1] × [y0, y1] × [z0, z1]` of placed size `(sx, sy, sz)` in a body `L × W × H`:
  **rear**, when a rear opening is at least `sz` high and `min(sx, sy)` wide:
  `[x1, L] × [y0, y1] × [zr, z1]`, with `zr = z0` for a unit carried by hand (box, cylinder,
  long goods or bag up to twice `manual_handling_max_kg`, or up to 15 kg without it) and
  `zr = 0` for one moved with equipment (pallet, IBC, machine, roll cage, big bag, or a heavier
  unit: the forklift's mast needs the full height), which also needs its top at most the top of
  the rear opening (the raised mast passes under the frame); **left** or **right**, when the unit lies
  within the opening's span along x and between its sill and its top:
  `[x0, x1] × [0, y0] × [z0, z1]` or `[x0, x1] × [y1, W] × [z0, z1]`; **top**, when its
  footprint lies within a roof opening: `[x0, x1] × [y0, y1] × [z1, H]`. A unit is **blocked**
  by a set of boxes that share a volume with every corridor, or when one of them is above it.
  The set is the units loaded before it for the way in (`loading_access`), the units of later
  stops for the delivery order, all other units for AD-04, where the top way never counts. A
  unit without any way out cannot be verified and is reported when a later stop is on board.
  **Openings in use** (ST-05, ADR-0067): only the openings on the sides the load list declares
  open count, the rear only when it declares none. The way in, the door passage, free-space
  reachability and the dismantling fit use the sides open at loading; the delivery order of a
  unit uses the sides open at its stop; AD-04 and customer access use the sides open at
  loading and at every stop of the list's lines (intersection). The engine adds one
  `openings_assumed` warning for undeclared places and one per declared side the vehicle
  lacks (ignored).
  **Hand reach** (ST-03, ST-05, ADR-0068): a unit carried by hand does not use the rear
  corridor above; see "Hand reach and loading sequence" below. From the side, its near face
  lies within the reach allowance `r` of that wall (`y0 <= r` on the left, `W - y1 <= r` on the
  right); a unit moved with equipment lies within the fork reach `f` (`y1 <= f`, `W - y0 <= f`;
  `f` is `fork_side_reach_cm`, 120 cm undeclared). The engine compares with `- t`, the
  validator with `+ t`.
  A movable bulkhead joins a set as soon as one unit of the set lies behind it (ADR-0062).
- **hand reach and loading sequence** (ST-03, ST-05, spec §6.2 and LI-04, AD-04, ADR-0068): the **reach
  allowance** `r` of a unit of depth `d` (its size away from the loader), bottom `z0` and hands
  at `z0 + sz/2`: `30 − d/2` when the hands are above the shoulder band (ADR-0060, 130 cm by
  default); else 60 when it rests on the floor (`z0 <= t`, pushed, to its near face); else 0
  for a team of two (mass above `manual_handling_max_kg`), at any height; else `40 − d/2` (held,
  to its centre); never below 0, and without tolerance. The shoulder is the ADR-0060 threshold,
  at most 130 cm. The **lane** width `w` is `max(60, sy + 15)`, `max(120, sy + 15)` for a team
  (engine `+ t`, validator `− t`). The **standing line** is `s = min(L, x1 + r)` and the band
  ends at `e = min(L, max(s, x1 + sx))`. A unit carried by hand has a **rear way** when, for
  one rear opening of y-span `[a, b]`: no box of the set lies in front of it at its height
  (`[x1, e] × [y0, y1] × [z0, z1]`); the boxes in `[x1, e] × [0, W] × [z0, z1]` beside it bound
  the band to `[left, right]`; and a window `[p, p + w]` exists in a free y-gap of the lane
  `[s, L] × [a, b] × [0, H]` (any box in it at any height takes its y-range away) with
  `p >= left`, `p + w <= right`, `p >= y1 − w − 25` and `p <= y0 + 25` (the sideways shift;
  engine tightened by `t`, validator relaxed by `t`). Lift over low units is not modelled. The
  engine keeps the order of construction as a sequence and inserts each new unit at the latest
  rank where its way is free and every later unit keeps its own; `loading_rank` is that order.
  For **access** (AD-04, MA-08) a unit carried by hand above the floor counts only by its
  straight rear corridor `[x1, L] × [y0, y1] × [z0, z1]` within a rear opening's span; the
  delivery order (spec §6.2, LI-04) uses the full rear way.
- **compartments of movable bulkheads** (TE-02, FL-07, ADR-0062): for positions
  `x_1 < … < x_n` and thicknesses `t_k` in a body `L × W × H`, bulkhead `k` is a forbidden slab
  `[x_k, x_k + t_k] × [0, W] × [0, H]` labelled `bulkhead {label}` (a `movable_bulkhead` zone
  when rigid, an `other` zone for a curtain, which gives no food-separation credit);
  compartment `j` runs from `x_j + t_j` (0 for the first) to `x_(j+1)` (`L` for the last) with
  the band `bands[j]`. A unit lies **behind** bulkhead `k` when its low x is at least
  `x_k + t_k − t`, in front when its high x is at most `x_k + t`. Every compartment has a
  positive length (`x_1 > 0`, `x_k > x_(k−1) + t_(k−1)`, `x_n + t_n < L`). A position is
  **admissible** when it is a grid position of its bulkhead (`min_x_cm + k × step_cm` up to
  `max_x_cm`), each compartment holds its declared evaporator, and its slab crosses no solid
  forbidden zone, no door clearance and no side opening's span; of the air-flow clearances it
  may cross only a full ceiling layer and a wall channel (ADR-0069).
- **passing an opening** (LO-04, ST-05): through a wall opening turned only about the vertical
  axis (`sz` within its height, `min(sx, sy)` within its width); through a roof opening lowered,
  `min(sx, sy)` within the shorter and `max(sx, sy)` within the longer side of the rectangle.
- **support (tipping)**: the bearing base on the floor (a pallet's blocks); on other units the
  bounding rectangle of the bearing base over the bearing faces below.
- **blocked in a direction**: the unit touches (gap at most t; at the headboard
  `max_headboard_gap_cm` + t) a rigid wall, or a unit that is itself held: a chain of touching
  units, each overlapping the next across and in height by more than t, ends at a rigid wall.
  Against tipping, the first contact also covers the unit's centre of gravity across and
  reaches its height. A void up to `max_gap_cm` is reported, but it never blocks.
- **rigid wall**: headboard of a box, reefer or container body, or certified L, XL or ISO 1496,
  or with a declared strength; side walls of a box, reefer or container, or certified XL, or
  with a declared strength (a curtain is no wall); rear doors of a box, reefer, container or
  curtainsider, or with a declared strength.
- **void**: the free distance from a unit to the nearest unit or wall whose face overlaps it
  across and in height, in each horizontal direction; reported once per pair.
- **accessible** (AD-04, project rule): nothing is above the unit and at least one way out
  holds no unit at all. Nothing above also means it is never under a heavy load.
- **toxic for food** (ADR 7.5.4): class or any label 6.1 or 6.2, or class 9 with UN 2212, 2315,
  2590, 3151, 3152 or 3245, also in limited or excepted quantities. **Food-like**: food, animal
  feed, pharmaceuticals and undeclared contents, without dangerous-goods data.
- **temperature band**: the band a body or compartment keeps on the trip lies within the
  unit's range, bounds inclusive; with compartments, the unit lies wholly inside exactly one.

## Physics and formulas

Formulas are documented here with their source and requirement ID when they are implemented,
for example the simplified McKee formula for the box compression strength of corrugated
cardboard (§4.2) and the securing forces of EN 12195-1 (§5.3). The cited standards are paid
documents. Values taken from secondary sources are flagged unverified (risk R1) and become
verified only after a comparison with the official text. For EN 12195-1 the sources are the
European Commission's European Best Practice Guidelines on Cargo Securing (2014) and the CTU
Code, the more conservative value winning, until the owner buys the standard
([ADR-0075](adr/0075-en-12195-1-source.md)).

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
