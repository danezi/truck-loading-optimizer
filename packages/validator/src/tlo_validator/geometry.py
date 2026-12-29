"""Independent geometry checks: bounds, overlaps, zones and door passage.

Requirements: FL-02, FL-07, LO-04 (and QL-02, OP-07: independent re-check of every plan).

This module re-checks a :class:`~tlo_domain.plan.LoadPlan` with its own implementation, never
importing the engine (ADR-0004). It does not use the domain's ``place_point`` or
``LoadPlan.placed_box`` helpers: it derives the placed size from the rotation matrix itself
(ADR-0009), so that a bug in a shared helper cannot hide a violation.

The checks favour simple, exhaustive code over speed:

- **bounds** (FL-02): every placed box lies inside the usable interior;
- **overlaps** (CA-01): no two placed boxes share a volume (touching faces are fine);
- **zones** (FL-07): nothing overlaps a forbidden zone; every unit pressing on a reduced zone
  (footprint overlapping the zone's footprint, at or above its bottom), counted in full with
  its high mass, stays within the zone's load limit;
- **doors** (LO-04): every placed unit passes through at least one opening in its placed pose,
  turned only about the vertical axis; whether that pose is allowed is checked separately
  (MA-04, P1.10), and tilting is never assumed. A unit lowered through a roof opening passes
  when its footprint, turned about the vertical axis if needed, fits the rectangle (ST-05,
  ADR-0061).

Comparisons use :data:`TOLERANCE_CM` as defined in ``docs/algorithms.md`` ("Shared geometric
definitions"): a box is inside when ``low >= -t`` and ``high <= limit + t``; two boxes overlap
when they share more than ``t`` along all three axes.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Final

from tlo_domain.load_list import OpeningSide
from tlo_domain.plan import LoadPlan, Placement, Severity, Violation, ViolationCode
from tlo_domain.vehicle import Opening, RoofOpening, Vehicle

from tlo_validator.compartments import check_bulkheads, with_compartments

__all__ = [
    "TOLERANCE_CM",
    "Extent",
    "check_geometry",
    "extents",
    "on_sides",
    "passes_an_opening",
]

#: Geometric tolerance in cm (0.001 mm).
TOLERANCE_CM: Final = 1e-4


@dataclass(frozen=True)
class Extent:
    """An axis-aligned box as min and max corners in the vehicle frame (cm).

    ``label`` is the unit identifier for a placed unit, or the zone label for a zone.
    """

    label: str
    low: tuple[float, float, float]
    high: tuple[float, float, float]

    def overlaps(self, other: Extent) -> bool:
        """True if the two boxes share more than the tolerance along every axis."""
        return all(
            min(self.high[i], other.high[i]) - max(self.low[i], other.low[i]) > TOLERANCE_CM
            for i in range(3)
        )

    def footprint_overlaps(self, other: Extent) -> bool:
        """True if the two boxes share more than the tolerance along x and y."""
        return all(
            min(self.high[i], other.high[i]) - max(self.low[i], other.low[i]) > TOLERANCE_CM
            for i in range(2)
        )


def _placed_size(plan: LoadPlan, placement: Placement) -> tuple[float, float, float]:
    """Size along x, y, z of a placed unit: |R| applied to the item's own dimensions."""
    dims = plan.unit(placement.unit_id).article.bounding_box().as_tuple()
    sx, sy, sz = (
        sum(abs(r) * d for r, d in zip(row, dims, strict=True)) for row in placement.rotation.matrix
    )
    return (sx, sy, sz)


def extents(plan: LoadPlan) -> tuple[Extent, ...]:
    """The placed boxes of a plan, in loading order.

    Args:
        plan: The plan to check.

    Returns:
        One extent per placement, corners in cm in the vehicle frame (FL-02).
    """
    result = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        size = _placed_size(plan, placement)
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
                f"{box.label} lies outside the cargo space along {', '.join(outside)}",
                (box.label,),
            ))  # fmt: skip
    return found


def _check_overlaps(boxes: tuple[Extent, ...]) -> list[Violation]:
    """Sweep along x: only boxes whose x ranges meet are compared; exact, O(n log n + n·m).

    ``m`` is the largest number of boxes whose x ranges meet one box. Boxes are sorted by their
    low x, so a box whose high x is not beyond the current low x can never meet a later one.
    """
    ordered = sorted(boxes, key=lambda b: (b.low[0], b.label))
    found: set[tuple[str, str]] = set()
    active: list[Extent] = []
    for box in ordered:
        active = [a for a in active if a.high[0] - box.low[0] > TOLERANCE_CM]
        for other in active:
            if box.overlaps(other):
                a, b = sorted((box.label, other.label))
                found.add((a, b))
        active.append(box)
    return [_error(ViolationCode.OVERLAP, f"{a} and {b} overlap", (a, b)) for a, b in sorted(found)]


