"""Air-flow clearances of a reefer (TE-03, ADR-0063): the validator's own version.

Derived from the vehicle and the rule set with the validator's own code (ADR-0004), as written
in ``docs/algorithms.md``:

- **Which vehicles.** Only a ``reefer`` body keeps air gaps. Its own ``airflow`` values apply;
  without them the rule set's ``airflow`` defaults do, with no gap along the side walls
  (ribbed or ducted walls assumed), and one ``estimated_data`` warning says so. A default the
  rule set lacks is not checked (DM-03): one ``estimated_data`` warning names it.
- **The gaps.** Full slabs of the cargo space, each clipped to the body: under the ceiling
  ``z >= H - ceiling``, in front of the refrigeration unit ``x <= front``, in front of the doors
  ``x >= L - rear``, along each side wall ``y <= walls`` and ``y >= W - walls``.
- **The rule.** No unit may enter a gap by more than the tolerance: one ``airflow`` error per
  gap with every unit in it. A hard constraint: temperature control is one (CLAUDE.md §2).

A movable bulkhead may cross a gap (ADR-0062); goods may not.
"""

from __future__ import annotations

from typing import Final

from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyType, Vehicle

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM, extents

__all__ = ["airflow_gaps", "check_airflow"]

#: Units named in one message; the rest are counted (the message length is bounded).
_NAMED: Final = 5

#: Rule-set fields of the defaults, with the name a warning gives them.
_DEFAULTS: Final = (("ceiling_cm", "ceiling"), ("front_cm", "front"), ("rear_cm", "rear"))

Box = tuple[tuple[float, float, float], tuple[float, float, float]]


def _sizes(vehicle: Vehicle, rules: RuleSet) -> tuple[dict[str, float], list[str]] | None:
    """The gap sizes (cm) by name and the defaults missing from the rule set, or ``None``."""
    if vehicle.body_type is not BodyType.REEFER:
        return None
    own = vehicle.airflow
    if own is not None:
        return ({"ceiling": own.ceiling_cm, "front": own.front_cm, "rear": own.rear_cm,
                 "walls": own.walls_cm}, [])  # fmt: skip
    sizes = {"walls": 0.0}
    missing = []
    for field, name in _DEFAULTS:
        sourced = getattr(rules.airflow, field)
        if sourced is None:
            missing.append(name)
            sizes[name] = 0.0
        else:
            sizes[name] = float(sourced.value)
    return sizes, missing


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
    sizes = found[0]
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
    sizes, missing = found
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
    if plan.vehicle.airflow is None:
        used = ", ".join(f"{n} {sizes[n]:g} cm" for _, n in _DEFAULTS if n not in missing)
        result.append(_violation(
            ViolationCode.ESTIMATED_DATA, Severity.WARNING,
            f"air-flow clearances not declared: rule-set defaults used ({used or 'none'}); side "
            "walls assumed ribbed, no wall gap (TE-03)", [],
        ))  # fmt: skip
    if missing:
        result.append(_violation(
            ViolationCode.ESTIMATED_DATA, Severity.WARNING,
            f"air-flow clearances not checked: the rule set gives no {', '.join(missing)} gap "
            "(TE-03)", [],
        ))  # fmt: skip
    return tuple(result)


def _violation(code: ViolationCode, severity: Severity, message: str,
               unit_ids: list[str]) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids})  # fmt: skip
