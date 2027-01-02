"""Air-flow clearances of a reefer (TE-03, ADR-0063): the validator's own version.

Derived from the vehicle and the rule set with the validator's own code (ADR-0004), as written
in ``docs/algorithms.md``:

- **Which vehicles.** A temperature-controlled body keeps air gaps: a ``reefer``, or any body
  with temperature limits, a multi-temperature layout or a temperature compartment (a reefer
  container, for example). Its own ``airflow`` values apply, and each one below the rule
  set's default gets an ``estimated_data`` warning; without them the defaults apply, with no
  gap along the side walls (ribbed or ducted walls assumed), and one ``estimated_data``
  warning says so. A default the rule set lacks is not checked (DM-03): one warning names it.
- **The gaps.** Full slabs of the cargo space, each clipped to the body: under the ceiling
  ``z >= H - ceiling``, in front of the refrigeration unit ``x <= front``, in front of the doors
  ``x >= L - rear``, along each side wall ``y <= walls`` and ``y >= W - walls``.
- **The rule.** No unit may enter a gap by more than the tolerance: one ``airflow`` error per
  gap with every unit in it. A hard constraint: temperature control is one (CLAUDE.md §2).

With movable bulkheads (ADR-0069 section 2) the plan's positions add, as further gaps:

- **under each declared evaporator** ``[e, e + l] x [0, W] x [H - drop - ceiling, H]``;
- **at each face of each bulkhead** a return-air gap of its ``return_gap_cm`` (else the rule
  set's rear gap) across the whole cross-section, clipped to the compartment.

A bulkhead may cross the ceiling and wall gaps; a slab in the front or rear gap is a
``bulkhead_position`` error (the return air of the unit, or the doors' air). Goods may not enter
any gap.
"""

from __future__ import annotations

from typing import Final, NamedTuple

from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyType, MultiTemperatureLayout, Vehicle, ZoneKind

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM, extents

__all__ = ["airflow_gaps", "check_airflow", "cooled"]

#: Units named in one message; the rest are counted (the message length is bounded).
_NAMED: Final = 5

#: Rule-set fields of the defaults, with the name a warning gives them.
_DEFAULTS: Final = (("ceiling_cm", "ceiling"), ("front_cm", "front"), ("rear_cm", "rear"))

Box = tuple[tuple[float, float, float], tuple[float, float, float]]


def cooled(vehicle: Vehicle) -> bool:
    """Whether the body is temperature-controlled (the reading of the airflow check).

    Args:
        vehicle: The vehicle.

    Returns:
        True for a reefer body, temperature limits, a layout or a temperature compartment.
    """
    return _cooled(vehicle)


def _cooled(vehicle: Vehicle) -> bool:
    """Temperature-controlled: a reefer body, temperature limits, a layout or a compartment."""
    if vehicle.body_type is BodyType.REEFER or vehicle.multi_temperature is not None:
        return True
    if vehicle.body_temperature_min_c is not None or vehicle.body_temperature_max_c is not None:
        return True
    return any(zone.kind is ZoneKind.TEMPERATURE_COMPARTMENT for zone in vehicle.zones)


class _Sizes(NamedTuple):
    """The gap sizes (cm) by name, the gaps given by the vehicle, the defaults missing."""

    sizes: dict[str, float]
    declared: frozenset[str]
    missing: list[str]


def _sizes(vehicle: Vehicle, rules: RuleSet) -> _Sizes | None:
    """The gaps of a cooled body: declared values, else the defaults; ``None`` if not cooled."""
    if not _cooled(vehicle):
        return None
    own = vehicle.airflow
    given = {"ceiling": own.ceiling_cm, "front": own.front_cm, "rear": own.rear_cm,
             "walls": own.walls_cm} if own is not None else {}  # fmt: skip
    declared = frozenset(name for name, value in given.items() if value is not None)
    sizes = {"walls": given.get("walls") or 0.0}
    missing = []
    for field, name in _DEFAULTS:
        value = given.get(name)
        sourced = getattr(rules.airflow, field)
        if value is not None:
            sizes[name] = value
        elif sourced is None:
            missing.append(name)
            sizes[name] = 0.0
        else:
            sizes[name] = float(sourced.value)
    return _Sizes(sizes, declared, missing)


def airflow_gaps(vehicle: Vehicle, rules: RuleSet,
                 positions: tuple[float, ...] = ()) -> list[tuple[str, Box]]:  # fmt: skip
    """The air gaps of a vehicle as named boxes (cm); empty when it keeps none.

    Args:
        vehicle: The vehicle of the plan.
        rules: The combined rule set (its ``airflow`` defaults).
        positions: The plan's bulkhead positions (cm), for the evaporator and return-air gaps
            of a multi-temperature layout (ADR-0069); empty without one.

    Returns:
        ``(name, (low, high))`` for each gap of positive size, clipped to the body.
    """
    return [(name, box) for name, _, box in _gaps(vehicle, rules, positions)]


