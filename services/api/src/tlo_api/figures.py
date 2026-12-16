"""Key figures of a checked plan: space, mass and axle loads (RE-01, RE-02, CF-06).

The axle loads come from the independent validator with the limits it checked them against, so a
figure above its limit always goes with a refused plan. Clients show these figures and never
compute loads themselves (ADR-0037).
"""

from __future__ import annotations

from math import fsum
from typing import Annotated

from pydantic import BaseModel, Field
from tlo_domain.plan import LoadPlan
from tlo_validator.axles import load_states, support_loads

from tlo_api.planning import Checked

__all__ = ["AxleFigure", "PlanFigures", "plan_figures", "units_total", "volume_share"]

Kilograms = Annotated[float, Field(ge=0)]


class AxleFigure(BaseModel):
    """The highest load on an axle group, kingpin or coupling with the full load (RE-02).

    ``limit_kg`` is the lower of the manufacturer's and the legal limit; ``null`` when the legal
    limit is unknown (the plan is then refused). ``load_kg`` is negative when the support lifts
    off.
    """

    tractor: bool
    label: str
    load_kg: float
    limit_kg: Kilograms | None


class PlanFigures(BaseModel):
    """What the top bar of a plan shows (CF-06).

    ``units_total`` counts the loaded and the unloaded units and the pieces of lines that could
    not be planned (missing data). ``mass_kg`` is the highest mass the mass ranges allow.
    ``volume_share`` is the sum of the units' bounding boxes over the cargo space (0 to 1).
    ``axles`` is empty when the vehicle has no axle data or nothing is loaded.
    """

    units_loaded: int
    units_total: int
    mass_kg: Kilograms
    payload_kg: Kilograms
    volume_share: Annotated[float, Field(ge=0)]
    axles: list[AxleFigure]


def units_total(plan: LoadPlan) -> int:
    """Units of the whole load list: loaded, left out, and pieces of lines never planned.

    Args:
        plan: The plan.

    Returns:
        The number the loaded units are compared with, so missing data never looks like a
        complete load (CA-06).
    """
    excluded = sum(line.quantity for line in plan.excluded_lines)
    return len(plan.placements) + len(plan.unplaced) + excluded


def volume_share(plan: LoadPlan) -> float:
    """Volume of the placed units' bounding boxes over the interior volume of the vehicle.

    Args:
        plan: The plan.

    Returns:
        The share, 0 for an empty vehicle and 1 for a full one. Wheel arches and other zones are
        not taken off the interior, so the share is never too high.
    """
    boxes = [plan.placed_box(p).size.as_tuple() for p in plan.placements]
    length, width, height = plan.vehicle.interior.as_tuple()
    return fsum(x * y * z for x, y, z in boxes) / (length * width * height)


def plan_figures(checked: Checked) -> PlanFigures:
    """The key figures of a plan the validator checked.

    Args:
        checked: The plan with the rule set it was checked with.

    Returns:
        The figures. A plan checked without a rule set has no axle figures: their limits would
        be unknown.
    """
    plan = checked.plan
    states = load_states(plan)
    axles = support_loads(plan, checked.rules) if checked.rules is not None else ()
    return PlanFigures(
        units_loaded=len(plan.placements),
        units_total=units_total(plan),
        mass_kg=states[0].mass_kg if states else 0.0,
        payload_kg=plan.vehicle.weights.payload_kg,
        volume_share=volume_share(plan),
        axles=[
            AxleFigure(tractor=a.tractor, label=a.label, load_kg=a.load_kg, limit_kg=a.limit_kg)
            for a in axles
        ],
    )
