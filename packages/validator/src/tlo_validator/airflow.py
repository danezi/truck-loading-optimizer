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

A movable bulkhead may cross a gap (ADR-0062); goods may not.
"""

from __future__ import annotations

from typing import Final, NamedTuple

from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyType, Vehicle, ZoneKind

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM, extents

__all__ = ["airflow_gaps", "check_airflow"]

#: Units named in one message; the rest are counted (the message length is bounded).
_NAMED: Final = 5

#: Rule-set fields of the defaults, with the name a warning gives them.
_DEFAULTS: Final = (("ceiling_cm", "ceiling"), ("front_cm", "front"), ("rear_cm", "rear"))

Box = tuple[tuple[float, float, float], tuple[float, float, float]]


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


def airflow_gaps(vehicle: Vehicle, rules: RuleSet) -> list[tuple[str, Box]]:
    """The air gaps of a vehicle as named boxes (cm); empty when it keeps none.

    Args:
        vehicle: The vehicle of the plan.
        rules: The combined rule set (its ``airflow`` defaults).

    Returns:
        ``(name, (low, high))`` for each gap of positive size, clipped to the body.
    """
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
    return [(name, box) for name, size, box in boxes if size > 0]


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
    result = []
    for name, box in airflow_gaps(plan.vehicle, rules):
        inside = sorted(e.label for e in placed if _enters(e.low, e.high, box))
        if inside:
            size = sizes["walls" if name.endswith("wall") else name]
            result.append(_violation(
                ViolationCode.AIRFLOW, Severity.ERROR,
                f"{_named(inside)} block the {name} air gap of {size:g} cm (TE-03)", inside,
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


def _violation(code: ViolationCode, severity: Severity, message: str,
               unit_ids: list[str]) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids})  # fmt: skip
