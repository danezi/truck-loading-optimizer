"""Air-flow clearances of a reefer: the engine's own version (TE-03, ADR-0063).

The definition is written in ``docs/algorithms.md`` and implemented here independently of the
validator (ADR-0004). A reefer keeps free slabs for the air of its refrigeration unit: under the
ceiling, in front of the unit at the headboard, in front of the doors and along each side wall.
A temperature-controlled body (a reefer, or temperature limits, a multi-temperature layout or a
temperature compartment) keeps them: the vehicle's own values apply, else the rule set's
defaults (no wall gap). Any other body keeps none.

The engine adds them to the hold's vehicle as forbidden ``airflow_clearance`` zones, so every
existing zone rule keeps units out of them, and starts its extreme points at the usable corner.

With movable bulkheads at chosen positions (ADR-0069 section 2) it adds the air layer under
each declared evaporator (the whole width, from the ceiling down by the evaporator's drop and
the ceiling gap) and a return-air gap at both faces of each bulkhead (its ``return_gap_cm``,
else the larger of the rear-door gap and the rule set's default), clipped to the bulkhead's
compartments.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyType, Vehicle, Zone, ZoneKind

__all__ = ["Clearances", "clearances", "cooled", "with_airflow"]


@dataclass(frozen=True)
class Clearances:
    """The four air gaps of a reefer, in cm (0: none).

    Attributes:
        ceiling_cm: Free height under the ceiling.
        front_cm: Free length in front of the refrigeration unit (from the headboard).
        rear_cm: Free length in front of the doors.
        walls_cm: Free width along each side wall.
    """

    ceiling_cm: float
    front_cm: float
    rear_cm: float
    walls_cm: float

    @property
    def low(self) -> tuple[float, float, float]:
        """The usable corner nearest the headboard, the left wall and the floor (cm)."""
        return (self.front_cm, self.walls_cm, 0.0)


def cooled(vehicle: Vehicle) -> bool:
    """Whether the body is temperature-controlled (public reading of :func:`_cooled`).

    Args:
        vehicle: The vehicle.

    Returns:
        True for a reefer, temperature limits, temperature bands or compartments.
    """
    return _cooled(vehicle)


def _cooled(vehicle: Vehicle) -> bool:
    """A temperature-controlled body: a reefer, or temperature limits, bands or compartments."""
    return (
        vehicle.body_type is BodyType.REEFER
        or vehicle.body_temperature_min_c is not None
        or vehicle.multi_temperature is not None
        or any(z.kind is ZoneKind.TEMPERATURE_COMPARTMENT for z in vehicle.zones)
    )


def clearances(vehicle: Vehicle, rules: RuleSet) -> Clearances | None:
    """The air gaps the engine keeps free in ``vehicle`` (TE-03, ADR-0063 section 3).

    Args:
        vehicle: The vehicle as given.
        rules: The combined rule set; its ``airflow`` section gives the defaults.

    Returns:
        For a cooled body the vehicle's own gaps, each one left out taking the rule set's
        default (a default the rule set does not define counts as 0: the validator flags it);
        ``None`` for any other body. A default larger than the body leaves no room: nothing is
        loaded (conservative).
    """
    if not _cooled(vehicle):
        return None
    own = vehicle.airflow

    def value(field: str) -> float:
        # The vehicle's value, else the rule set's default (none for the walls).
        declared = getattr(own, field) if own is not None else None
        if declared is not None:
            return float(declared)
        sourced = getattr(rules.airflow, field, None)
        return float(sourced.value) if sourced is not None else 0.0

    return Clearances(value("ceiling_cm"), value("front_cm"), value("rear_cm"),
                      value("walls_cm"))  # fmt: skip


def _slab(label: str, low: tuple[float, float, float],
          high: tuple[float, float, float]) -> Zone:  # fmt: skip
    return Zone.model_validate({
        "label": label, "kind": ZoneKind.AIRFLOW_CLEARANCE, "forbidden": True,
        "region": {"origin": {"x_cm": low[0], "y_cm": low[1], "z_cm": low[2]},
                   "size": {"length_cm": high[0] - low[0], "width_cm": high[1] - low[1],
                            "height_cm": high[2] - low[2]}},
    })  # fmt: skip


def _zones(vehicle: Vehicle, gaps: Clearances) -> list[Zone]:
    length, width, height = vehicle.interior.as_tuple()
    # Each slab is clipped to the body: a default larger than a small body fills it.
    gaps = Clearances(min(gaps.ceiling_cm, height), min(gaps.front_cm, length),
                      min(gaps.rear_cm, length), min(gaps.walls_cm, width))  # fmt: skip
    zones = []
    if gaps.ceiling_cm > 0:
        zones.append(_slab("air gap ceiling", (0.0, 0.0, height - gaps.ceiling_cm),
                           (length, width, height)))  # fmt: skip
    if gaps.front_cm > 0:
        zones.append(_slab("air gap front", (0.0, 0.0, 0.0), (gaps.front_cm, width, height)))
    if gaps.rear_cm > 0:
        zones.append(_slab("air gap rear", (length - gaps.rear_cm, 0.0, 0.0),
                           (length, width, height)))  # fmt: skip
    if gaps.walls_cm > 0:
        zones.append(_slab("air gap left wall", (0.0, 0.0, 0.0),
                           (length, gaps.walls_cm, height)))  # fmt: skip
        zones.append(_slab("air gap right wall", (0.0, width - gaps.walls_cm, 0.0),
                           (length, width, height)))  # fmt: skip
    return zones


def _per_compartment(vehicle: Vehicle, gaps: Clearances, positions: Sequence[float],
                     default_cm: float) -> list[Zone]:  # fmt: skip
    """The evaporator layers and bulkhead return-air gaps at ``positions`` (ADR-0069)."""
    layout = vehicle.multi_temperature
    if layout is None or not positions:
        return []
    length, width, height = vehicle.interior.as_tuple()
    zones = []
    ceiling = min(gaps.ceiling_cm, height)
    for band in layout.bands:
        e = band.evaporator
        if e is not None and e.length_cm > 0:
            depth = min(e.drop_cm + ceiling, height)
            zones.append(_slab(f"evaporator {e.label}", (e.x_cm, 0.0, height - depth),
                               (e.x_cm + e.length_cm, width, height)))  # fmt: skip
    backs = [x + b.thickness_cm for b, x in zip(layout.bulkheads, positions, strict=True)]
    for k, (bulkhead, x) in enumerate(zip(layout.bulkheads, positions, strict=True)):
        gap = bulkhead.return_gap_cm if bulkhead.return_gap_cm is not None else default_cm
        if gap <= 0:
            continue
        start = backs[k - 1] if k > 0 else 0.0
        stop = positions[k + 1] if k + 1 < len(positions) else length
        name = f"return air {bulkhead.label[:90]}"
        if x - start > 0:
            zones.append(
                _slab(f"{name} front", (max(start, x - gap), 0.0, 0.0), (x, width, height))
            )
        if stop - backs[k] > 0:
            zones.append(_slab(f"{name} rear", (backs[k], 0.0, 0.0),
                               (min(stop, backs[k] + gap), width, height)))  # fmt: skip
    return zones


def with_airflow(vehicle: Vehicle, rules: RuleSet, bulkheads: Sequence[float] = ()) -> Vehicle:
    """The vehicle with its air gaps appended as forbidden zones, or ``vehicle`` itself.

    Args:
        vehicle: The vehicle, possibly already carrying derived compartments (ADR-0062).
        rules: The combined rule set.
        bulkheads: The chosen bulkhead positions (cm), for the evaporator layers and the
            return-air gaps of a multi-temperature layout (ADR-0069); empty for none.

    Returns:
        A copy with the ``airflow_clearance`` zones appended, or the same vehicle when it keeps
        no gap.
    """
    gaps = clearances(vehicle, rules)
    if gaps is None:
        return vehicle
    # A bulkhead's return gap, when not declared: the larger of the body's rear gap and the rule
    # set's default, so a body without a rear gap does not give its bulkheads none (DM-03).
    sourced = rules.airflow.rear_cm
    default = max(gaps.rear_cm, float(sourced.value) if sourced is not None else 0.0)
    zones = _zones(vehicle, gaps) + _per_compartment(vehicle, gaps, bulkheads, default)
    if not zones:
        return vehicle
    # model_copy skips validation: the zones are derived within the body (domain bounds).
    return vehicle.model_copy(update={"zones": (*vehicle.zones, *zones)})
