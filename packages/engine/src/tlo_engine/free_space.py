"""Free spaces after loading and the final indicators (CF-04, CF-05, CF-06; ADR-0022).

:func:`analyse_free_space` turns a load plan into a :class:`~tlo_domain.free_space.FreeSpaceReport`.
The validator checks the report with its own code (``tlo_validator.free_space``, ADR-0004).

- **Maximal empty boxes (CF-04).** Placed units and forbidden zones are obstacles. Starting
  from the cargo space, every free box an obstacle cuts is split into the up to six boxes
  around it, and boxes contained in another are dropped (difference process; Lai and Chan
  1997, "Developing a simulated annealing algorithm for the cutting stock problem",
  secondary source). What is left is every maximal empty box, and together they cover all
  empty space. Boxes thinner than the tolerance are numerical noise and are not kept.
- **Large enough.** All three sizes reach ``min_usable_cm``, a project parameter (default
  10 cm: the specification aims at last small items, §3.8; it gives no value).
- **Reachable (CF-05).** A large-enough box touches an opening when it reaches the opening's
  wall and overlaps the door frame by at least ``min_usable_cm`` across and in height. Another
  one is reachable when it shares at least ``min_usable_cm`` on every axis with a reachable
  one: an item of the minimum size passes from one to the next. ``hops`` counts the boxes
  passed. Large boxes that cannot be reached are inaccessible (CF-06).
- **Rank (CF-05).** Reachable first, by hops, then the largest volume; ties by position.
- **Admissible load (CF-04).** For a usable box, the largest mass an item on its floor may have
  (on top of units: on the best top face of one unit, the ``load_area``):
  the remaining payload, the reduced zones under it, the floor rating times the box's floor
  area for a box on the floor (ST-02, ADR-0059: an item smaller than the box has a lower limit,
  checked when it is placed), the stacking limits and carton strength
  of every unit of the load path below (:meth:`Hold.capacity_on_top_kg`: 0 unless the floor
  rests fully on boxes), and the axle loads with the item's centre at the box's centre in every
  state after each stop (RE-01), at both ends of the box along x so that the figure holds
  anywhere in it. The axle check is the engine's own (:class:`AxleModel`), solved
  by bisection, which is exact up to ``_LOAD_STEP_KG``: every limit is linear in the mass, so
  the masses that pass form an interval starting at 0. Every figure is rounded down to
  ``_LOAD_STEP_KG``. Unusable boxes take 0 kg.
- **Indicators (CF-06).** Body volume, loaded volume, forbidden volume, the union of usable
  boxes (``remaining``, an upper bound: filling one box may block another) and the rest of the
  empty space split into too small and inaccessible. Unions are exact (sweep over the box
  coordinates).

Example:
    >>> # see packages/engine/tests/test_free_space.py for worked examples
"""

from __future__ import annotations

from collections import deque
from collections.abc import Collection, Sequence
from itertools import pairwise
from math import floor, fsum, inf
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.article import Article
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.free_space import FreeSpace, FreeSpaceReport, SpaceFloor
from tlo_domain.geometry import Box, Dimensions, Point3
from tlo_domain.load_list import OpeningSide
from tlo_domain.plan import LoadPlan
from tlo_domain.rotation import Rotation
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Vehicle, Wall, ZoneKind

from tlo_engine.airflow import with_airflow
from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.compartments import bulkhead_payload_kg, effective_vehicle
from tlo_engine.geometry import TOLERANCE_CM, Placed, placed_from_plan
from tlo_engine.hold import Hold, hold_for_plan
from tlo_engine.openings import in_use

__all__ = [
    "DEFAULT_MIN_USABLE_CM",
    "Corners",
    "analyse_free_space",
    "maximal_spaces",
    "reachable_spaces",
    "union_volume",
]

#: Default smallest usable size along each axis (cm); a project parameter, not a spec value.
DEFAULT_MIN_USABLE_CM: Final = 10.0

#: Resolution of the axle-load bisection (kg); the result is always on the passing side.
_LOAD_STEP_KG: Final = 0.1

#: Relative margin inside the floor rating, as the engine's other capacity limits.
_FLOOR_MARGIN: Final = 1e-9

