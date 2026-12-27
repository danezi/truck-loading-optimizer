---
status: accepted
date: 2026-12-27
---

# 0057 Multi-vehicle split: whole stop and group blocks assigned vehicle by vehicle with the single-vehicle engine, splitting only as a last resort

## Context and Problem Statement

Plan step P2.26 implements CA-03 (should): "split the load over several vehicles, minimising
their number", and extends CA-02 (recommend vehicles from the available fleet). The
specification (section on algorithms) asks for "assignment of orders to vehicles (minimise the
number or the cost), then loading of each vehicle". The acceptance criteria are: golden
multi-vehicle scenarios pass with zero validator errors, and the same input and seed give
byte-identical results. P2.27 then exposes the split through the API and a comparison screen, so
the engine interface must be easy to serialise.

What exists:

- `build_plan` (ADR-0018 to ADR-0021) plans one vehicle: every placement passes the engine's own
  checks, every unit left out carries a typed `UnplacedReason`, mandatory units left out add a
  `mandatory_not_loaded` error to the plan.
- Rental mode (ADR-0025) picks the smallest candidate that takes everything, and a two-trip
  alternative that plans a first trip and the units it left out (`_left_over`, which renumbers the
  units of the second list from `line/1`). It does not keep stops or groups together.
- A load list groups lines by stop and by a free `group` (customer or room, LI-04). Stops are
  numbered in delivery order; the delivery-order rule applies inside one vehicle.
- The engine may not import the validator (ADR-0004); the service and the golden harness re-check
  every plan.

Questions: how are units assigned to vehicles? What is kept together? What decides the order
of vehicles, and when may a stop or group be split? How are units identified across the per-vehicle
lists? What is reported for units no vehicle takes?

## Decision Drivers

- Safety first (CLAUDE.md section 2): every vehicle plan is a normal `build_plan` result with no
  unit left out, so the validator checks it like any single-vehicle plan. No new safety rule and no
  second placement logic in the split.
- Determinism (ADR-0005): no randomness besides the injected seed, every ordering has an
  identifier as last tie-breaker, no dictionary or set iteration order matters.
- Explainability (principle 4): every unit is either in exactly one vehicle plan or reported
  unassigned with a reason; every split of a stop or group is flagged.
- Operational sense (LI-04): a stop or a customer delivered by two trucks costs a second stop; keep
  them together unless impossible.
- One pull request: a few hundred lines, reuse `build_plan` unchanged, no change of the domain
  models.

## Considered Options

- **A.** Sequential greedy with the single-vehicle engine: open vehicles one after the other in
  objective order, plan the remaining units with `build_plan`, keep only whole blocks
  (stop and group) the plan placed, rebuild until the plan places all it holds, then move on;
  split a block only in a second pass when no vehicle took it whole; finish with a downsizing
  pass.
- **B.** Scalar bin packing first (first-fit decreasing on volume and payload per block), then one
  `build_plan` per vehicle, with a repair loop for the units a plan leaves out.
- **C.** Joint optimisation: one search (ALNS, ADR-0021) whose moves also exchange units between
  vehicles.
- **D.** Generalise the rental two-trip logic to n trips of one vehicle type.

### Pros and cons of the rejected options

- **B.** Good, because the assignment is instant. Bad, because volume and mass say little about
  geometry, stacking, axle loads or ADR separation (ADR-0025 rejected the same shortcut); the
  repair loop needed for every left-out unit is option A anyway, with a worse starting point.
- **C.** Good, because it can find splits A misses. Bad, because it is a new engine, much slower
  (each evaluation plans several vehicles), and too large for one step. Kept as a later
  improvement behind the same interface.
- **D.** Good, because it exists. Bad, because it handles one vehicle type, no costs, no counts,
  no blocks, and renumbers units without a mapping.

## Decision Outcome

Chosen option: "A. Sequential greedy with the single-vehicle engine", because every plan it
returns is an ordinary `build_plan` result (no new safety logic), it keeps stops and groups
together by construction, it is deterministic and it fits one step. A joint search (C) can
replace the assignment later without changing the result types.

### Interface (module `tlo_engine.fleet`, exported from `tlo_engine`)

- `FleetVehicle` (frozen dataclass): `id: str`, `vehicle: Vehicle`, `tractor: Tractor | None =
  None`, `cost: float | None = None` (cost of using one vehicle once, in the client's currency,
  finite and at least 0), `count: int = 1` (vehicles of this kind available, at least 1).
