"""Fill suggestions after loading: where an extra unit goes, what still fits, minimal changes.

Requirements RP-01, RP-02, RP-03 (ADR-0023). Every position comes from the free spaces of the
plan (:mod:`tlo_engine.free_space`) and passes the engine's full check of every hard constraint
(:meth:`Hold.reason`) with all units on board; the validator re-checks the resulting plan
(ADR-0004).

- **Suggestions (RP-01).** A unit lies inside one maximal empty box. For each reachable box
  (CF-05) and each allowed rotation that fits it, the candidates are the box's floor corners,
  front and rear, left and right. Each needs a free way in from an opening for the unit itself
  (the delivery-order corridors), since it is loaded last. They are ranked: fewest hops from an
  opening, lowest, flush against the front of its box (a unit, a zone or the headboard on the
  floor; on top of a stack the front may be open, and the validator reports the void, AR-03,
  RP-04), nearest the doors, then by position and rotation. Placed units never move: the extra
  unit takes the next loading rank.
- **What still fits (RP-02).** Each item (an unplaced unit of the plan or a new line) is asked
  on its own against the current plan; answers do not add up, since two items may want the same
  space.
- **Minimal changes (RP-03).** When an item fits nowhere, up to three proposals, each a complete
  plan: move one unit that carries nothing and can be taken out through an opening (the last
  loaded first), put the item in its place and the moved unit elsewhere, loaded last; load a new
  item dismantled (LI-05, never combined with a move); or plan everything again in the smallest
  larger vehicle of a given list (cargo volume, then payload).

Example:
    >>> # see packages/engine/tests/test_fill.py for worked examples
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.data_quality import estimated_data_violations
from tlo_domain.load_list import ExpandedUnit, LoadLine, LoadList, Priority
from tlo_domain.plan import (
    EquipmentKind,
    LoadPlan,
    Parameter,
    Placement,
    Severity,
    UnplacedReason,
    UnplacedUnit,
    Violation,
    ViolationCode,
)
from tlo_domain.rotation import Rotation
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Vehicle, VehicleKind

from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.bars import with_locking_bars
from tlo_engine.construct import EngineParameters, build_plan, dismantle_safe, dismantling_needed
from tlo_engine.free_space import DEFAULT_MIN_USABLE_CM, reachable_spaces
from tlo_engine.geometry import TOLERANCE_CM, Placed, allowed_rotations, placed_size
from tlo_engine.hold import Hold, hold_for_plan

__all__ = [
    "Fit",
    "Item",
    "Proposal",
    "ProposalKind",
    "Suggestion",
    "add_item",
    "minimal_changes",
    "pending_items",
    "search_positions",
    "suggest_positions",
    "what_fits",
]

#: The provenance parameter counting the units added or moved after the computation.
FILL_PARAMETER: Final = "fill_changes"

#: At most this many units are tried as the one to move (RP-03).
DEFAULT_MOVE_TRIALS: Final = 30

#: An item to add: a new load line of quantity 1, or the identifier of an unplaced unit.
Item = LoadLine | str

Point = tuple[float, float, float]
Size = tuple[float, float, float]


@dataclass(frozen=True)
class Suggestion:
    """A checked position for one unit (RP-01).

    Attributes:
        rank: 1 = best.
        position: Minimum corner in the vehicle (cm).
        rotation: Pose of the unit (ADR-0009).
        size: Placed size along x, y and z (cm).
        hops: Free spaces passed from an opening to reach the position (CF-05).
    """

    rank: int
    position: Point
    rotation: Rotation
    size: Size
    hops: int


@dataclass(frozen=True)
class Fit:
    """The answer for one item of "what still fits?" (RP-02).

    Attributes:
        item: The unit identifier or line identifier asked about.
        suggestion: Its best position, or ``None``.
        reason: Why it fits nowhere, or ``None`` when it fits.
    """

    item: str
    suggestion: Suggestion | None
    reason: UnplacedReason | None


class ProposalKind(StrEnum):
    """What a minimal change does (RP-03)."""

    MOVE_UNIT = "move_unit"
    DISMANTLE = "dismantle"
    LARGER_VEHICLE = "larger_vehicle"


@dataclass(frozen=True)
class Proposal:
    """A minimal change that makes room for an item, as a complete plan (RP-03).

    Attributes:
        kind: What changes.
        plan: The plan with the item loaded; the validator checks it like any plan.
        moved_units: Units taken out and loaded elsewhere (``move_unit``).
        vehicle: Name of the vehicle (``larger_vehicle``).
    """

    kind: ProposalKind
    plan: LoadPlan
    moved_units: tuple[str, ...] = ()
    vehicle: str | None = None


@dataclass(frozen=True)
class _Request:
    """An item resolved against a plan: the load list with it, and its unit."""

    load_list: LoadList
    dismantled: tuple[str, ...]
    unit: ExpandedUnit
    new_line: LoadLine | None


def _request(plan: LoadPlan, item: Item, dismantle: bool = False) -> _Request:
    dismantled = set(plan.dismantled_lines)
    if isinstance(item, str):
        unplaced = {u.unit_id for u in plan.unplaced}
        if item not in unplaced:
            raise ValueError(f"{item} is not an unplaced unit of the plan")
        unit = plan.unit(item)
        return _Request(plan.load_list, tuple(sorted(dismantled)), unit, None)
    if item.quantity != 1:
        raise ValueError(f"line {item.id}: add one unit at a time (quantity 1)")
    if item.id in {line.id for line in plan.load_list.lines}:
        raise ValueError(f"line {item.id} is already in the load list")
    load_list = plan.load_list.model_copy(update={"lines": (*plan.load_list.lines, item)})
    if dismantle:
        dismantled.add(item.id)
    units = [u for u in load_list.expand(frozenset(dismantled)) if u.line_id == item.id]
    return _Request(load_list, tuple(sorted(dismantled)), units[0], item)


def _axle_gap(plan: LoadPlan) -> str:
    """Why :func:`_axles` gives no model, for the unplaced reason (explainability, 2.4)."""
    if plan.vehicle.multi_temperature is not None and not plan.bulkhead_positions_cm:
        return "the plan has no bulkhead layout: compute a new plan"
    return "axle loads cannot be checked"


def _axles(plan: LoadPlan, rules: RuleSet) -> AxleModel | None:
    # Without a layout the bulkheads, their compartments and their mass are unknown (ADR-0071).
    if plan.vehicle.multi_temperature is not None and not plan.bulkhead_positions_cm:
        return None
    try:
        return AxleModel(plan.vehicle, plan.tractor, rules, plan.bulkhead_positions_cm)
    except NotComputableError:
        return None


def _rotations(unit: ExpandedUnit, hold: Hold, compatibility: CompatibilityData,
               directed: bool = True) -> list[tuple[Rotation, Size]]:  # fmt: skip
    """Allowed rotations that fit the cargo space and pass an opening.

    ``directed=False`` ignores the loading direction the customer requires (MA-08), to tell
    whether that direction is what leaves no rotation.
    """
    interior = hold.vehicle.interior.as_tuple()
    wanted = unit.customer_requirements if directed else None
    result = []
    for rotation in allowed_rotations(unit.article, compatibility, wanted):
        size = placed_size(unit.article, rotation)
        if all(size[i] <= interior[i] + TOLERANCE_CM for i in range(3)) and hold.fits_a_door(size):
            result.append((rotation, size))
    return result


def _check(hold: Hold, unit: ExpandedUnit, rotation: Rotation, point: Point
           ) -> UnplacedReason | None:  # fmt: skip
    """The engine's full check; it includes a free way in for a unit added last (ADR-0061)."""
    return hold.reason(unit, rotation, point)