#: A box as (minimum corner, maximum corner), in cm.
Corners = tuple[tuple[float, float, float], tuple[float, float, float]]

_PROBE_ID: Final = "free-space-probe"


def _cuts(space: Corners, obstacle: Corners) -> bool:
    (s0, s1), (o0, o1) = space, obstacle
    return all(min(s1[i], o1[i]) - max(s0[i], o0[i]) > TOLERANCE_CM for i in range(3))


def _contains(outer: Corners, inner: Corners) -> bool:
    return all(outer[0][i] <= inner[0][i] + TOLERANCE_CM
               and inner[1][i] <= outer[1][i] + TOLERANCE_CM for i in range(3))  # fmt: skip


def _pieces(space: Corners, obstacle: Corners) -> list[Corners]:
    """The up to six largest boxes of ``space`` on each side of ``obstacle``."""
    low, high = space
    result = []
    for axis in range(3):
        if obstacle[0][axis] - low[axis] > TOLERANCE_CM:
            top = list(high)
            top[axis] = obstacle[0][axis]
            result.append((low, (top[0], top[1], top[2])))
        if high[axis] - obstacle[1][axis] > TOLERANCE_CM:
            bottom = list(low)
            bottom[axis] = obstacle[1][axis]
            result.append(((bottom[0], bottom[1], bottom[2]), high))
    return result


def maximal_spaces(limits: tuple[float, float, float], obstacles: Sequence[Corners]
                   ) -> list[Corners]:  # fmt: skip
    """Every maximal empty box of the cargo space around the obstacles, sorted (cm).

    Args:
        limits: Interior length, width and height (cm).
        obstacles: Boxes that hold something (placed units, forbidden zones), clipped or not.

    Returns:
        The maximal empty boxes, sorted by corners. Their union is the empty space.

    Example:
        >>> maximal_spaces((10, 10, 10), [((0, 0, 0), (10, 10, 4))])
        [((0, 0, 4), (10, 10, 10))]
    """
    spaces: list[Corners] = [((0.0, 0.0, 0.0), limits)]
    for obstacle in obstacles:
        kept = [s for s in spaces if not _cuts(s, obstacle)]
        cut = [s for s in spaces if _cuts(s, obstacle)]
        if not cut:
            continue
        new = sorted({p for s in cut for p in _pieces(s, obstacle)})
        # A new piece is dropped when another box holds it: a kept box, or another new piece
        # (the first of two equal pieces stays).
        fresh = []
        for i, piece in enumerate(new):
            if any(_contains(k, piece) for k in kept):
                continue
            if any(j != i and _contains(other, piece) and (not _contains(piece, other) or j < i)
                   for j, other in enumerate(new)):  # fmt: skip
                continue
            fresh.append(piece)
        spaces = kept + fresh
    return sorted(spaces)


def union_volume(boxes: Sequence[Corners]) -> float:
    """Exact volume of the union of boxes (cm³): a sweep over x, then y, then z intervals.

    Example:
        >>> union_volume([((0, 0, 0), (2, 1, 1)), ((1, 0, 0), (3, 1, 1))])
        3.0
    """
    xs = sorted({b[0][0] for b in boxes} | {b[1][0] for b in boxes})
    parts = []
    for x0, x1 in pairwise(xs):
        slab = [b for b in boxes if b[0][0] <= x0 and b[1][0] >= x1]
        ys = sorted({b[0][1] for b in slab} | {b[1][1] for b in slab})
        area = []
        for y0, y1 in pairwise(ys):
            spans = sorted((b[0][2], b[1][2]) for b in slab if b[0][1] <= y0 and b[1][1] >= y1)
            length, end = [], -inf
            for z0, z1 in spans:
                if z1 > end:
                    length.append(z1 - max(z0, end))
                    end = z1
            area.append((y1 - y0) * fsum(length))
        parts.append((x1 - x0) * fsum(area))
    return fsum(parts)


def _size(box: Corners) -> tuple[float, float, float]:
    return (box[1][0] - box[0][0], box[1][1] - box[0][1], box[1][2] - box[0][2])


