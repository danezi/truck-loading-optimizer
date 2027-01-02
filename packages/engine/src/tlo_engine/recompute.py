"""Recalculation after a change of the load list: keep what still holds (CA-07, LI-06, OP-03).

A full computation of a large list takes longer than the user waits after a small change
(OP-03: under 3 s). :func:`recompute` starts from the previous plan instead (ADR-0030):

1. **Keep.** The placements of units that are still in the list unchanged (same article, stop,
   priority and wishes) are put back in their loading order, each one checked again by the
   engine's full check (:meth:`Hold.reason`) against the units already back on board. A unit
   that no longer passes (its support was removed, the axle loads changed) is set aside.
2. **Place.** New units, changed units and those set aside are placed at their best position
   in the free spaces, loaded last: mandatory units before the others (spec 6.1, objective 2),
   then the later stops first and units without a stop before every stop (they stay on board
   to the end; LI-04, spec 6.2 delivery order), larger units first; each position passes the
   same check and needs a free way in from an opening (the fill rule, ADR-0023). A unit that
   fits nowhere is unplaced with the most frequent refusal as its reason.
3. **Mandatory first.** If a mandatory unit is left out while kept units are optional or
   desired, the two steps run again keeping only the mandatory units, so that the others
   cannot take the place of a mandatory one (as in the full computation). The second result
   is taken when it loads more mandatory units.

The payload and axle loads of the kept units are checked once for the whole set (the full load
and the load after each stop, RE-01); new units are checked with everything on board. The
states while loading at the dock are not limits (RE-01 names the full plan and each stop) and
are not checked for the kept units: the step view shows them as information (ADR-0030).

The result is a complete plan; the validator re-checks it like any plan (ADR-0004). It can be
less dense than a new computation: the user may always ask for one.

Example:
    >>> # see packages/engine/tests/test_recompute.py
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.data_quality import estimated_data_violations, excluded_line_violations
from tlo_domain.load_list import ExpandedUnit, LoadList, Priority
from tlo_domain.plan import (
    ExcludedLine,
    LoadPlan,
    Parameter,
    Severity,
    UnplacedUnit,
    Violation,
    ViolationCode,
)
from tlo_domain.rules import RuleSet

from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.bars import with_locking_bars
from tlo_engine.construct import (
    ENGINE_VERSION,
    dismantle_safe,
    dismantling_needed,
    dismantling_notices,
)
from tlo_engine.fill import search_positions
from tlo_engine.free_space import DEFAULT_MIN_USABLE_CM
from tlo_engine.geometry import Placed, placed_size
from tlo_engine.hold import Hold
from tlo_engine.openings import OpeningsInUse, openings_notices, reach_notices
from tlo_engine.slots import StrapSlot, listed_slots
from tlo_engine.strapping import assign_straps, explained, lashing_possible, strap_settings

__all__ = ["RECOMPUTE_PARAMETER", "recompute"]

#: The provenance parameter counting the recalculations since the computation.
RECOMPUTE_PARAMETER: Final = "recomputations"

#: Lashing attempts before the mode-off rule (ADR-0079), as in build_plan.
_LASHING_ATTEMPTS: Final = 4

#: One run of the recomputation: the units on board, those left out and the hold.
_Run = tuple[list[Placed], list[UnplacedUnit], Hold]

_PRIORITY_ORDER: Final = {Priority.MANDATORY: 0, Priority.DESIRED: 1, Priority.OPTIONAL: 2}


def _unchanged(old: ExpandedUnit, new: ExpandedUnit) -> bool:
    """True when nothing that a rule reads differs (the remarks are notes only)."""
    return old.model_copy(update={"remarks": None}) == new.model_copy(update={"remarks": None})


def _placement(placed: Placed, rank: int) -> dict[str, object]:
    x, y, z = placed.low
    return {"unit_id": placed.unit_id, "loading_rank": rank, "rotation": placed.rotation.value,
            "position": {"x_cm": x, "y_cm": y, "z_cm": z}}  # fmt: skip


def recompute(
    previous: LoadPlan,
    load_list: LoadList,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    excluded_lines: Sequence[ExcludedLine] | None = None,
    min_usable_cm: float = DEFAULT_MIN_USABLE_CM,
) -> LoadPlan:
    """The plan for a changed load list, keeping every placement that still holds (CA-07).

    Args:
        previous: The plan computed before the change, in the same vehicle.
        load_list: The changed load list (lines added, removed or edited).
        rules: The plan's rule set.
        compatibility: Compatibility data.
        adr: ADR tables.
        excluded_lines: Lines left out of the list for missing data; by default those of the
            previous plan that are still not in the list.
        min_usable_cm: Smallest passage to reach a free space (cm).

    Returns:
        A new plan: kept units first in their old order, the others after them; the provenance
        parameter ``recomputations`` counts the recalculations.

    Raises:
        ValueError: If the axle loads of the vehicle cannot be checked (compute a new plan,
            which reports every unit as ``missing_data``), or if the vehicle has movable
            bulkheads and the plan no positions (compute a new plan, ADR-0062).
    """
    if previous.vehicle.multi_temperature is not None and not previous.bulkhead_positions_cm:
        raise ValueError("the plan has no bulkhead layout: compute a new plan")
    try:
        axles = AxleModel(previous.vehicle, previous.tractor, rules,
                          previous.bulkhead_positions_cm)  # fmt: skip
    except NotComputableError as error:
        raise ValueError(f"axle loads cannot be checked: {error}") from None
    # A line taken apart before stays apart only while that is still safe: no loading direction
    # since (MA-08), parts that still fit, weigh enough and keep the object's rules (DM-03).
    # Any line that can only travel taken apart now is taken apart, as a new plan would do
    # (LI-05), with a notice when it was not apart before.
    lines = {line.id: line for line in load_list.lines}
    vehicle = previous.vehicle
    sides = load_list.sides_at_loading()
    kept_apart = {d for d in previous.dismantled_lines if d in lines
                  and dismantle_safe(lines[d], vehicle, compatibility, sides)}  # fmt: skip
    needed = dismantling_needed(load_list, previous.vehicle, compatibility)
    added = {k: v for k, v in needed.items() if k not in previous.dismantled_lines}
    dismantled = tuple(sorted(kept_apart | set(needed)))
    units = load_list.expand(frozenset(dismantled))
    by_id = {u.id: u for u in units}

    def run(keep: Callable[[ExpandedUnit], bool], credit: frozenset[str] | None) -> _Run:
        # The bulkheads stay where the crew may already have set them (ADR-0062).
        hold = Hold(previous.vehicle, previous.tractor, rules, compatibility, adr, axles, {},
                    openings=OpeningsInUse.of(load_list),
                    bulkheads=previous.bulkhead_positions_cm, strap_credit=credit)  # fmt: skip
        kept_slots = slots if credit is not None else {}
        kept = _keep(previous, by_id, hold, keep, check_axles=False, slots=kept_slots)
        # Payload and axle loads are checked once for the kept set; only if it fails is each
        # unit checked with them, which drops the first one that tips a limit.
        if hold.placed and axles.check(hold.placed) is not None:
            hold.restore([])
            kept = _keep(previous, by_id, hold, keep, check_axles=True, slots=kept_slots)
        # The units placed below join the hold: the kept set is read after them.
        unplaced = _place([u for u in units if u.id not in kept], hold, compatibility,
                          min_usable_cm)  # fmt: skip
        return list(hold.placed), unplaced, hold

    def attempt(credit: frozenset[str] | None) -> _Run:
        placed, unplaced, hold = run(lambda _: True, credit)
        missing = _missing(unplaced, by_id)
        if missing and any(by_id[p.unit_id].priority is not Priority.MANDATORY for p in placed):
            again = run(lambda u: u.priority is Priority.MANDATORY, credit)
            if _missing(again[1], by_id) < missing:
                return again
        return placed, unplaced, hold

    # The lashing mode as in build_plan (ADR-0079): the units of a column no strap set holds
    # may not be held that way in the next attempt; the last attempt uses the mode-off rule.
    credit: frozenset[str] | None = (
        frozenset() if lashing_possible(load_list, vehicle, rules) else None
    )
    # The strapped columns of the previous plan keep their strap slots (ADR-0080).
    settings = strap_settings(load_list, vehicle, rules) if credit is not None else None
    slots = listed_slots(previous, settings) if settings is not None else {}
    lashing: dict[str, str] = {}
    refusals: dict[str, str] = {}
    for attempt_number in range(1, _LASHING_ATTEMPTS + 2):
        placed, unplaced, hold = attempt(credit)
        straps: tuple[dict[str, object], ...] = ()
        equipment: tuple[dict[str, object], ...] = ()
        if credit is None:
            if attempt_number > 1:
                lashing["lashing_fallback"] = "mode_off"
            break
        lashing["lashing_rounds"] = str(attempt_number)
        if settings is not None:  # informational, never read back (ADR-0081)
            lashing["lashing_placement_tolerance_cm"] = f"{settings.tolerance_cm:g}"
        assignment = assign_straps(load_list, vehicle, hold, rules)
        straps, equipment = assignment.straps, assignment.equipment
        if not assignment.failed:
            break
        refusals.update(assignment.reasons)
        wider = credit | assignment.members
        credit = wider if attempt_number < _LASHING_ATTEMPTS and wider != credit else None
    unplaced = [explained(u, refusals) for u in unplaced]
    return _assemble(previous, load_list, dismantled, placed, unplaced, excluded_lines,
                     rules, compatibility,
                     dismantling_notices(added, (p.unit_id for p in placed)), straps,
                     lashing, equipment)  # fmt: skip


def _missing(unplaced: list[UnplacedUnit], by_id: dict[str, ExpandedUnit]) -> int:
    """The number of mandatory units left out."""
    return sum(by_id[u.unit_id].priority is Priority.MANDATORY for u in unplaced)


def _place(waiting: list[ExpandedUnit], hold: Hold, compatibility: CompatibilityData,
           min_usable_cm: float) -> list[UnplacedUnit]:  # fmt: skip
    """Place the units not kept at their best free position; those that fit nowhere."""
    order = {u.id: i for i, u in enumerate(waiting)}
    # Mandatory units first (spec 6.1); within a class the later stops first, since they are
    # unloaded last, and units without a stop before every stop (they stay on board; LI-04).
    waiting = sorted(waiting, key=lambda u: (
        _PRIORITY_ORDER[u.priority], -(math.inf if u.stop_sequence is None else u.stop_sequence),
        -u.article.bounding_box().volume_cm3, order[u.id]))  # fmt: skip
    unplaced: list[UnplacedUnit] = []
    for unit in waiting:
        hold.info(unit)
        found, reason = search_positions(unit, hold, compatibility, 1, min_usable_cm)
        if not found:
            unplaced.append(UnplacedUnit(unit_id=unit.id, reason=reason))
            continue
        spot = found[0]
        hold.place(Placed(unit.id, unit.article, spot.rotation, spot.position, spot.size,
                          unit.stop_sequence, len(hold.placed) + 1))  # fmt: skip
    return unplaced


def _keep(previous: LoadPlan, by_id: dict[str, ExpandedUnit], hold: Hold,
          keep: Callable[[ExpandedUnit], bool], *, check_axles: bool,
          slots: Mapping[str, StrapSlot]) -> set[str]:  # fmt: skip
    """Put the unchanged units back in their loading order, each checked again; their ids.

    A unit of ``slots`` goes back into its strap slot (ADR-0080).
    """
    kept: set[str] = set()
    for placement in previous.loading_sequence():
        unit = by_id.get(placement.unit_id)
        if unit is None or not keep(unit) or not _unchanged(previous.unit(placement.unit_id),
                                                            unit):  # fmt: skip
            continue
        hold.info(unit)
        point = placement.position.as_tuple()
        slot = slots.get(unit.id)
        if hold.reason(unit, placement.rotation, point, check_axles=check_axles,
                       slot=slot) is None:  # fmt: skip
            hold.place(Placed(unit.id, unit.article, placement.rotation, point,
                              placed_size(unit.article, placement.rotation), unit.stop_sequence,
                              len(hold.placed) + 1), slot)  # fmt: skip
            kept.add(unit.id)
    return kept


def _assemble(previous: LoadPlan, load_list: LoadList, dismantled: tuple[str, ...],
              placed: list[Placed], unplaced: list[UnplacedUnit],
              excluded_lines: Sequence[ExcludedLine] | None, rules: RuleSet,
              compatibility: CompatibilityData, notices: Sequence[Violation] = (),
              straps: Sequence[dict[str, object]] = (),
              lashing: Mapping[str, str] | None = None,
              equipment: Sequence[dict[str, object]] = ()) -> LoadPlan:  # fmt: skip
    """The new plan: violations about units recomputed, those about remaining lines kept.

    ``lashing`` replaces the lashing parameters of the previous plan (ADR-0079);
    ``equipment`` is the new securing equipment list (ADR-0082).
    """
    units = load_list.expand(frozenset(dismantled))
    order = {u.id: i for i, u in enumerate(units)}
    line_ids = {line.id for line in load_list.lines}
    excluded = (tuple(e for e in previous.excluded_lines if e.line_id not in line_ids)
                if excluded_lines is None else tuple(excluded_lines))  # fmt: skip
    known_lines = line_ids | {e.line_id for e in excluded}
    # Violations about units described the old placements: estimated data and unloaded
    # mandatory units are recomputed, the rest is for the validator to find again. The errors
    # for excluded lines are rebuilt (a line fixed since is no longer left out); other notices
    # about lines still in the plan (dismantling, while the line stays taken apart) are kept;
    # ``notices`` adds those of lines taken apart now (LI-05). The openings in use may have
    # changed: their notices are rebuilt (ADR-0067), and so are those of the reaches (ADR-0068).
    violations = [v for v in previous.violations
                  if not v.unit_ids and v.code is not ViolationCode.MANDATORY_NOT_LOADED
                  and v.code not in (ViolationCode.OPENINGS_ASSUMED,
                                     ViolationCode.REACH_ASSUMED)
                  and set(v.line_ids) <= known_lines
                  and (v.code is not ViolationCode.DISMANTLING_NEEDED
                       or set(v.line_ids) <= set(dismantled))]  # fmt: skip
    violations.extend(notices)
    violations.extend(openings_notices(load_list, previous.vehicle))
    violations.extend(reach_notices(load_list, previous.vehicle))
    violations.extend(excluded_line_violations(excluded))
    violations.extend(estimated_data_violations(units))
    priority = {u.id: u.priority for u in units}
    missing = sorted(u.unit_id for u in unplaced if priority[u.unit_id] is Priority.MANDATORY)
    if missing:
        violations.append(Violation(code=ViolationCode.MANDATORY_NOT_LOADED,
                                    severity=Severity.ERROR,
                                    message=f"{len(missing)} mandatory unit(s) not loaded",
                                    unit_ids=tuple(missing)))  # fmt: skip
    parameters = {p.name: p.value for p in previous.provenance.parameters}
    parameters[RECOMPUTE_PARAMETER] = str(int(parameters.get(RECOMPUTE_PARAMETER, "0")) + 1)
    for name in ("lashing_rounds", "lashing_fallback", "lashing_placement_tolerance_cm"):
        parameters.pop(name, None)
    parameters.update(lashing or {})
    # The versions are those that computed this plan (OP-05); seed, objective and the search
    # settings stay those of the computation it started from.
    provenance = previous.provenance.model_copy(update={
        "engine_version": ENGINE_VERSION, "rule_set_id": rules.id,
        "rule_set_version": rules.version, "compatibility_id": compatibility.id,
        "compatibility_version": compatibility.version,
        "parameters": tuple(Parameter(name=k, value=v) for k, v in sorted(parameters.items())),
    })  # fmt: skip
    # Locking bars from the new geometry (ADR-0084 section 5).
    return with_locking_bars(LoadPlan.model_validate({
        "name": previous.name, "vehicle": previous.vehicle, "tractor": previous.tractor,
        "load_list": load_list, "dismantled_lines": dismantled, "excluded_lines": excluded,
        "placements": [_placement(p, i) for i, p in enumerate(placed, start=1)],
        "unplaced": sorted(unplaced, key=lambda u: order[u.unit_id]),
        "bulkhead_positions_cm": previous.bulkhead_positions_cm,
        "violations": violations, "provenance": provenance, "straps": list(straps),
        "equipment": list(equipment),
    }), rules)  # fmt: skip