def search_positions(unit: ExpandedUnit, hold: Hold, compatibility: CompatibilityData, limit: int,
            min_usable_cm: float) -> tuple[list[Suggestion], UnplacedReason]:  # fmt: skip
    """Checked positions for ``unit`` in the hold's current state, best first.

    The reason is the most frequent refusal (the first in enum order on a tie) when nothing is
    found, ``no_space`` when no candidate exists, ``loading_direction`` when only the
    direction the customer requires leaves no rotation that fits (MA-08).
    """
    rotations = _rotations(unit, hold, compatibility)
    if not rotations:
        if _rotations(unit, hold, compatibility, directed=False):
            return [], UnplacedReason.LOADING_DIRECTION
        return [], UnplacedReason.DOES_NOT_FIT_VEHICLE
    length = hold.vehicle.interior.length_cm
    spaces = reachable_spaces(
        hold.vehicle, [(p.low, p.high) for p in hold.placed], min_usable_cm, hold.openings.loading
    )
    candidates: dict[tuple[Point, str], tuple[tuple[object, ...], Rotation, Size, int]] = {}
    for (low, high), hops in spaces:
        for rotation, size in rotations:
            if any(size[i] > high[i] - low[i] + TOLERANCE_CM for i in range(3)):
                continue
            # Clamped: a size within the tolerance of the box must not start before it.
            for x in (low[0], max(low[0], high[0] - size[0])):
                for y in (low[1], max(low[1], high[1] - size[1])):
                    point = (x, y, low[2])
                    # Flush against the unit ahead or the headboard first: a gap in front
                    # is a gap to block against braking (AR-02, AR-03, RP-04).
                    gap = x - low[0]
                    key = (hops, point[2], gap, length - (x + size[0]), y, x, rotation.value)
                    known = candidates.get((point, rotation.value))
                    if known is None or key < known[0]:
                        candidates[(point, rotation.value)] = (key, rotation, size, hops)
    found: list[Suggestion] = []
    refusals: Counter[UnplacedReason] = Counter()
    for (point, _), (_, rotation, size, hops) in sorted(candidates.items(),
                                                        key=lambda c: c[1][0]):  # fmt: skip
        problem = _check(hold, unit, rotation, point)
        if problem is not None:
            refusals[problem] += 1
            continue
        found.append(Suggestion(len(found) + 1, point, rotation, size, hops))
        if len(found) >= limit:
            break
    if found or not refusals:
        return found, UnplacedReason.NO_SPACE
    order = list(UnplacedReason)
    return found, max(refusals, key=lambda r: (refusals[r], -order.index(r)))