def _volume(box: Corners) -> float:
    size = _size(box)
    return size[0] * size[1] * size[2]


def _shared(a: float, b: float, c: float, d: float) -> float:
    return min(b, d) - max(a, c)


def _walls_reached(vehicle: Vehicle) -> tuple[float, float, float]:
    """Where a box reaches the rear, left and right wall (cm): at the wall or at an air gap.

    An air gap along a wall (TE-03, ADR-0063) is empty space the loader reaches through: a box
    touching a full-height gap that spans the whole wall reaches the wall behind it.
    """
    length, width, height = vehicle.interior.as_tuple()
    rear, left, right = length, 0.0, width
    t = TOLERANCE_CM
    for zone in vehicle.zones:
        if zone.kind is not ZoneKind.AIRFLOW_CLEARANCE:
            continue
        (x0, y0, z0), (x1, y1, z1) = zone.region.origin.as_tuple(), zone.region.max_corner_cm
        if z0 > t or z1 < height - t:
            continue
        across, along = y0 <= t and y1 >= width - t, x0 <= t and x1 >= length - t
        if across and x1 >= length - t:
            rear = min(rear, x0)
        if along and y0 <= t and y1 < width - t:
            left = max(left, y1)
        if along and y1 >= width - t and y0 > t:
            right = min(right, y0)
    return rear, left, right


def _at_opening(box: Corners, vehicle: Vehicle, minimum: float,
                sides: Collection[OpeningSide]) -> bool:  # fmt: skip
    """True if the box reaches the wall of an opening on ``sides`` and overlaps its frame enough.

    Only the sides open at loading count (CF-05, ADR-0067).
    """
    (x0, y0, z0), (x1, y1, z1) = box
    length, left, width = _walls_reached(vehicle)
    need = minimum - TOLERANCE_CM
    for o in in_use(vehicle, sides)[0]:
        frame = (o.offset_cm, o.offset_cm + o.width_cm)
        height = _shared(z0, z1, o.sill_cm, o.sill_cm + o.height_cm)
        if o.wall is Wall.REAR:
            if x1 >= length - TOLERANCE_CM and height >= need and _shared(y0, y1, *frame) >= need:
                return True
            continue
        at_wall = y0 <= left + TOLERANCE_CM if o.wall is Wall.LEFT else y1 >= width - TOLERANCE_CM
        if at_wall and height >= need and _shared(x0, x1, *frame) >= need:
            return True
    return False


def _hops(boxes: list[Corners], vehicle: Vehicle, minimum: float,
          sides: Collection[OpeningSide]) -> list[int | None]:  # fmt: skip
    """Breadth-first passes from the openings on ``sides`` through shared parts large enough."""
    hops: list[int | None] = [0 if _at_opening(b, vehicle, minimum, sides) else None
                              for b in boxes]  # fmt: skip
    queue = deque(i for i, h in enumerate(hops) if h == 0)
    need = minimum - TOLERANCE_CM
    while queue:
        i = queue.popleft()
        a = boxes[i]
        for j, b in enumerate(boxes):
            if hops[j] is None and all(_shared(a[0][k], a[1][k], b[0][k], b[1][k]) >= need
                                       for k in range(3)):  # fmt: skip
                hops[j] = (hops[i] or 0) + 1
                queue.append(j)
    return hops


