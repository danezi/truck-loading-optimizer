"""Units of measurement and their conversion at the system boundary (CLAUDE.md section 8).

Inside the system, lengths are in cm, masses in kg and forces in N. Users, files and
integrations may speak millimetres, inches, pounds or decanewtons; their values are converted
here, once, when they enter or leave the system. Nothing else in the code base converts units.

Every conversion factor is exact by definition:

- 1 in = 2.54 cm and 1 lb = 0.453 592 37 kg (international yard and pound agreement, 1959);
- 1 kgf = 9.806 65 N (standard gravity, 3rd CGPM, 1901); 1 lbf = 1 lb x standard gravity;
- 1 daN = 10 N (the unit of lashing capacity LC and standard tension force STF in EN 12195-1).

The factors are stored as the nearest IEEE-754 double, so a conversion and its inverse agree
within a few units in the last place (property-tested to a relative error of 1e-12).

Requirements: OP-05 (a fixed conversion path keeps results reproducible); the internal units
themselves are a project convention (CLAUDE.md section 8), not a numbered requirement.

The functions reject NaN, infinities and booleans, and fail instead of returning an infinite
result, so that a bad input value can never become a silent wrong number (CLAUDE.md section 2.5).
"""

from __future__ import annotations

import math
from enum import StrEnum
from types import MappingProxyType
from typing import Final

__all__ = [
    "ForceUnit",
    "LengthUnit",
    "MassUnit",
    "UnitConversionError",
    "convert_force",
    "convert_length",
    "convert_mass",
    "from_cm",
    "from_kg",
    "from_newton",
    "to_cm",
    "to_kg",
    "to_newton",
]


class UnitConversionError(ValueError):
    """Raised when a value cannot be converted: not a finite number, or out of range."""


class LengthUnit(StrEnum):
    """Length units accepted at the boundary. The internal unit is ``CM``."""

    MM = "mm"
    CM = "cm"
    M = "m"
    INCH = "in"
    FOOT = "ft"


class MassUnit(StrEnum):
    """Mass units accepted at the boundary. The internal unit is ``KG``."""

    G = "g"
    KG = "kg"
    TONNE = "t"
    POUND = "lb"


class ForceUnit(StrEnum):
    """Force units accepted at the boundary. The internal unit is ``N``."""

    N = "N"
    DAN = "daN"
    KN = "kN"
    KGF = "kgf"
    LBF = "lbf"


_POUND_KG: Final = 0.45359237
_STANDARD_GRAVITY_M_S2: Final = 9.80665

# Size of one unit expressed in the internal unit.
_CM_PER_UNIT: Final = MappingProxyType(
    {
        LengthUnit.MM: 0.1,
        LengthUnit.CM: 1.0,
        LengthUnit.M: 100.0,
        LengthUnit.INCH: 2.54,
        LengthUnit.FOOT: 30.48,
    }
)
_KG_PER_UNIT: Final = MappingProxyType(
    {MassUnit.G: 0.001, MassUnit.KG: 1.0, MassUnit.TONNE: 1000.0, MassUnit.POUND: _POUND_KG}
)
_N_PER_UNIT: Final = MappingProxyType(
    {
        ForceUnit.N: 1.0,
        ForceUnit.DAN: 10.0,
        ForceUnit.KN: 1000.0,
        ForceUnit.KGF: _STANDARD_GRAVITY_M_S2,
        ForceUnit.LBF: _POUND_KG * _STANDARD_GRAVITY_M_S2,
    }
)


def _checked(value: float, what: str) -> float:
    """Return ``value`` as a float if it is a finite real number, else raise."""
    # bool is a subclass of int; True must never be read as "1 cm".
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise UnitConversionError(f"{what} must be a number, got {type(value).__name__}")
    try:
        # Python ints are unbounded (e.g. 10**400 from a JSON file) and may not fit a float.
        number = float(value)
    except OverflowError as exc:
        raise UnitConversionError(f"{what} is out of range") from exc
    if not math.isfinite(number):
        raise UnitConversionError(f"{what} must be finite, got {value!r}")
    return number