def suggest_positions(
    plan: LoadPlan,
    item: Item,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    limit: int = 5,
    min_usable_cm: float = DEFAULT_MIN_USABLE_CM,
) -> tuple[Suggestion, ...] | UnplacedUnit:
    """Ranked positions for an extra unit without moving any placed unit (RP-01).

    Args:
        plan: The current plan; its placements stay as they are.
        item: A new line of quantity 1, or the identifier of an unplaced unit of the plan.
        rules: The plan's rule set.
        compatibility: Compatibility data.
        adr: ADR tables.
        limit: Most suggestions returned.
        min_usable_cm: Smallest passage to reach a free space (cm, CF-05).

    Returns:
        Up to ``limit`` suggestions, best first, or the reason why the unit fits nowhere.

    Raises:
        ValueError: If the item is not an unplaced unit, has a quantity other than 1 or reuses
            a line identifier, or if ``limit`` is not positive.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    request = _request(plan, item)
    axles = _axles(plan, rules)
    if axles is None:
        return UnplacedUnit(unit_id=request.unit.id, reason=UnplacedReason.MISSING_DATA,
                            detail=_axle_gap(plan))  # fmt: skip
    hold = hold_for_plan(plan, rules, compatibility, adr, axles)
    found, reason = search_positions(request.unit, hold, compatibility, limit, min_usable_cm)
    if not found:
        return UnplacedUnit(unit_id=request.unit.id, reason=reason,
                            detail="no checked position in the free spaces")  # fmt: skip
    return tuple(found)


def _placement(placed: Placed, rank: int) -> dict[str, object]:
    x, y, z = placed.low
    return {"unit_id": placed.unit_id, "loading_rank": rank, "rotation": placed.rotation.value,
            "position": {"x_cm": x, "y_cm": y, "z_cm": z}}  # fmt: skip


def _assemble(plan: LoadPlan, request: _Request, hold: Hold, changes: int, rules: RuleSet,
              extra: Sequence[Violation] = ()) -> LoadPlan:  # fmt: skip
    """A plan with these units in this loading order; the rest of the list stays unplaced.

    The locking bars are derived again from the new geometry (ADR-0084 section 5): a new unit
    can fill a void or stand where a bar went.
    """
    placed = list(hold.placed)
    units = request.load_list.expand(frozenset(request.dismantled))
    on_board = {p.unit_id for p in placed}
    old = {u.unit_id: u for u in plan.unplaced}
    unplaced = [old.get(u.id) or UnplacedUnit(unit_id=u.id, reason=UnplacedReason.NO_SPACE)
                for u in units if u.id not in on_board]  # fmt: skip
    priority = {u.id: u.priority for u in units}
    missing = sorted(u.unit_id for u in unplaced if priority[u.unit_id] is Priority.MANDATORY)
    # Violations about units describe the old placements: recomputed below (estimated data,
    # unloaded mandatory units), the rest is for the validator to find again. Kept: those about
    # lines only (excluded lines, dismantling notices).
    violations = [v for v in plan.violations if not v.unit_ids]
    violations.extend(estimated_data_violations(units))
    violations.extend(extra)
    if missing:
        violations.append(Violation(code=ViolationCode.MANDATORY_NOT_LOADED,
                                    severity=Severity.ERROR,
                                    message=f"{len(missing)} mandatory unit(s) not loaded",
                                    unit_ids=tuple(missing)))  # fmt: skip
    previous = {p.name: p.value for p in plan.provenance.parameters}
    previous[FILL_PARAMETER] = str(int(previous.get(FILL_PARAMETER, "0")) + changes)
    parameters = tuple(Parameter(name=k, value=v) for k, v in sorted(previous.items()))
    return with_locking_bars(LoadPlan.model_validate({
        "name": plan.name, "vehicle": plan.vehicle, "tractor": plan.tractor,
        "load_list": request.load_list, "dismantled_lines": request.dismantled,
        "excluded_lines": plan.excluded_lines,
        "placements": [_placement(p, i) for i, p in enumerate(placed, start=1)],
        "unplaced": unplaced, "violations": violations,
        "bulkhead_positions_cm": plan.bulkhead_positions_cm,
        "provenance": plan.provenance.model_copy(update={"parameters": parameters}),
        "straps": _straps_kept(plan, placed), "equipment": _equipment_kept(plan, placed),
    }), rules)  # fmt: skip


def _straps_kept(plan: LoadPlan, placed: Sequence[Placed]) -> list[dict[str, object]]:
    """The plan's straps unchanged, applied after the same unit at its new rank (ADR-0079).

    No new unit enters a strap's swept range or rests on a unit a strap holds or presses, and
    none of those is taken out (:func:`tlo_engine.hold.hold_for_plan`): the listed straps hold
    their columns as before. Only the loading ranks move; the units keep their order.
    """
    if not plan.straps:
        return []
    old = {p.loading_rank: p.unit_id for p in plan.placements}
    new = {p.unit_id: i for i, p in enumerate(placed, start=1)}
    return [{**s.model_dump(mode="json"), "after_rank": new[old[s.after_rank]]}
            for s in plan.straps]  # fmt: skip


def _equipment_kept(plan: LoadPlan, placed: Sequence[Placed]) -> list[dict[str, object]]:
    """The plan's securing equipment, sorted again by the units' new ranks (ADR-0082).

    The units under the mats keep their straps and positions (:func:`_straps_kept`); only the
    loading ranks move.
    """
    new = {p.unit_id: i for i, p in enumerate(placed, start=1)}
    # Locking bars are derived again by _assemble: a moved unit may no longer need its bar.
    listed = [item for item in plan.equipment if item.kind is not EquipmentKind.LOCKING_BAR]
    lost = sorted(uid for item in listed for uid in item.unit_ids if uid not in new)
    if lost:  # never silently dropped: hold_for_plan keeps strapped floor units in place
        raise ValueError(f"the securing equipment names units no longer placed: {lost}")
    kept = [item.model_dump(mode="json") for item in listed]
    return sorted(kept, key=lambda e: (e["kind"], new[e["unit_ids"][0]], e["unit_ids"]))


def add_item(
    plan: LoadPlan,
    item: Item,
    suggestion: Suggestion,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
) -> LoadPlan:
    """The plan with the item loaded at a suggested position, every other unit unchanged (RP-01).

    The position is checked again with the current plan, way in included: a suggestion is
    never trusted.

    Args:
        plan: The current plan.
        item: The item the suggestion was made for.
        suggestion: A position from :func:`suggest_positions` (or any position to check).
        rules: The plan's rule set.
        compatibility: Compatibility data.
        adr: ADR tables.

    Returns:
        A new plan: the item at the next loading rank, the provenance parameter
        ``fill_changes`` counting the change.

    Raises:
        ValueError: If the item is invalid (see :func:`suggest_positions`) or the position does
            not pass the engine's checks.
    """
    request = _request(plan, item)
    axles = _axles(plan, rules)
    if axles is None:
        raise ValueError(_axle_gap(plan))
    hold = hold_for_plan(plan, rules, compatibility, adr, axles)
    problem = _check(hold, request.unit, suggestion.rotation, suggestion.position)
    if problem is not None:
        raise ValueError(f"the position is refused: {problem}")
    unit = request.unit
    hold.place(Placed(unit.id, unit.article, suggestion.rotation, suggestion.position,
                      placed_size(unit.article, suggestion.rotation), unit.stop_sequence,
                      len(hold.placed) + 1))  # fmt: skip
    return _assemble(plan, request, hold, 1, rules)


def pending_items(plan: LoadPlan) -> tuple[str, ...]:
    """The unplaced units of a plan, in list order: the waiting items of RP-02.

    Args:
        plan: The current plan.

    Returns:
        Unit identifiers to pass to :func:`what_fits` or :func:`suggest_positions`.
    """
    return tuple(u.unit_id for u in plan.unplaced)


def what_fits(
    plan: LoadPlan,
    items: Sequence[Item],
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    min_usable_cm: float = DEFAULT_MIN_USABLE_CM,
) -> tuple[Fit, ...]:
    """For each item on its own, the best position in the current plan or why none (RP-02).

    Args:
        plan: The current plan.
        items: Waiting units (:func:`pending_items`) and catalogue lines of quantity 1.
        rules: The plan's rule set.
        compatibility: Compatibility data.
        adr: ADR tables.
        min_usable_cm: Smallest passage to reach a free space (cm).

    Returns:
        One answer per item, in the given order. Answers do not add up.

    Example:
        >>> # what_fits(plan, pending_items(plan) + catalogue_lines, rules, compat, adr)
    """
    answers = []
    for item in items:
        name = item if isinstance(item, str) else item.id
        result = suggest_positions(plan, item, rules, compatibility, adr, limit=1,
                                   min_usable_cm=min_usable_cm)  # fmt: skip
        if isinstance(result, UnplacedUnit):
            answers.append(Fit(name, None, result.reason))
        else:
            answers.append(Fit(name, result[0], None))
    return tuple(answers)


def _move_one(plan: LoadPlan, request: _Request, hold: Hold, compatibility: CompatibilityData,
              trials: int, min_usable_cm: float, rules: RuleSet) -> Proposal | None:  # fmt: skip
    """Take out one unit, load the item, load the unit elsewhere (last loaded tried first)."""
    original = list(hold.placed)
    # can_take_out also requires that nothing rests on the unit.
    movable = [p for p in reversed(original) if hold.can_take_out(p)][:trials]
    for moved in movable:
        # Renumbered: the stacking checks key units by loading rank, so ranks must stay
        # unique and the next unit must take len + 1 (MA-05, EM-03).
        kept = [replace(p, rank=i) for i, p in enumerate((p for p in original if p is not moved),
                                                          start=1)]  # fmt: skip
        hold.restore(kept)
        if not hold.stacks_stand():
            continue  # the unit taken out held a stack against tipping (AR-04)
        found, _ = search_positions(request.unit, hold, compatibility, 1, min_usable_cm)
        if not found:
            continue
        unit = request.unit
        spot = found[0]
        hold.place(Placed(unit.id, unit.article, spot.rotation, spot.position, spot.size,
                          unit.stop_sequence, len(hold.placed) + 1))  # fmt: skip
        again, _ = search_positions(plan.unit(moved.unit_id), hold, compatibility, 1, min_usable_cm)
        if not again:
            continue
        back = again[0]
        hold.place(Placed(moved.unit_id, moved.article, back.rotation, back.position, back.size,
                          moved.stop, len(hold.placed) + 1))  # fmt: skip
        result = _assemble(plan, request, hold, 2, rules)
        hold.restore(original)
        return Proposal(ProposalKind.MOVE_UNIT, result, moved_units=(moved.unit_id,))
    hold.restore(original)
    return None


def _dismantled(plan: LoadPlan, item: Item, rules: RuleSet, compatibility: CompatibilityData,
                adr: AdrTables, axles: AxleModel, min_usable_cm: float
                ) -> Proposal | None:  # fmt: skip
    """Load every part of the item's dismantled form (LI-05), each at its best position."""
    if isinstance(item, str) or not dismantle_safe(
        item, plan.vehicle, compatibility, plan.load_list.sides_at_loading()
    ):
        # No dismantled form, a loading direction (MA-08), or parts that would hide a rule of
        # the object or understate its mass (DM-03, SA-05): never proposed (ADR-0066).
        return None
    request = _request(plan, item, dismantle=True)
    hold = hold_for_plan(plan, rules, compatibility, adr, axles)
    parts = [u for u in request.load_list.expand(frozenset(request.dismantled))
             if u.line_id == item.id]  # fmt: skip
    for part in parts:
        found, _ = search_positions(part, hold, compatibility, 1, min_usable_cm)
        if not found:
            return None
        spot = found[0]
        hold.place(Placed(part.id, part.article, spot.rotation, spot.position, spot.size,
                          part.stop_sequence, len(hold.placed) + 1))  # fmt: skip
    # LI-05: the engine says when an object must travel dismantled.
    notice = Violation(code=ViolationCode.DISMANTLING_NEEDED, severity=Severity.WARNING,
                       message=f"line {item.id} must be dismantled to be loaded",
                       line_ids=(item.id,))  # fmt: skip
    return Proposal(ProposalKind.DISMANTLE,
                    _assemble(plan, request, hold, len(parts), rules, (notice,)))  # fmt: skip


