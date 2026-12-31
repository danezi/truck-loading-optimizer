"""Placed boxes, rotations and centres of gravity for the engine (CA-01, MA-04, MA-06).

The engine has its own geometry, independent of the validator (ADR-0004, ADR-0018). Shared
words ("inside", "overlap", "above") follow ``docs/algorithms.md`` with the tolerance
``TOLERANCE_CM``; where the engine needs a margin it is stricter, never looser.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from typing import Final

from tlo_domain.article import (
    Article,
    BagShape,
    BoxShape,
    CylinderAxis,
    CylinderShape,
    LongGoodsShape,
    PalletShape,
)
from tlo_domain.compatibility import CompatibilityData, effective_handling
from tlo_domain.load_list import CustomerRequirements, OpeningSide, Toward
from tlo_domain.plan import LoadPlan
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle

__all__ = [
    "TOLERANCE_CM",
    "Placed",
    "Rect",
    "SlabIndex",
    "allowed_rotations",
    "covered",
    "footprints_overlap",
    "intersection",
    "is_above",
    "moved_by_hand",
    "overlaps",
    "overlaps_any",
    "passes_an_opening",
    "placed_from_plan",
    "placed_size",
    "static_fit",
]

#: Geometric tolerance in cm, as in the shared definitions.
TOLERANCE_CM: Final = 1e-4

Rect = tuple[float, float, float, float]  # x0, x1, y0, y1


def placed_size(article: Article, rotation: Rotation) -> tuple[float, float, float]:
    """Size along x, y and z of an article in a rotation (cm, ADR-0009)."""
    dims = article.bounding_box().as_tuple()
    letters = {"L": 0, "W": 1, "H": 2}
    value = rotation.value
    return (dims[letters[value[1]]], dims[letters[value[3]]], dims[letters[value[5]]])


def passes_an_opening(vehicle: Vehicle, size: tuple[float, float, float],
                      sides: Collection[OpeningSide]) -> bool:  # fmt: skip
    """True if a placed size passes an opening in use of the vehicle (LO-04, ST-05).

    Through a wall opening turned only about the vertical axis; through a roof opening lowered,
    with both sides of the footprint inside the rectangle, turned if needed (ADR-0061). Only
    the openings on ``sides`` count (ADR-0067).
    """
    short, long = sorted((size[0], size[1]))
    walls = [o for o in vehicle.openings if o.wall.value in {s.value for s in sides}]
    roofs = vehicle.roof_openings if OpeningSide.TOP in sides else ()
    return any(size[2] <= o.height_cm + TOLERANCE_CM and short <= o.width_cm + TOLERANCE_CM
               for o in walls) or any(
        short <= min(r.length_cm, r.width_cm) + TOLERANCE_CM
        and long <= max(r.length_cm, r.width_cm) + TOLERANCE_CM
        for r in roofs
    )  # fmt: skip


def static_fit(article: Article, vehicle: Vehicle, data: CompatibilityData,
               wanted: CustomerRequirements | None, sides: Collection[OpeningSide]
               ) -> str | None:  # fmt: skip
    """Why an article can never be loaded in a vehicle, whatever else is on board, or None.

    ``"cargo_space"`` when it is larger than the cargo space in every allowed rotation,
    ``"opening"`` when no rotation that fits inside passes an opening on ``sides``, the sides
    open at loading (LO-04, LI-05, ADR-0067).
    """
    interior = vehicle.interior.as_tuple()
    sizes = [placed_size(article, r) for r in allowed_rotations(article, data, wanted)]
    inside = [s for s in sizes if all(s[i] <= interior[i] + TOLERANCE_CM for i in range(3))]
    if not inside:
        return "cargo_space"
    if not any(passes_an_opening(vehicle, s, sides) for s in inside):
        return "opening"
    return None


def _must_stay_upright(article: Article, data: CompatibilityData) -> bool:
    """Upright by declaration, by shape (only stands on its base) or by content handling."""
    if article.orientation.this_side_up:
        return True
    shape = article.shape
    up = shape.up_axis()
    admissible = shape.admissible_orientations()
    if admissible and all(o.value[2] == up for o in admissible):
        return True
    return effective_handling(article, data).handling.this_side_up


#: Placed axis and sign of a face's outward normal for each direction of the vehicle frame.
_TOWARD: Final = {Toward.REAR: (0, 1), Toward.FRONT: (0, -1), Toward.LEFT: (1, -1),
                  Toward.RIGHT: (1, 1)}  # fmt: skip


def meets_direction(rotation: Rotation, wanted: CustomerRequirements | None) -> bool:
    """True if ``rotation`` gives the loading direction a customer requires (MA-08, ADR-0065).

    The engine's own reading of the rotation string (ADR-0004): the placed axis j whose source
    letter is the face's axis carries the face's outward normal with sign (face sign) x (axis
    sign of j). A travel axis must be the source of the placed x axis, either sign.
    """
    if wanted is None:
        return True
    text = rotation.value
    if wanted.travel_axis is not None and text[1] != wanted.travel_axis.value:
        return False
    if wanted.facing is not None:
        face = wanted.facing.face.value
        axis = next((j for j in range(3) if text[2 * j + 1] == face[1]), None)
        if axis is None:
            return False
        sign = (1 if face[0] == "+" else -1) * (1 if text[2 * axis] == "+" else -1)
        if (axis, sign) != _TOWARD[wanted.facing.toward]:
            return False
    return True


def allowed_rotations(article: Article, data: CompatibilityData,
                      wanted: CustomerRequirements | None = None
                      ) -> tuple[Rotation, ...]:  # fmt: skip
    """The rotations the engine may use for an article (MA-04, MA-08), one per placed size.

    A rotation is allowed when its permutation is admitted by the shape and by the shipper,
    when an item that must stay upright stands on its up axis, and when it gives the loading
    direction the customer requires (``wanted``). Of the rotations giving the same placed size,
    the first in canonical order is kept, so a required face keeps its exact signed rotation.
    """
    admissible = article.shape.admissible_orientations()
    shipper = article.orientation.allowed
    upright = _must_stay_upright(article, data)
    up = article.shape.up_axis()
    result: list[Rotation] = []
    sizes: set[tuple[float, float, float]] = set()
    for rotation in Rotation:
        if rotation.orientation not in admissible:
            continue
        if shipper is not None and rotation.orientation not in shipper:
            continue
        if upright and not rotation.stands_on(up):
            continue
        if not meets_direction(rotation, wanted):
            continue
        size = placed_size(article, rotation)
        if size in sizes:
            continue
        sizes.add(size)
        result.append(rotation)
    return tuple(result)


@dataclass(frozen=True)
class Placed:
    """A unit placed by the engine: its box, rotation, article and masses."""

    unit_id: str
    article: Article
    rotation: Rotation
    low: tuple[float, float, float]
    size: tuple[float, float, float]
    stop: int | None
    rank: int

    @cached_property
    def high(self) -> tuple[float, float, float]:
        """The maximum corner (cm); cached, since the checks ask for it millions of times."""
        return (self.low[0] + self.size[0], self.low[1] + self.size[1],
                self.low[2] + self.size[2])  # fmt: skip

    @property
    def mass_low_kg(self) -> float:
        """Low end of the mass band (kg, ADR-0011)."""
        return self.article.mass_band_kg[0]

    @property
    def mass_high_kg(self) -> float:
        """High end of the mass band (kg, ADR-0011)."""
        return self.article.mass_band_kg[1]

    def footprint(self) -> Rect:
        """The rectangle covered on the floor plan."""
        return self._footprint

    @cached_property
    def _footprint(self) -> Rect:
        high = self.high
        return (self.low[0], high[0], self.low[1], high[1])

    def _centred(self, size_x: float, size_y: float) -> Rect:
        cx = self.low[0] + self.size[0] / 2
        cy = self.low[1] + self.size[1] / 2
        return (cx - size_x / 2, cx + size_x / 2, cy - size_y / 2, cy + size_y / 2)

    def bearing_base(self) -> Rect:
        """The part of the bottom that stands: a pallet's base, else the footprint."""
        shape = self.article.shape
        if isinstance(shape, PalletShape):
            length, width = shape.base_cm
            letters = {"L": length, "W": width}
            value = self.rotation.value
            return self._centred(letters.get(value[1], self.size[0]),
                                 letters.get(value[3], self.size[1]))  # fmt: skip
        return self.footprint()

    def carries_load(self) -> bool:
        """True if the engine lets another unit rest on this one (boxes only, ADR-0018)."""
        return isinstance(self.article.shape, BoxShape)

    def rolling_axis(self) -> int | None:
        """The horizontal axis a lying cylinder rolls along (0: x, 1: y), or ``None``."""
        shape = self.article.shape
        if not isinstance(shape, CylinderShape):
            return None
        own = "H" if shape.axis is CylinderAxis.VERTICAL else "L"
        value = self.rotation.value
        placed = {value[1]: 0, value[3]: 1, value[5]: 2}[own]
        return None if placed == 2 else 1 - placed

    def centre_of_gravity(self) -> tuple[float, float, float]:
        """Centre of gravity in the vehicle frame (cm): declared and turned, else the centre."""
        return self._centre_of_gravity

    @cached_property
    def _centre_of_gravity(self) -> tuple[float, float, float]:
        """The centre of gravity, computed once: the stack checks ask for it very often."""
        dims = self.article.bounding_box().as_tuple()
        declared = self.article.center_of_gravity
        point = declared.as_tuple() if declared is not None else (dims[0] / 2, dims[1] / 2,
                                                                  dims[2] / 2)  # fmt: skip
        letters = {"L": 0, "W": 1, "H": 2}
        value = self.rotation.value
        result = []
        for axis in range(3):
            sign, source = value[2 * axis], letters[value[2 * axis + 1]]
            offset = point[source] if sign == "+" else dims[source] - point[source]
            result.append(self.low[axis] + offset)
        return (result[0], result[1], result[2])


