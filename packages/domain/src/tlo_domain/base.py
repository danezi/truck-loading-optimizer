"""Base class and constrained number types of the domain models.

Every domain model is immutable and rejects unknown fields, so that a typo in an input file
fails loudly at the boundary instead of being ignored (CLAUDE.md section 2.5). Numbers and flags
are strict: a string such as ``"12"`` or a boolean is never read as a number, and ``1`` or
``"yes"`` is never read as ``True``. Integers are accepted for float fields (``120`` and
``120.0`` are the same length). Enumerations accept their value (``"van"``) and sequences
accept lists, because that is how JSON, YAML and CSV deliver them.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, Strict, model_validator

__all__ = [
    "MAX_ABS_CM",
    "MAX_KG",
    "MAX_N",
    "Celsius",
    "Count",
    "DomainModel",
    "FiniteCm",
    "Flag",
    "Fraction",
    "KgPerM2",
    "Label",
    "NonNegativeCm",
    "NonNegativeKg",
    "PositiveCm",
    "PositiveKg",
    "PositiveN",
    "Ratio",
]

#: Largest accepted length or coordinate magnitude: 10 km, far beyond any vehicle, so that
#: sums such as ``origin + size`` can never overflow and absurd inputs fail at the boundary.
MAX_ABS_CM = 1_000_000.0

#: A coordinate or offset in cm: a finite number within ±:data:`MAX_ABS_CM`.
FiniteCm = Annotated[float, Strict(), Field(ge=-MAX_ABS_CM, le=MAX_ABS_CM, allow_inf_nan=False)]

#: A size in cm: a finite number greater than zero and at most :data:`MAX_ABS_CM`.
PositiveCm = Annotated[float, Strict(), Field(gt=0, le=MAX_ABS_CM, allow_inf_nan=False)]

#: A size or offset in cm that may be zero.
NonNegativeCm = Annotated[float, Strict(), Field(ge=0, le=MAX_ABS_CM, allow_inf_nan=False)]

#: Largest accepted mass: 1 000 t, far beyond any road vehicle or container.
MAX_KG = 1_000_000.0

#: A mass in kg, strictly positive.
PositiveKg = Annotated[float, Strict(), Field(gt=0, le=MAX_KG, allow_inf_nan=False)]

#: A mass in kg, zero or more.
NonNegativeKg = Annotated[float, Strict(), Field(ge=0, le=MAX_KG, allow_inf_nan=False)]

#: An area load in kg/m², strictly positive (floor ratings).
KgPerM2 = Annotated[float, Strict(), Field(gt=0, le=MAX_KG, allow_inf_nan=False)]

#: A fraction between 0 and 1, e.g. a share of the total mass.
Fraction = Annotated[float, Strict(), Field(ge=0, le=1, allow_inf_nan=False)]

#: Largest accepted force: 10 MN.
MAX_N = 10_000_000.0

#: A force in N, strictly positive.
PositiveN = Annotated[float, Strict(), Field(gt=0, le=MAX_N, allow_inf_nan=False)]

#: A temperature in °C, within the range of any refrigerated or heated transport.
Celsius = Annotated[float, Strict(), Field(ge=-100, le=100, allow_inf_nan=False)]

#: A count (axles, bars): a whole number, never a float or a string.
Count = Annotated[int, Strict(), Field(ge=0, le=1000)]

#: A yes/no flag: only ``true`` or ``false``.
Flag = Annotated[bool, Strict()]

#: A dimensionless ratio, e.g. a friction coefficient.
Ratio = Annotated[float, Strict(), Field(ge=0, le=1000, allow_inf_nan=False)]

#: A short, non-blank label (names, registration plates).
Label = Annotated[str, Strict(), Field(min_length=1, max_length=120, pattern=r"\S")]


class DomainModel(BaseModel):
    """Immutable, closed base class of all shared domain models.

    Numbers, flags and text are strict through the constrained types of this module; a test
    walks every domain model and fails on a plain ``int``, ``float``, ``bool`` or ``str`` field.
    Unordered collections (sets) and one-shot iterators are rejected everywhere, so that the
    order of every sequence, and therefore the serialised output, is reproducible (ADR-0005).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _ordered_input(cls, data: object) -> object:
        # Each nested model runs this check on its own input, so one level is enough. Only
        # dict input is inspected: JSON, YAML and CSV parsers deliver dicts at the boundary.
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, set | frozenset | Iterator):
                    raise ValueError(
                        f"{key}: unordered or one-shot collections are not accepted; use a list"
                    )
        return data
