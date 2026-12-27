"""Split a load over several vehicles of a fleet (plan step P2.26; CA-03, CA-02; ADR-0057).

The split reuses the single-vehicle engine: vehicles are opened one after the other, each is
planned with :func:`~tlo_engine.construct.build_plan`, and only whole blocks (the units of one
stop and group, LI-04) are kept, so that a stop or a customer is delivered by one vehicle. A
block is cut over several vehicles only when no vehicle takes it whole, and every cut is
reported. Every vehicle plan is an ordinary ``build_plan`` result that loads all of its units, so
the validator re-checks it like any other plan (ADR-0004); this module adds no safety rule.

Rules in short (ADR-0057):

- **Objective:** fewest vehicles, or lowest cost when every fleet entry has a cost (a partial
  cost list is refused, never guessed).
- **Vehicle order:** largest first for the vehicle count; lowest cost per cargo volume first for
  the cost. Every ordering ends on an identifier (OP-05).
- **Priority (SA-06):** optional units never open a vehicle; they travel only with their block,
  in room the mandatory and desired units left (``build_plan`` loads mandatory units first).
- **Identifiers:** a vehicle's own load list numbers its units from ``line/1``;
  :attr:`VehicleLoad.source_unit_ids` maps every unit back to the original list.
"""

from __future__ import annotations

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
    but none takes it; ``left_out_of_its_block_vehicle``: an optional unit the vehicle of its
    block had no room for; ``optional_only``: optional units never open a vehicle (SA-06).
    """

    FLEET_EXHAUSTED = "fleet_exhausted"
    REFUSED_BY_EVERY_VEHICLE = "refused_by_every_vehicle"
    LEFT_OUT_OF_ITS_BLOCK_VEHICLE = "left_out_of_its_block_vehicle"
    OPTIONAL_ONLY = "optional_only"


@dataclass(frozen=True)
class FleetVehicle:
    """A kind of vehicle of the fleet.

    Attributes:
        id: Fleet identifier, unique in the fleet.
        vehicle: The complete vehicle (with its supports, so that axle loads are checked).
        tractor: The tractor, for a semi-trailer.
        cost: Cost of using one such vehicle once, in the client's currency (finite, at least
            0), or ``None`` when unknown.
        count: How many such vehicles are available (at least 1).

    Raises:
        ValueError: For an empty identifier, a count below 1 or an invalid cost.
    """

    id: str
    vehicle: Vehicle
    tractor: Tractor | None = None
    cost: float | None = None
    count: int = 1

    def __post_init__(self) -> None:
        """Check the identifier, the count and the cost at the boundary."""
        if not self.id:
            raise ValueError("a fleet vehicle needs an identifier")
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
        engine_reason: The reason of the last plan that left it out, if one was tried.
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

    Attributes:
        objective: The objective used.
        keep_together: What was kept together.
        loads: The vehicles used, in opening order.
        total_cost: The sum of the costs of the vehicles used, for the cost objective.
        unassigned: The units in no vehicle, in list order.
        splits: The blocks carried by more than one vehicle.
    """

    objective: FleetObjective
    keep_together: KeepTogether
    loads: tuple[VehicleLoad, ...]
    total_cost: float | None
    unassigned: tuple[Unassigned, ...]
    splits: tuple[BlockSplit, ...]

    @property
    def vehicle_count(self) -> int:
        """How many vehicles the split uses."""
        return len(self.loads)

    def complete(self, load_list: LoadList) -> bool:
        """True if every mandatory unit of ``load_list`` is in a vehicle (SA-06)."""
        by_id = {u.id: u for u in load_list.expand()}
        return all(by_id[u.unit_id].priority is not Priority.MANDATORY for u in self.unassigned)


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


BlockKey = tuple[str | None, str | None, str | None]