def _scale(value: float, factor: float, divide: bool, what: str) -> float:
    number = _checked(value, what)
    result = number / factor if divide else number * factor
    if not math.isfinite(result):
        raise UnitConversionError(f"{what} {value!r} is out of range after conversion")
    return result


def to_cm(value: float, unit: LengthUnit) -> float:
    """Convert a length from ``unit`` to centimetres.

    Args:
        value: Length expressed in ``unit``.
        unit: Unit of ``value``.

    Returns:
        The length in cm.

    Raises:
        UnitConversionError: If ``value`` is not a finite number or the result overflows.

    Example:
        >>> to_cm(1200, LengthUnit.MM)
        120.0
    """
    return _scale(value, _CM_PER_UNIT[LengthUnit(unit)], divide=False, what="length")


def from_cm(value_cm: float, unit: LengthUnit) -> float:
    """Convert a length in centimetres to ``unit`` (for output at the boundary).

    Args:
        value_cm: Length in cm.
        unit: Target unit.

    Returns:
        The length expressed in ``unit``.

    Raises:
        UnitConversionError: If ``value_cm`` is not a finite number or the result overflows.

    Example:
        >>> from_cm(254.0, LengthUnit.INCH)
        100.0
    """
    return _scale(value_cm, _CM_PER_UNIT[LengthUnit(unit)], divide=True, what="length")


def to_kg(value: float, unit: MassUnit) -> float:
    """Convert a mass from ``unit`` to kilograms.

    Args:
        value: Mass expressed in ``unit``.
        unit: Unit of ``value``.

    Returns:
        The mass in kg.

    Raises:
        UnitConversionError: If ``value`` is not a finite number or the result overflows.

    Example:
        >>> to_kg(2.5, MassUnit.TONNE)
        2500.0
    """
    return _scale(value, _KG_PER_UNIT[MassUnit(unit)], divide=False, what="mass")


def from_kg(value_kg: float, unit: MassUnit) -> float:
    """Convert a mass in kilograms to ``unit``.

    Args:
        value_kg: Mass in kg.
        unit: Target unit.

    Returns:
        The mass expressed in ``unit``.

    Raises:
        UnitConversionError: If ``value_kg`` is not a finite number or the result overflows.
    """
    return _scale(value_kg, _KG_PER_UNIT[MassUnit(unit)], divide=True, what="mass")


def to_newton(value: float, unit: ForceUnit) -> float:
    """Convert a force from ``unit`` to newtons.

    Args:
        value: Force expressed in ``unit``.
        unit: Unit of ``value``, e.g. ``ForceUnit.DAN`` for a lashing capacity.

    Returns:
        The force in N.

    Raises:
        UnitConversionError: If ``value`` is not a finite number or the result overflows.

    Example:
        >>> to_newton(500, ForceUnit.DAN)
        5000.0
    """
    return _scale(value, _N_PER_UNIT[ForceUnit(unit)], divide=False, what="force")


def from_newton(value_n: float, unit: ForceUnit) -> float:
    """Convert a force in newtons to ``unit``.

    Args:
        value_n: Force in N.
        unit: Target unit.

    Returns:
        The force expressed in ``unit``.

    Raises:
        UnitConversionError: If ``value_n`` is not a finite number or the result overflows.
    """
    return _scale(value_n, _N_PER_UNIT[ForceUnit(unit)], divide=True, what="force")


def convert_length(value: float, source: LengthUnit, target: LengthUnit) -> float:
    """Convert a length between two boundary units, through centimetres.

    Raises:
        UnitConversionError: If the value is not a finite number or the result overflows.
    """
    return from_cm(to_cm(value, source), target)


def convert_mass(value: float, source: MassUnit, target: MassUnit) -> float:
    """Convert a mass between two boundary units, through kilograms.

    Raises:
        UnitConversionError: If the value is not a finite number or the result overflows.
    """
    return from_kg(to_kg(value, source), target)


def convert_force(value: float, source: ForceUnit, target: ForceUnit) -> float:
    """Convert a force between two boundary units, through newtons.

    Raises:
        UnitConversionError: If the value is not a finite number or the result overflows.
    """
    return from_newton(to_newton(value, source), target)
