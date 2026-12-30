"""Independent check of a free-space report (CF-04, CF-05, CF-06; ADR-0022).

The engine computes the free spaces of a plan (``tlo_engine.free_space``); this module checks
the report with its own code and never imports the engine (ADR-0004). It answers: is every
reported space really empty, inside the cargo space and maximal; do the spaces together cover
all empty space; are reachability, ranking, volumes and the remaining weight right; and does
every admissible load stay within the remaining payload (and, on the floor, within the floor
rating times the space's floor area, ST-02) and sit on a fully supported floor, on no unit
that takes nothing on top?

The stacking limits and axle loads behind an admissible load are not recomputed here: an
item actually added at a free space is re-checked in full with the plan (plan step P1.22).

- **Maximal.** A face of a space cannot move outward when it lies on a wall, or when an
  obstacle (placed unit or forbidden zone) has its opposite face on the same plane and shares
  a surface with it. Otherwise a thin slab beyond the face is empty and the space could grow.
- **Complete.** The spaces are empty, so their union lies in the empty space; it is all of
  it when the volumes match. The union volume is computed by splitting the boxes into
  disjoint pieces (the engine uses a sweep).
- **Reachable.** Recomputed from the definition: a large-enough space touches an opening
  (reaches its wall and shares at least the minimum size with the door frame across and in
  height) or shares at least the minimum size on every axis with a reachable one.
"""

from __future__ import annotations

from math import fsum, isclose
from typing import Final

from tlo_domain.free_space import FreeSpace, FreeSpaceReport
from tlo_domain.geometry import Box
from tlo_domain.plan import LoadPlan
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Wall

from tlo_validator.airflow import airflow_gaps
from tlo_validator.compartments import bulkhead_payload_kg, with_compartments
from tlo_validator.geometry import TOLERANCE_CM, Extent, extents, on_sides

__all__ = ["check_free_spaces", "disjoint_volume"]

#: Relative tolerance of volume comparisons (sums of many products of floats).
_VOLUME_REL: Final = 1e-6

#: Absolute tolerance of volume comparisons (cm³): one cubic millimetre.
_VOLUME_ABS: Final = 1e-3

#: Absolute tolerance of mass comparisons (kg).
_MASS_ABS: Final = 1e-6

Corners = tuple[tuple[float, float, float], tuple[float, float, float]]


def _corners(box: Box) -> Corners:
    return (box.origin.as_tuple(), box.max_corner_cm)


def _subtract(piece: Corners, cutter: Corners) -> list[Corners]:
    """``piece`` minus ``cutter`` as disjoint boxes (slicing off one axis after the other)."""
    low, high = list(piece[0]), list(piece[1])
    if any(min(high[i], cutter[1][i]) <= max(low[i], cutter[0][i]) for i in range(3)):
        return [piece]
    result: list[Corners] = []
    for axis in range(3):
        if cutter[0][axis] > low[axis]:
            top = list(high)
            top[axis] = cutter[0][axis]
            result.append(((low[0], low[1], low[2]), (top[0], top[1], top[2])))
            low[axis] = cutter[0][axis]
        if cutter[1][axis] < high[axis]:
            bottom = list(low)
            bottom[axis] = cutter[1][axis]
            result.append(((bottom[0], bottom[1], bottom[2]), (high[0], high[1], high[2])))
            high[axis] = cutter[1][axis]
    return result


def disjoint_volume(boxes: list[Corners]) -> float:
    """Exact volume of the union of boxes (cm³), by splitting them into disjoint pieces.

    Example:
        >>> disjoint_volume([((0, 0, 0), (2, 1, 1)), ((1, 0, 0), (3, 1, 1))])
        3.0
    """
    pieces: list[Corners] = []
    for box in boxes:
        new = [box]
        for existing in pieces:
            new = [part for n in new for part in _subtract(n, existing)]
        pieces.extend(new)
    return fsum((h[0] - lo[0]) * (h[1] - lo[1]) * (h[2] - lo[2]) for lo, h in pieces)