def _gaps(vehicle: Vehicle, rules: RuleSet,
          positions: tuple[float, ...]) -> list[tuple[str, float, Box]]:  # fmt: skip
    """The named gaps with their size (cm) and box."""
    found = _sizes(vehicle, rules)
    if found is None:
        return []
    sizes = found.sizes
    length, width, height = vehicle.interior.as_tuple()
    ceiling = min(sizes["ceiling"], height)
    front, rear = min(sizes["front"], length), min(sizes["rear"], length)
    walls = min(sizes["walls"], width)
    boxes: list[tuple[str, float, Box]] = [
        ("ceiling", ceiling, ((0.0, 0.0, height - ceiling), (length, width, height))),
        ("front", front, ((0.0, 0.0, 0.0), (front, width, height))),
        ("rear", rear, ((length - rear, 0.0, 0.0), (length, width, height))),
        ("left wall", walls, ((0.0, 0.0, 0.0), (length, walls, height))),
        ("right wall", walls, ((0.0, width - walls, 0.0), (length, width, height))),
    ]
    layout = vehicle.multi_temperature
    if layout is not None and positions:
        boxes += _evaporator_gaps(layout, vehicle, ceiling)
        # Without a declared gap, the larger of the body's rear gap and the rule set's default:
        # a body with no rear gap must not silently give a bulkhead none (DM-03, ADR-0069).
        sourced = rules.airflow.rear_cm
        default = max(sizes["rear"], float(sourced.value) if sourced is not None else 0.0)
        boxes += _return_gaps(layout, vehicle, positions, default)
    return [(name, size, box) for name, size, box in boxes if size > 0]


def _evaporator_gaps(layout: MultiTemperatureLayout, vehicle: Vehicle,
                     ceiling: float) -> list[tuple[str, float, Box]]:  # fmt: skip
    """The air layer under each declared evaporator, the whole width (ADR-0069 section 2)."""
    _, width, height = vehicle.interior.as_tuple()
    found: list[tuple[str, float, Box]] = []
    for band in layout.bands:
        e = band.evaporator
        if e is None or e.length_cm <= 0:
            continue
        depth = min(e.drop_cm + ceiling, height)
        box = ((e.x_cm, 0.0, height - depth), (e.x_cm + e.length_cm, width, height))
        found.append((f"air under evaporator {e.label}", depth, box))
    return found


def _return_gaps(layout: MultiTemperatureLayout, vehicle: Vehicle, positions: tuple[float, ...],
                 default: float) -> list[tuple[str, float, Box]]:  # fmt: skip
    """The return-air gap at both faces of each bulkhead, clipped to its compartment."""
    length, width, height = vehicle.interior.as_tuple()
    backs = [x + b.thickness_cm for b, x in zip(layout.bulkheads, positions, strict=True)]
    found: list[tuple[str, float, Box]] = []
    for k, (bulkhead, x) in enumerate(zip(layout.bulkheads, positions, strict=True)):
        gap = bulkhead.return_gap_cm if bulkhead.return_gap_cm is not None else default
        start = backs[k - 1] if k > 0 else 0.0
        stop = positions[k + 1] if k + 1 < len(positions) else length
        front = ((max(start, x - gap), 0.0, 0.0), (x, width, height))
        rear = ((backs[k], 0.0, 0.0), (min(stop, backs[k] + gap), width, height))
        found.append((f"return-air gap at the front face of bulkhead {bulkhead.label}", gap, front))
        found.append((f"return-air gap at the rear face of bulkhead {bulkhead.label}", gap, rear))
    return found


def _enters(low: tuple[float, ...], high: tuple[float, ...], box: Box) -> bool:
    return all(min(high[i], box[1][i]) - max(low[i], box[0][i]) > TOLERANCE_CM for i in range(3))


def _named(ids: list[str]) -> str:
    shown = ", ".join(ids[:_NAMED])
    rest = len(ids) - _NAMED
    return f"{shown} and {rest} more" if rest > 0 else shown