- `FleetObjective` (StrEnum): `vehicle_count`, `cost`.
- `KeepTogether` (StrEnum): `stop_and_group` (default), `stop`, `line`.
- `split_load(load_list, fleet, rules, compatibility, adr, *, seed, parameters=EngineParameters(),
  objective=None, keep_together=KeepTogether.STOP_AND_GROUP, clock=None) -> FleetSplit`.
- `FleetSplit` (frozen dataclass): `objective: FleetObjective`, `keep_together: KeepTogether`,
  `loads: tuple[VehicleLoad, ...]` (in the order vehicles were opened), `total_cost: float | None`,
  `unassigned: tuple[Unassigned, ...]` (in list order), `splits: tuple[BlockSplit, ...]`, and the
  properties `vehicle_count` and `complete` (no mandatory unit unassigned).
- `VehicleLoad`: `vehicle_id: str` (instance identifier `"<fleet id>#<k>"`, k from 1),
  `fleet_id: str`, `plan: LoadPlan`, `source_unit_ids: tuple[str, ...]` (aligned with
  `plan.load_list.expand()`: the identifier of each plan unit in the original list), `cost: float
  | None`, `fill_rate: float`.
- `Unassigned`: `unit_id: str` (original identifier), `reason: UnassignedReason`
  (`fleet_exhausted`, `refused_by_every_vehicle`, `left_out_of_its_block_vehicle`,
  `optional_only`),
  `engine_reason: UnplacedReason | None` (the reason of the last plan that refused it),
  `detail: str | None`.
- `BlockSplit`: `stop_id: str | None`, `group: str | None`, `line_id: str | None` (the block key),
  `vehicle_ids: tuple[str, ...]`.

Errors (`ValueError`): an empty fleet, duplicate fleet identifiers, `objective=cost` with a fleet
entry without a cost, some but not all entries with a cost, more than `MAX_FLEET_VEHICLES` (100)
vehicle instances in total, a time budget without a clock (as `build_plan`).

### Rules

1. **Objective.** `None` means `cost` when every entry has a cost, else `vehicle_count`; the
   chosen objective is in the result. A partial cost list is refused, never guessed.
2. **Vehicle order.** Instances are expanded per entry (`id#1 ... id#count`). `vehicle_count`:
   largest first (cargo volume, then payload, descending), then fleet id, then k. `cost`: cost per
   cargo volume ascending, then cost ascending, then fleet id, then k.
3. **Blocks.** Units are grouped by key: `stop_and_group` uses `(stop_id, group)` when either is
   set, else the line; `stop` uses `stop_id` when set, else the line; `line` uses the line. Blocks
   are ordered by total bounding-box volume descending, then upper mass descending, then the index
   of their first unit in the list (first-fit decreasing). A block is "whole" in a vehicle when all
   its non-optional units are placed there.
4. **Optional units never open a vehicle.** A vehicle is opened only for a block with at least one
   mandatory or desired unit. Optional units travel only with their block; those the block's
   vehicle left out are reported `left_out_of_its_block_vehicle` with the engine reason.
5. **Pass 1, whole blocks.** For each vehicle instance in order, while blocks remain:
   (a) plan all remaining units; (b) keep the blocks that are whole in that plan; (c) rebuild the
   kept units alone and repeat (b) and (c) until the plan places every unit it holds (a fixpoint:
   the set only shrinks, so it ends); (d) when nothing is kept, try each remaining block alone, in
   block order, after a volume and payload pre-check, and keep the first one placed whole;
   (e) top up: try adding each remaining block, in block order, after the same pre-check on the
   remaining capacity, and keep it when the rebuilt plan still places everything. A vehicle that
   keeps nothing stays unused; later instances of the same fleet entry are skipped while the
   remaining units are unchanged (the same input gives the same refusal).
6. **Pass 2, split as a last resort.** When blocks remain after pass 1 and unused instances are
   left, the same loop runs on them with splitting allowed: in an empty vehicle, the first block in
   block order with any unit placed alone is cut to the units placed (rebuilt to the fixpoint) and
   recorded in `splits`, with every vehicle that carries part of it. Pass 2 never adds units to a
   vehicle used in pass 1.
6a. **Pass 3, the room left.** Only when mandatory or desired units are still left after pass 2
   (every vehicle used, or none of the unused ones takes anything), each used vehicle in opening
   order takes the parts of the remaining blocks that its rebuilt plan loads while still loading
   everything it held. Without a pre-check: a part may fit where the whole block does not. A
   block cut this way is in `splits`. Loading more of the list is worth more than keeping a block
   together: the keep-together rule is a preference (LI-04), the number of units loaded is not.
