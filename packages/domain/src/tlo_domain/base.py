"""Base class and constrained number types of the domain models.

Every domain model is immutable, rejects unknown fields and validates in strict mode, so that a
typo in an input file or a string where a number is expected fails loudly at the boundary
instead of being guessed (CLAUDE.md section 2.5). Strict mode still accepts integers for float
fields: ``120`` and ``120.0`` are the same length.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["MAX_ABS_CM", "DomainModel", "FiniteCm", "PositiveCm"]

#: Largest accepted length or coordinate magnitude: 10 km, far beyond any vehicle, so that
#: sums such as ``origin + size`` can never overflow and absurd inputs fail at the boundary.
MAX_ABS_CM = 1_000_000.0

#: A coordinate or offset in cm: a finite number within ±:data:`MAX_ABS_CM`.
FiniteCm = Annotated[float, Field(ge=-MAX_ABS_CM, le=MAX_ABS_CM, allow_inf_nan=False)]

#: A size in cm: a finite number greater than zero and at most :data:`MAX_ABS_CM`.
PositiveCm = Annotated[float, Field(gt=0, le=MAX_ABS_CM, allow_inf_nan=False)]


class DomainModel(BaseModel):
    """Immutable, strict base class of all shared domain models."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
