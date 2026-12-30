"""Movable bulkheads: the engine's own compartments and its choice of positions (TE-02, ADR-0062).

The definition is written in ``docs/algorithms.md`` and implemented here independently of the
validator (ADR-0004): bulkhead ``k`` at ``x_k`` is a forbidden full-width, full-height slab of
its thickness, and compartment ``j`` runs from the back of the bulkhead in front of it (or the
headboard) to the front of the next one (or the doors), with the band ``bands[j]``.

The engine chooses the positions from each bulkhead's grid: an estimate of the floor each band
needs gives ideal positions, the admissible layouts nearest to them are built, and the best plan
wins (:func:`tlo_engine.construct.build_plan`).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from typing import Final

from tlo_domain.load_list import ExpandedUnit
from tlo_domain.vehicle import (
    GRID_TOLERANCE_CM,
    CompartmentBand,
    MultiTemperatureLayout,
    Vehicle,
    Wall,
    Zone,
    ZoneKind,
    on_grid,
)

from tlo_engine.geometry import TOLERANCE_CM

__all__ = [
    "Slab",
    "admissible",
    "band_count",
    "bulkhead_payload_kg",
    "candidate_layouts",
    "compartment_rank",
    "effective_vehicle",
    "slabs",
]

#: A bulkhead slab: low corner, high corner and the x from which a unit lies behind it.
Slab = tuple[tuple[float, float, float], tuple[float, float, float], float]

#: Slack of the evaporator bounds (cm): the engine is stricter than the validator's tolerance.
_EVAPORATOR_SLACK_CM: Final = 1e-6


def _crossable(zone: Zone, vehicle: Vehicle) -> bool:
    """An air-flow clearance a bulkhead may cross: under the whole ceiling or a wall channel.

    ADR-0069 section 2: the bulkhead seals the compartments there. A return-air gap, the air
    under an evaporator or any local clearance is an obstacle. Compared without slack, so the
    engine crosses no clearance the validator would refuse.
    """
    if zone.kind is not ZoneKind.AIRFLOW_CLEARANCE:
        return False
    length, width, height = vehicle.interior.as_tuple()
    low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
    if low[0] > 0 or high[0] < length:
        return False
    if low[1] <= 0 and high[1] >= width:
        return high[2] >= height and low[2] > TOLERANCE_CM
    # A wall channel touches exactly one side wall, clearly, and is narrower than half the body:
    # judged with the validator's tolerance on the strict side.
    narrow = high[1] - low[1] < width / 2 - TOLERANCE_CM
    left = low[1] <= 0 and high[1] < width - TOLERANCE_CM
    right = high[1] >= width and low[1] > TOLERANCE_CM
    return narrow and (left or right)


def _layout(vehicle: Vehicle) -> MultiTemperatureLayout:
    layout = vehicle.multi_temperature
    if layout is None:
        raise ValueError("the vehicle has no movable bulkheads")
    return layout


def _region(x0: float, x1: float, vehicle: Vehicle) -> dict[str, object]:
    _, width, height = vehicle.interior.as_tuple()
    return {"origin": {"x_cm": x0, "y_cm": 0.0, "z_cm": 0.0},
            "size": {"length_cm": x1 - x0, "width_cm": width, "height_cm": height}}  # fmt: skip


def _compartment(band: CompartmentBand, x0: float, x1: float, vehicle: Vehicle) -> Zone:
    return Zone.model_validate({
        "label": band.label, "kind": ZoneKind.TEMPERATURE_COMPARTMENT, "forbidden": False,
        "region": _region(x0, x1, vehicle), "temperature_min_c": band.temperature_min_c,
        "temperature_max_c": band.temperature_max_c,
    })  # fmt: skip


def effective_vehicle(vehicle: Vehicle, positions: Sequence[float]) -> Vehicle:
    """The vehicle with the zones of its bulkheads at ``positions`` and its compartments.

    A rigid bulkhead is a ``movable_bulkhead`` zone (a solid partition, ADR 7.5.4 (a)); a
    curtain an ``other`` zone. A vehicle without a layout is returned unchanged.

    Args:
        vehicle: The vehicle as given.
        positions: Front face x of each bulkhead (cm), front to back; admissible
            (:func:`admissible`).

    Returns:
        A copy with the derived zones appended, or ``vehicle`` itself (also without
        positions: no layout was chosen).
    """
    layout = vehicle.multi_temperature
    if layout is None or not positions:
        return vehicle
    zones = list(vehicle.zones)
    front = 0.0
    for bulkhead, band, x in zip(layout.bulkheads, layout.bands[:-1], positions, strict=True):
        zones.append(_compartment(band, front, x, vehicle))
        front = x + bulkhead.thickness_cm
        zones.append(Zone.model_validate({
            "label": f"bulkhead {bulkhead.label}", "forbidden": True,
            "kind": ZoneKind.MOVABLE_BULKHEAD if bulkhead.rigid else ZoneKind.OTHER,
            "region": _region(x, front, vehicle),
        }))  # fmt: skip
    zones.append(_compartment(layout.bands[-1], front, vehicle.interior.length_cm, vehicle))
    return vehicle.model_copy(update={"zones": tuple(zones)})


def bulkhead_payload_kg(vehicle: Vehicle) -> float:
    """The bulkhead mass that takes payload: outside the tare or inclusion unknown (kg).

    A bulkhead in the tare only shifts mass (its moment is in the axle model); one outside it,
    or whose inclusion is unknown (the conservative case, ADR-0071), is carried as payload
    whatever the layout, even before one is chosen (RE-01, TE-02, P2.85). A bulkhead without a
    declared mass counts nothing (flagged by the validator).

    Args:
        vehicle: The vehicle.

    Returns:
        The sum, 0 without a multi-temperature layout.
    """
    layout = vehicle.multi_temperature
    if layout is None:
        return 0.0
    return math.fsum(b.mass.mass_kg for b in layout.bulkheads
                if b.mass is not None and b.mass.in_tare is not True)  # fmt: skip


def slabs(vehicle: Vehicle, positions: Sequence[float]) -> tuple[Slab, ...]:
    """The bulkhead slabs at ``positions``, front to back; empty without a layout or positions."""
    layout = vehicle.multi_temperature
    if layout is None or not positions:
        return ()
    _, width, height = vehicle.interior.as_tuple()
    return tuple(((x, 0.0, 0.0), (x + b.thickness_cm, width, height), x + b.thickness_cm)
                 for b, x in zip(layout.bulkheads, positions, strict=True))  # fmt: skip


def admissible(vehicle: Vehicle, positions: Sequence[float]) -> str | None:
    """Why the bulkheads cannot stand at ``positions``, or ``None`` if they can (ADR-0062).

    Each position lies in its range and on its grid; every compartment keeps a positive
    length and holds its declared evaporator (ADR-0069); no slab crosses a solid forbidden
    zone, an air-flow clearance other than the ceiling layer or a wall channel, a door
    clearance or a side door. The engine is at least as strict as the validator: it adds the
    tolerance on the safe side. Pass the vehicle with its air gaps
    (:func:`tlo_engine.airflow.with_airflow`) so that the front and rear gaps count.
    """
    layout = _layout(vehicle)
    if len(positions) != len(layout.bulkheads):
        return f"{len(positions)} positions for {len(layout.bulkheads)} bulkheads"
    behind = 0.0
    length = vehicle.interior.length_cm
    for index, (bulkhead, x) in enumerate(zip(layout.bulkheads, positions, strict=True)):
        end = x + bulkhead.thickness_cm
        name = f"bulkhead {bulkhead.label} at {x:g} cm"
        front, back = _evaporator_bounds(layout, index)
        if x < front - _EVAPORATOR_SLACK_CM or end > back + _EVAPORATOR_SLACK_CM:
            return f"{name} leaves an evaporator outside its compartment"
        if not bulkhead.min_x_cm <= x <= bulkhead.max_x_cm or not on_grid(
            x, bulkhead.min_x_cm, bulkhead.step_cm
        ):
            return f"{name} is not one of its positions"
        if x <= behind + 2 * TOLERANCE_CM or end >= length - 2 * TOLERANCE_CM:
            return f"{name} leaves a compartment without length"
        for zone in vehicle.zones:
            if not (zone.forbidden and not _crossable(zone, vehicle)) and (
                zone.kind is not ZoneKind.DOOR_CLEARANCE
            ):
                continue
            x0, x1 = zone.region.origin.x_cm, zone.region.max_corner_cm[0]
            if min(end, x1) - max(x, x0) > -TOLERANCE_CM:
                return f"{name} crosses zone {zone.label}"
        for opening in vehicle.openings:
            if (
                opening.wall in (Wall.LEFT, Wall.RIGHT)
                and min(end, opening.offset_cm + opening.width_cm) - max(x, opening.offset_cm)
                > -TOLERANCE_CM
            ):
                return f"{name} stands in the {opening.wall} door"
        behind = end
    return None


def _evaporator_bounds(layout: MultiTemperatureLayout, index: int) -> tuple[float, float]:
    """Lowest front face and highest back face of bulkhead ``index`` (ADR-0069 section 2).

    The engine's own copy of the definition (the domain has one for its feasibility check), so
    that a change of either is caught by the property tests against the validator.
    """
    ahead, behind = layout.bands[index].evaporator, layout.bands[index + 1].evaporator
    return (ahead.x_cm + ahead.length_cm if ahead is not None else 0.0,
            behind.x_cm if behind is not None else math.inf)  # fmt: skip


def _fits(band: CompartmentBand, unit: ExpandedUnit) -> bool:
    contents = unit.article.contents
    low, high = contents.temperature_min_c, contents.temperature_max_c
    return (low is None or band.temperature_min_c >= low) and (
        high is None or band.temperature_max_c <= high
    )


def _ranged(unit: ExpandedUnit) -> bool:
    contents = unit.article.contents
    return contents.temperature_min_c is not None or contents.temperature_max_c is not None


def _warmest(layout: MultiTemperatureLayout) -> int:
    """The compartment with the highest lower limit; ties go to the rearmost."""
    return max(range(len(layout.bands)), key=lambda j: (layout.bands[j].temperature_min_c, j))


def compartment_rank(vehicle: Vehicle, unit: ExpandedUnit) -> int:
    """The compartment a unit is loaded into first, for the loading order (ADR-0062).

    A unit with a range goes to the frontmost compartment whose band it accepts (the last one
    if none does: it is left out with a temperature reason); a unit without a range to the
    warmest compartment, where freezing cannot harm it.
    """
    layout = _layout(vehicle)
    if not _ranged(unit):
        return _warmest(layout)
    for j, band in enumerate(layout.bands):
        if _fits(band, unit):
            return j
    return len(layout.bands) - 1


def band_count(vehicle: Vehicle, unit: ExpandedUnit) -> int:
    """How many compartments' bands a unit accepts (all of them without a range)."""
    layout = _layout(vehicle)
    if not _ranged(unit):
        return len(layout.bands)
    return sum(1 for band in layout.bands if _fits(band, unit))


