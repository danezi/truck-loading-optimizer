"""Split a load over several vehicles of a fleet (plan step P2.26; CA-03, CA-02; ADR-0057).

The split reuses the single-vehicle engine: vehicles are opened one after the other, each is
planned with :func:`~tlo_engine.construct.build_plan`, and only whole blocks (the units of one
stop and group, LI-04) are kept, so that a stop or a customer is delivered by one vehicle. A
block is cut over several vehicles only when no vehicle takes it whole; every block carried by
more than one vehicle is listed in :attr:`FleetSplit.splits`, and a block loaded in part has its
other units in :attr:`FleetSplit.unassigned`. Every vehicle plan is an ordinary ``build_plan``
result that loads all of its units, so the validator re-checks it like any other plan
(ADR-0004); this module adds no safety rule.

Rules in short (ADR-0057):

- **Objective:** fewest vehicles, or lowest cost when every fleet entry has a cost (a partial
  cost list is refused, never guessed).
- **Vehicle order:** largest first for the vehicle count; lowest cost per cargo volume first for
  the cost. Every ordering ends on an identifier (OP-05).
- **Priority (SA-06):** mandatory blocks are placed before desired ones, and only a block of the
  highest priority still to place may open a vehicle. Optional units never open a vehicle: they
  fill the room left in vehicles opened for mandatory or desired units, at the end.
- **Identifiers:** a vehicle's own load list numbers its units from ``line/1``;
  :attr:`VehicleLoad.source_unit_ids` maps every unit back to the original list.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import fsum, isfinite
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.load_list import ExpandedUnit, LoadList, Priority
from tlo_domain.plan import LoadPlan, UnplacedReason
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Tractor, Vehicle

from tlo_engine.construct import EngineParameters, build_plan

__all__ = [
    "MAX_FLEET_VEHICLES",
    "MAX_PLANS",
    "BlockSplit",
    "FleetObjective",
    "FleetSplit",
    "FleetVehicle",
    "KeepTogether",
    "Unassigned",
    "UnassignedReason",
    "VehicleLoad",
    "split_load",
]

#: Largest number of vehicles (all counts together) one split may consider: every vehicle costs
#: several engine runs, so the bound keeps a request's computing time in check.
MAX_FLEET_VEHICLES: Final = 100

#: Largest number of single-vehicle plans one split may build. When it is reached, the split
#: stops where it is and says so (:attr:`FleetSplit.budget_reached`); with a time budget in the
#: engine parameters, each plan gets that budget, so a split may take up to this many times it.
MAX_PLANS: Final = 2000

#: Fleet identifiers: letters, digits, ``.``, ``_`` and ``-`` (no ``#``, which separates the
#: number of the vehicle), at most 64 characters.
_FLEET_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")

#: Longest plan name (the domain's label length).
_NAME_LENGTH: Final = 120


class FleetObjective(StrEnum):
    """What the split minimises first (CA-03)."""

    VEHICLE_COUNT = "vehicle_count"
    COST = "cost"


class KeepTogether(StrEnum):
    """Which units must travel in one vehicle when possible (LI-04)."""

    STOP_AND_GROUP = "stop_and_group"
    STOP = "stop"
    LINE = "line"


class UnassignedReason(StrEnum):
    """Why a unit is in no vehicle (OP-06).

    ``fleet_exhausted``: every vehicle is used; ``refused_by_every_vehicle``: vehicles are left
    but none takes it; ``left_out_of_its_block_vehicle``: an optional unit the vehicles carrying
    its block had no room for; ``optional_only``: an optional unit of a block nobody carries
    (optional units never open a vehicle, SA-06); ``budget_reached``: the split stopped at
    :data:`MAX_PLANS` before trying it everywhere.
    """

    FLEET_EXHAUSTED = "fleet_exhausted"
    REFUSED_BY_EVERY_VEHICLE = "refused_by_every_vehicle"
    LEFT_OUT_OF_ITS_BLOCK_VEHICLE = "left_out_of_its_block_vehicle"
    OPTIONAL_ONLY = "optional_only"
    BUDGET_REACHED = "budget_reached"


@dataclass(frozen=True)
class FleetVehicle:
    """A kind of vehicle of the fleet.

    Attributes:
        id: Fleet identifier, unique in the fleet: letters, digits, ``.``, ``_`` and ``-``, at
            most 64 characters.
        vehicle: The complete vehicle (with its supports, so that axle loads are checked).
        tractor: The tractor, for a semi-trailer.
        cost: Cost of using one such vehicle once, in the client's currency (finite, at least
            0), or ``None`` when unknown.
        count: How many such vehicles are available (at least 1).

    Raises:
        ValueError: For an invalid identifier, a count below 1 or an invalid cost.
    """

    id: str
    vehicle: Vehicle
    tractor: Tractor | None = None
    cost: float | None = None
    count: int = 1

    def __post_init__(self) -> None:
        """Check the identifier, the count and the cost at the boundary."""
        if not _FLEET_ID.fullmatch(self.id):
            raise ValueError(f"fleet vehicle identifier {self.id!r}: use 1 to 64 letters, digits,"
                             " '.', '_' or '-'")  # fmt: skip
        if self.count < 1:
            raise ValueError(f"fleet vehicle {self.id}: count must be at least 1")
        if self.cost is not None and (not isfinite(self.cost) or self.cost < 0):
            raise ValueError(f"fleet vehicle {self.id}: cost must be finite and not negative")


@dataclass(frozen=True)
class VehicleLoad:
    """One vehicle of the split and its plan.

    Attributes:
        vehicle_id: The vehicle: ``"<fleet id>#<k>"``, k counted from 1.
        fleet_id: The fleet entry.
        plan: Its plan; it loads every unit of its own list (no unit unplaced).
        source_unit_ids: The identifier in the original list of each unit of the plan's list,
            in ``plan.load_list.expand()`` order.
        cost: The cost of the fleet entry, if known.
        fill_rate: Loaded volume over cargo volume (0 to 1).
    """

    vehicle_id: str
    fleet_id: str
    plan: LoadPlan
    source_unit_ids: tuple[str, ...]
    cost: float | None
    fill_rate: float


@dataclass(frozen=True)
class Unassigned:
    """A unit no vehicle carries (OP-06).

    Attributes:
        unit_id: Its identifier in the original list.
        reason: Why no vehicle carries it.
        engine_reason: The reason of the last plan that left it out, if a plan did.
        detail: More detail from that plan, if any.
    """

    unit_id: str
    reason: UnassignedReason
    engine_reason: UnplacedReason | None
    detail: str | None


@dataclass(frozen=True)
class BlockSplit:
    """A block (stop and group, stop or line) carried by more than one vehicle (LI-04).

    Attributes:
        stop_id: The stop of the block, if any.
        group: The group of the block, if any.
        line_id: The line, for a block of one line.
        vehicle_ids: The vehicles carrying part of it, in opening order.
    """

    stop_id: str | None
    group: str | None
    line_id: str | None
    vehicle_ids: tuple[str, ...]


@dataclass(frozen=True)
class FleetSplit:
    """The split of a load over a fleet (CA-03).

    The vehicle plans are valid on their own even when mandatory units are unassigned: a caller
    shows the split as complete only when :attr:`complete` holds and every plan passes the
    validator (ADR-0057).

    Attributes:
        objective: The objective used.
        keep_together: What was kept together.
        loads: The vehicles used, in opening order.
        total_cost: The sum of the costs of the vehicles used, for the cost objective.
        unassigned: The units in no vehicle, in list order.
        splits: The blocks carried by more than one vehicle.
        mandatory_unassigned: How many mandatory units are in no vehicle.
        budget_reached: True if the split stopped at :data:`MAX_PLANS` plans.
    """

    objective: FleetObjective
    keep_together: KeepTogether
    loads: tuple[VehicleLoad, ...]
    total_cost: float | None
    unassigned: tuple[Unassigned, ...]
    splits: tuple[BlockSplit, ...]
    mandatory_unassigned: int
    budget_reached: bool

    @property
    def vehicle_count(self) -> int:
        """How many vehicles the split uses."""
        return len(self.loads)

    @property
    def complete(self) -> bool:
        """True if every mandatory unit is in a vehicle (SA-06)."""
        return self.mandatory_unassigned == 0


@dataclass(frozen=True)
class _Instance:
    """One physical vehicle: a fleet entry and its number."""

    entry: FleetVehicle
    number: int

    @property
    def id(self) -> str:
        return f"{self.entry.id}#{self.number}"


@dataclass(frozen=True)
class _Built:
    """A plan of some units in one vehicle, with the original identifiers."""

    plan: LoadPlan
    source: tuple[str, ...]
    placed: frozenset[str]

    @property
    def complete(self) -> bool:
        return not self.plan.unplaced


class _BudgetReachedError(Exception):
    """Raised inside the split when :data:`MAX_PLANS` plans were built or its time ran out."""


BlockKey = tuple[str | None, str | None, str | None]

#: Rank of a priority: mandatory first (SA-06).
_RANK: Final = {Priority.MANDATORY: 0, Priority.DESIRED: 1, Priority.OPTIONAL: 2}


def _key(unit: ExpandedUnit, keep: KeepTogether) -> BlockKey:
    """The block of a unit: (stop, group, line), with the line only when nothing else groups."""
    if keep is KeepTogether.STOP_AND_GROUP and (unit.stop_id or unit.group):
        return (unit.stop_id, unit.group, None)
    if keep is KeepTogether.STOP and unit.stop_id:
        return (unit.stop_id, None, None)
    return (None, None, unit.line_id)


def _volume_cm3(units: Iterable[ExpandedUnit]) -> float:
    return fsum(u.article.bounding_box().volume_cm3 for u in units)


def _upper_mass_kg(units: Iterable[ExpandedUnit]) -> float:
    # The upper end of the mass band, as the rental check does (conservative, DM-03).
    return fsum(u.article.mass_band_kg[1] for u in units)


def _fill_rate(plan: LoadPlan) -> float:
    loaded = fsum(plan.placed_box(p).size.volume_cm3 for p in plan.placements)
    return loaded / plan.vehicle.interior.volume_cm3


def _vehicle_order(instances: list[_Instance], objective: FleetObjective) -> list[_Instance]:
    def size(i: _Instance) -> tuple[float, float]:
        return (i.entry.vehicle.interior.volume_cm3, i.entry.vehicle.weights.payload_kg)

    if objective is FleetObjective.COST:
        return sorted(instances, key=lambda i: (
            (i.entry.cost or 0.0) / i.entry.vehicle.interior.volume_cm3, i.entry.cost or 0.0,
            i.entry.id, i.number))  # fmt: skip
    return sorted(instances, key=lambda i: (-size(i)[0], -size(i)[1], i.entry.id, i.number))


def _plan_name(list_name: str, vehicle_id: str) -> str:
    """``"<list> - <vehicle>"``, the list name shortened to fit the label length."""
    suffix = f" - {vehicle_id}"
    return list_name[: _NAME_LENGTH - len(suffix)].rstrip() + suffix


class _Splitter:
    """The state of one split: units, blocks, vehicles and the plans built so far."""

    def __init__(self, load_list: LoadList, rules: RuleSet, compatibility: CompatibilityData,
                 adr: AdrTables, seed: int, parameters: EngineParameters,
                 clock: Callable[[], float] | None, keep: KeepTogether,
                 deadline: float | None = None) -> None:  # fmt: skip
        self.load_list = load_list
        # Clock reading after which no further plan is built (whole-split time limit).
        self.deadline = deadline
        self.rules, self.compatibility, self.adr = rules, compatibility, adr
        self.seed, self.parameters, self.clock = seed, parameters, clock
        self.units = load_list.expand()
        self.by_id = {u.id: u for u in self.units}
        self.order = {u.id: i for i, u in enumerate(self.units)}
        keys: dict[BlockKey, list[str]] = {}
        for unit in self.units:
            keys.setdefault(_key(unit, keep), []).append(unit.id)
        self.block_of = {uid: k for k, ids in keys.items() for uid in ids}

        # Highest priority first (SA-06), then first-fit decreasing: largest blocks first,
        # ties by the list position (OP-05).
        def rank(k: BlockKey) -> tuple[int, float, float, int]:
            members = [self.by_id[u] for u in keys[k]]
            return (min(_RANK[u.priority] for u in members), -_volume_cm3(members),
                    -_upper_mass_kg(members), self.order[keys[k][0]])  # fmt: skip

        self.block_order = {k: n for n, k in enumerate(sorted(keys, key=rank))}
        # Optional units wait for the end: they only fill room in vehicles already used.
        self.remaining: set[str] = {u.id for u in self.units if not self.optional(u.id)}
        self.optional_left: set[str] = {u.id for u in self.units if self.optional(u.id)}
        self.last_reason: dict[str, tuple[UnplacedReason, str | None]] = {}
        self.plans = 0

    # -- helpers -------------------------------------------------------------------------------

    def optional(self, uid: str) -> bool:
        return self.by_id[uid].priority is Priority.OPTIONAL

    def sorted_ids(self, ids: Iterable[str]) -> list[str]:
        return sorted(ids, key=self.order.__getitem__)

    def blocks(self, ids: Iterable[str]) -> list[list[str]]:
        """The units grouped by block, blocks in priority and first-fit-decreasing order."""
        grouped: dict[BlockKey, list[str]] = {}
        for uid in self.sorted_ids(ids):
            grouped.setdefault(self.block_of[uid], []).append(uid)
        return [grouped[k] for k in sorted(grouped, key=self.block_order.__getitem__)]

    def top_rank(self) -> int | None:
        """The highest priority among the units still to place, or ``None``."""
        return min((_RANK[self.by_id[u].priority] for u in self.remaining), default=None)

    def opens(self, ids: Iterable[str]) -> bool:
        """True if the units may open a vehicle: one has the highest priority left (SA-06)."""
        top = self.top_rank()
        return top is not None and any(_RANK[self.by_id[u].priority] == top for u in ids)

    def fits_roughly(self, ids: Iterable[str], vehicle: Vehicle) -> bool:
        """Volume and payload pre-check: no plan is needed when even these fail."""
        units = [self.by_id[u] for u in ids]
        return (_volume_cm3(units) <= vehicle.interior.volume_cm3
                and _upper_mass_kg(units) <= vehicle.weights.payload_kg)  # fmt: skip

    def sub_list(self, ids: Iterable[str]) -> tuple[LoadList, tuple[str, ...]]:
        """The original list reduced to some units, and the original id of each unit of it.

        ``expand`` numbers a line's units ``line/1 ...`` in order, line by line, so the k-th unit
        of a line in the reduced list is the k-th chosen unit of that line in list order.
        """
        chosen = set(ids)
        per_line: dict[str, list[str]] = {}
        for unit in self.units:
            if unit.id in chosen:
                per_line.setdefault(unit.line_id, []).append(unit.id)
        lines = [dict(line.model_copy(update={"quantity": len(per_line[line.id])}))
                 for line in self.load_list.lines if line.id in per_line]  # fmt: skip
        data = {"name": self.load_list.name, "stops": self.load_list.stops, "lines": lines,
                "currency": self.load_list.currency,
                "loading_openings": self.load_list.loading_openings,
                "fork_side_reach_cm": self.load_list.fork_side_reach_cm}  # fmt: skip
        reduced = LoadList.model_validate(data)
        source = tuple(uid for line in self.load_list.lines for uid in per_line.get(line.id, ()))
        return reduced, source

    def build(self, instance: _Instance, ids: Iterable[str]) -> _Built:
        """Plan some units in one vehicle and record why each unit left out was refused.

        Raises:
            _BudgetReachedError: When :data:`MAX_PLANS` plans were already built.
        """
        if self.plans >= MAX_PLANS:
            raise _BudgetReachedError
        if self.deadline is not None and self.clock is not None and self.clock() >= self.deadline:
            raise _BudgetReachedError
        self.plans += 1
        reduced, source = self.sub_list(ids)
        plan = build_plan(reduced, instance.entry.vehicle, self.rules, self.compatibility,
                          self.adr, seed=self.seed, tractor=instance.entry.tractor,
                          parameters=self.parameters, clock=self.clock,
                          name=_plan_name(self.load_list.name, instance.id))  # fmt: skip
        to_source = dict(zip((u.id for u in reduced.expand()), source, strict=True))
        placed = frozenset(to_source[p.unit_id] for p in plan.placements)
        for uid in placed:
            self.last_reason.pop(uid, None)  # a later refusal elsewhere is the one to report
        for left in plan.unplaced:
            self.last_reason[to_source[left.unit_id]] = (left.reason, left.detail)
        return _Built(plan, source, placed)

    def settle(self, instance: _Instance, ids: Iterable[str], *, whole: bool) -> _Built | None:
        """Plan units and shrink them until the plan loads all it holds (a fixpoint).

        With ``whole``, only blocks whose units are all placed are kept; without it, every
        placed unit is kept. Returns ``None`` when nothing that may open a vehicle is left. The
        set only shrinks, so the loop ends.
        """
        current = set(ids)
        while current:
            built = self.build(instance, current)
            if built.complete:
                return built if self.opens(current) else None
            kept: set[str] = set()
            for block in self.blocks(current):
                if not whole or all(u in built.placed for u in block):
                    kept.update(u for u in block if u in built.placed)
            if not self.opens(kept):
                return None
            current = kept
        return None

    def add(self, instance: _Instance, built: _Built, block: list[str], *, whole: bool
            ) -> _Built | None:  # fmt: skip
        """The vehicle's plan with (part of) a block added, or ``None`` if it cannot be.

        Everything the vehicle held must stay placed; with ``whole``, the whole block too.
        """
        held = set(built.placed)
        trial = self.build(instance, held | set(block))
        gained = {u for u in block if u in trial.placed}
        if not held <= trial.placed or not gained or (whole and len(gained) != len(block)):
            return None
        if not trial.complete:
            trial = self.build(instance, held | gained)
            if not trial.complete:
                return None
        return trial

    def top_up(self, instance: _Instance, built: _Built) -> _Built:
        """Add the remaining whole blocks that still fit, in block order."""
        for block in self.blocks(self.remaining - built.placed):
            if self.fits_roughly(set(built.placed) | set(block), instance.entry.vehicle):
                built = self.add(instance, built, block, whole=True) or built
        return built

    def squeeze(self, instance: _Instance, built: _Built, ids: Iterable[str]) -> _Built:
        """Add parts of the blocks of ``ids`` to a used vehicle's free room (pass 3, optional).

        No pre-check: the whole block may not fit, a part of it may.
        """
        for block in self.blocks(set(ids) - built.placed):
            built = self.add(instance, built, block, whole=False) or built
        return built

    def fill(self, instance: _Instance, *, split: bool) -> _Built | None:
        """The units one empty vehicle takes, whole blocks first, or ``None``."""
        vehicle = instance.entry.vehicle
        built = self.settle(instance, self.remaining, whole=True)
        if built is None:
            for block in self.blocks(self.remaining):
                if self.opens(block) and self.fits_roughly(block, vehicle):
                    built = self.settle(instance, block, whole=True)
                    if built is not None:
                        break
        if built is None and split:
            # Last resort (ADR-0057 pass 2): cut the first block that loads in part.
            for block in self.blocks(self.remaining):
                if self.opens(block):
                    built = self.settle(instance, block, whole=False)
                    if built is not None:
                        break
        return None if built is None else self.top_up(instance, built)


def _check(fleet: Sequence[FleetVehicle], objective: FleetObjective | None,
           parameters: EngineParameters, clock: Callable[[], float] | None
           ) -> FleetObjective:  # fmt: skip
    if not fleet:
        raise ValueError("the fleet is empty")
    ids = [v.id for v in fleet]
    if len(set(ids)) != len(ids):
        raise ValueError("fleet identifiers must be unique")
    if sum(v.count for v in fleet) > MAX_FLEET_VEHICLES:
        raise ValueError(f"at most {MAX_FLEET_VEHICLES} vehicles may be considered")
    if parameters.time_budget_s is not None and clock is None:
        raise ValueError("a time budget needs a clock")
    costed = [v.cost is not None for v in fleet]
    if any(costed) and not all(costed):
        raise ValueError("give a cost for every fleet vehicle or for none")
    if objective is FleetObjective.COST and not all(costed):
        raise ValueError("the cost objective needs a cost for every fleet vehicle")
    if objective is not None:
        return objective
    return FleetObjective.COST if all(costed) else FleetObjective.VEHICLE_COUNT


def split_load(
    load_list: LoadList,
    fleet: Sequence[FleetVehicle],
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    seed: int,
    parameters: EngineParameters | None = None,
    objective: FleetObjective | None = None,
    keep_together: KeepTogether = KeepTogether.STOP_AND_GROUP,
    clock: Callable[[], float] | None = None,
    time_limit_s: float | None = None,
) -> FleetSplit:
    """Split a load over the vehicles of a fleet, using as few (or as cheap) as it can (CA-03).

    Pass 1 opens the vehicles in objective order and keeps only whole blocks; pass 2 lets the
    unused vehicles cut a block no vehicle took whole; pass 3, only when mandatory or desired
    units are still left, puts parts of the remaining blocks into the room the used vehicles
    left. Then each load moves to a smaller or cheaper unused vehicle that still takes it all,
    and last the optional units fill the room left (ADR-0057).

    Args:
        load_list: What to load.
        fleet: The vehicles available.
        rules: Rule set for the plans.
        compatibility: Compatibility data.
        adr: ADR tables.
        seed: Seed of every plan (OP-05).
        parameters: Engine parameters of every plan (defaults when ``None``).
        objective: ``None`` chooses the cost when every entry has one, else the vehicle count.
        keep_together: What to keep in one vehicle when possible (LI-04).
        clock: Seconds from a fixed origin, needed only with a time budget or a time limit
            (no hidden I/O).
        time_limit_s: Longest time of the whole split (s), checked before each plan is built;
            when it runs out the split stops as at :data:`MAX_PLANS` (``budget_reached``). A
            split stopped by time depends on the machine: it is not reproducible (OP-05).

    Returns:
        The vehicles used with their plans (each loads every unit of its list; the caller
        re-checks them with the validator), the units in no vehicle and the blocks cut.

    Raises:
        ValueError: For an empty fleet, duplicate identifiers, a partial cost list or the cost
            objective without costs, more than :data:`MAX_FLEET_VEHICLES` vehicles, a time
            budget or time limit without a clock, or a time limit not above 0.

    Example:
        >>> # see packages/engine/tests/test_fleet.py
    """
    settings = parameters or EngineParameters()
    chosen = _check(fleet, objective, settings, clock)
    deadline = None
    if time_limit_s is not None:
        if clock is None:
            raise ValueError("a time limit needs a clock")
        if not time_limit_s > 0:
            raise ValueError("the time limit must be above 0")
        deadline = clock() + time_limit_s
    state = _Splitter(load_list, rules, compatibility, adr, seed, settings, clock,
                      keep_together, deadline)  # fmt: skip
    instances = _vehicle_order([_Instance(v, k) for v in fleet for k in range(1, v.count + 1)],
                               chosen)  # fmt: skip
    used: dict[str, tuple[_Instance, _Built]] = {}
    opened: list[str] = []
    budget_reached = False
    try:
        _assign(state, instances, used, opened)
        _downsize(state, instances, used, opened, chosen)
        _add_optional(state, used, opened)
    except _BudgetReachedError:
        budget_reached = True  # reported in the result; every vehicle kept so far is complete
    return _result(state, instances, used, opened, chosen, keep_together, budget_reached)


def _assign(state: _Splitter, instances: list[_Instance],
            used: dict[str, tuple[_Instance, _Built]], opened: list[str]) -> None:  # fmt: skip
    """Passes 1 to 3 over the mandatory and desired units."""
    for split in (False, True):
        refused: dict[str, frozenset[str]] = {}
        for instance in instances:
            if not state.remaining:
                return
            if instance.id in used or refused.get(instance.entry.id) == frozenset(state.remaining):
                continue  # the same vehicle with the same units refuses again (OP-05)
            built = state.fill(instance, split=split)
            if built is None:
                refused[instance.entry.id] = frozenset(state.remaining)
                continue
            state.remaining -= built.placed
            used[instance.id] = (instance, built)
            opened.append(instance.id)
    # Pass 3 (last resort): parts of the blocks left go into the room the vehicles left.
    for vehicle_id in opened:
        if not state.remaining:
            return
        instance, before = used[vehicle_id]
        after = state.squeeze(instance, before, state.remaining)
        state.remaining -= after.placed
        used[vehicle_id] = (instance, after)


def _downsize(state: _Splitter, instances: list[_Instance],
              used: dict[str, tuple[_Instance, _Built]], opened: list[str],
              objective: FleetObjective) -> None:  # fmt: skip
    """Move each load to a smaller (or cheaper) unused vehicle that still takes all of it."""

    def rank(i: _Instance) -> tuple[float, float, str, int]:
        if objective is FleetObjective.COST:
            return (i.entry.cost or 0.0, i.entry.vehicle.interior.volume_cm3, i.entry.id, i.number)
        return (i.entry.vehicle.interior.volume_cm3, i.entry.vehicle.weights.payload_kg,
                i.entry.id, i.number)  # fmt: skip

    for position, vehicle_id in enumerate(list(opened)):
        current, built = used[vehicle_id]
        smaller = sorted((i for i in instances
                          if i.id not in used and i.entry.id != current.entry.id
                          and rank(i)[:2] < rank(current)[:2]), key=rank)  # fmt: skip
        tried: set[str] = set()
        for instance in smaller:
            if instance.entry.id in tried or not state.fits_roughly(
                built.placed, instance.entry.vehicle
            ):
                continue
            tried.add(instance.entry.id)
            trial = state.build(instance, built.placed)
            if trial.complete:
                del used[vehicle_id]
                used[instance.id] = (instance, trial)
                opened[position] = instance.id
                break


def _add_optional(state: _Splitter, used: dict[str, tuple[_Instance, _Built]],
                  opened: list[str]) -> None:  # fmt: skip
    """Optional units fill the room left, their own block's vehicles first (SA-06, LI-04)."""
    for prefer_own in (True, False):
        for vehicle_id in opened:
            if not state.optional_left:
                return
            instance, before = used[vehicle_id]
            carried = {state.block_of[u] for u in before.placed}
            ids = {u for u in state.optional_left if (state.block_of[u] in carried) == prefer_own}
            after = state.squeeze(instance, before, ids)
            state.optional_left -= after.placed
            used[vehicle_id] = (instance, after)


