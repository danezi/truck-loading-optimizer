"""Independent checks of support, loading order, orientation and stacking limits.

Requirements: ST-01, ST-03, MA-04, MA-05 (and QL-02, OP-07).

The validator derives everything from the geometry of the plan (ADR-0004): it does not trust
the engine's ``supported_by`` claims.

- **Support (ST-01).** A unit not on the floor rests on the units whose top is at its bottom
  (within the tolerance). Only real bearing faces count: a lying cylinder bears nothing (line
  contact), a standing cylinder bears its inscribed square, a pallet bears its load only above
  its base. The share of the unit's bearing base covered by the union of those faces must reach
  the rule set's minimum (100 % for bags). The bearing base is the pallet base for a pallet and
  the disc for a standing cylinder. A rigid load needs all four base corners on a bearing face;
  long goods need at least their declared number of supports (2 by default) unless fully
  supported. A lying cylinder resting on other units is reported: it needs a cradle or chocks.
- **Loading order (ST-03).** Every unit is loaded after every unit below it (any unit it is
  above, not only the ones it touches); no unit floats in the loading sequence.
- **Orientation (MA-04).** The placed permutation is admitted by the shape and allowed by the
  shipper; an item that must stay upright (declared, by its shape, or by its content handling)
  stands on its up axis (``shape.up_axis()``, ADR-0009): a drum described lying stands upright
  on its end.
- **Stacking (MA-05).** The units a unit carries are those above it by footprint plus those
  resting on it through other units (the load path). Nothing may be among them if it takes
  nothing on top; their tiers may not exceed its level limit minus one; a unit that may not
  rest on others stays on the floor. Limits come from ``conservative_stacking`` (ADR-0011) and
  the content handling (ADR-0012).

Not covered here: the mass carried on top (:mod:`tlo_validator.loads`), stability against
tipping and chocks for cylinders on the floor (P1.15), nested stacking of cylinders (reported
as unsupported).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from tlo_domain.article import (
    Article,
    BagShape,
    BoxShape,
    CylinderAxis,
    CylinderShape,
    IbcShape,
    LongGoodsShape,
    MachineShape,
    PackagingType,
    PalletShape,
    RollCageShape,
)
from tlo_domain.compatibility import CompatibilityData, effective_handling
from tlo_domain.data_quality import conservative_stacking
from tlo_domain.plan import LoadPlan, Placement, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM, Extent, extents

__all__ = ["check_stacking"]

_RIGID_PACKAGING: Final = frozenset({PackagingType.WOODEN_CRATE, PackagingType.PLASTIC_CONTAINER})

#: Grid used to measure how much of a standing cylinder's disc is supported.
_DISC_SAMPLES: Final = 48

#: Default number of supports under long goods when none is declared (specification 4.1).
_DEFAULT_LONG_GOODS_SUPPORTS: Final = 2

Rect = tuple[float, float, float, float]  # x0, x1, y0, y1


def _error(
    code: ViolationCode, message: str, unit_ids: tuple[str, ...], **values: object
) -> Violation:
    data = {"code": code, "severity": Severity.ERROR, "message": message, "unit_ids": unit_ids}
    return Violation.model_validate({**data, **values})


@dataclass(frozen=True)
class _Unit:
    """A placed unit with what the checks need."""

    box: Extent
    placement: Placement
    article: Article

    @property
    def label(self) -> str:
        return self.box.label

    @property
    def on_floor(self) -> bool:
        return self.box.low[2] <= TOLERANCE_CM

    def axis_vertical(self) -> bool:
        """For a cylinder: whether its axis is vertical as placed."""
        shape = self.article.shape
        if not isinstance(shape, CylinderShape):  # pragma: no cover - cylinders only
            raise TypeError(f"{self.label} is not a cylinder")
        axis = "H" if shape.axis is CylinderAxis.VERTICAL else "L"
        return self.placement.rotation.value[5] == axis

    def _centred(self, size_x: float, size_y: float) -> Rect:
        cx = (self.box.low[0] + self.box.high[0]) / 2
        cy = (self.box.low[1] + self.box.high[1]) / 2
        return (cx - size_x / 2, cx + size_x / 2, cy - size_y / 2, cy + size_y / 2)

    def _pallet_base(self, shape: PalletShape) -> Rect:
        length, width = shape.base_cm
        by_letter = {"L": length, "W": width}
        value = self.placement.rotation.value
        size_x = by_letter.get(value[1], self.box.high[0] - self.box.low[0])
        size_y = by_letter.get(value[3], self.box.high[1] - self.box.low[1])
        return self._centred(size_x, size_y)

    def footprint(self) -> Rect:
        return (self.box.low[0], self.box.high[0], self.box.low[1], self.box.high[1])

    def bearing_face(self) -> Rect | None:
        """The part of the top that can carry a load, or ``None`` (lying cylinder)."""
        shape = self.article.shape
        if isinstance(shape, CylinderShape):
            if not self.axis_vertical():
                return None
            side = shape.diameter_cm / math.sqrt(2)
            return self._centred(side, side)
        if isinstance(shape, PalletShape):
            return _intersection(self.footprint(), self._pallet_base(shape))
        return self.footprint()

    def bearing_base(self) -> Rect:
        """The part of the bottom that must be supported."""
        shape = self.article.shape
        if isinstance(shape, PalletShape):
            return self._pallet_base(shape)
        return self.footprint()


def _intersection(a: Rect, b: Rect) -> Rect | None:
    x0, x1 = max(a[0], b[0]), min(a[1], b[1])
    y0, y1 = max(a[2], b[2]), min(a[3], b[3])
    if x1 - x0 <= TOLERANCE_CM or y1 - y0 <= TOLERANCE_CM:
        return None
    return (x0, x1, y0, y1)


def _union_area(rects: list[Rect]) -> float:
    """Area of the union of rectangles, by coordinate compression (exact)."""
    xs = sorted({v for r in rects for v in r[:2]})
    ys = sorted({v for r in rects for v in r[2:]})
    area = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            mx, my = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if any(r[0] <= mx <= r[1] and r[2] <= my <= r[3] for r in rects):
                area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return area


def _disc_coverage(base: Rect, faces: list[Rect]) -> float:
    """Share of the disc inscribed in ``base`` that lies on a bearing face (grid estimate)."""
    cx, cy = (base[0] + base[1]) / 2, (base[2] + base[3]) / 2
    radius = (base[1] - base[0]) / 2
    inside = covered = 0
    for i in range(_DISC_SAMPLES):
        for j in range(_DISC_SAMPLES):
            x = base[0] + (i + 0.5) * (base[1] - base[0]) / _DISC_SAMPLES
            y = base[2] + (j + 0.5) * (base[3] - base[2]) / _DISC_SAMPLES
            if (x - cx) ** 2 + (y - cy) ** 2 > radius**2:
                continue
            inside += 1
            if any(f[0] <= x <= f[1] and f[2] <= y <= f[3] for f in faces):
                covered += 1
    return covered / inside if inside else 0.0


def _is_above(upper: Extent, lower: Extent) -> bool:
    """Shared definition (docs/algorithms.md): bottom at or above the top, footprints overlap."""
    if upper.low[2] < lower.high[2] - TOLERANCE_CM:
        return False
    dx = min(upper.high[0], lower.high[0]) - max(upper.low[0], lower.low[0])
    dy = min(upper.high[1], lower.high[1]) - max(upper.low[1], lower.low[1])
    return dx > TOLERANCE_CM and dy > TOLERANCE_CM


def _below_map(units: list[_Unit]) -> dict[str, list[_Unit]]:
    """For each unit, the units whose top is at its bottom with an overlapping footprint.

    Computed once per plan: the units are grouped by their top height in slices one tolerance
    thick, so only the units of the three slices around a bottom are compared (a top within
    the tolerance of the bottom always falls in one of them). The lists keep the order of
    ``units``.
    """
    index = {id(u): i for i, u in enumerate(units)}
    slices: dict[int, list[_Unit]] = {}
    for other in units:
        slices.setdefault(math.floor(other.box.high[2] / TOLERANCE_CM), []).append(other)
    found: dict[str, list[_Unit]] = {}
    for unit in units:
        bottom = unit.box.low[2]
        key = math.floor(bottom / TOLERANCE_CM)
        near = [o for k in (key - 1, key, key + 1) for o in slices.get(k, ())]
        footprint = unit.footprint()
        found[unit.label] = sorted(
            (o for o in near
             if o is not unit and abs(o.box.high[2] - bottom) <= TOLERANCE_CM
             and _intersection(footprint, o.footprint()) is not None),
            key=lambda o: index[id(o)])  # fmt: skip
    return found


def _is_rigid(article: Article) -> bool:
    shape = article.shape
    if isinstance(shape, PalletShape | MachineShape | IbcShape | RollCageShape):
        return True
    return isinstance(shape, BoxShape) and article.packaging.type in _RIGID_PACKAGING


def _check_support(units: list[_Unit], min_ratio: float | None) -> list[Violation]:
    found = []
    below_of = _below_map(units)
    for unit in units:
        if unit.on_floor:
            continue
        shape = unit.article.shape
        if isinstance(shape, CylinderShape) and not unit.axis_vertical():
            found.append(_error(ViolationCode.SUPPORT,
                                f"{unit.label} is a lying cylinder resting on other units; it "
                                "needs a cradle or chocks", (unit.label,)))  # fmt: skip
            continue
        below = below_of[unit.label]
        base = unit.bearing_base()
        faces = [r for o in below if (f := o.bearing_face()) is not None
                 if (r := _intersection(base, f)) is not None]  # fmt: skip
        if isinstance(shape, CylinderShape):
            ratio = _disc_coverage(base, faces)
        else:
            area = (base[1] - base[0]) * (base[3] - base[2])
            ratio = min(_union_area(faces) / area, 1.0) if faces else 0.0
        required = 1.0 if isinstance(shape, BagShape) else min_ratio
        if required is None:
            found.append(_error(ViolationCode.SUPPORT,
                                f"{unit.label}: no minimum support ratio in the rule set",
                                (unit.label,)))  # fmt: skip
        elif ratio < required - 1e-9:
            found.append(_error(
                ViolationCode.SUPPORT,
                f"{unit.label} is supported on {ratio:.0%} of its base, below {required:.0%}",
                (unit.label,), measured=round(ratio, 6), limit=required, unit_of_measure="ratio",
            ))  # fmt: skip
        if _is_rigid(unit.article):
            corners = [(x, y) for x in base[:2] for y in base[2:]]
            if not all(any(f[0] - TOLERANCE_CM <= x <= f[1] + TOLERANCE_CM
                           and f[2] - TOLERANCE_CM <= y <= f[3] + TOLERANCE_CM for f in faces)
                       for x, y in corners):  # fmt: skip
                found.append(_error(ViolationCode.SUPPORT,
                                    f"{unit.label} is a rigid load without support at all four "
                                    "corners", (unit.label,)))  # fmt: skip
        if isinstance(shape, LongGoodsShape) and ratio < 1.0 - 1e-9:
            needed = shape.min_supports or _DEFAULT_LONG_GOODS_SUPPORTS
            bearing = sum(1 for o in below if o.bearing_face() is not None)
            if bearing < needed:
                found.append(_error(ViolationCode.SUPPORT,
                                    f"{unit.label} is long goods on {bearing} support(s); "
                                    f"{needed} needed", (unit.label,)))  # fmt: skip
    return found


def _check_order(units: list[_Unit]) -> list[Violation]:
    found = []
    for unit in units:
        late = sorted(
            other.label
            for other in units
            if other is not unit
            and _is_above(unit.box, other.box)
            and other.placement.loading_rank > unit.placement.loading_rank
        )
        if late:
            found.append(_error(ViolationCode.SUPPORT,
                                f"{unit.label} is loaded before {', '.join(late)}, which is "
                                "below it", (unit.label, *late)))  # fmt: skip
    return found


def _must_stay_upright(article: Article, data: CompatibilityData) -> bool:
    if article.orientation.this_side_up:
        return True
    shape = article.shape
    up = shape.up_axis()
    admissible = shape.admissible_orientations()
    if admissible and all(o.value[2] == up for o in admissible):
        return True  # the shape only stands on its base: never upside down
    return effective_handling(article, data).handling.this_side_up


def _check_orientation(units: list[_Unit], data: CompatibilityData) -> list[Violation]:
    found = []
    for unit in units:
        article, rotation = unit.article, unit.placement.rotation
        permutation = rotation.orientation
        reasons = []
        if permutation not in article.shape.admissible_orientations():
            reasons.append(f"its shape does not admit {permutation}")
        allowed = article.orientation.allowed
        if allowed is not None and permutation not in allowed:
            reasons.append(f"the shipper allows only {', '.join(allowed)}")
        up = article.shape.up_axis()
        if _must_stay_upright(article, data) and not rotation.stands_on(up):
            reasons.append(f"it must stand on its {up} axis pointing up")
        if reasons:
            found.append(_error(ViolationCode.ROTATION,
                                f"{unit.label} placed as {rotation.value}: {'; '.join(reasons)}",
                                (unit.label,)))  # fmt: skip
    return found


def _resting_on(units: list[_Unit]) -> dict[str, list[_Unit]]:
    """For each unit, the units touching its top (computed once: a quadratic pass)."""
    above: dict[str, list[_Unit]] = {u.label: [] for u in units}
    below_of = _below_map(units)
    for other in units:
        for below in below_of[other.label]:
            above[below.label].append(other)
    return above


def _carried(unit: _Unit, units: list[_Unit],
             resting_on: dict[str, list[_Unit]]) -> list[_Unit]:  # fmt: skip
    """Units above ``unit`` by footprint plus every unit resting on those, transitively.

    ``resting_on`` comes from :func:`_resting_on` for the same ``units``.
    """
    carried = {o.label: o for o in units if o is not unit and _is_above(o.box, unit.box)}
    frontier = list(carried.values())
    while frontier:
        current = frontier.pop()
        for other in resting_on[current.label]:
            if other.label in carried or other is unit:
                continue
            carried[other.label] = other
            frontier.append(other)
    return sorted(carried.values(), key=lambda u: u.label)


def _tiers(carried: list[_Unit]) -> int:
    """Length of the longest chain of units stacked above one another among ``carried``."""
    ordered = sorted(carried, key=lambda u: (u.box.low[2], u.label))
    depth: dict[str, int] = {}
    for i, unit in enumerate(ordered):
        below = [depth[o.label] for o in ordered[:i] if _is_above(unit.box, o.box)]
        depth[unit.label] = 1 + max(below, default=0)
    return max(depth.values(), default=0)


def _check_stacking_limits(units: list[_Unit], data: CompatibilityData) -> list[Violation]:
    found = []
    resting_on = _resting_on(units)
    for unit in units:
        limits = conservative_stacking(unit.article)
        nothing_on_top = (
            limits.nothing_on_top or effective_handling(unit.article, data).handling.nothing_on_top
        )
        carried = _carried(unit, units, resting_on)
        names = tuple(o.label for o in carried)
        if nothing_on_top and carried:
            found.append(_error(ViolationCode.NOTHING_ON_TOP,
                                f"{', '.join(names)} carried by {unit.label}, which takes "
                                "nothing on top", (unit.label, *names)))  # fmt: skip
        elif limits.max_levels is not None and _tiers(carried) > limits.max_levels - 1:
            tiers = _tiers(carried)
            found.append(_error(
                ViolationCode.STACK_LEVELS,
                f"{tiers} tiers carried by {unit.label}; at most {limits.max_levels - 1} allowed",
                (unit.label, *names), measured=float(tiers),
                limit=float(limits.max_levels - 1), unit_of_measure="tiers",
            ))  # fmt: skip
        if limits.may_rest_on_others is False and not unit.on_floor:
            found.append(_error(ViolationCode.STACK_LEVELS,
                                f"{unit.label} may not rest on other units but is not on the floor",
                                (unit.label,)))  # fmt: skip
    return found


@with_compartments
def check_stacking(
    plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData
) -> tuple[Violation, ...]:
    """Support, loading-order, orientation and stacking violations (ST-01, ST-03, MA-04, MA-05).

    Args:
        plan: The plan to check; the engine's ``supported_by`` claims are ignored.
        rules: The combined rule set; ``stowage.min_support_ratio`` sets the minimum support.
            Without it, every unit not on the floor is reported (a blocking gap).
        compatibility: Content handling data; category defaults such as glass "this way up"
            or "nothing on top" and legal restrictions are checked with it (required, so that
            they can never be skipped silently).

    Returns:
        Errors in the order support, loading order, orientation, stacking; within each by
        loading order.

    Example:
        Two equal boxes stacked squarely, loaded bottom first, upright, without stacking
        limits on the lower one, give ``()``.
    """
    by_label = {p.unit_id: p for p in plan.placements}
    units = [_Unit(box, by_label[box.label], plan.unit(box.label).article) for box in extents(plan)]
    ratio = rules.stowage.min_support_ratio
    return (
        *_check_support(units, ratio.value if ratio is not None else None),
        *_check_order(units),
        *_check_orientation(units, compatibility),
        *_check_stacking_limits(units, compatibility),
    )
