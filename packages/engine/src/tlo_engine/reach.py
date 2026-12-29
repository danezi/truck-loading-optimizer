"""How far a loader reaches, for units carried by hand and forks from the side (ADR-0068).

A unit carried by hand goes in through the rear opening only if a loader can stand in a free
lane and reach its place (ST-03, ST-05):

- the **lane** runs from the doors to a standing line, free from floor to roof, inside the
  y-span of a rear opening: at least ``max(60, unit width + 15)`` cm wide for one loader, and
  ``max(120, unit width + 15)`` cm for a team of two;
- the **reach** from the standing line: 60 cm to the near face for a unit pushed on the floor,
  40 cm to the centre for a unit held, 30 cm to the centre above shoulder height; a team does
  not hold a unit at reach, it stands at the near face;
- between the lane and the unit, the unit may be **shifted sideways** by at most 25 cm, through
  a band at its own height that is free, from its near face to the standing line and at least
  its own depth;
- there is no lift over low units (deferred, ADR-0068 section 7).

Forks reach a given distance from the side wall: the declared ``fork_side_reach_cm`` of the load
list, or 120 cm (a standard fork arm) when undeclared.

Every figure is a project assumption from secondary sources (flagged in ADR-0068, to confirm).
The engine widens each lane and narrows each shift by the tolerance, so it is never more
lenient than the validator, which has its own implementation (ADR-0004). Every check here is
monotone: more obstacles never open a way.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from tlo_engine.geometry import TOLERANCE_CM

__all__ = [
    "DEFAULT_FORK_SIDE_REACH_CM",
    "HELD_REACH_CM",
    "HIGH_REACH_CM",
    "LANE_CM",
    "PUSH_REACH_CM",
    "SHIFT_CM",
    "SHOULDER_CM",
    "TEAM_LANE_CM",
    "Box",
    "lane_width_cm",
    "reach_allowance_cm",
    "rear_way_free",
]

#: Forward reach to the near face of a unit pushed on the floor (cm). Forward grip reach of the
#: 5th percentile woman, about 61-65 cm (DIN 33402-2, ISO 7250-1; secondary, unverified).
PUSH_REACH_CM: Final = 60.0
#: Reach to the centre of a unit held in the hands (cm): close to the body (UK HSE L23
#: arm's-length zones, EN 1005-4 trunk posture; secondary, unverified).
HELD_REACH_CM: Final = 40.0
#: Reach to the centre above shoulder height (cm): the reach envelope narrows overhead.
HIGH_REACH_CM: Final = 30.0
#: Clear width a loader needs to walk (EN ISO 14122-2 minimum walkway width, by analogy).
LANE_CM: Final = 60.0
#: Room for the hands on both sides of a unit carried in the lane (2 x 7.5 cm); a project
#: assumption (no standard gives it).
HANDS_CM: Final = 15.0
#: Lane width for a team of two carrying side by side.
TEAM_LANE_CM: Final = 120.0
#: The shoulder height the reach uses at most (cm), the ADR-0060 default: a client may raise
#: its ergonomic threshold, but not a person's shoulder.
SHOULDER_CM: Final = 130.0
#: Largest sideways shift between the lane and the unit's place (cm); a project assumption
#: (no standard gives it).
SHIFT_CM: Final = 25.0
#: Forks reach this far from the side wall when the load list declares nothing (a standard
#: 1200 mm fork arm, ISO 2331 / ISO 2328; secondary, unverified).
DEFAULT_FORK_SIDE_REACH_CM: Final = 120.0

#: A box from its low corner to its high corner (cm).
Box = tuple[tuple[float, float, float], tuple[float, float, float]]


def reach_allowance_cm(depth_cm: float, bottom_cm: float, hand_height_cm: float,
                       shoulder_cm: float, *, team: bool = False) -> float:  # fmt: skip
    """How far from the near face of a unit the loader may stand (cm), never below zero.

    Args:
        depth_cm: The unit's size away from the loader (cm).
        bottom_cm: Height of the unit's bottom above the cargo floor (cm).
        hand_height_cm: Height of the hands holding it: bottom plus half its height (cm).
        shoulder_cm: The shoulder height limit (cm): above it the reach is shorter.
        team: Whether two people carry the unit: they never hold it at reach.

    Returns:
        The allowance. It fixes the standing line of the shared definition, so it carries no
        tolerance: a longer reach is not more lenient (the lane shortens, the band in front of
        the unit grows); the tolerance goes into the lane width and the shift instead.

    Example:
        >>> reach_allowance_cm(60.0, 0.0, 30.0, 130.0)  # pushed on the floor
        60.0
        >>> reach_allowance_cm(40.0, 40.0, 60.0, 130.0)  # held: 40 cm to its centre
        20.0
    """
    if bottom_cm <= TOLERANCE_CM:
        allowance = PUSH_REACH_CM
    elif team:
        allowance = 0.0  # a team never holds a unit at reach, at any height
    elif hand_height_cm > min(shoulder_cm, SHOULDER_CM):
        allowance = HIGH_REACH_CM - depth_cm / 2
    else:
        allowance = HELD_REACH_CM - depth_cm / 2
    return max(0.0, allowance)


def lane_width_cm(unit_width_cm: float, *, team: bool) -> float:
    """The width of free lane a loader, or a team of two, needs to carry a unit (cm).

    Widened by the tolerance (the engine's safe side).
    """
    if team:
        return max(TEAM_LANE_CM, unit_width_cm + HANDS_CM) + TOLERANCE_CM
    return max(LANE_CM, unit_width_cm + HANDS_CM) + TOLERANCE_CM


def _gaps(low: float, high: float, covered: Sequence[tuple[float, float]]
          ) -> list[tuple[float, float]]:  # fmt: skip
    """The largest intervals of ``[low, high]`` that no covered interval meets."""
    gaps = []
    start = low
    for a, b in sorted(covered):
        if a > start:
            gaps.append((start, min(a, high)))
        start = max(start, b)
        if start >= high:
            break
    if start < high:
        gaps.append((start, high))
    return [g for g in gaps if g[1] > g[0]]


def _meets(box: Box, low: tuple[float, float, float], high: tuple[float, float, float]) -> bool:
    """True if a box shares more than the tolerance with another on every axis."""
    return all(min(box[1][i], high[i]) - max(box[0][i], low[i]) > TOLERANCE_CM for i in range(3))


def rear_way_free(unit: Box, obstacles: Sequence[Box], body: tuple[float, float, float],
                  doors: Sequence[tuple[float, float]], standing_x_cm: float,
                  lane_cm: float) -> bool:  # fmt: skip
    """True if a loader in a free lane can carry the unit to its place (ST-03, ADR-0068).

    Args:
        unit: The unit's box.
        obstacles: The units (and set bulkheads) that are in the way, as boxes.
        body: Interior length, width and height (cm).
        doors: The y-spans (from, to) of the rear openings the unit passes (cm).
        standing_x_cm: The farthest x from the doors where the loader may stand: the near face
            plus the reach allowance (cm).
        lane_cm: The lane width needed (cm), from :func:`lane_width_cm`.

    Returns:
        True if, for one rear opening, a lane of that width runs free from floor to roof from
        the doors to the standing line, within the opening's y-span, and the unit reaches its
        place from the lane with a sideways shift of at most 25 cm through a free band at its
        own height.
    """
    length, _, height = body
    (x0, y0, z0), (x1, y1, z1) = unit
    standing = min(max(standing_x_cm, x1), length)
    # The shift happens while the unit travels its own depth from the lane: the band runs at
    # least that far behind its near face, else an obstacle beside its last stretch is missed.
    band_end = min(length, max(standing, x1 + (x1 - x0)))
    has_lane = standing < length - TOLERANCE_CM
    # Anything in the lane, at any height, takes its width away: the lane is free floor to roof.
    covered = [(o[0][1], o[1][1]) for o in obstacles
               if has_lane and min(o[1][0], length) - max(o[0][0], standing) > TOLERANCE_CM
               and o[1][2] > TOLERANCE_CM and o[0][2] < height - TOLERANCE_CM]  # fmt: skip
    # The band between the standing line and the unit, at the unit's own height: the shift
    # through it is free between the nearest obstacles left and right of the unit.
    left, right = 0.0, float("inf")
    if band_end - x1 > TOLERANCE_CM:
        for o in obstacles:
            if (min(o[1][0], band_end) - max(o[0][0], x1) <= TOLERANCE_CM
                    or min(o[1][2], z1) - max(o[0][2], z0) <= TOLERANCE_CM):  # fmt: skip
                continue
            if min(o[1][1], y1) - max(o[0][1], y0) > TOLERANCE_CM:
                return False  # in front of the unit at its own height
            if o[1][1] <= y0 + TOLERANCE_CM:
                left = max(left, o[1][1])
            else:
                right = min(right, o[0][1])
    for door_low, door_high in doors:
        for a, b in _gaps(door_low, door_high, covered):
            # A window [p, p + lane] inside the gap, the unit at most SHIFT_CM beside it, and
            # the sweep from the window to the unit clear of the band's obstacles.
            first = max(a, left, y1 - lane_cm - SHIFT_CM + TOLERANCE_CM)
            last = min(b, right) - lane_cm
            last = min(last, y0 + SHIFT_CM - TOLERANCE_CM)
            if first <= last:
                return True
    return False