def placed_from_plan(plan: LoadPlan) -> list[Placed]:
    """The placements of a plan as engine boxes, in loading order (sizes from the rotation)."""
    result = []
    for placement in plan.loading_sequence():
        unit = plan.unit(placement.unit_id)
        result.append(Placed(unit.id, unit.article, placement.rotation,
                             placement.position.as_tuple(),
                             placed_size(unit.article, placement.rotation), unit.stop_sequence,
                             placement.loading_rank))  # fmt: skip
    return result


def moved_by_hand(article: Article) -> bool:
    """True for kinds of units carried by hand; the others are moved with equipment.

    Boxes, cylinders, long goods and bags other than big bags (ADR-0060). It also decides how
    high the rear way in of a unit must be free (ADR-0061).
    """
    shape = article.shape
    return isinstance(shape, BoxShape | CylinderShape | LongGoodsShape) or (
        isinstance(shape, BagShape) and not shape.big_bag
    )


def overlaps(a: Placed, low: tuple[float, float, float], high: tuple[float, float, float]
             ) -> bool:  # fmt: skip
    """True if a placed unit shares more than the tolerance with a box on every axis."""
    a_high = a.high
    return all(min(a_high[i], high[i]) - max(a.low[i], low[i]) > TOLERANCE_CM for i in range(3))