@with_compartments
def check_airflow(plan: LoadPlan, rules: RuleSet) -> tuple[Violation, ...]:
    """The units of a reefer stay out of its air gaps (TE-03, ADR-0063).

    Args:
        plan: The plan to check.
        rules: The combined rule set; its ``airflow`` section gives the defaults.

    Returns:
        One ``airflow`` error per gap with units in it (ceiling, front, rear, left wall, right
        wall), then the ``estimated_data`` warnings: defaults used, defaults missing.
    """
    found = _sizes(plan.vehicle, rules)
    if found is None:
        return ()
    sizes, declared, missing = found
    placed = list(extents(plan))
    result = _slabs_in_gaps(plan, rules)
    for name, size, box in _gaps(plan.vehicle, rules, plan.bulkhead_positions_cm):
        inside = sorted(e.label for e in placed if _enters(e.low, e.high, box))
        if inside:
            result.append(_violation(
                ViolationCode.AIRFLOW, Severity.ERROR,
                f"{_named(inside)} block the {_gap_name(name)} of {size:g} cm (TE-03)", inside,
            ))  # fmt: skip
    defaulted = [n for _, n in _DEFAULTS if n not in declared and n not in missing]
    if defaulted or "walls" not in declared:
        how = "not declared" if not declared else "partly declared"
        parts = []
        if defaulted:
            used = ", ".join(f"{n} {sizes[n]:g} cm" for n in defaulted)
            parts.append(f"rule-set defaults used ({used})")
        if "walls" not in declared:
            parts.append("side walls assumed ribbed, no wall gap")
        result.append(_violation(
            ViolationCode.ESTIMATED_DATA, Severity.WARNING,
            f"air-flow clearances {how}: {'; '.join(parts)} (TE-03)", [],
        ))  # fmt: skip
    result += _below_defaults(sizes, declared, rules)
    result += _return_below_default(plan.vehicle, rules)
    if missing:
        result.append(_violation(
            ViolationCode.ESTIMATED_DATA, Severity.WARNING,
            f"air-flow clearances not checked: the rule set gives no {', '.join(missing)} gap "
            "(TE-03)", [],
        ))  # fmt: skip
    return tuple(result)


def _below_defaults(sizes: dict[str, float], declared: frozenset[str],
                    rules: RuleSet) -> list[Violation]:  # fmt: skip
    """One warning per declared gap smaller than the rule set's default (ADR-0063 section 3)."""
    found = []
    for field, name in _DEFAULTS:
        default = getattr(rules.airflow, field)
        if name not in declared or default is None:
            continue
        if sizes[name] < float(default.value) - TOLERANCE_CM:
            found.append(_violation(
                ViolationCode.ESTIMATED_DATA, Severity.WARNING,
                f"declared {name} air gap {sizes[name]:g} cm is below the default "
                f"{float(default.value):g} cm: check the body, or that the unit is off (TE-03)",
                [],
            ))  # fmt: skip
    return found


def _gap_name(name: str) -> str:
    """How a message names a gap: the body's gaps by their place, the others as they are."""
    return name if name.startswith(("return-air", "air under")) else f"{name} air gap"


def _slabs_in_gaps(plan: LoadPlan, rules: RuleSet) -> list[Violation]:
    """A bulkhead slab in the front or rear gap blocks that air (TE-03, ADR-0069 section 2)."""
    layout = plan.vehicle.multi_temperature
    if layout is None or not plan.bulkhead_positions_cm:
        return []
    ends = {name: box for name, _, box in _gaps(plan.vehicle, rules, ())
            if name in ("front", "rear")}  # fmt: skip
    found = []
    for bulkhead, x in zip(layout.bulkheads, plan.bulkhead_positions_cm, strict=True):
        for name, (low, high) in ends.items():
            if min(x + bulkhead.thickness_cm, high[0]) - max(x, low[0]) > TOLERANCE_CM:
                found.append(_violation(
                    ViolationCode.BULKHEAD_POSITION, Severity.ERROR,
                    f"bulkhead {bulkhead.label} at {x:g} cm: stands in the {name} air gap of "
                    f"{high[0] - low[0]:g} cm (TE-03)", [],
                ))  # fmt: skip
    return found


def _return_below_default(vehicle: Vehicle, rules: RuleSet) -> list[Violation]:
    """One warning per declared return-air gap below the rule set's rear gap (ADR-0069)."""
    layout, default = vehicle.multi_temperature, rules.airflow.rear_cm
    if layout is None or default is None:
        return []
    found = []
    for bulkhead in layout.bulkheads:
        gap = bulkhead.return_gap_cm
        if gap is not None and gap < float(default.value) - TOLERANCE_CM:
            found.append(_violation(
                ViolationCode.ESTIMATED_DATA, Severity.WARNING,
                f"declared return-air gap of bulkhead {bulkhead.label} {gap:g} cm is below the "
                f"default {float(default.value):g} cm: check the body (TE-03)", [],
            ))  # fmt: skip
    return found


def _violation(code: ViolationCode, severity: Severity, message: str,
               unit_ids: list[str]) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids})  # fmt: skip