def _share(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


def _face_blocked(space: Corners, axis: int, upper: bool, limits: tuple[float, float, float],
                  obstacles: list[Corners]) -> bool:  # fmt: skip
    plane = space[1][axis] if upper else space[0][axis]
    wall = limits[axis] if upper else 0.0
    if abs(plane - wall) <= TOLERANCE_CM:
        return True
    others = [k for k in range(3) if k != axis]
    for low, high in obstacles:
        face = low[axis] if upper else high[axis]
        if abs(face - plane) > TOLERANCE_CM:
            continue
        if all(_share(space[0][k], space[1][k], low[k], high[k]) > TOLERANCE_CM for k in others):
            return True
    return False


def _door_contact(space: Corners, plan: LoadPlan, minimum: float,
                  rules: RuleSet) -> bool:  # fmt: skip
    """True if a space reaches an opening; an air gap along a wall is reached through."""
    length, width, _ = plan.vehicle.interior.as_tuple()
    gaps = dict(airflow_gaps(plan.vehicle, rules, plan.bulkhead_positions_cm))
    if "rear" in gaps:
        length = gaps["rear"][0][0]
    left = gaps["left wall"][1][1] if "left wall" in gaps else 0.0
    if "right wall" in gaps:
        width = gaps["right wall"][0][1]
    (x0, y0, z0), (x1, y1, z1) = space
    need = minimum - TOLERANCE_CM
    # Only the sides open at loading count (CF-05, ADR-0067); roof openings never did.
    for opening in on_sides(plan.vehicle, plan.load_list.sides_at_loading())[0]:
        along = (opening.offset_cm, opening.offset_cm + opening.width_cm)
        tall = _share(z0, z1, opening.sill_cm, opening.sill_cm + opening.height_cm) >= need
        if opening.wall is Wall.REAR:
            reached = x1 >= length - TOLERANCE_CM
            wide = _share(y0, y1, *along) >= need
        elif opening.wall is Wall.LEFT:
            reached, wide = y0 <= left + TOLERANCE_CM, _share(x0, x1, *along) >= need
        else:
            reached, wide = y1 >= width - TOLERANCE_CM, _share(x0, x1, *along) >= need
        if reached and tall and wide:
            return True
    return False


def _reach(spaces: list[Corners], large: list[bool], plan: LoadPlan, minimum: float,
           rules: RuleSet) -> list[int | None]:  # fmt: skip
    """Fewest passes from an opening for each space (Bellman-Ford style relaxation)."""
    hops: list[int | None] = [
        0 if ok and _door_contact(s, plan, minimum, rules) else None
        for s, ok in zip(spaces, large, strict=True)
    ]
    need = minimum - TOLERANCE_CM
    changed = True
    while changed:
        changed = False
        for i, a in enumerate(spaces):
            if not large[i]:
                continue
            for j, b in enumerate(spaces):
                hj = hops[j]
                if hj is None or j == i:
                    continue
                if all(_share(a[0][k], a[1][k], b[0][k], b[1][k]) >= need for k in range(3)):
                    hi = hops[i]
                    if hi is None or hj + 1 < hi:
                        hops[i] = hj + 1
                        changed = True
    return hops


def _close(a: float, b: float) -> bool:
    return isclose(a, b, rel_tol=_VOLUME_REL, abs_tol=_VOLUME_ABS)


def _supported(area: Corners, units: list[Extent], plan: LoadPlan) -> bool:
    """True if the area's base is on the floor or fully on top faces of box-shaped units.

    A unit under the area that takes nothing on top (MA-05) makes the area unsupported.
    """
    (x0, y0, z0), (x1, y1, _) = area
    if z0 <= TOLERANCE_CM:
        return True
    faces = []
    for unit in units:
        if abs(unit.high[2] - z0) > TOLERANCE_CM:
            continue
        lo = (max(x0, unit.low[0]), max(y0, unit.low[1]), 0.0)
        hi = (min(x1, unit.high[0]), min(y1, unit.high[1]), 1.0)
        if hi[0] - lo[0] <= TOLERANCE_CM or hi[1] - lo[1] <= TOLERANCE_CM:
            continue
        article = plan.unit(unit.label).article
        if article.stacking.nothing_on_top:
            return False
        if article.shape.kind == "box":
            faces.append((lo, hi))
    return _close(disjoint_volume(faces), (x1 - x0) * (y1 - y0))


def _check_space(space: FreeSpace, corners: Corners, plan: LoadPlan, report: FreeSpaceReport,
                 obstacles: list[Corners], units: list[Extent]) -> list[str]:  # fmt: skip
    limits = plan.vehicle.interior.as_tuple()
    name = f"space {space.rank}"
    problems = []
    low, high = corners
    if any(low[i] < -TOLERANCE_CM or high[i] > limits[i] + TOLERANCE_CM for i in range(3)):
        problems.append(f"{name} is outside the cargo space")
    if any(all(_share(low[k], high[k], o[0][k], o[1][k]) > TOLERANCE_CM for k in range(3))
           for o in obstacles):  # fmt: skip
        problems.append(f"{name} intersects a placed unit or a forbidden zone")
    for axis in range(3):
        for upper in (False, True):
            if not _face_blocked(corners, axis, upper, limits, obstacles):
                problems.append(f"{name} is not maximal: it can grow along axis {axis}")
    sizes = [high[i] - low[i] for i in range(3)]
    if space.large_enough != all(s >= report.min_usable_cm - TOLERANCE_CM for s in sizes):
        problems.append(f"{name}: large_enough does not match its size")
    if not space.usable and space.admissible_load_kg != 0:
        problems.append(f"{name} is not usable but takes a load")
    if space.admissible_load_kg > max(0.0, report.remaining_weight_kg) + _MASS_ABS:
        problems.append(f"{name} takes more than the remaining payload")
    rating = plan.vehicle.floor.max_load_kg_per_m2
    if rating is not None and low[2] <= TOLERANCE_CM:
        # A load on the floor stands on at most the space's floor area (ST-02, ADR-0059).
        floor_kg = rating * (high[0] - low[0]) * (high[1] - low[1]) / 1e4
        if space.admissible_load_kg > floor_kg + _MASS_ABS:
            problems.append(f"{name} takes more than the floor rating allows on its area")
    if space.load_area is not None:
        area = _corners(space.load_area)
        if abs(area[0][2] - low[2]) > TOLERANCE_CM:
            problems.append(f"{name}: the load area is not at the space's floor")
        if not _supported(area, units, plan):
            problems.append(f"{name}: the load area does not rest fully on the floor or boxes")
    return problems


@with_compartments
def check_free_spaces(plan: LoadPlan, report: FreeSpaceReport,
                      rules: RuleSet) -> tuple[str, ...]:  # fmt: skip
    """Every problem of a free-space report for this plan; empty when it is right.

    Args:
        plan: The plan the report was computed for. Its placements are checked elsewhere
            (``check_geometry`` and the other checks); here they are the obstacles.
        report: The engine's free-space report.
        rules: The rule set the report was computed with: the air gaps of a cooled body are
            obstacles, and a space reaches a door through them (TE-03, ADR-0063).

    Returns:
        Human-readable problems, in a fixed order (spaces by rank, then the indicators).

    Example:
        >>> # see packages/validator/tests/test_free_space.py
    """
    limits = plan.vehicle.interior.as_tuple()
    placed = list(extents(plan))
    units = [(e.low, e.high) for e in placed]
    forbidden = []
    for zone in plan.vehicle.zones:
        if zone.forbidden:
            low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            lo = tuple(max(low[i], 0.0) for i in range(3))
            hi = tuple(min(high[i], limits[i]) for i in range(3))
            if all(hi[i] - lo[i] > TOLERANCE_CM for i in range(3)):
                forbidden.append(((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])))
    forbidden += [box for _, box in airflow_gaps(plan.vehicle, rules, plan.bulkhead_positions_cm)]
    obstacles = units + forbidden
    spaces = [_corners(s.box) for s in report.spaces]
    problems: list[str] = []
    for space, corners in zip(report.spaces, spaces, strict=True):
        problems.extend(_check_space(space, corners, plan, report, obstacles, placed))

    large = [s.large_enough for s in report.spaces]
    expected = _reach(spaces, large, plan, report.min_usable_cm, rules)
    for space, hops in zip(report.spaces, expected, strict=True):
        if space.hops != hops:
            problems.append(f"space {space.rank}: hops {space.hops}, expected {hops}")
    keys = [(s.hops is None, s.hops or 0) for s in report.spaces]
    volumes = [s.box.size.volume_cm3 for s in report.spaces]
    for i in range(1, len(keys)):
        larger = volumes[i] > volumes[i - 1] * (1 + _VOLUME_REL)
        if keys[i] < keys[i - 1] or (keys[i] == keys[i - 1] and larger):
            problems.append(f"space {i + 1} is ranked before a better one")

    body = limits[0] * limits[1] * limits[2]
    loaded = fsum((h[0] - lo[0]) * (h[1] - lo[1]) * (h[2] - lo[2]) for lo, h in units)
    forbidden_volume = disjoint_volume(forbidden)
    free = body - loaded - forbidden_volume
    usable = disjoint_volume([c for c, s in zip(spaces, report.spaces, strict=True) if s.usable])
    large_volume = disjoint_volume([c for c, ok in zip(spaces, large, strict=True) if ok])
    covered = disjoint_volume(spaces)
    checks = (
        ("body volume", report.body_volume_cm3, body),
        ("loaded volume", report.loaded_volume_cm3, loaded),
        ("forbidden volume", report.forbidden_volume_cm3, forbidden_volume),
        ("free volume", report.free_volume_cm3, max(0.0, free)),
        ("free spaces cover the empty space", covered, max(0.0, free)),
        ("remaining volume", report.remaining_volume_cm3, usable),
        ("too small volume", report.too_small_volume_cm3, max(0.0, free - large_volume)),
        ("inaccessible volume", report.inaccessible_volume_cm3, max(0.0, large_volume - usable)),
        ("unusable volume", report.unusable_volume_cm3, max(0.0, body - loaded - usable)),
        ("remaining = body - loaded - unusable", report.remaining_volume_cm3,
         report.body_volume_cm3 - report.loaded_volume_cm3 - report.unusable_volume_cm3),
        ("unusable = too small + inaccessible + forbidden", report.unusable_volume_cm3,
         report.too_small_volume_cm3 + report.inaccessible_volume_cm3
         + report.forbidden_volume_cm3),
    )  # fmt: skip
    for label, stated, computed in checks:
        if not _close(stated, computed):
            problems.append(f"{label}: {stated:.6g} cm³ stated, {computed:.6g} cm³ computed")
    loaded_kg = fsum(plan.unit(p.unit_id).article.mass_band_kg[1] for p in plan.placements)
    # A bulkhead outside the tare (or of unknown inclusion) takes payload too (P2.85).
    remaining_kg = plan.vehicle.weights.payload_kg - loaded_kg - bulkhead_payload_kg(plan.vehicle)
    if abs(report.remaining_weight_kg - remaining_kg) > _MASS_ABS:
        problems.append(f"remaining weight: {report.remaining_weight_kg:.6g} kg stated, "
                        f"{remaining_kg:.6g} kg computed")  # fmt: skip
    return tuple(problems)
