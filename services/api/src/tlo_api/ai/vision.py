"""From a photo measurement to a draft line the user confirms (VI-01, DM-02, IA-03; ADR-0031)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from tlo_domain.article import DataSource
from tlo_domain.data_quality import DraftLine

from tlo_api.ai.ports import Measurement

__all__ = ["REVIEW_BELOW", "MeasuredDraft", "measured_draft"]

#: Below this confidence the user must check the measurement before it is used (VI-01). A
#: draft value: the vision levels set their own once tested (P2.05).
REVIEW_BELOW: Final = 0.8


@dataclass(frozen=True)
class MeasuredDraft:
    """A draft line with the measured box, and whether a person must check it first.

    Attributes:
        draft: The line; its dimensions are ``estimated`` until the user confirms them.
        needs_review: True when the confidence is below the threshold or not a number in 0..1.
        confidence: The measurement's confidence.
    """

    draft: DraftLine
    needs_review: bool
    confidence: float


def measured_draft(draft: DraftLine, measurement: Measurement, *,
                   review_below: float = REVIEW_BELOW) -> MeasuredDraft:  # fmt: skip
    """``draft`` with the measured box, flagged as an AI estimate (VI-01, IA-03).

    The longest horizontal side becomes the length. A confidence outside 0..1 is treated as
    zero (an adapter bug must not look certain).

    Raises:
        pydantic.ValidationError: If a measured size is not a positive length.
    """
    length, width = sorted((measurement.length_cm, measurement.width_cm), reverse=True)
    confidence = measurement.confidence if 0.0 <= measurement.confidence <= 1.0 else 0.0
    line = DraftLine.model_validate({
        **draft.model_dump(), "length_cm": length, "width_cm": width,
        "height_cm": measurement.height_cm, "dimensions_source": DataSource.ESTIMATED,
    })  # fmt: skip
    return MeasuredDraft(line, confidence < review_below, confidence)