def _result(state: _Splitter, instances: list[_Instance],
            used: dict[str, tuple[_Instance, _Built]], opened: list[str],
            objective: FleetObjective, keep: KeepTogether, budget_reached: bool
            ) -> FleetSplit:  # fmt: skip
    loads = tuple(VehicleLoad(vehicle_id=vid, fleet_id=used[vid][0].entry.id,
                              plan=used[vid][1].plan, source_unit_ids=used[vid][1].source,
                              cost=used[vid][0].entry.cost, fill_rate=_fill_rate(used[vid][1].plan))
                  for vid in opened)  # fmt: skip
    carriers: dict[BlockKey, list[str]] = {}
    for load in loads:
        for key in sorted({state.block_of[u] for u in load.source_unit_ids},
                          key=state.block_order.__getitem__):  # fmt: skip
            carriers.setdefault(key, []).append(load.vehicle_id)
    if budget_reached:
        general = UnassignedReason.BUDGET_REACHED
    elif len(used) == len(instances):
        general = UnassignedReason.FLEET_EXHAUSTED
    else:
        general = UnassignedReason.REFUSED_BY_EVERY_VEHICLE
    unassigned: list[Unassigned] = []
    for uid in state.sorted_ids(state.remaining | state.optional_left):
        reason = general
        if state.optional(uid) and not budget_reached:
            block = state.block_of[uid]
            if block in carriers:
                reason = UnassignedReason.LEFT_OUT_OF_ITS_BLOCK_VEHICLE
            elif all(state.optional(u) for u, k in state.block_of.items() if k == block):
                reason = UnassignedReason.OPTIONAL_ONLY
        engine_reason, detail = state.last_reason.get(uid, (None, None))
        unassigned.append(Unassigned(uid, reason, engine_reason, detail))
    splits = tuple(BlockSplit(k[0], k[1], k[2], tuple(v))
                   for k, v in sorted(carriers.items(), key=lambda kv: state.block_order[kv[0]])
                   if len(v) > 1)  # fmt: skip
    total = (fsum(load.cost or 0.0 for load in loads) if objective is FleetObjective.COST
             else None)  # fmt: skip
    missing = sum(1 for u in unassigned if state.by_id[u.unit_id].priority is Priority.MANDATORY)
    return FleetSplit(objective, keep, loads, total, tuple(unassigned), splits, missing,
                      budget_reached)  # fmt: skip
