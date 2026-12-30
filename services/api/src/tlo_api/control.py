"""Final indicators and free spaces of a finished load (CF-04 to CF-06, ADR-0042, ADR-0043).

The engine's free-space analysis (ADR-0022) states what is left: the remaining volume, the
remaining weight and the empty space that cannot be used because it is too small or cannot be
reached. The independent validator recomputes every one of these volumes and the remaining
weight (``tlo_validator.free_space.check_free_spaces``); a report it does not confirm never
reaches the user. Only the volumes and the weight leave this module: the admissible load of
each free space is not re-derived by the validator, so it stays behind until a step that
checks it in full (P1.43).

A refused plan has no indicators: its placements may overlap, and nothing about it is a load to
use (CLAUDE.md 2.2).

Example:
    >>> # see services/api/tests/test_control.py
"""

from __future__ import annotations

import logging
from typing import Final

from pydantic import BaseModel
from tlo_domain.free_space import FreeSpace, SpaceFloor
from tlo_domain.geometry import Box
from tlo_engine.free_space import analyse_free_space
from tlo_validator.free_space import check_free_spaces

from tlo_api.planning import Checked, PlanStatus, reference

__all__ = [
    "MAX_SPACES",
    "BoxOut",
    "FinalIndicatorsOut",
    "FreeSpaceOut",
    "FreeSpacesOut",
    "final_indicators",
    "free_spaces",
]

#: Free spaces answered at most: the best ranked; more would not help anyone choose.
MAX_SPACES: Final = 30

logger = logging.getLogger("tlo_api.control")


class FinalIndicatorsOut(BaseModel):
    """What is left once the load is on board (CF-06), confirmed by the validator.

    ``remaining = body - loaded - unusable`` and
    ``unusable = too_small + inaccessible + forbidden`` (cm³).

    Attributes:
        body_volume_cm3: Volume of the cargo space (cm³).
        loaded_volume_cm3: Volume the placed units take (cm³).
        remaining_volume_cm3: Empty space an item of at least ``min_usable_cm`` on every side
            can reach from an opening (cm³). An upper bound: filling one space can block
            another.
        unusable_volume_cm3: Empty space that cannot be used (cm³).
        too_small_volume_cm3: Of that, the space narrower than ``min_usable_cm`` (cm³).
        inaccessible_volume_cm3: Of that, the space large enough but out of reach (cm³).
        forbidden_volume_cm3: Of that, the forbidden zones of the vehicle (cm³, FL-07).
        remaining_weight_kg: Payload minus the loaded mass, upper ends of mass ranges, and minus
            the movable bulkheads that take payload (kg); negative when the load is above the
            payload.
        min_usable_cm: Smallest usable size along each axis (cm).
    """

    body_volume_cm3: float
    loaded_volume_cm3: float
    remaining_volume_cm3: float
    unusable_volume_cm3: float
    too_small_volume_cm3: float
    inaccessible_volume_cm3: float
    forbidden_volume_cm3: float
    remaining_weight_kg: float
    min_usable_cm: float


def final_indicators(checked: Checked) -> FinalIndicatorsOut | None:
    """The final indicators of a checked plan (CF-06).

    Args:
        checked: The plan with the independent validator's verdict and rule set.

    Returns:
        The indicators; ``None`` for a refused plan, a plan checked without a rule set, or when
        the validator does not confirm the engine's report (logged as an error, never shown).
    """
    if checked.status is PlanStatus.REFUSED or checked.rules is None:
        return None
    data = reference()
    # The admissible loads stay behind (see the module docstring): not searching them saves most
    # of the time of a plan read.
    report = analyse_free_space(checked.plan, checked.rules, data.compatibility, data.adr,
                                with_loads=False)  # fmt: skip
    problems = check_free_spaces(checked.plan, report, checked.rules)
    if problems:
        logger.error("free-space report not confirmed by the validator: %s",
                     "; ".join(problems[:3]))  # fmt: skip
        return None
    return FinalIndicatorsOut(
        body_volume_cm3=report.body_volume_cm3,
        loaded_volume_cm3=report.loaded_volume_cm3,
        remaining_volume_cm3=report.remaining_volume_cm3,
        unusable_volume_cm3=report.unusable_volume_cm3,
        too_small_volume_cm3=report.too_small_volume_cm3,
        inaccessible_volume_cm3=report.inaccessible_volume_cm3,
        forbidden_volume_cm3=report.forbidden_volume_cm3,
        remaining_weight_kg=report.remaining_weight_kg,
        min_usable_cm=report.min_usable_cm,
    )