def overlaps_any(units: Iterable[Placed], low: tuple[float, float, float],
                 high: tuple[float, float, float]) -> bool:  # fmt: skip
    """True if any unit :func:`overlaps` the box from ``low`` to ``high``.

    The same test written out without generators: it runs for every candidate position against
    the units near it, the hottest loop of the engine (OP-01, OP-02, ADR-0050).
    """
    lx, ly, lz = low
    hx, hy, hz = high
    for unit in units:
        ul, uh = unit.low, unit.high
        if (
            (uh[0] if uh[0] < hx else hx) - (ul[0] if ul[0] > lx else lx) > TOLERANCE_CM
            and (uh[1] if uh[1] < hy else hy) - (ul[1] if ul[1] > ly else ly) > TOLERANCE_CM
            and (uh[2] if uh[2] < hz else hz) - (ul[2] if ul[2] > lz else lz) > TOLERANCE_CM
        ):
            return True
    return False


def footprints_overlap(a: Rect, b: Rect) -> bool:
    """True if two rectangles share more than the tolerance along x and y."""
    return (min(a[1], b[1]) - max(a[0], b[0]) > TOLERANCE_CM
            and min(a[3], b[3]) - max(a[2], b[2]) > TOLERANCE_CM)  # fmt: skip


def intersection(a: Rect, b: Rect) -> Rect | None:
    """The common rectangle of two rectangles, or ``None``."""
    x0, x1 = max(a[0], b[0]), min(a[1], b[1])
    y0, y1 = max(a[2], b[2]), min(a[3], b[3])
    if x1 - x0 <= TOLERANCE_CM or y1 - y0 <= TOLERANCE_CM:
        return None
    return (x0, x1, y0, y1)


