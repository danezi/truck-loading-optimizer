"""Floor pressure and forklift floor load (ST-02, FL-05, ADR-0059).

The validator's own check of the cargo floor, from the geometry of the plan alone (ADR-0004).

- **Floor pressure (hard).** Every unit standing on the floor presses with its column mass: its
  own high mass plus the static load resting on it, from the validator's load paths (EM-03,
  :func:`tlo_validator.loads.propagate_loads`), divided by its contact area. Above
  ``Floor.max_load_kg_per_m2`` it is a ``floor_load`` error. A kg/m² rating is a uniformly
  distributed load, so the pressure under each unit is the measure; it also bounds the average
  over any window of the floor, so no averaging is done (averaging only dilutes a concentrated
  load). No dynamic factor: the rating is for the payload in transport. In the lashing mode the
  clamp force of the listed straps adds to the column (ADR-0079 rule 14).
- **Contact area.** The footprint for boxes, bags, long goods, crates, containers and IBCs; the
  pallet base for pallets (not the overhanging load; the usual reading of a kg/m² rating, the
  EPAL bottom deck itself touches about 43 % of the base, secondary source); the disc
  ``π d² / 4`` for a standing cylinder. A lying cylinder, a machine and a roll cage touch the
  floor on a line, feet or castors the model does not describe: they are checked on their
  footprint, a lower bound of the true pressure, and each gets an ``estimated_data`` warning.
- **Forklift (warning).** A forklift driving into the cargo space with a pallet or an IBC, on
  the floor or stacked, puts an estimated front-axle load of ``2000 kg + 1.5 x the unit's high
  mass`` on the floor (engineering estimate for trucks up to 2.5 t capacity, to verify against
  VDI 2198 type sheets; secondary source). Above ``Floor.max_forklift_axle_load_kg`` it is a
  ``forklift_floor_load`` warning: load from the dock with a pallet truck or from the side. A
  unit above 2500 kg is outside the estimate's basis (a heavier truck has a heavier axle) and
  always gets the warning. Neither the plan nor the article says which equipment is used, so
  this is never an error (ADR-0059).
- **Missing ratings.** No default value (DM-03): an unknown floor rating with a unit on the
  floor gives one ``floor_not_checked`` warning carrying the highest unit pressure, to compare
  with the body plate; an unknown forklift rating with a pallet or an IBC on board gives one
  ``forklift_floor_load`` warning.

Limit (ADR-0014): the load split follows the contact areas, so a support under an eccentric
load is under-loaded.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Final

from tlo_domain.article import CylinderShape, IbcShape, MachineShape, PalletShape, RollCageShape
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import extents
from tlo_validator.loads import STANDARD_GRAVITY_M_S2, propagate_loads
from tlo_validator.stacking import _Unit
from tlo_validator.strapping import clamp_loads_n, strap_paths, strap_values

__all__ = ["FORKLIFT_LOAD_FACTOR", "FORKLIFT_RATED_CAPACITY_KG", "FORKLIFT_UNLADEN_FRONT_AXLE_KG",
           "check_floor"]  # fmt: skip

#: Front-axle load of an unladen counterbalanced forklift, in kg (engineering estimate for a
#: 2.5 t truck; to verify against VDI 2198 type sheets, ADR-0059).
FORKLIFT_UNLADEN_FRONT_AXLE_KG: Final = 2000.0

#: Front-axle load added per kg on the forks at a 500 mm load centre (estimate, ADR-0059).
FORKLIFT_LOAD_FACTOR: Final = 1.5

#: Largest load the forklift estimate is meant for, in kg (a 2.5 t truck, ADR-0059).
FORKLIFT_RATED_CAPACITY_KG: Final = 2500.0

#: Relative margin: a pressure equal to the rating passes (summation order, ADR-0059).
_RELATIVE_TOLERANCE: Final = 1e-9


def _contact_m2(unit: _Unit) -> tuple[float, bool]:
    """The contact area with the floor in m², and whether it is only a lower bound."""
    shape = unit.article.shape
    if isinstance(shape, CylinderShape) and unit.axis_vertical():
        return math.pi * shape.diameter_cm**2 / 4 / 1e4, False
    base = unit.bearing_base()
    area = (base[1] - base[0]) * (base[3] - base[2]) / 1e4
    concentrated = isinstance(shape, CylinderShape | MachineShape | RollCageShape)
    return area, concentrated


def _warning(code: ViolationCode, message: str, unit_ids: tuple[str, ...], **values: object
             ) -> Violation:  # fmt: skip
    data = {"code": code, "severity": Severity.WARNING, "message": message, "unit_ids": unit_ids}
    return Violation.model_validate({**data, **values})


def _pressures(plan: LoadPlan, units: list[_Unit], clamp_n: Mapping[str, float]
               ) -> list[tuple[_Unit, float, float, float, bool]]:  # fmt: skip
    """Per floor unit: column mass (kg), contact area (m²), pressure (kg/m²), lower bound."""
    on_top_n = propagate_loads(plan, clamp_n).on_top_n
    found = []
    for unit in units:
        column_kg = unit.article.mass_band_kg[1] + on_top_n[unit.label] / STANDARD_GRAVITY_M_S2
        area_m2, concentrated = _contact_m2(unit)
        found.append((unit, column_kg, area_m2, column_kg / area_m2, concentrated))
    return found


def _pressure(plan: LoadPlan, units: list[_Unit], limit: float,
              clamp_n: Mapping[str, float]) -> list[Violation]:  # fmt: skip
    found = []
    for unit, column_kg, area_m2, pressure, concentrated in _pressures(plan, units, clamp_n):
        if pressure > limit * (1 + _RELATIVE_TOLERANCE):
            found.append(Violation.model_validate({
                "code": ViolationCode.FLOOR_LOAD, "severity": Severity.ERROR,
                "message": f"{unit.label} puts {pressure:.0f} kg/m² on the floor "
                           f"({column_kg:.1f} kg on {area_m2:.3f} m²); the floor takes "
                           f"{limit:g} kg/m² (ST-02)",
                "unit_ids": (unit.label,), "measured": pressure, "limit": limit,
                "unit_of_measure": "kg/m²"}))  # fmt: skip
        if concentrated:
            found.append(_warning(ViolationCode.ESTIMATED_DATA,
                                  f"{unit.label} stands on a line, feet or castors: its floor "
                                  "point load is not verified, only the pressure on its "
                                  "footprint (ST-02)", (unit.label,)))  # fmt: skip
    return found


def _not_checked(plan: LoadPlan, units: list[_Unit], clamp_n: Mapping[str, float]) -> Violation:
    # The units come sorted by label and max keeps the first of equal pressures.
    unit, _, _, pressure, _ = max(_pressures(plan, units, clamp_n), key=lambda row: row[3])
    return _warning(ViolationCode.FLOOR_NOT_CHECKED,
                    f"permissible floor load unknown: floor pressure not checked; the highest is "
                    f"{pressure:.0f} kg/m² under {unit.label}, compare it with the body plate "
                    "(ST-02, FL-05)", (unit.label,), measured=pressure,
                    unit_of_measure="kg/m²")  # fmt: skip


def _forklift(units: list[_Unit], limit: float | None) -> list[Violation]:
    forkable = [u for u in units if isinstance(u.article.shape, PalletShape | IbcShape)]
    if not forkable:
        return []
    if limit is None:
        return [_warning(ViolationCode.FORKLIFT_FLOOR_LOAD,
                         "forklift floor rating unknown: no forklift in the cargo space unless "
                         "the body maker confirms it (ST-02, FL-05)",
                         tuple(u.label for u in forkable))]  # fmt: skip
    found = []
    for unit in forkable:
        mass_kg = unit.article.mass_band_kg[1]
        axle_kg = FORKLIFT_UNLADEN_FRONT_AXLE_KG + FORKLIFT_LOAD_FACTOR * mass_kg
        if mass_kg > FORKLIFT_RATED_CAPACITY_KG:
            found.append(_warning(
                ViolationCode.FORKLIFT_FLOOR_LOAD,
                f"Do not drive a forklift into the cargo space with {unit.label} "
                f"({mass_kg:g} kg) unless the truck's type sheet shows a laden front axle within "
                f"the floor rating of {limit:g} kg: the estimate covers loads up to "
                f"{FORKLIFT_RATED_CAPACITY_KG:g} kg only (ST-02, FL-05)",
                (unit.label,), limit=limit, unit_of_measure="kg"))  # fmt: skip
        elif axle_kg > limit:
            found.append(_warning(
                ViolationCode.FORKLIFT_FLOOR_LOAD,
                f"Do not drive a forklift into the cargo space with {unit.label} "
                f"({mass_kg:g} kg): estimated front axle {axle_kg:.0f} kg > floor rating "
                f"{limit:g} kg. Load from the dock with a pallet truck or from the side "
                "(ST-02, FL-05)",
                (unit.label,), measured=axle_kg, limit=limit, unit_of_measure="kg"))  # fmt: skip
    return found


@with_compartments
def check_floor(plan: LoadPlan, rules: RuleSet | None = None) -> tuple[Violation, ...]:
    """Floor pressure and forklift floor load of a plan (ST-02, FL-05, ADR-0059).

    Args:
        plan: The plan to check; loads come from its geometry, the ratings from
            ``plan.vehicle.floor``.
        rules: The rule set; needed only for a plan with straps (their clamp force).

    Returns:
        ``floor_load`` errors and ``estimated_data`` warnings by label (or one
        ``floor_not_checked`` warning with the highest unit pressure when the floor rating is
        unknown), then the ``forklift_floor_load`` warnings. An empty plan gives ``()``.

    Example:
        A 1000 kg EUR pallet (0.96 m²) on a floor rated 1000 kg/m² gives a ``floor_load``
        error of about 1042 kg/m²; at 960 kg it passes.

    Raises:
        ValueError: If the plan lists straps and ``rules`` is ``None``: their clamp force
            loads the floor and cannot be left out silently (ADR-0079).
    """
    labels = {p.unit_id: p for p in plan.placements}
    units = sorted((_Unit(box, labels[box.label], plan.unit(box.label).article)
                    for box in extents(plan)), key=lambda u: u.label)  # fmt: skip
    on_floor = [u for u in units if u.on_floor]
    if not on_floor:
        return ()
    rating = plan.vehicle.floor
    found: list[Violation] = []
    clamp_n: dict[str, float] = {}
    if plan.straps:
        if rules is None:
            raise ValueError("a plan with straps needs the rule set: their clamp force loads "
                             "the floor (ADR-0079)")  # fmt: skip
        values = strap_values(plan, rules)
        if isinstance(values, str):
            found.append(Violation.model_validate({
                "code": ViolationCode.FLOOR_LOAD, "severity": Severity.ERROR,
                "message": f"the floor load under the straps cannot be checked: the rule set "
                           f"lacks {values} (ST-02, DM-03)",
                "unit_ids": tuple(u.label for u in on_floor)}))  # fmt: skip
        else:
            clamp_n = clamp_loads_n(strap_paths(plan, values), values)
    if rating.max_load_kg_per_m2 is None:
        found.append(_not_checked(plan, on_floor, clamp_n))
    else:
        found.extend(_pressure(plan, on_floor, rating.max_load_kg_per_m2, clamp_n))
    found.extend(_forklift(units, rating.max_forklift_axle_load_kg))
    return tuple(found)