def _demand(layout: MultiTemperatureLayout, units: Sequence[ExpandedUnit]) -> list[float]:
    """Floor area (cm²) each band needs: a unit's base split between the bands it accepts."""
    need = [0.0] * len(layout.bands)
    warmest = _warmest(layout)
    for unit in units:
        box = unit.article.bounding_box()
        area = box.length_cm * box.width_cm
        bands = [j for j, b in enumerate(layout.bands) if _fits(b, unit)] if _ranged(unit) else (
            [warmest]
        )  # fmt: skip
        for j in bands:
            need[j] += area / len(bands)
    return need


def _ideal(vehicle: Vehicle, units: Sequence[ExpandedUnit]) -> list[float]:
    """Ideal front face of each bulkhead: band lengths in proportion to their demand."""
    layout = _layout(vehicle)
    need = _demand(layout, units)
    thickness = sum(b.thickness_cm for b in layout.bulkheads)
    free = max(vehicle.interior.length_cm - thickness, 0.0)
    total = sum(need)
    shares = [n / total for n in need] if total > 0 else [1 / len(need)] * len(need)
    ideal, x = [], 0.0
    for index, (bulkhead, share) in enumerate(zip(layout.bulkheads, shares, strict=False)):
        x += share * free
        # Each compartment keeps its evaporator (ADR-0069): the ideal stays within the bounds.
        front, back = _evaporator_bounds(layout, index)
        ideal.append(min(max(x, front), max(back - bulkhead.thickness_cm, front)))
        x += bulkhead.thickness_cm
    return ideal


