"""Free spaces left in a load plan and the final indicators (CF-04, CF-05, CF-06; ADR-0022).

The engine computes a :class:`FreeSpaceReport` from a plan; the validator checks it with its
own code (ADR-0004). This module holds value types only: what a free space is, how it is
ranked and which volumes and masses the report states. The rules that compute them live in
``tlo_engine.free_space`` and, independently, in ``tlo_validator.free_space``.

A free space is a **maximal empty box**: an axis-aligned box inside the cargo space that
intersects no placed unit and cannot grow along any axis without doing so. Free spaces
overlap each other; together they cover every empty point of the cargo space.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.base import MAX_KG, DomainModel, Flag, NonNegativeKg, PositiveCm
from tlo_domain.geometry import Box

__all__ = ["FreeSpace", "FreeSpaceReport", "SpaceFloor"]

Volume = Annotated[float, Strict(), Field(ge=0, allow_inf_nan=False)]
Fraction = Annotated[float, Strict(), Field(ge=0, le=1, allow_inf_nan=False)]


class SpaceFloor(StrEnum):
    """What the bottom of a free space is."""

    FLOOR = "floor"
    ON_TOP = "on_top"


def _within(inner: Box, outer: Box, tolerance_cm: float = 1e-4) -> bool:
    low_i, high_i = inner.origin.as_tuple(), inner.max_corner_cm
    low_o, high_o = outer.origin.as_tuple(), outer.max_corner_cm
    return all(low_o[k] - tolerance_cm <= low_i[k] and high_i[k] <= high_o[k] + tolerance_cm
               for k in range(3))  # fmt: skip


class FreeSpace(DomainModel):
    """One maximal empty box, with what it can still take (CF-04) and its rank (CF-05).

    Attributes:
        box: The empty box (cm).
        large_enough: All three sizes reach the report's ``min_usable_cm``.
        hops: How many free spaces an item passes through from an opening to reach this one:
            0 when it touches an opening, ``None`` when it cannot be reached (inaccessible,
            CF-06). Only large-enough spaces are ever reachable.
        floor: Whether the space stands on the cargo floor or on top of units.
        supported_fraction: Share of the base area resting on the floor or on top faces of
            units that may carry a load; the rest is over a gap or a unit that carries nothing.
        admissible_load_kg: Largest mass an item on this space's floor may have: remaining
            payload, reduced zones, stacking limits and packaging strength of the units below
            (0 unless the floor rests fully on boxes), and axle loads with the item anywhere in
            its ``load_area``, rounded down to 0.1 kg; 0 for a space that is not usable.
            Placing a real item is still checked in full (its size, tipping and securing are
            not known here).
        load_area: Where that load may go: the whole space on the floor; on top of units, the
            column above the best fully supported part of the floor (one unit's top face).
            ``None`` when the admissible load is 0.
        rank: 1-based position in the report, reachable spaces first (fewest hops), then the
            largest volume.
    """

    box: Box
    large_enough: Flag
    hops: Annotated[int, Strict(), Field(ge=0, le=100_000)] | None
    floor: SpaceFloor
    supported_fraction: Fraction
    admissible_load_kg: NonNegativeKg
    load_area: Box | None = None
    rank: Annotated[int, Strict(), Field(ge=1, le=10_000_000)]

    @property
    def usable(self) -> bool:
        """Large enough and reachable from an opening."""
        return self.large_enough and self.hops is not None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.hops is not None and not self.large_enough:
            raise ValueError("only a large-enough space can be reachable")
        if (self.load_area is None) != (self.admissible_load_kg == 0):
            raise ValueError("a load area goes with a positive admissible load, and only then")
        if self.load_area is not None and not _within(self.load_area, self.box):
            raise ValueError("the load area lies inside the free space")
        return self


class FreeSpaceReport(DomainModel):
    """Free spaces of a plan and its final indicators (CF-04, CF-05, CF-06).

    Volumes are in cm³, masses in kg. ``free_volume_cm3`` is the body volume minus the loaded
    volume and the forbidden zones (FL-07); it splits into the ``remaining_volume_cm3`` (the
    union of usable spaces, an upper bound: filling one space may block another) and the
    empty space that cannot be used, either too small (covered by no large-enough space) or
    inaccessible (large enough, not reachable). The unusable volume also counts the
    forbidden zones:

    ``remaining = body - loaded - unusable`` and
    ``unusable = too_small + inaccessible + forbidden``.

    ``remaining_weight_kg`` is the payload minus the loaded mass (upper ends of mass ranges) and
    minus the movable bulkheads that take payload (outside the tare or of unknown inclusion).
    ``axle_loads_checked`` is false when the axle loads could not be computed; every admissible
    load is then 0.
    """

    min_usable_cm: PositiveCm
    spaces: tuple[FreeSpace, ...] = Field(default=(), max_length=1_000_000)
    body_volume_cm3: Volume
    loaded_volume_cm3: Volume
    forbidden_volume_cm3: Volume = 0.0
    free_volume_cm3: Volume
    remaining_volume_cm3: Volume
    unusable_volume_cm3: Volume
    too_small_volume_cm3: Volume
    inaccessible_volume_cm3: Volume
    remaining_weight_kg: Annotated[
        float, Strict(), Field(ge=-MAX_KG, le=MAX_KG, allow_inf_nan=False)
    ]
    axle_loads_checked: Flag = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ranks = [s.rank for s in self.spaces]
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("free spaces are listed in rank order from 1")
        return self