def _key(unit: ExpandedUnit, keep: KeepTogether) -> BlockKey:
    """The block of a unit: (stop, group, line), with the line only when nothing else groups."""
    if keep is KeepTogether.STOP_AND_GROUP and (unit.stop_id or unit.group):
        return (unit.stop_id, unit.group, None)
    if keep is KeepTogether.STOP and unit.stop_id:
        return (unit.stop_id, None, None)
    return (None, None, unit.line_id)


def _volume(units: Iterable[ExpandedUnit]) -> float:
    return fsum(u.article.bounding_box().volume_cm3 for u in units)


def _mass(units: Iterable[ExpandedUnit]) -> float:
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


class _Splitter:
    """The state of one split: units, blocks, vehicles and the plans built so far."""

    def __init__(self, load_list: LoadList, rules: RuleSet, compatibility: CompatibilityData,
                 adr: AdrTables, seed: int, parameters: EngineParameters,
                 clock: Callable[[], float] | None, keep: KeepTogether) -> None:  # fmt: skip
        self.load_list = load_list
        self.rules, self.compatibility, self.adr = rules, compatibility, adr
        self.seed, self.parameters, self.clock = seed, parameters, clock
        self.units = load_list.expand()
        self.by_id = {u.id: u for u in self.units}
        self.order = {u.id: i for i, u in enumerate(self.units)}
        keys: dict[BlockKey, list[str]] = {}
        for unit in self.units:
            keys.setdefault(_key(unit, keep), []).append(unit.id)
        self.block_of = {uid: k for k, ids in keys.items() for uid in ids}
        # First-fit decreasing: largest blocks first, ties by the list position (OP-05).
        self.block_order = {k: n for n, k in enumerate(sorted(keys, key=lambda k: (
            -_volume(self.by_id[u] for u in keys[k]), -_mass(self.by_id[u] for u in keys[k]),
            self.order[keys[k][0]])))}  # fmt: skip
        self.remaining: set[str] = set(self.by_id)
        self.last_reason: dict[str, tuple[UnplacedReason, str | None]] = {}
        self.left_out: dict[str, Unassigned] = {}

    # -- helpers -------------------------------------------------------------------------------

    def sorted_ids(self, ids: Iterable[str]) -> list[str]:
        return sorted(ids, key=self.order.__getitem__)

    def blocks(self, ids: Iterable[str]) -> list[list[str]]:
        """The units grouped by block, blocks in first-fit-decreasing order."""
        grouped: dict[BlockKey, list[str]] = {}
        for uid in self.sorted_ids(ids):
            grouped.setdefault(self.block_of[uid], []).append(uid)
        return [grouped[k] for k in sorted(grouped, key=self.block_order.__getitem__)]

    def opens(self, ids: Iterable[str]) -> bool:
        """True if the units may open a vehicle: one of them is not optional (SA-06)."""
        return any(self.by_id[u].priority is not Priority.OPTIONAL for u in ids)

    def fits_roughly(self, ids: Iterable[str], vehicle: Vehicle) -> bool:
        """Volume and payload pre-check: no plan is needed when even these fail."""
        units = [self.by_id[u] for u in ids]
        return (_volume(units) <= vehicle.interior.volume_cm3
                and _mass(units) <= vehicle.weights.payload_kg)  # fmt: skip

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
        data = {"name": self.load_list.name, "stops": self.load_list.stops, "lines": lines}
        reduced = LoadList.model_validate(data)
        source = tuple(uid for line in self.load_list.lines for uid in per_line.get(line.id, ()))
        return reduced, source

    def build(self, instance: _Instance, ids: Iterable[str]) -> _Built:
        """Plan some units in one vehicle and record why each unit left out was refused."""
        reduced, source = self.sub_list(ids)
        plan = build_plan(reduced, instance.entry.vehicle, self.rules, self.compatibility,
                          self.adr, seed=self.seed, tractor=instance.entry.tractor,
                          parameters=self.parameters, clock=self.clock,
                          name=f"{self.load_list.name} - {instance.id}")  # fmt: skip
        to_source = dict(zip((u.id for u in reduced.expand()), source, strict=True))
        for left in plan.unplaced:
            self.last_reason[to_source[left.unit_id]] = (left.reason, left.detail)
        placed = frozenset(to_source[p.unit_id] for p in plan.placements)
        return _Built(plan, source, placed)

    def settle(self, instance: _Instance, ids: Iterable[str], *, whole: bool) -> _Built | None:
        """Plan units and shrink them until the plan loads all it holds (a fixpoint).

        With ``whole``, only blocks whose non-optional units are all placed are kept (optional
        units the plan left out drop off their block); without it, every placed unit is kept.
        Returns ``None`` when nothing that may open a vehicle is left. The set only shrinks, so
        the loop ends.
        """
        current = set(ids)
        while current:
            built = self.build(instance, current)
            if built.complete:
                return built if self.opens(current) else None
            kept: set[str] = set()
            for block in self.blocks(current):
                needed = [u for u in block if self.by_id[u].priority is not Priority.OPTIONAL]
                if not whole or all(u in built.placed for u in needed):
                    kept.update(u for u in block if u in built.placed)
            if not self.opens(kept):
                return None
            current = kept
        return None

    def top_up(self, instance: _Instance, built: _Built) -> _Built:
        """Add the remaining whole blocks that still fit, in block order."""
        for block in self.blocks(self.remaining - built.placed):
            held = set(built.placed)
            if not self.fits_roughly(held | set(block), instance.entry.vehicle):
                continue
            trial = self.build(instance, held | set(block))
            needed = [u for u in block if self.by_id[u].priority is not Priority.OPTIONAL]
            if not held <= trial.placed or not all(u in trial.placed for u in needed):
                continue
            if not trial.complete:
                kept = held | {u for u in block if u in trial.placed}
                trial = self.build(instance, kept)
                if not trial.complete:
                    continue
            built = trial
        return built

    def squeeze(self, instance: _Instance, built: _Built) -> _Built:
        """Add parts of the remaining blocks to a used vehicle's free room (pass 3).

        No pre-check: the whole block may not fit, a part of it may. A part is kept only when
        the rebuilt plan still loads everything the vehicle held.
        """
        for block in self.blocks(self.remaining - built.placed):
            held = set(built.placed)
            trial = self.build(instance, held | set(block))
            gained = {u for u in block if u in trial.placed}
            if not held <= trial.placed or not gained:
                continue
            if not trial.complete:
                trial = self.build(instance, held | gained)
                if not trial.complete:
                    continue
            built = trial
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

    def take(self, built: _Built) -> None:
        """Assign a vehicle's units; drop the optional units of a block once it is all placed.

        Optional units travel only with their block (SA-06): when no mandatory or desired unit
        of a block is left, its optional units nobody took are reported, not given a vehicle.
        """
        self.remaining -= built.placed
        touched = {self.block_of[u] for u in built.placed}
        left = self.sorted_ids(u for u in self.remaining if self.block_of[u] in touched)
        open_blocks = {self.block_of[u] for u in left
                       if self.by_id[u].priority is not Priority.OPTIONAL}  # fmt: skip
        for uid in left:
            if self.block_of[uid] not in open_blocks:
                reason, detail = self.last_reason.get(uid, (None, None))
                self.left_out[uid] = Unassigned(
                    uid, UnassignedReason.LEFT_OUT_OF_ITS_BLOCK_VEHICLE, reason, detail
                )
                self.remaining.discard(uid)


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
) -> FleetSplit:
    """Split a load over the vehicles of a fleet, using as few (or as cheap) as it can (CA-03).

    Pass 1 opens the vehicles in objective order and keeps only whole blocks; pass 2 lets the
    unused vehicles cut a block no vehicle took whole; pass 3, only when mandatory or desired
    units are still left, puts parts of the remaining blocks into the room the used vehicles
    left; a last pass moves each load to a smaller or cheaper unused vehicle that still takes
    it all (ADR-0057).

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
        clock: Seconds from a fixed origin, needed only with a time budget (no hidden I/O).

    Returns:
        The vehicles used with their plans (each loads every unit of its list; the caller
        re-checks them with the validator), the units in no vehicle and the blocks cut.

    Raises:
        ValueError: For an empty fleet, duplicate identifiers, a partial cost list or the cost
            objective without costs, more than :data:`MAX_FLEET_VEHICLES` vehicles, or a time
            budget without a clock.

    Example:
        >>> # see packages/engine/tests/test_fleet.py
    """
    settings = parameters or EngineParameters()
    chosen = _check(fleet, objective, settings, clock)
    state = _Splitter(load_list, rules, compatibility, adr, seed, settings, clock,
                      keep_together)  # fmt: skip
    instances = _vehicle_order([_Instance(v, k) for v in fleet for k in range(1, v.count + 1)],
                               chosen)  # fmt: skip
    used: dict[str, tuple[_Instance, _Built]] = {}
    opened: list[str] = []
    for split in (False, True):
        refused: dict[str, frozenset[str]] = {}
        for instance in instances:
            if not state.opens(state.remaining):
                break
            if instance.id in used or refused.get(instance.entry.id) == frozenset(state.remaining):
                continue  # the same vehicle with the same units refuses again (OP-05)
            built = state.fill(instance, split=split)
            if built is None:
                refused[instance.entry.id] = frozenset(state.remaining)
                continue
            state.take(built)
            used[instance.id] = (instance, built)
            opened.append(instance.id)
    if state.opens(state.remaining):
        # Pass 3 (last resort): parts of the blocks left go into the room the vehicles left.
        for vehicle_id in opened:
            instance, before = used[vehicle_id]
            after = state.squeeze(instance, before)
            if after.placed != before.placed:
                state.take(_Built(after.plan, after.source, after.placed - before.placed))
                used[vehicle_id] = (instance, after)
    _downsize(state, instances, used, opened, chosen)
    return _result(state, instances, used, opened, chosen, keep_together)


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