def _larger_vehicle(plan: LoadPlan, request: _Request, rules: RuleSet,
                    compatibility: CompatibilityData, adr: AdrTables,
                    vehicles: Sequence[Vehicle], parameters: EngineParameters
                    ) -> Proposal | None:  # fmt: skip
    """Plan everything again in the smallest larger vehicle that loads the item and the rest."""
    if plan.excluded_lines:
        # A new plan would lose them (build_plan starts from the load list alone).
        return None
    automatic = set(dismantling_needed(request.load_list, plan.vehicle, compatibility))
    if not set(plan.dismantled_lines) <= automatic:
        # Lines taken apart on a proposal the user accepted: a new plan would not keep them.
        return None
    volume = plan.vehicle.interior.volume_cm3
    larger = sorted((v for v in vehicles if v.interior.volume_cm3 > volume),
                    key=lambda v: (v.interior.volume_cm3, v.weights.payload_kg,
                                   v.name))  # fmt: skip

    # Compared by object (``line/n``): an object loaded in parts here may travel assembled in
    # the larger vehicle (LI-05).
    def objects(placements: Sequence[Placement]) -> set[str]:
        return {"/".join(p.unit_id.split("/")[:2]) for p in placements}

    before = objects(plan.placements)
    for vehicle in larger:
        tractor = plan.tractor if vehicle.kind is VehicleKind.SEMI_TRAILER else None
        if vehicle.kind is VehicleKind.SEMI_TRAILER and tractor is None:
            continue
        # The new vehicle decides again what must be taken apart (LI-05, ADR-0066): a larger
        # one may carry an object assembled.
        candidate = build_plan(request.load_list, vehicle, rules, compatibility, adr,
                               seed=plan.provenance.seed, tractor=tractor,
                               parameters=parameters, name=plan.name,
                               dismantle=bool(plan.dismantled_lines))  # fmt: skip
        loaded = objects(candidate.placements)
        if request.unit.id in {p.unit_id for p in candidate.placements} and before <= loaded:
            return Proposal(ProposalKind.LARGER_VEHICLE, candidate, vehicle=vehicle.name)
    return None


