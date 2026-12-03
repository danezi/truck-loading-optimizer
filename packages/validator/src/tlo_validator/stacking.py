"""Independent checks of support, loading order, orientation and stacking limits.

Requirements: ST-01, ST-03, MA-04, MA-05 (and QL-02, OP-07).

The validator derives everything from the geometry of the plan (ADR-0004): it does not trust
the engine's ``supported_by`` claims. For every placed unit:

- **support** (ST-01): a unit not on the floor rests on the units whose top is at its bottom
  (within the tolerance) and whose footprint overlaps its own; the share of its base they
  cover must reach the minimum support ratio of the rule set. A rigid load (pallet, machine,
  IBC, roll cage, crate or plastic container) must also have all four bottom corners supported.
- **loading order** (ST-03): every supporting unit is loaded before the unit it carries; no
  unit floats in the loading sequence.
- **orientation** (MA-04): the placed rotation's permutation is one the shape admits and the
  shipper allows; items that must stay upright (declared, by their shape, or by their content
  handling) are upright, never lying or upside down (ADR-0009).
- **stacking** (MA-05): nothing is above a unit that takes nothing on top; no unit has more
  units above it than its level limit allows; a unit that may not rest on others is on the
  floor. Limits come from the article, completed conservatively (DM-03, ADR-0011) and from the
  content handling defaults (ADR-0012).

"Above" follows the shared definition of ``docs/algorithms.md``: the bottom of one unit at or
above the top of the other (minus the tolerance) with an overlapping footprint, at any height.
"""

from __future__ import annotations

from typing import Final

from tlo_domain.article import (
    Article,
    BagShape,
    BoxShape,
    CylinderAxis,
    CylinderShape,
    IbcShape,
    MachineShape,
    PackagingType,
    PalletShape,
    RollCageShape,
)
from tlo_domain.compatibility import CompatibilityData, effective_handling
from tlo_domain.data_quality import conservative_stacking
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rotation import HeightAxis
from tlo_domain.rules import RuleSet

from tlo_validator.geometry import TOLERANCE_CM, Extent, extents

__all__ = ["check_stacking"]

_RIGID_PACKAGING: Final = frozenset({PackagingType.WOODEN_CRATE, PackagingType.PLASTIC_CONTAINER})


def _error(
    code: ViolationCode, message: str, unit_ids: tuple[str, ...], **values: object
) -> Violation:
    data = {"code": code, "severity": Severity.ERROR, "message": message, "unit_ids": unit_ids}
    return Violation.model_validate({**data, **values})


def _overlap_area(a: Extent, b: Extent) -> float:
    dx = min(a.high[0], b.high[0]) - max(a.low[0], b.low[0])
    dy = min(a.high[1], b.high[1]) - max(a.low[1], b.low[1])
    return dx * dy if dx > TOLERANCE_CM and dy > TOLERANCE_CM else 0.0


def _on_floor(box: Extent) -> bool:
    return box.low[2] <= TOLERANCE_CM


def _supporters(box: Extent, boxes: tuple[Extent, ...]) -> list[Extent]:
    """Units whose top is at the bottom of ``box`` and whose footprint overlaps its own."""
    return [
        other
        for other in boxes
        if other is not box
        and abs(other.high[2] - box.low[2]) <= TOLERANCE_CM
        and _overlap_area(box, other) > 0
    ]


def _is_above(upper: Extent, lower: Extent) -> bool:
    return upper.low[2] >= lower.high[2] - TOLERANCE_CM and _overlap_area(upper, lower) > 0


def _is_rigid(article: Article) -> bool:
    shape = article.shape
    if isinstance(shape, PalletShape | MachineShape | IbcShape | RollCageShape):
        return True
    return isinstance(shape, BoxShape) and article.packaging.type in _RIGID_PACKAGING


def _corner_supported(x: float, y: float, z: float, supporters: list[Extent]) -> bool:
    return any(
        abs(s.high[2] - z) <= TOLERANCE_CM
        and s.low[0] - TOLERANCE_CM <= x <= s.high[0] + TOLERANCE_CM
        and s.low[1] - TOLERANCE_CM <= y <= s.high[1] + TOLERANCE_CM
        for s in supporters
    )


