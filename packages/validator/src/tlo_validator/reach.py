"""A loader's reach and the forks' side reach, the validator's own reading (ADR-0004, ADR-0068).

Shared definition (``docs/algorithms.md``, "Hand reach and loading sequence"):

- A unit carried by hand enters through a rear opening when a **lane** of width
  ``max(60, unit width + 15)`` cm (``max(120, unit width)`` for a team of two) runs from the
  doors to a standing line, free from floor to roof, inside the opening's y-span; the unit is
  within **reach** of the standing line (60 cm to its near face when pushed on the floor, 40 cm
  to its centre when held, 30 cm to its centre above shoulder height, none when a team holds
  it); and it gets from the lane to its place with a
  **sideways shift** of at most 25 cm through a band at its own height that is free.
- A unit carried by hand enters from the side when the same reach holds from that wall.
- Forks set a unit down within ``fork_side_reach_cm`` of the side wall (120 cm undeclared).

Figures are project assumptions from secondary sources, flagged in ADR-0068.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from tlo_domain.article import Article
from tlo_domain.rules import RuleSet

from tlo_validator.geometry import TOLERANCE_CM, Extent

__all__ = ["fork_reach_cm", "lane_cm", "rear_lane_free", "standing_depth_cm"]

_PUSHED_CM: Final = 60.0
_HELD_CM: Final = 40.0
_OVERHEAD_CM: Final = 30.0
_WALK_CM: Final = 60.0
_TEAM_WALK_CM: Final = 120.0
_HANDS_CM: Final = 15.0
_SHIFT_CM: Final = 25.0
_FORKS_CM: Final = 120.0
#: A length beyond any body (cm): the open bounds of the lane and band boxes.
_FAR_CM: Final = 1e9
#: The shoulder band limit of ADR-0060 when the rule set has none (cm).
_SHOULDER_CM: Final = 130.0


def fork_reach_cm(declared_cm: float | None) -> float:
    """How far from the side wall forks set a unit down: as declared, else a fork arm (cm)."""
    return _FORKS_CM if declared_cm is None else declared_cm


def _team(article: Article, rules: RuleSet | None) -> bool:
    """Whether two people carry the unit: above the manual handling reference."""
    reference = None if rules is None else rules.ergonomics.manual_handling_max_kg
    return reference is not None and article.mass_band_kg[1] > reference.value


def standing_depth_cm(depth_cm: float, bottom_cm: float, height_cm: float, article: Article,
                      rules: RuleSet | None) -> float:  # fmt: skip
    """How far beyond the unit's near face the loader may stand and still reach it (cm).

    Args:
        depth_cm: The unit's size away from the loader (cm).
        bottom_cm: Its bottom above the cargo floor (cm).
        height_cm: Its height (cm); the hands hold it at mid-height.
        article: The unit's article (a team of two never holds it at reach).
        rules: The rule set (its shoulder band limit); ``None`` uses 130 cm.

    Returns:
        The depth, never negative. It fixes the standing line exactly, without tolerance: a
        longer reach shortens the lane but lengthens the band in front of the unit.
    """
    shoulder = None if rules is None else rules.ergonomics.max_hand_height_10_15kg_cm
    limit = _SHOULDER_CM if shoulder is None else shoulder.value
    if bottom_cm <= TOLERANCE_CM:
        depth = _PUSHED_CM
    elif _team(article, rules):
        depth = 0.0  # never held at reach by two people, at any height
    elif bottom_cm + height_cm / 2 > min(limit, _SHOULDER_CM):
        depth = _OVERHEAD_CM - depth_cm / 2
    else:
        depth = _HELD_CM - depth_cm / 2
    return max(0.0, depth)


def lane_cm(width_cm: float, article: Article, rules: RuleSet | None) -> float:
    """The free width a loader (or a team of two) needs to carry the unit (cm)."""
    if _team(article, rules):
        return max(_TEAM_WALK_CM, width_cm + _HANDS_CM) - TOLERANCE_CM
    return max(_WALK_CM, width_cm + _HANDS_CM) - TOLERANCE_CM


def _free_spans(span: tuple[float, float], taken: Iterable[tuple[float, float]]
                ) -> list[tuple[float, float]]:  # fmt: skip
    """The parts of ``span`` that no taken interval covers, by a sweep over the endpoints."""
    low, high = span
    edges = sorted((max(a, low), min(b, high)) for a, b in taken if b > low and a < high)
    spans, cursor = [], low
    for a, b in edges:
        if a > cursor:
            spans.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < high:
        spans.append((cursor, high))
    return spans


def rear_lane_free(unit: Extent, others: Iterable[Extent], body: tuple[float, float, float],
                   door_spans: Iterable[tuple[float, float]], standing_cm: float,
                   lane: float) -> bool:  # fmt: skip
    """True if a loader in a free lane reaches the unit's place through a rear opening.

    Args:
        unit: The unit's box.
        others: The boxes that can be in the way (units before it, set bulkheads).
        body: Interior length, width and height (cm).
        door_spans: Y-spans of the rear openings the unit passes (cm).
        standing_cm: From :func:`standing_depth_cm`.
        lane: From :func:`lane_cm`.
    """
    length, _, height = body
    boxes = list(others)
    near_x = unit.high[0]
    stand_x = min(length, near_x + standing_cm)
    # The sideways shift lasts while the unit covers its own depth: the band is never shorter.
    band_x = min(length, max(stand_x, near_x + (unit.high[0] - unit.low[0])))

    def meets(box: Extent, low: tuple[float, float, float],
              high: tuple[float, float, float]) -> bool:  # fmt: skip
        return all(min(box.high[i], high[i]) - max(box.low[i], low[i]) > TOLERANCE_CM
                   for i in range(3))  # fmt: skip

    # The lane: from the standing line to the doors, floor to roof.
    in_lane = [(b.low[1], b.high[1]) for b in boxes
               if stand_x < length - TOLERANCE_CM
               and meets(b, (stand_x, -_FAR_CM, 0.0), (length, _FAR_CM, height))]  # fmt: skip
    # The band between the unit and the standing line, at the unit's own height.
    lowest, highest = -_FAR_CM, _FAR_CM
    if band_x > near_x + TOLERANCE_CM:
        band_low, band_high = (near_x, -_FAR_CM, unit.low[2]), (band_x, _FAR_CM, unit.high[2])
        for b in boxes:
            if not meets(b, band_low, band_high):
                continue
            if b.high[1] <= unit.low[1] + TOLERANCE_CM:
                lowest = max(lowest, b.high[1])
            elif b.low[1] >= unit.high[1] - TOLERANCE_CM:
                highest = min(highest, b.low[1])
            else:
                return False
    for door in door_spans:
        for start, end in _free_spans(door, in_lane):
            # Positions p of a lane [p, p + lane] in this free span, the unit within the
            # shift of it, and the move clear of the band's obstacles.
            p_min = max(start, lowest, unit.high[1] - lane - _SHIFT_CM) - TOLERANCE_CM
            p_max = min(end, highest) - lane + TOLERANCE_CM
            p_max = min(p_max, unit.low[1] + _SHIFT_CM + TOLERANCE_CM)
            if p_min <= p_max:
                return True
    return False