def is_above(upper: Placed, lower: Placed) -> bool:
    """Shared definition "a above b": bottom at or above the top, footprints overlap."""
    return upper.low[2] >= lower.high[2] - TOLERANCE_CM and footprints_overlap(
        upper.footprint(), lower.footprint()
    )


def covered(target: Rect, rects: list[Rect]) -> bool:
    """True if the union of ``rects`` covers ``target`` entirely (exact, compressed grid)."""
    xs = sorted({target[0], target[1], *(v for r in rects for v in r[:2]
                                         if target[0] < v < target[1])})  # fmt: skip
    ys = sorted({target[2], target[3], *(v for r in rects for v in r[2:]
                                         if target[2] < v < target[3])})  # fmt: skip
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            mx, my = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if not any(r[0] <= mx <= r[1] and r[2] <= my <= r[3] for r in rects):
                return False
    return True


class SlabIndex:
    """Placed units bucketed in slabs along x, for exact neighbour queries (ADR-0006).

    Two boxes overlap, touch top to bottom with overlapping footprints, or stand one above the
    other only if their x ranges overlap by more than the tolerance. A query returns every unit
    whose x range meets the queried one (a superset: callers still run the exact test), so the
    checks scan the units near a candidate instead of every unit on board, with the same answer.
    """

    def __init__(self, width_cm: float = 50.0) -> None:
        """Start empty, with slabs ``width_cm`` long."""
        self._width = width_cm
        self._slabs: dict[int, list[Placed]] = {}

    def _keys(self, x0: float, x1: float) -> range:
        return range(int((x0 - TOLERANCE_CM) // self._width),
                     int((x1 + TOLERANCE_CM) // self._width) + 1)  # fmt: skip

    def add(self, unit: Placed) -> None:
        """Index a newly placed unit."""
        for key in self._keys(unit.low[0], unit.high[0]):
            self._slabs.setdefault(key, []).append(unit)

    def clear(self) -> None:
        """Forget every unit."""
        self._slabs.clear()

    def scan(self, x0: float, x1: float) -> Iterator[Placed]:
        """Units whose x range may meet ``[x0, x1]``, some more than once, in no set order.

        Cheaper than :meth:`near`, for tests where neither repeats nor order matter (any, all,
        or a dictionary keyed by unit).
        """
        slabs = self._slabs
        for key in self._keys(x0, x1):
            yield from slabs.get(key, ())

    def near(self, x0: float, x1: float) -> list[Placed]:
        """Units whose x range may meet ``[x0, x1]``, once each, in order of construction."""
        found: dict[int, Placed] = {}
        for key in self._keys(x0, x1):
            for unit in self._slabs.get(key, ()):
                found[unit.rank] = unit
        return [found[rank] for rank in sorted(found)]