class BoxOut(BaseModel):
    """An axis-aligned box: its minimum corner and its size (cm)."""

    x_cm: float
    y_cm: float
    z_cm: float
    length_cm: float
    width_cm: float
    height_cm: float


def _box(box: Box) -> BoxOut:
    origin, size = box.origin, box.size
    return BoxOut(x_cm=origin.x_cm, y_cm=origin.y_cm, z_cm=origin.z_cm,
                  length_cm=size.length_cm, width_cm=size.width_cm,
                  height_cm=size.height_cm)  # fmt: skip


class FreeSpaceOut(BaseModel):
    """One usable free space (CF-04), in rank order (CF-05).

    Attributes:
        rank: 1-based rank: fewest passes from an opening first, then the largest volume.
        box: The empty box (cm); maximal boxes overlap one another.
        hops: Free spaces an item passes from an opening (0: it touches an opening).
        floor: ``floor`` or ``on_top`` (of units).
        supported_fraction: Share of its base resting on the floor or on top faces that may
            carry a load.
        admissible_load_kg: The optimizer's estimate of the largest mass an item may have in
            ``load_area`` (kg, rounded down); 0 when nothing may go there. Not re-derived by the
            validator: an item placed there is checked in full.
        load_area: Where that load may go, or ``None`` when it is 0.
    """

    rank: int
    box: BoxOut
    hops: int
    floor: SpaceFloor
    supported_fraction: float
    admissible_load_kg: float
    load_area: BoxOut | None


class FreeSpacesOut(BaseModel):
    """The usable free spaces of a plan, confirmed by the validator (CF-04, CF-05).

    Attributes:
        spaces: At most :data:`MAX_SPACES` usable spaces, best ranked first.
        total: How many usable spaces there are in all.
        loads_checked: Whether the admissible loads could be estimated (axle data known);
            when false every load is 0 and must be read as unknown.
        min_usable_cm: Smallest usable size along each axis (cm).
    """

    spaces: list[FreeSpaceOut]
    total: int
    loads_checked: bool
    min_usable_cm: float


def _space(space: FreeSpace, rank: int) -> FreeSpaceOut:
    area = space.load_area
    # Only usable spaces are answered, and a usable space is reachable: it has its hops.
    if space.hops is None:
        raise ValueError("an unreachable space is not usable")
    return FreeSpaceOut(rank=rank, box=_box(space.box), hops=space.hops, floor=space.floor,
                        supported_fraction=space.supported_fraction,
                        admissible_load_kg=space.admissible_load_kg,
                        load_area=None if area is None else _box(area))  # fmt: skip


def free_spaces(checked: Checked) -> FreeSpacesOut | None:
    """The usable free spaces of a checked plan with their admissible loads (CF-04, CF-05).

    Args:
        checked: The plan with the independent validator's verdict and rule set.

    Returns:
        The spaces, ranked from 1; ``None`` for a refused plan, a plan checked without a rule
        set, or when the validator does not confirm the engine's report (logged as an error,
        never shown).
    """
    if checked.status is PlanStatus.REFUSED or checked.rules is None:
        return None
    data = reference()
    report = analyse_free_space(checked.plan, checked.rules, data.compatibility, data.adr)
    problems = check_free_spaces(checked.plan, report, checked.rules)
    if problems:
        logger.error("free-space report not confirmed by the validator: %s",
                     "; ".join(problems[:3]))  # fmt: skip
        return None
    usable = [space for space in report.spaces if space.usable]
    return FreeSpacesOut(
        spaces=[_space(space, rank) for rank, space in enumerate(usable[:MAX_SPACES], start=1)],
        total=len(usable),
        loads_checked=report.axle_loads_checked,
        min_usable_cm=report.min_usable_cm,
    )
