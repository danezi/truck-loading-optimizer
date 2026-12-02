"""Base class and constrained number types of the domain models.

Every domain model is immutable, rejects unknown fields and validates in strict mode, so that a
typo in an input file or a string where a number is expected fails loudly at the boundary
instead of being guessed (CLAUDE.md section 2.5). Strict mode still accepts integers for float
fields: ``120`` and ``120.0`` are the same length.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["DomainModel", "FiniteCm", "PositiveCm"]

#: A coordinate or offset in cm: any finite real number.
FiniteCm = Annotated[float, Field(allow_inf_nan=False)]

#: A size in cm: a finite number strictly greater than zero.
PositiveCm = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class DomainModel(BaseModel):
    """Immutable, strict base class of all shared domain models."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
