"""Walls and layers of identical units (CA-01; ADR-0020).

A wall is a vertical slice across the cargo space, one unit deep, filled as a regular grid: a
floor row from the left wall to the right wall, then the next tier on top of it, then the next
wall behind it toward the doors (George and Robinson, 1980; Bischoff and Marriott, 1990;
secondary sources). When a unit may carry nothing, a wall is a single floor row and the walls
together form one floor layer. Loaders build such a load fast: every unit of a run has the same
orientation and sits exactly on the one below.

This module only proposes positions. :class:`tlo_engine.hold.Hold` checks every one of them
like any other candidate; a refused position is skipped and a unit that finds no position in
the grid falls back to the extreme points (:mod:`tlo_engine.construct`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from tlo_domain.rotation import Rotation

from tlo_engine.geometry import TOLERANCE_CM

__all__ = ["WallLayout", "choose_layout"]

Point = tuple[float, float, float]
Size = tuple[float, float, float]


@dataclass(frozen=True)
class WallLayout:
    """A grid of identical units: its rotation, placed size and positions in loading order.

    Attributes:
        rotation: The rotation every unit of the run takes.
        size: The placed size of one unit (cm, along x, y, z).
        positions: Minimum corners (cm), wall by wall from the front, in each wall tier by tier
            from the floor, in each tier from the left.
    """

    rotation: Rotation
    size: Size
    positions: tuple[Point, ...]


def _fit(space_cm: float, unit_cm: float) -> int:
    """How many units fit one after the other in a space (never negative)."""
    return max(0, math.floor((space_cm + TOLERANCE_CM) / unit_cm))


def choose_layout(options: list[tuple[Rotation, Size]], start_x_cm: float,
                  interior: Size, count: int, levels: int | None) -> WallLayout | None:  # fmt: skip
    """The grid that holds most of ``count`` units behind ``start_x_cm``, or ``None``.

    Each allowed rotation gives a grid: walls along the length, rows across the width, tiers
    up to the height and to ``levels`` (the most units the engine expects in one stack; the
    hold still checks the real limits). The grid holding the most units wins; between equal
    grids, the one using the shortest length (more room behind it), then the first rotation in
    canonical order, so that the choice is deterministic.

    Args:
        options: Allowed rotations with their placed sizes (cm).
        start_x_cm: Where the first wall starts (cm from the headboard).
        interior: Length, width and height of the cargo space (cm).
        count: Number of units in the run (at least 1).
        levels: Most units in one stack, or ``None`` when only the height limits it.

    Returns:
        The chosen layout with at most ``count`` positions, or ``None`` if no grid holds a unit.

    Example:
        >>> from tlo_domain.rotation import Rotation
        >>> layout = choose_layout([(Rotation.PL_PW_PH, (120.0, 80.0, 150.0)),
        ...                         (Rotation.MW_PL_PH, (80.0, 120.0, 150.0))],
        ...                        0.0, (1360.0, 248.0, 270.0), 40, 1)
        >>> layout.rotation.value, len(layout.positions)
        ('-W+L+H', 34)
    """
    best: tuple[tuple[int, float, int], Rotation, Size, tuple[int, int, int]] | None = None
    for index, (rotation, size) in enumerate(options):
        walls = _fit(interior[0] - start_x_cm, size[0])
        rows = _fit(interior[1], size[1])
        tiers = _fit(interior[2], size[2])
        if levels is not None:
            tiers = min(tiers, levels)
        per_wall = rows * tiers
        held = min(count, walls * per_wall)
        if held == 0:
            continue
        length = math.ceil(held / per_wall) * size[0]
        key = (-held, length, index)
        if best is None or key < best[0]:
            best = (key, rotation, size, (walls, rows, tiers))
    if best is None:
        return None
    _, rotation, size, (walls, rows, tiers) = best
    positions = [
        (start_x_cm + w * size[0], r * size[1], t * size[2])
        for w in range(walls) for t in range(tiers) for r in range(rows)
    ][:count]  # fmt: skip
    return WallLayout(rotation=rotation, size=size, positions=tuple(positions))