def _meets(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    """True if two floor rectangles ``(x0, x1, y0, y1)`` share more than the tolerance."""
    return (_shared(a[0], a[1], b[0], b[1]) > TOLERANCE_CM
            and _shared(a[2], a[3], b[2], b[3]) > TOLERANCE_CM)  # fmt: skip


def _supported_fraction(box: Corners, units: list[Placed]) -> float:
    """Share of the box's base on the floor or on top faces of boxes that may carry a load."""
    (x0, y0, z0), (x1, y1, _) = box
    if z0 <= TOLERANCE_CM:
        return 1.0
    faces = []
    for u in units:
        if abs(u.high[2] - z0) > TOLERANCE_CM or not u.carries_load():
            continue
        fx0, fx1 = max(x0, u.low[0]), min(x1, u.high[0])
        fy0, fy1 = max(y0, u.low[1]), min(y1, u.high[1])
        if fx1 - fx0 > TOLERANCE_CM and fy1 - fy0 > TOLERANCE_CM:
            faces.append(((fx0, fy0, 0.0), (fx1, fy1, 1.0)))
    base = (x1 - x0) * (y1 - y0)
    return min(1.0, union_volume(faces) / base) if faces else 0.0


class _Loads:
    """The admissible load of a box's floor (CF-04): payload, zones, stacking, axle loads."""

    def __init__(self, plan: LoadPlan, hold: Hold, axles: AxleModel) -> None:
        self.plan, self.hold, self.axles = plan, hold, axles
        self.loaded_kg = fsum(p.mass_high_kg for p in hold.placed)
        # A bulkhead outside the tare takes payload too (P2.85, ADR-0071).
        self.remaining_kg = (plan.vehicle.weights.payload_kg - self.loaded_kg
                             - bulkhead_payload_kg(plan.vehicle))  # fmt: skip

    def _probe(self, box: Corners, mass_kg: float, size: tuple[float, float, float]) -> Placed:
        article = Article.model_validate({
            "reference": "PROBE", "designation": "Free-space probe", "gross_mass_kg": mass_kg,
            "shape": {"kind": "box", "size": {"length_cm": size[0], "width_cm": size[1],
                                              "height_cm": size[2]}},
            "contents": {"fragility": "low", "categories": ["general"]},
        })  # fmt: skip
        return Placed(_PROBE_ID, article, Rotation.PL_PW_PH, box[0], size, None,
                      len(self.hold.placed) + 1)  # fmt: skip

    def _zones_kg(self, box: Corners) -> float:
        capacity = inf
        (x0, y0, _), (x1, y1, _) = box
        for zone in self.plan.vehicle.zones:
            if zone.max_load_kg is None:
                continue
            (zx0, zy0, _), (zx1, zy1, _) = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            rect = (zx0, zx1, zy0, zy1)
            if _meets(rect, (x0, x1, y0, y1)):
                pressing = fsum(p.mass_high_kg for p in self.hold.placed
                                if _meets(rect, p.footprint()))  # fmt: skip
                capacity = min(capacity, zone.max_load_kg - pressing)
        return capacity

    def _floor_kg(self, box: Corners) -> float:
        """Floor rating times the box's floor area, for a box on the floor (ST-02, ADR-0059)."""
        rating = self.plan.vehicle.floor.max_load_kg_per_m2
        (x0, y0, z0), (x1, y1, _) = box
        if rating is None or z0 > TOLERANCE_CM:
            return inf
        return rating * (1 - _FLOOR_MARGIN) * (x1 - x0) * (y1 - y0) / 1e4

    def _axles_pass(self, box: Corners, mass_kg: float) -> bool:
        """True if the mass passes the axle check at both ends of the box along x.

        Axle loads are linear in the position of the mass, so passing at both ends means
        passing anywhere in between: the figure holds wherever the item goes in the box.
        """
        (x0, y0, z0), (x1, y1, _) = box
        length = min(1.0, x1 - x0)
        for start in (x0, x1 - length):
            low = (start, y0, z0)
            probe = self._probe((low, low), mass_kg, (length, y1 - y0, 1.0))
            if self.axles.check([*self.hold.placed, probe]) is not None:
                return False
        return True

    def best_area(self, box: Corners, minimum: float) -> tuple[float, Corners | None]:
        """The part of the box's floor taking the most mass, and that mass (kg).

        On the floor, the whole box. On top of units, a maximal box often spans stacks of
        several heights, so its whole base never rests on boxes; each top face of a unit at the
        box's floor, at least ``minimum`` long and wide, is a fully supported part: the column
        above it gets its own admissible load and the largest wins (ties: larger area, then
        position). ``(0.0, None)`` when no part takes any mass.
        """
        if box[0][2] <= TOLERANCE_CM:
            kg = self.admissible_kg(box)
            return (kg, box) if kg > 0 else (0.0, None)
        (x0, y0, z0), (x1, y1, z1) = box
        options: list[tuple[float, float, Corners]] = []
        for u in self.hold.placed:
            if abs(u.high[2] - z0) > TOLERANCE_CM or not u.carries_load():
                continue
            fx0, fx1 = max(x0, u.low[0]), min(x1, u.high[0])
            fy0, fy1 = max(y0, u.low[1]), min(y1, u.high[1])
            if min(fx1 - fx0, fy1 - fy0) < minimum - TOLERANCE_CM:
                continue
            area: Corners = ((fx0, fy0, z0), (fx1, fy1, z1))
            kg = self.admissible_kg(area)
            if kg > 0:
                options.append((-kg, -(fx1 - fx0) * (fy1 - fy0), area))
        if not options:
            return (0.0, None)
        best = min(options)
        return (-best[0], best[2])

    def admissible_kg(self, box: Corners) -> float:
        """Largest mass (kg) an item on the box's floor may have, on the passing side.

        Rounded down to ``_LOAD_STEP_KG``: a value solved at a limit's equality could exceed it
        by a rounding error when the engine recomputes the load.
        """
        return floor(self._admissible_kg(box) / _LOAD_STEP_KG) * _LOAD_STEP_KG

    def _admissible_kg(self, box: Corners) -> float:
        stacking = self.hold.capacity_on_top_kg(self._probe(box, 1.0, _size(box)))
        upper = min(self.remaining_kg, self._zones_kg(box), self._floor_kg(box), stacking)
        if upper < _LOAD_STEP_KG or not self._axles_pass(box, _LOAD_STEP_KG):
            return 0.0
        if self._axles_pass(box, upper):
            return upper
        good, bad = _LOAD_STEP_KG, upper
        while bad - good > _LOAD_STEP_KG:
            middle = (good + bad) / 2
            good, bad = (middle, bad) if self._axles_pass(box, middle) else (good, middle)
        return good


def _box(corners: Corners) -> Box:
    (x0, y0, z0), _ = corners
    size = _size(corners)
    return Box(origin=Point3(x_cm=x0, y_cm=y0, z_cm=z0),
               size=Dimensions(length_cm=size[0], width_cm=size[1], height_cm=size[2]))  # fmt: skip


def _forbidden(vehicle: Vehicle) -> list[Corners]:
    limits = vehicle.interior.as_tuple()
    result = []
    for zone in vehicle.zones:
        if not zone.forbidden:
            continue
        low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
        lo = (max(low[0], 0.0), max(low[1], 0.0), max(low[2], 0.0))
        hi = (min(high[0], limits[0]), min(high[1], limits[1]), min(high[2], limits[2]))
        if all(hi[i] - lo[i] > TOLERANCE_CM for i in range(3)):
            result.append((lo, hi))
    return sorted(result)


def reachable_spaces(vehicle: Vehicle, obstacles: Sequence[Corners], min_usable_cm: float,
                     sides: Collection[OpeningSide]) -> list[tuple[Corners, int]]:  # fmt: skip
    """Large-enough maximal empty boxes reachable from an opening, with their hops (CF-05).

    The forbidden zones of the vehicle are added to ``obstacles`` (placed boxes, cm); only the
    openings on ``sides``, the sides open at loading, count (ADR-0067).
    """
    spaces = maximal_spaces(vehicle.interior.as_tuple(), [*obstacles, *_forbidden(vehicle)])
    large = [b for b in spaces if all(s >= min_usable_cm - TOLERANCE_CM for s in _size(b))]
    hops = _hops(large, vehicle, min_usable_cm, sides)
    return [(b, h) for b, h in zip(large, hops, strict=True) if h is not None]


def analyse_free_space(
    plan: LoadPlan,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    min_usable_cm: float = DEFAULT_MIN_USABLE_CM,
    with_loads: bool = True,
) -> FreeSpaceReport:
    """The free spaces of a plan, ranked, with the final indicators (CF-04, CF-05, CF-06).

    Args:
        plan: A load plan; its placements are trusted to be legal (the validator checks them).
        rules: The rule set the plan was computed with (stacking, carton strength, axles).
        compatibility: Compatibility data (handling rules of the units below a space).
        adr: ADR tables (needed by the engine's checks; dangerous goods do not change spaces).
        min_usable_cm: Smallest usable size along each axis (cm).
        with_loads: Whether to search the admissible load of every usable space. Without it,
            only the spaces and the indicators are computed, much faster: every admissible
            load is then 0 and ``axle_loads_checked`` is false, as when axle loads cannot be
            computed (the final indicators of the control view need no loads, ADR-0042).

    Returns:
        The report: free spaces ranked by reachability and size, volumes and remaining weight.
        When axle loads cannot be computed (or are not asked for), every admissible load is 0
        and ``axle_loads_checked`` is false.

    Raises:
        ValueError: If ``min_usable_cm`` is not positive.

    Example:
        >>> # see packages/engine/tests/test_free_space.py
    """
    if not min_usable_cm > 0:
        raise ValueError("min_usable_cm must be positive")
    # The bulkheads are forbidden slabs; their compartments carry no load limit (ADR-0062).
    # The air gaps of a reefer are no free space (TE-03, ADR-0063).
    vehicle = with_airflow(effective_vehicle(plan.vehicle, plan.bulkhead_positions_cm), rules,
                           plan.bulkhead_positions_cm)  # fmt: skip
    limits = vehicle.interior.as_tuple()
    axles: AxleModel | None = None
    if with_loads:
        try:
            axles = AxleModel(vehicle, plan.tractor, rules, plan.bulkhead_positions_cm)
        except NotComputableError:
            axles = None
    placed = placed_from_plan(plan)
    loads = None
    if axles is not None:
        hold = hold_for_plan(plan, rules, compatibility, adr, axles)
        loads = _Loads(plan, hold, axles)
    units: list[Corners] = [(p.low, p.high) for p in placed]
    forbidden = _forbidden(vehicle)
    spaces = maximal_spaces(limits, units + forbidden)

    large = [all(s >= min_usable_cm - TOLERANCE_CM for s in _size(b)) for b in spaces]
    large_boxes = [b for b, ok in zip(spaces, large, strict=True) if ok]
    reach = dict(
        zip(
            large_boxes,
            _hops(large_boxes, vehicle, min_usable_cm, plan.load_list.sides_at_loading()),
            strict=True,
        )
    )
    hops = [reach.get(b) if ok else None for b, ok in zip(spaces, large, strict=True)]

    order = sorted(range(len(spaces)), key=lambda i: (
        hops[i] is None, hops[i] or 0, -_volume(spaces[i]), spaces[i]))  # fmt: skip
    ranked = []
    for rank, i in enumerate(order, start=1):
        box, usable = spaces[i], hops[i] is not None
        kg, area = loads.best_area(box, min_usable_cm) if usable and loads else (0.0, None)
        ranked.append(FreeSpace(
            box=_box(box), large_enough=large[i], hops=hops[i],
            floor=SpaceFloor.FLOOR if box[0][2] <= TOLERANCE_CM else SpaceFloor.ON_TOP,
            supported_fraction=_supported_fraction(box, placed),
            admissible_load_kg=kg, load_area=_box(area) if area is not None else None,
            rank=rank,
        ))  # fmt: skip

    body = limits[0] * limits[1] * limits[2]
    loaded = fsum(_volume(u) for u in units)
    forbidden_volume = union_volume(forbidden)
    free = body - loaded - forbidden_volume
    usable_volume = union_volume([s for s, h in zip(spaces, hops, strict=True) if h is not None])
    large_volume = union_volume(large_boxes)
    return FreeSpaceReport(
        min_usable_cm=min_usable_cm, spaces=tuple(ranked), body_volume_cm3=body,
        loaded_volume_cm3=loaded, forbidden_volume_cm3=forbidden_volume,
        free_volume_cm3=max(0.0, free), remaining_volume_cm3=usable_volume,
        unusable_volume_cm3=max(0.0, body - loaded - usable_volume),
        too_small_volume_cm3=max(0.0, free - large_volume),
        inaccessible_volume_cm3=max(0.0, large_volume - usable_volume),
        remaining_weight_kg=(vehicle.weights.payload_kg - fsum(p.mass_high_kg for p in placed)
                             - bulkhead_payload_kg(vehicle)),
        axle_loads_checked=axles is not None,
    )  # fmt: skip