def _check_support(
    plan: LoadPlan, boxes: tuple[Extent, ...], min_ratio: float | None
) -> list[Violation]:
    found = []
    rank = {p.unit_id: p.loading_rank for p in plan.placements}
    for box in boxes:
        if _on_floor(box):
            continue
        supporters = _supporters(box, boxes)
        area = (box.high[0] - box.low[0]) * (box.high[1] - box.low[1])
        covered = min(sum(_overlap_area(box, s) for s in supporters), area)
        ratio = covered / area
        if min_ratio is None:
            found.append(_error(ViolationCode.SUPPORT,
                                f"{box.label}: no minimum support ratio in the rule set",
                                (box.label,)))  # fmt: skip
        elif ratio < min_ratio - 1e-9:
            found.append(_error(
                ViolationCode.SUPPORT,
                f"{box.label} is supported on {ratio:.0%} of its base, below {min_ratio:.0%}",
                (box.label,), measured=round(ratio, 6), limit=min_ratio, unit_of_measure="ratio",
            ))  # fmt: skip
        article = plan.unit(box.label).article
        if _is_rigid(article):
            corners = [(x, y) for x in (box.low[0], box.high[0]) for y in (box.low[1], box.high[1])]
            if not all(_corner_supported(x, y, box.low[2], supporters) for x, y in corners):
                found.append(_error(ViolationCode.SUPPORT,
                                    f"{box.label} is a rigid load without support at all four "
                                    "corners", (box.label,)))  # fmt: skip
        late = sorted(s.label for s in supporters if rank[s.label] > rank[box.label])
        if late:
            found.append(_error(ViolationCode.SUPPORT,
                                f"{box.label} is loaded before its support {', '.join(late)}",
                                (box.label, *late)))  # fmt: skip
    return found


def _must_stay_upright(article: Article, data: CompatibilityData | None) -> bool:
    if article.orientation.this_side_up:
        return True
    shape = article.shape
    if isinstance(shape, PalletShape | BagShape | IbcShape | MachineShape | RollCageShape):
        return True
    if isinstance(shape, CylinderShape) and shape.axis is CylinderAxis.VERTICAL:
        return True
    return data is not None and effective_handling(article, data).handling.this_side_up


def _check_orientation(plan: LoadPlan, data: CompatibilityData | None) -> list[Violation]:
    found = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        article = plan.unit(placement.unit_id).article
        rotation = placement.rotation
        permutation = rotation.orientation
        reasons = []
        if permutation not in article.shape.admissible_orientations():
            reasons.append(f"its shape does not admit {permutation}")
        allowed = article.orientation.allowed
        if allowed is not None and permutation not in allowed:
            reasons.append(f"the shipper allows only {', '.join(allowed)}")
        if _must_stay_upright(article, data) and rotation.height_axis is not HeightAxis.UPRIGHT:
            reasons.append(f"it must stay upright but is {rotation.height_axis.value}")
        if reasons:
            found.append(_error(ViolationCode.ROTATION,
                                f"{placement.unit_id} placed as {rotation.value}: "
                                f"{'; '.join(reasons)}", (placement.unit_id,)))  # fmt: skip
    return found


def _check_stacking_limits(
    plan: LoadPlan, boxes: tuple[Extent, ...], data: CompatibilityData | None
) -> list[Violation]:
    found = []
    for box in boxes:
        article = plan.unit(box.label).article
        limits = conservative_stacking(article)
        nothing_on_top = limits.nothing_on_top or (
            data is not None and effective_handling(article, data).handling.nothing_on_top
        )
        above = sorted(other.label for other in boxes if other is not box and _is_above(other, box))
        if nothing_on_top and above:
            found.append(_error(ViolationCode.NOTHING_ON_TOP,
                                f"{', '.join(above)} above {box.label}, which takes nothing on "
                                "top", (box.label, *above)))  # fmt: skip
        elif limits.max_levels is not None and len(above) > limits.max_levels - 1:
            found.append(_error(
                ViolationCode.STACK_LEVELS,
                f"{len(above)} units above {box.label}; at most {limits.max_levels - 1} allowed",
                (box.label, *above), measured=float(len(above)),
                limit=float(limits.max_levels - 1), unit_of_measure="units",
            ))  # fmt: skip
        if limits.may_rest_on_others is False and not _on_floor(box):
            found.append(_error(ViolationCode.STACK_LEVELS,
                                f"{box.label} may not rest on other units but is not on the floor",
                                (box.label,)))  # fmt: skip
    return found


def check_stacking(
    plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData | None = None
) -> tuple[Violation, ...]:
    """Support, loading-order, orientation and stacking violations (ST-01, ST-03, MA-04, MA-05).

    Args:
        plan: The plan to check; the engine's ``supported_by`` claims are ignored.
        rules: The combined rule set; ``stowage.min_support_ratio`` sets the minimum support.
            Without it, every unit not on the floor is reported (a blocking gap).
        compatibility: Content handling data; with it, category defaults such as glass "this
            way up" or "nothing on top" are checked too.

    Returns:
        Errors in the order support, orientation, stacking; within each by loading order.
    """
    boxes = extents(plan)
    ratio = rules.stowage.min_support_ratio
    return (
        *_check_support(plan, boxes, ratio.value if ratio is not None else None),
        *_check_orientation(plan, compatibility),
        *_check_stacking_limits(plan, boxes, compatibility),
    )