#: Grid positions tried per bulkhead when looking for the admissible one nearest its ideal: a
#: 1 cm grid on a long body has thousands, and each try checks every zone and opening (T17).
MAX_POSITION_TRIES: Final = 500


def _last_index(start: float, stop: float, step: float) -> int:
    """Index of the last grid position, ``start + k * step <= stop``."""
    return math.floor((stop - start + GRID_TOLERANCE_CM) / step)


def _outward(start: float, stop: float, step: float, target: float) -> list[float]:
    """Grid positions nearest ``target`` first (ties: the lower), at most the tries allowed.

    Computed from the indices, never from the whole grid, so the work does not grow with the
    length of the rail.
    """
    last = _last_index(start, stop, step)
    centre = min(max(round((target - start) / step), 0), last)
    indices = [centre]
    offset = 1
    while len(indices) < MAX_POSITION_TRIES and (centre - offset >= 0 or centre + offset <= last):
        for k in (centre - offset, centre + offset):
            if 0 <= k <= last:
                indices.append(k)
        offset += 1
    positions = [start + k * step for k in indices[:MAX_POSITION_TRIES]]
    return sorted(positions, key=lambda x: (abs(x - target), x))


def candidate_layouts(vehicle: Vehicle, units: Sequence[ExpandedUnit], count: int,
                      radius: int) -> list[tuple[float, ...]]:  # fmt: skip
    """The admissible layouts to build, best first (ADR-0062 section 5).

    Per bulkhead, the grid positions within ``radius`` steps of the one nearest its ideal;
    their admissible combinations ranked by the summed distance to the ideals, then by the
    positions (lowest first). The admissible layout nearest the ideals (each bulkhead at its
    nearest admissible position behind the previous one) always comes first.

    Args:
        vehicle: The vehicle as given, with a layout.
        units: The units to load.
        count: How many layouts to return at most.
        radius: Grid steps around each ideal position.

    Returns:
        Up to ``count`` layouts; empty only if no admissible layout exists (a complete scan
        confirms it when the search near the ideals finds none).
    """
    layout = _layout(vehicle)
    ideal = _ideal(vehicle, units)
    options = []
    for bulkhead, target in zip(layout.bulkheads, ideal, strict=True):
        near = _outward(bulkhead.min_x_cm, bulkhead.max_x_cm, bulkhead.step_cm, target)
        options.append(sorted(near[: 2 * radius + 1]))

    def distance(xs: tuple[float, ...]) -> float:
        return math.fsum(abs(x - t) for x, t in zip(xs, ideal, strict=True))

    ranked = sorted((xs for xs in itertools.product(*options) if admissible(vehicle, xs) is None),
                    key=lambda xs: (round(distance(xs), 6), xs))  # fmt: skip
    # The bounded search near the ideals first; if it finds nothing, the complete scan.
    first = _nearest_admissible(vehicle, ideal) or _foremost_admissible(vehicle)
    result = [first] if first is not None else []
    result += [xs for xs in ranked if xs != first]
    return result[:count]