def _result(state: _Splitter, instances: list[_Instance],
            used: dict[str, tuple[_Instance, _Built]], opened: list[str],
            objective: FleetObjective, keep: KeepTogether) -> FleetSplit:  # fmt: skip
    loads = tuple(VehicleLoad(vehicle_id=vid, fleet_id=used[vid][0].entry.id,
                              plan=used[vid][1].plan, source_unit_ids=used[vid][1].source,
                              cost=used[vid][0].entry.cost, fill_rate=_fill_rate(used[vid][1].plan))
                  for vid in opened)  # fmt: skip
    exhausted = len(used) == len(instances)
    reason = (UnassignedReason.FLEET_EXHAUSTED if exhausted
              else UnassignedReason.REFUSED_BY_EVERY_VEHICLE)  # fmt: skip
    unassigned: list[Unassigned] = list(state.left_out.values())
    for uid in state.remaining:
        engine_reason, detail = state.last_reason.get(uid, (None, None))
        optional = state.by_id[uid].priority is Priority.OPTIONAL
        why = UnassignedReason.OPTIONAL_ONLY if optional and not exhausted else reason
        unassigned.append(Unassigned(uid, why, engine_reason, detail))
    unassigned.sort(key=lambda u: state.order[u.unit_id])
    carriers: dict[BlockKey, list[str]] = {}
    for load in loads:
        for key in sorted({state.block_of[u] for u in load.source_unit_ids},
                          key=state.block_order.__getitem__):  # fmt: skip
            carriers.setdefault(key, []).append(load.vehicle_id)
    splits = tuple(BlockSplit(k[0], k[1], k[2], tuple(v))
                   for k, v in sorted(carriers.items(), key=lambda kv: state.block_order[kv[0]])
                   if len(v) > 1)  # fmt: skip
    total = (fsum(load.cost or 0.0 for load in loads) if objective is FleetObjective.COST
             else None)  # fmt: skip
    return FleetSplit(objective, keep, loads, total, tuple(unassigned), splits)
