"""Key figures of a checked plan: space, mass, axle loads and value (RE-01, RE-02, CF-06, MA-08).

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
from tlo_validator.compartments import bulkhead_masses

from tlo_api.planning import Checked

__all__ = [
    "AxleFigure",
    "BulkheadFigure",
    "PlanFigures",
    "StopValue",
    "ValueFigures",
    "floor_share",
    "handling_runs",
    "plan_figures",
    "plan_values",
    "units_total",
    "volume_share",
]

#: Height up to which a placed unit counts as standing on the floor (cm): a rounding margin.
_ON_FLOOR_CM = 1e-6

Kilograms = Annotated[float, Field(ge=0)]

#: An amount in the list's currency, never negative.
Amount = Annotated[float, Field(ge=0)]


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


class BulkheadFigure(BaseModel):
    """The declared mass of a movable bulkhead, as the figures show it (RE-01, TE-02, P2.85).

    ``in_tare`` true: the tare includes it, it only shifts mass (its moment is in the axle
    loads) and ``payload_kg`` is 0. False: it takes payload. Null: unknown, counted in the
    payload to be safe (ADR-0071). A bulkhead without a declared mass is not listed.
    """

    label: str
    mass_kg: Kilograms
    in_tare: bool | None
    payload_kg: Kilograms


class StopValue(BaseModel):
    """The declared value loaded for one stop (``stop_id`` null: units without a stop)."""

    stop_id: str | None
    loaded: Amount


class ValueFigures(BaseModel):
    """Declared value of the load list and of what the plan loads (MA-08, ADR-0065).

    Reporting only: the value never changes a safety check. ``currency`` is the list's ISO 4217
    code, null when the list does not state one. ``total`` sums the value of every object of
    the list, loaded or not; ``loaded`` only the objects the plan loads complete: a dismantled
    object counts when all its parts are loaded, never partly. ``by_stop`` lists every stop
    with a valued line (0 when nothing of it is loaded) in the stop sequence, units without a
    stop last.
    """

    currency: str | None
    total: Amount
    loaded: Amount
    by_stop: list[StopValue]


class PlanFigures(BaseModel):
    """What the top bar of a plan shows (CF-06).

    ``units_total`` counts the loaded and the unloaded units and the pieces of lines that could
    not be planned (missing data). ``mass_kg`` is the highest mass the mass ranges allow.
    ``volume_share`` is the sum of the units' bounding boxes over the cargo space (0 to 1).
    ``axles`` is empty when the vehicle has no axle data or nothing is loaded. ``values`` is
    null when no line of the list declares a value. ``bulkheads`` lists the declared masses of
    the movable bulkheads; ``payload_used_kg`` is ``mass_kg`` plus the bulkheads that take
    payload, the figure compared with ``payload_kg`` (P2.85).
    """

    units_loaded: int
    units_total: int
    mass_kg: Kilograms
    payload_kg: Kilograms
    volume_share: Annotated[float, Field(ge=0)]
    axles: list[AxleFigure]
    values: ValueFigures | None = None
    bulkheads: list[BulkheadFigure] = []
    payload_used_kg: Kilograms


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


def floor_share(plan: LoadPlan) -> float:
    """Footprint of the units standing on the floor over the floor area of the vehicle (CA-05).

    Args:
        plan: The plan.

    Returns:
        The share, 0 for an empty vehicle. Units on top of others are not counted, so a stacked
        load shows a lower share than its volume share; wheel arches are not taken off the
        floor, so the share is never too high.
    """
    boxes = [plan.placed_box(p) for p in plan.placements]
    footprints = [b.size.as_tuple() for b in boxes if b.origin.z_cm <= _ON_FLOOR_CM]
    length, width, _ = plan.vehicle.interior.as_tuple()
    return fsum(x * y for x, y, _ in footprints) / (length * width)


def handling_runs(plan: LoadPlan) -> int:
    """Article or orientation changes along the loading sequence (CA-05, ADR-0058).

    Counts the runs of consecutive loading steps with the same article, the same stop and the
    same placed size, the key the walls builder groups by. A proxy for the effort of loading,
    never a time: each new run is a change of article or of orientation for the loader
    (specification sections 6.1 and 6.3: identical parcels grouped, walls and layers load
    faster). Two rotations that give the same box are no change. It ignores how the units are
    handled (fork-lift or by hand) and the loading height.

    Args:
        plan: The plan.

    Returns:
        0 for an empty plan, otherwise between 1 and the number of loaded units.
    """
    runs = 0
    previous: tuple[str, int | None, tuple[float, float, float]] | None = None
    for placement in plan.loading_sequence():
        unit = plan.unit(placement.unit_id)
        key = (unit.article.model_dump_json(), unit.stop_sequence,
               plan.placed_box(placement).size.as_tuple())  # fmt: skip
        if key != previous:
            runs += 1
        previous = key
    return runs


def plan_values(plan: LoadPlan) -> ValueFigures | None:
    """The declared value of the list and of the objects the plan loads (MA-08, CA-04).

    An object is one item of a line: its unit, or all the parts of its dismantled form, whose
    unit ids share the object's ``line/n`` prefix. It counts as loaded when it has a placement
    and none of its units is left out.

    Args:
        plan: The plan.

    Returns:
        The figures, or None when no line declares a value.
    """
    load_list = plan.load_list
    valued = {line.id: line for line in load_list.lines if line.value is not None}
    if not valued:
        return None
    total = fsum(line.value * line.quantity for line in valued.values() if line.value)

    def object_of(unit_id: str) -> str:
        return "/".join(unit_id.split("/")[:2])

    left_out = {object_of(u.unit_id) for u in plan.unplaced}
    loaded: dict[str, str] = {}
    for placement in plan.placements:
        unit = plan.unit(placement.unit_id)
        key = object_of(placement.unit_id)
        if unit.line_id in valued and key not in left_out:
            loaded[key] = unit.line_id
    sequence = {s.id: s.sequence for s in load_list.stops}
    # Every stop with a valued line is listed, 0 when nothing of it is loaded.
    by_stop: dict[str | None, list[float]] = {line.stop_id: [] for line in valued.values()}
    for line_id in loaded.values():
        line = valued[line_id]
        by_stop.setdefault(line.stop_id, []).append(line.value or 0.0)
    order = sorted(by_stop, key=lambda s: (s is None, sequence.get(s or "", 0)))
    return ValueFigures(
        currency=load_list.currency,
        total=total,
        loaded=fsum(v for values in by_stop.values() for v in values),
        by_stop=[StopValue(stop_id=s, loaded=fsum(by_stop[s])) for s in order],
    )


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
    mass = states[0].mass_kg if states else 0.0
    bulkheads = [BulkheadFigure(label=b.label, mass_kg=b.mass_kg, in_tare=b.in_tare,
                                payload_kg=b.payload_kg)
                 for b in bulkhead_masses(plan.vehicle)]  # fmt: skip
    return PlanFigures(
        units_loaded=len(plan.placements),
        units_total=units_total(plan),
        mass_kg=mass,
        payload_kg=plan.vehicle.weights.payload_kg,
        volume_share=volume_share(plan),
        axles=[
            AxleFigure(tractor=a.tractor, label=a.label, load_kg=a.load_kg, limit_kg=a.limit_kg)
            for a in axles
        ],
        values=plan_values(plan),
        bulkheads=bulkheads,
        payload_used_kg=mass + fsum(b.payload_kg for b in bulkheads),
    )
