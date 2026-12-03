"""Independent geometry checks: bounds, overlaps, zones and door passage.

Requirements: FL-02, FL-07, LO-04 (and QL-02, OP-07: independent re-check of every plan).

This module re-checks a :class:`~tlo_domain.plan.LoadPlan` with its own implementation, never
importing the engine (ADR-0004). It also does not use the domain's ``place_point`` or
``LoadPlan.placed_box`` helpers: it derives the placed size from the rotation matrix itself
(ADR-0009), so that a bug in a shared helper cannot hide a violation.

The checks favour simple, exhaustive code over speed:

- **bounds** (FL-02): every placed box lies inside the usable interior;
- **overlaps**: no two placed boxes share a volume (touching faces are fine);
- **zones** (FL-07): nothing overlaps a forbidden zone; the units overlapping a reduced zone,
  each counted in full with its high mass, stay within its load limit;
- **doors** (LO-04): every placed unit fits through at least one opening in a pose its handling
  allows (upright only when it must stay upright); tilting beyond axis-aligned poses is not
  assumed, which is the conservative reading.

Distances are compared with a tolerance of :data:`TOLERANCE_CM`, far below any measuring
precision, so that rounding never creates or hides a violation by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
from typing import Final

from tlo_domain.article import (
    Article,
    BagShape,
    CylinderAxis,
    CylinderShape,
    IbcShape,
    MachineShape,
    PalletShape,
    RollCageShape,
)
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode

__all__ = ["TOLERANCE_CM", "Extent", "check_geometry", "extents"]

#: Geometric tolerance in cm (0.001 mm).
TOLERANCE_CM: Final = 1e-4


@dataclass(frozen=True)
class Extent:
    """An axis-aligned box as min and max corners in the vehicle frame (cm)."""

    unit_id: str
    low: tuple[float, float, float]
    high: tuple[float, float, float]

    def overlaps(self, other: Extent) -> bool:
        """True if the two boxes share a volume larger than the tolerance on every axis."""
        return all(
            min(self.high[i], other.high[i]) - max(self.low[i], other.low[i]) > TOLERANCE_CM
            for i in range(3)
        )


def _placed_size(article: Article, matrix: tuple[tuple[int, int, int], ...]) -> tuple[float, ...]:
    """Size along x, y, z of a rotated item: |R| applied to its own dimensions."""
    dims = article.bounding_box().as_tuple()
    return tuple(sum(abs(r) * d for r, d in zip(row, dims, strict=True)) for row in matrix)


def extents(plan: LoadPlan) -> tuple[Extent, ...]:
    """The placed boxes of a plan, in loading order."""
    articles = {u.id: u.article for u in plan.load_list.expand(frozenset(plan.dismantled_lines))}
    result = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        size = _placed_size(articles[placement.unit_id], placement.rotation.matrix)
        low = placement.position.as_tuple()
        high = (low[0] + size[0], low[1] + size[1], low[2] + size[2])
        result.append(Extent(placement.unit_id, low, high))
    return tuple(result)


def _error(
    code: ViolationCode, message: str, unit_ids: tuple[str, ...], **values: object
) -> Violation:
    return Violation.model_validate(
        {
            "code": code,
            "severity": Severity.ERROR,
            "message": message,
            "unit_ids": unit_ids,
            **values,
        }
    )


def _check_bounds(plan: LoadPlan, boxes: tuple[Extent, ...]) -> list[Violation]:
    limits = plan.vehicle.interior.as_tuple()
    found = []
    for box in boxes:
        outside = [
            axis
            for i, axis in enumerate("xyz")
            if box.low[i] < -TOLERANCE_CM or box.high[i] > limits[i] + TOLERANCE_CM
        ]
        if outside:
            found.append(_error(
                ViolationCode.OUT_OF_BOUNDS,
                f"{box.unit_id} lies outside the cargo space along {', '.join(outside)}",
                (box.unit_id,),
            ))  # fmt: skip
    return found


def _check_overlaps(boxes: tuple[Extent, ...]) -> list[Violation]:
    """Sweep along x: only boxes whose x ranges meet are compared (exact, O(n log n + k))."""
    ordered = sorted(boxes, key=lambda b: (b.low[0], b.unit_id))
    found: list[tuple[str, str]] = []
    active: list[Extent] = []
    for box in ordered:
        active = [a for a in active if a.high[0] - box.low[0] > TOLERANCE_CM]
        for other in active:
            if box.overlaps(other):
                found.append(tuple(sorted((box.unit_id, other.unit_id))))  # type: ignore[arg-type]
        active.append(box)
    return [
        _error(ViolationCode.OVERLAP, f"{a} and {b} overlap", (a, b)) for a, b in sorted(set(found))
    ]


def _check_zones(plan: LoadPlan, boxes: tuple[Extent, ...]) -> list[Violation]:
    articles = {u.id: u.article for u in plan.load_list.expand(frozenset(plan.dismantled_lines))}
    found = []
    for zone in plan.vehicle.zones:
        low = zone.region.origin.as_tuple()
        region = Extent(zone.label, low, zone.region.max_corner_cm)
        inside = tuple(b.unit_id for b in boxes if b.overlaps(region))
        if not inside:
            continue
        if zone.forbidden:
            found.append(
                _error(
                    ViolationCode.ZONE,
                    f"{', '.join(inside)} in forbidden zone {zone.label}",
                    inside,
                )
            )
        elif zone.max_load_kg is not None:
            load = sum(articles[u].mass_band_kg[1] for u in inside)
            if load > zone.max_load_kg:
                found.append(_error(
                    ViolationCode.ZONE, f"zone {zone.label} carries {load:g} kg", inside,
                    measured=load, limit=zone.max_load_kg, unit_of_measure="kg",
                ))  # fmt: skip
    return found


def _must_stay_upright(article: Article) -> bool:
    """Conservative: declared "this way up" or a shape that only stands on its base."""
    if article.orientation.this_side_up:
        return True
    shape = article.shape
    if isinstance(shape, CylinderShape):
        return shape.axis is CylinderAxis.VERTICAL
    return isinstance(shape, PalletShape | BagShape | IbcShape | MachineShape | RollCageShape)


def _fits_opening(article: Article, width_cm: float, height_cm: float) -> bool:
    """True if some allowed pose presents a cross-section within the opening."""
    dims = article.bounding_box().as_tuple()
    for across, up, _along in permutations(range(3)):
        if _must_stay_upright(article) and up != 2:
            continue
        if dims[across] <= width_cm + TOLERANCE_CM and dims[up] <= height_cm + TOLERANCE_CM:
            return True
    return False


def _check_doors(plan: LoadPlan) -> list[Violation]:
    articles = {u.id: u.article for u in plan.load_list.expand(frozenset(plan.dismantled_lines))}
    openings = plan.vehicle.openings
    found = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        article = articles[placement.unit_id]
        if not any(_fits_opening(article, o.width_cm, o.height_cm) for o in openings):
            sizes = ", ".join(f"{o.wall} {o.width_cm:g} x {o.height_cm:g}" for o in openings)
            found.append(_error(
                ViolationCode.DOOR,
                f"{placement.unit_id} does not pass through any opening ({sizes} cm)",
                (placement.unit_id,),
            ))  # fmt: skip
    return found


def check_geometry(plan: LoadPlan) -> tuple[Violation, ...]:
    """All geometry violations of a plan, in a fixed order (FL-02, FL-07, LO-04).

    Order: bounds, overlaps, zones, doors; within each, by loading order or by unit id.

    Example:
        A plan whose units all lie inside the vehicle, apart, outside forbidden zones and pass
        through a door gives ``()``.
    """
    boxes = extents(plan)
    return (
        *_check_bounds(plan, boxes),
        *_check_overlaps(boxes),
        *_check_zones(plan, boxes),
        *_check_doors(plan),
    )