7. **Downsizing.** For each used vehicle in opening order, try the unused instances of other
   entries that are cheaper (`cost`) or smaller (`vehicle_count`: volume, payload, id), cheapest or
   smallest first, after the pre-check; take the first whose plan places all the units the vehicle
   carries. The vehicle count never grows.
8. **Unassigned units.** After all passes: `fleet_exhausted` when every instance is used,
   `refused_by_every_vehicle` otherwise, and `optional_only` for an optional unit while vehicles
   are left (optional units never open a vehicle, SA-06); the engine reason comes from the last
   plan that left the unit out. Optional units of a block are reported
   `left_out_of_its_block_vehicle` only once no mandatory or desired unit of the block is left
   to place.
9. **Per-vehicle lists and identifiers.** A vehicle's list is the original list with the same name,
   all its stops and the same lines with reduced quantities (lines with none dropped), so unit
   identifiers are renumbered from `line/1`. `source_unit_ids` maps them back: the k-th unit of a
   line in the vehicle list is the k-th, in list order, of that line's original units assigned to
   the vehicle. Dismantling (LI-05) is out of scope: units are expanded assembled, as `build_plan`
   does.
10. **Plans.** Every call uses `build_plan` with the same `seed`, `parameters` and `clock`, and the
    name `"<list name> - <vehicle id>"`. Every `VehicleLoad.plan` has no unplaced unit, so it never
    carries `mandatory_not_loaded`. The engine does not validate: the caller re-checks every plan
    with the validator and never shows a split with a refused plan (ADR-0004, ADR-0030).
11. **Determinism.** No sets or dictionaries are iterated for ordering; every sort ends on an
    identifier; costs and fill rates are summed with `math.fsum`. Without a time budget, the same
    input and seed give byte-identical plans (`model_dump_json`).

### Consequences

- Good, because the safety of every vehicle plan rests on the existing engine and is re-checked
  by the existing validator: no new rule, no new check.
- Good, because stops and groups stay in one vehicle unless no vehicle can take them whole, and
  every exception is reported.
- Good, because ADR separation, temperature and axle limits split goods naturally: units a plan
  refuses go to the next vehicle.
- Bad, because the greedy split can use more vehicles than an optimal one (the order of vehicles
  and blocks decides), and pass 2 does not fill the room left in pass 1 vehicles. Mitigated by the
  top-up and downsizing steps; a joint search can replace it later.
- Bad, because a split costs many `build_plan` calls (about vehicles times (3 + blocks) in the
  worst case); the API runs it as a background job (ADR-0030) and P2.27 must not promise the
  single-plan response time (OP-01).
- Neutral: a stop split over two vehicles is delivered by both; delivery order is checked inside
  each vehicle only, as before.

### Confirmation

- Property tests (hypothesis, `@pytest.mark.req("CA-03")`): the loads and the unassigned units
  partition the expanded units (each original unit exactly once); every load's plan has no
  unplaced unit; no block appears in two vehicles unless it is in `splits`; no vehicle carries
  only optional units; instances used per entry never exceed its count; the same input and seed
  give byte-identical results (JSON of every plan and of the result).
- Unit tests: objective inference and the refused partial cost list; vehicle order for both
  objectives; the downsizing pass; ADR-incompatible goods ending in two vehicles; a block larger
  than any vehicle split and flagged; `fleet_exhausted` and `refused_by_every_vehicle`.
- Golden scenarios in `tests/scenarios/fleet/` with their own `expected.json`, replayed by
  `tools/scenarios/golden.py`: every vehicle plan has no validator error; the harness checks on
  its own (not with engine code) that every unit is in exactly one vehicle or unassigned and that
  no vehicle is used twice; a new violation code, more vehicles, a higher total cost, fewer placed
  units, more mandatory unassigned units or more blocks cut fail the build.

## More Information

Requirements CA-03, CA-02, LI-04, SA-06, OP-05. Builds on ADR-0004, ADR-0005, ADR-0018,
ADR-0019, ADR-0025 and ADR-0030. Module `tlo_engine.fleet`; P2.27 adds the API route and the
comparison screen. To be reviewed with the domain-expert agent (keeping stops and customers
together, optional units, split policy). Decision support, not certification (AR-07).