#: Prefix checks of the depth-first search for an admissible layout, in all (T17).
MAX_LAYOUT_PROBES: Final = 3000


def _nearest_admissible(vehicle: Vehicle, ideal: list[float]) -> tuple[float, ...] | None:
    """An admissible layout near the ideals, found depth first, front to back.

    Each bulkhead tries its grid positions nearest its ideal (from the previous bulkhead on);
    when a later bulkhead finds no room, the search goes back and moves the earlier one. The
    search stops after :data:`MAX_LAYOUT_PROBES` checks: a layout is then reported as not found,
    never guessed.
    """
    layout = _layout(vehicle)
    probes = 0

    def place(chosen: tuple[float, ...]) -> tuple[float, ...] | None:
        nonlocal probes
        k = len(chosen)
        if k == len(layout.bulkheads):
            return chosen
        bulkhead = layout.bulkheads[k]
        start = max(ideal[k], chosen[-1]) if chosen else ideal[k]
        for x in _outward(bulkhead.min_x_cm, bulkhead.max_x_cm, bulkhead.step_cm, start):
            if probes >= MAX_LAYOUT_PROBES:
                return None
            probes += 1
            if _prefix_ok(vehicle, (*chosen, x)):
                found = place((*chosen, x))
                if found is not None:
                    return found
        return None

    result = place(())
    return result if result is not None and admissible(vehicle, result) is None else None


def _foremost_admissible(vehicle: Vehicle) -> tuple[float, ...] | None:
    """Each bulkhead at its foremost admissible grid position behind the previous one.

    Complete: where a bulkhead may stand depends on the others only through their order, so
    setting each one as far forward as it can go leaves the most room for those behind it. If
    this finds nothing, no admissible layout exists. The domain caps each rail at 2000 grid
    positions, which bounds the scan (T17).
    """
    layout = _layout(vehicle)
    chosen: tuple[float, ...] = ()
    for bulkhead in layout.bulkheads:
        last = _last_index(bulkhead.min_x_cm, bulkhead.max_x_cm, bulkhead.step_cm)
        grid = (bulkhead.min_x_cm + k * bulkhead.step_cm for k in range(last + 1))
        x = next((x for x in grid if _prefix_ok(vehicle, (*chosen, x))), None)
        if x is None:
            return None
        chosen = (*chosen, x)
    return chosen if admissible(vehicle, chosen) is None else None


def _prefix_ok(vehicle: Vehicle, prefix: tuple[float, ...]) -> bool:
    """True if the first bulkheads can stand there (ignoring those not yet placed)."""
    layout = _layout(vehicle)
    head = layout.model_copy(update={"bulkheads": layout.bulkheads[: len(prefix)],
                                     "bands": layout.bands[: len(prefix) + 1]})  # fmt: skip
    return admissible(vehicle.model_copy(update={"multi_temperature": head}), prefix) is None