def minimal_changes(
    plan: LoadPlan,
    item: Item,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    vehicles: Sequence[Vehicle] = (),
    parameters: EngineParameters | None = None,
    move_trials: int = DEFAULT_MOVE_TRIALS,
    min_usable_cm: float = DEFAULT_MIN_USABLE_CM,
) -> tuple[Proposal, ...] | UnplacedUnit:
    """Small changes that make room for an item that fits nowhere as the plan stands (RP-03).

    Args:
        plan: The current plan.
        item: A new line of quantity 1, or the identifier of an unplaced unit.
        rules: The plan's rule set.
        compatibility: Compatibility data.
        adr: ADR tables.
        vehicles: Vehicles to offer instead; only those with a larger cargo space are tried,
            smallest first.
        parameters: Engine parameters for a new plan in a larger vehicle (default settings
            when ``None``).
        move_trials: Most units tried as the one to move.
        min_usable_cm: Smallest passage to reach a free space (cm).

    Returns:
        At most one proposal of each kind, in the order move a unit, dismantle, larger vehicle;
        empty when the item already fits (use :func:`suggest_positions`) or nothing helps;
        ``missing_data`` when axle loads cannot be checked.

    Raises:
        ValueError: If the item is invalid (see :func:`suggest_positions`).
    """
    request = _request(plan, item)
    axles = _axles(plan, rules)
    if axles is None:
        return UnplacedUnit(unit_id=request.unit.id, reason=UnplacedReason.MISSING_DATA,
                            detail=_axle_gap(plan))  # fmt: skip
    hold = hold_for_plan(plan, rules, compatibility, adr, axles)
    found, _ = search_positions(request.unit, hold, compatibility, 1, min_usable_cm)
    if found:
        return ()
    proposals = [
        _move_one(plan, request, hold, compatibility, move_trials, min_usable_cm, rules),
        _dismantled(plan, item, rules, compatibility, adr, axles, min_usable_cm),
        _larger_vehicle(plan, request, rules, compatibility, adr, vehicles,
                        parameters or EngineParameters()),
    ]  # fmt: skip
    return tuple(p for p in proposals if p is not None)
