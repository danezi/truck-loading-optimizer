"""Compartments derived from movable bulkheads, the validator's own version (TE-02, FL-07).

A multi-temperature layout (:class:`~tlo_domain.vehicle.MultiTemperatureLayout`) and the bulkhead
positions of a plan define, as written in ``docs/algorithms.md`` (ADR-0062 section 2):

- bulkhead ``k`` at ``x_k`` with thickness ``t_k``: a forbidden full-width, full-height slab
  ``[x_k, x_k + t_k]``; a rigid panel is a ``movable_bulkhead`` zone (a solid partition for
  ADR 7.5.4 (a)), a curtain an ``other`` zone (no partition credit);
- compartment ``j``: a ``temperature_compartment`` zone from the back of bulkhead ``j - 1`` (or
  the headboard) to the front of bulkhead ``j`` (or the doors), with the band ``bands[j]``.

Every public check of the validator runs on the *effective* plan, whose vehicle carries these
zones (:func:`with_compartments`), so that no caller can check a plan without them and every
existing zone and temperature rule applies unchanged. The engine derives them with its own code
(ADR-0004).
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Concatenate, Final

from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.vehicle import GRID_TOLERANCE_CM, Vehicle, Wall, Zone, ZoneKind, on_grid

__all__ = ["BULKHEAD_PREFIX", "check_bulkheads", "effective_plan", "with_compartments"]

#: Same value as ``tlo_validator.geometry.TOLERANCE_CM`` (a test keeps them equal); repeated
#: here because the geometry checks import this module.
_TOLERANCE_CM: Final = 1e-4

#: Zone labels of derived bulkheads start with this, so that they never clash with a unit id.
BULKHEAD_PREFIX: Final = "bulkhead "

#: Forbidden zones a bulkhead may cross: the air gap under the ceiling is empty space.
_CROSSABLE: Final = frozenset({ZoneKind.AIRFLOW_CLEARANCE})


def _zone(label: str, kind: ZoneKind, x0: float, x1: float, vehicle: Vehicle,
          band: tuple[float, float] | None = None) -> Zone:  # fmt: skip
    _, width, height = vehicle.interior.as_tuple()
    data: dict[str, object] = {
        "label": label, "kind": kind, "forbidden": band is None,
        "region": {"origin": {"x_cm": x0, "y_cm": 0.0, "z_cm": 0.0},
                   "size": {"length_cm": x1 - x0, "width_cm": width, "height_cm": height}},
    }  # fmt: skip
    if band is not None:
        data["temperature_min_c"], data["temperature_max_c"] = band
    return Zone.model_validate(data)


def _derived(vehicle: Vehicle, positions: tuple[float, ...]) -> tuple[Zone, ...]:
    """The bulkhead and compartment zones of a layout at the given positions."""
    layout = vehicle.multi_temperature
    if layout is None:
        return ()
    zones = []
    front = 0.0
    for bulkhead, band, x in zip(layout.bulkheads, layout.bands[:-1], positions, strict=True):
        zones.append(_zone(band.label, ZoneKind.TEMPERATURE_COMPARTMENT, front, x, vehicle,
                           (band.temperature_min_c, band.temperature_max_c)))  # fmt: skip
        kind = ZoneKind.MOVABLE_BULKHEAD if bulkhead.rigid else ZoneKind.OTHER
        front = x + bulkhead.thickness_cm
        zones.append(_zone(BULKHEAD_PREFIX + bulkhead.label, kind, x, front, vehicle))
    last = layout.bands[-1]
    zones.append(_zone(last.label, ZoneKind.TEMPERATURE_COMPARTMENT, front,
                       vehicle.interior.length_cm, vehicle,
                       (last.temperature_min_c, last.temperature_max_c)))  # fmt: skip
    return tuple(zones)


def _derived_already(vehicle: Vehicle) -> bool:
    return vehicle.multi_temperature is not None and any(
        z.kind is ZoneKind.TEMPERATURE_COMPARTMENT for z in vehicle.zones
    )


def _own_zones(vehicle: Vehicle) -> tuple[Zone, ...]:
    """The zones of the vehicle as given, without derived ones (they are appended last)."""
    layout = vehicle.multi_temperature
    if layout is None or not _derived_already(vehicle):
        return vehicle.zones
    return vehicle.zones[: len(vehicle.zones) - 2 * len(layout.bulkheads) - 1]


def effective_plan(plan: LoadPlan) -> LoadPlan:
    """The plan with its vehicle carrying the derived zones (ADR-0062 section 2).

    Idempotent: a vehicle with a layout never has compartment zones of its own (the domain
    forbids both), so finding them means they were derived already. A plan without a layout is
    returned unchanged.

    Args:
        plan: The plan as given.

    Returns:
        The same plan, or a copy whose vehicle has the bulkhead and compartment zones appended.
    """
    vehicle = plan.vehicle
    if vehicle.multi_temperature is None or _derived_already(vehicle):
        return plan
    zones = (*vehicle.zones, *_derived(vehicle, plan.bulkhead_positions_cm))
    # model_copy keeps the expanded units of the plan; the domain already checked the bookkeeping
    # that makes every derived zone valid (positive compartment lengths).
    return plan.model_copy(update={"vehicle": vehicle.model_copy(update={"zones": zones})})


def with_compartments[**P, R](
    check: Callable[Concatenate[LoadPlan, P], R],
) -> Callable[Concatenate[LoadPlan, P], R]:
    """Run a check on the effective plan (ADR-0062: no caller can forget the compartments)."""

    @functools.wraps(check)
    def wrapper(plan: LoadPlan, /, *args: P.args, **kwargs: P.kwargs) -> R:
        return check(effective_plan(plan), *args, **kwargs)

    return wrapper


def _problem(vehicle: Vehicle, index: int, x: float, behind: float) -> str | None:
    """Why bulkhead ``index`` cannot stand at ``x``; ``None`` if it can."""
    layout = vehicle.multi_temperature
    assert layout is not None  # noqa: S101 - callers check; keeps mypy narrow
    bulkhead = layout.bulkheads[index]
    end = x + bulkhead.thickness_cm
    if x < bulkhead.min_x_cm - GRID_TOLERANCE_CM or x > bulkhead.max_x_cm + GRID_TOLERANCE_CM:
        return f"outside its range {bulkhead.min_x_cm:g} to {bulkhead.max_x_cm:g} cm"
    if not on_grid(x, bulkhead.min_x_cm, bulkhead.step_cm):
        return f"not on its {bulkhead.step_cm:g} cm grid from {bulkhead.min_x_cm:g} cm"
    if x <= behind + _TOLERANCE_CM or end >= vehicle.interior.length_cm - _TOLERANCE_CM:
        return "leaves no room for the compartment in front of it or behind it"
    for zone in _own_zones(vehicle):
        x0, x1 = zone.region.origin.x_cm, zone.region.max_corner_cm[0]
        solid = zone.forbidden and zone.kind not in _CROSSABLE
        if (solid or zone.kind is ZoneKind.DOOR_CLEARANCE) and min(end, x1) - max(x, x0) > (
            _TOLERANCE_CM
        ):
            return f"crosses zone {zone.label}"
    for opening in vehicle.openings:
        side = opening.wall in (Wall.LEFT, Wall.RIGHT)
        if side and min(end, opening.offset_cm + opening.width_cm) - max(x, opening.offset_cm) > (
            _TOLERANCE_CM
        ):
            return f"stands in the {opening.wall} door"
    return None


def check_bulkheads(plan: LoadPlan) -> list[Violation]:
    """The bulkhead positions of a plan are admissible (TE-02, FL-07, ADR-0062 section 3).

    One ``bulkhead_position`` error per bulkhead that is outside its range, off its grid, leaves
    a compartment without length, or stands in a solid forbidden zone, a door clearance or a
    side door. One ``estimated_data`` warning per plan with a layout: the cooling of each
    compartment at these positions and the shift of the bulkheads' mass are not verified.

    Args:
        plan: The plan, as given or effective (only the vehicle's own zones are obstacles).

    Returns:
        The violations, bulkheads front to back, then the warning.
    """
    vehicle = plan.vehicle
    layout = vehicle.multi_temperature
    if layout is None:
        return []
    found = []
    positions = plan.bulkhead_positions_cm
    if len(positions) != len(layout.bulkheads):
        return [_violation(ViolationCode.BULKHEAD_POSITION, Severity.ERROR,
                           f"the plan gives {len(positions)} bulkhead positions for "
                           f"{len(layout.bulkheads)} movable bulkheads (TE-02)")]  # fmt: skip
    behind = 0.0
    for index, (bulkhead, x) in enumerate(zip(layout.bulkheads, positions, strict=True)):
        problem = _problem(vehicle, index, x, behind)
        if problem is not None:
            found.append(_violation(ViolationCode.BULKHEAD_POSITION, Severity.ERROR,
                                    f"bulkhead {bulkhead.label} at {x:g} cm: {problem} (TE-02, "
                                    "FL-07)"))  # fmt: skip
        behind = x + bulkhead.thickness_cm
    found.append(_violation(ViolationCode.ESTIMATED_DATA, Severity.WARNING,
                            "movable bulkheads: the cooling of each compartment at these "
                            "positions and the shift of the bulkheads' mass are not verified "
                            "(TE-02, ADR-0062)"))  # fmt: skip
    return found


def _violation(code: ViolationCode, severity: Severity, message: str) -> Violation:
    return Violation.model_validate({"code": code, "severity": severity, "message": message})