def _check_zones(plan: LoadPlan, boxes: tuple[Extent, ...]) -> list[Violation]:
    found = []
    for zone in plan.vehicle.zones:
        region = Extent(zone.label, zone.region.origin.as_tuple(), zone.region.max_corner_cm)
        if zone.forbidden:
            inside = tuple(b.label for b in boxes if b.overlaps(region))
            if inside:
                found.append(_error(ViolationCode.ZONE,
                                    f"{', '.join(inside)} in forbidden zone {zone.label}",
                                    inside))  # fmt: skip
        elif zone.max_load_kg is not None:
            # Every unit standing on or above the zone presses on it (conservative reading).
            pressing = tuple(
                b.label
                for b in boxes
                if b.footprint_overlaps(region) and b.high[2] - region.low[2] > TOLERANCE_CM
            )
            load = sum(plan.unit(u).article.mass_band_kg[1] for u in pressing)
            if load > zone.max_load_kg:
                found.append(_error(
                    ViolationCode.ZONE, f"zone {zone.label} carries {load:g} kg", pressing,
                    measured=load, limit=zone.max_load_kg, unit_of_measure="kg",
                ))  # fmt: skip
    return found


def on_sides(vehicle: Vehicle, sides: Collection[OpeningSide]
             ) -> tuple[tuple[Opening, ...], tuple[RoofOpening, ...]]:  # fmt: skip
    """The wall and roof openings of the vehicle on the given sides (ST-05, ADR-0067).

    ``rear``, ``left`` and ``right`` select the openings on that wall, ``top`` the roof openings.
    """
    walls = tuple(o for o in vehicle.openings if o.wall.value in {s.value for s in sides})
    roofs = vehicle.roof_openings if OpeningSide.TOP in sides else ()
    return walls, roofs


def passes_an_opening(size: tuple[float, float, float], vehicle: Vehicle,
                      sides: Collection[OpeningSide]) -> bool:  # fmt: skip
    """True if a box of this placed size passes through an opening on ``sides`` (LO-04, ST-05).

    Through a wall opening the unit is turned only about the vertical axis: the height stays and
    either side can go first. Through a roof opening it is lowered: both sides of its footprint
    must fit the rectangle, turned if needed; the height is limited by the interior only
    (ADR-0061).

    Args:
        size: Placed size along x, y, z (cm).
        vehicle: The vehicle with its wall and roof openings.
        sides: The sides open at loading (ADR-0067); openings on other sides do not count.

    Returns:
        Whether some opening in use lets the unit in.
    """
    sx, sy, sz = size
    short, long = sorted((sx, sy))
    walls, roofs = on_sides(vehicle, sides)
    through_wall = any(
        sz <= o.height_cm + TOLERANCE_CM and short <= o.width_cm + TOLERANCE_CM for o in walls
    )
    through_roof = any(
        short <= min(r.length_cm, r.width_cm) + TOLERANCE_CM
        and long <= max(r.length_cm, r.width_cm) + TOLERANCE_CM
        for r in roofs
    )
    return through_wall or through_roof


def _check_doors(plan: LoadPlan) -> list[Violation]:
    """Every unit passes an opening on a side open at loading (LO-04, ST-05, ADR-0067)."""
    sides = plan.load_list.sides_at_loading()
    walls, roofs = on_sides(plan.vehicle, sides)
    sizes = ", ".join([f"{o.wall} {o.width_cm:g} x {o.height_cm:g} cm" for o in walls]
                      + [f"roof {r.length_cm:g} x {r.width_cm:g} cm" for r in roofs])  # fmt: skip
    open_sides = ", ".join(s.value for s in sides)
    found = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        sx, sy, sz = _placed_size(plan, placement)
        if not passes_an_opening((sx, sy, sz), plan.vehicle, sides):
            where = f"({sizes})" if sizes else "(none on these sides)"
            found.append(_error(
                ViolationCode.DOOR,
                f"{placement.unit_id} ({sx:g} x {sy:g} x {sz:g} cm as placed) does not pass "
                f"through any opening open at loading ({open_sides}): {where}",
                (placement.unit_id,),
            ))  # fmt: skip
    return found


@with_compartments
def check_geometry(plan: LoadPlan) -> tuple[Violation, ...]:
    """All geometry violations of a plan, in a fixed order (FL-02, FL-07, LO-04, CA-01).

    Args:
        plan: The plan to check; its own violations are ignored.

    Returns:
        Errors in the order bounds, overlaps, zones, doors; within each, by loading order or by
        unit identifier. The result does not depend on the order of the placements.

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
        *check_bulkheads(plan),
    )
