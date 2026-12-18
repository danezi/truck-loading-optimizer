"""Final indicators of a finished load for the control view (CF-06, ADR-0042).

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

from pydantic import BaseModel
from tlo_engine.free_space import analyse_free_space
from tlo_validator.free_space import check_free_spaces

from tlo_api.planning import Checked, PlanStatus, reference

__all__ = ["FinalIndicatorsOut", "final_indicators"]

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
        remaining_weight_kg: Payload minus the loaded mass, upper ends of mass ranges (kg);
            negative when the load is above the payload.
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
    problems = check_free_spaces(checked.plan, report)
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
