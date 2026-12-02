"""Tests for tlo_domain.units (plan step P1.01).

Acceptance criterion: unit conversions round-trip within tolerance (property test).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from enum import StrEnum

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain import units as u

# Magnitudes far beyond any vehicle or item, still far from float overflow.
values = st.floats(min_value=-1e12, max_value=1e12, allow_nan=False, allow_infinity=False)

Converter = Callable[[float, StrEnum], float]

QUANTITIES: list[tuple[type[StrEnum], Callable[..., float], Callable[..., float]]] = [
    (u.LengthUnit, u.to_cm, u.from_cm),
    (u.MassUnit, u.to_kg, u.from_kg),
    (u.ForceUnit, u.to_newton, u.from_newton),
]


def _close(a: float, b: float) -> bool:
    # Two roundings (multiply then divide) cost at most a few ulps.
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-300)


@pytest.mark.parametrize(("units", "to_internal", "from_internal"), QUANTITIES)
@given(data=st.data(), value=values)
def test_round_trip_through_the_internal_unit(
    units: type[StrEnum],
    to_internal: Callable[..., float],
    from_internal: Callable[..., float],
    data: st.DataObject,
    value: float,
) -> None:
    unit = data.draw(st.sampled_from(list(units)))
    assert _close(from_internal(to_internal(value, unit), unit), value)


@given(value=values, a=st.sampled_from(list(u.LengthUnit)), b=st.sampled_from(list(u.LengthUnit)))
def test_length_round_trip_between_any_two_units(
    value: float, a: u.LengthUnit, b: u.LengthUnit
) -> None:
    assert _close(u.convert_length(u.convert_length(value, a, b), b, a), value)


@given(value=values, a=st.sampled_from(list(u.MassUnit)), b=st.sampled_from(list(u.MassUnit)))
def test_mass_round_trip_between_any_two_units(value: float, a: u.MassUnit, b: u.MassUnit) -> None:
    assert _close(u.convert_mass(u.convert_mass(value, a, b), b, a), value)


@given(value=values, a=st.sampled_from(list(u.ForceUnit)), b=st.sampled_from(list(u.ForceUnit)))
def test_force_round_trip_between_any_two_units(
    value: float, a: u.ForceUnit, b: u.ForceUnit
) -> None:
    assert _close(u.convert_force(u.convert_force(value, a, b), b, a), value)


@given(value=st.floats(min_value=0, max_value=1e12), extra=st.floats(min_value=0, max_value=1e6))
def test_conversion_preserves_order(value: float, extra: float) -> None:
    for unit in u.LengthUnit:
        assert u.to_cm(value, unit) <= u.to_cm(value + extra, unit)


@pytest.mark.parametrize(
    ("convert", "value", "unit", "expected"),
    [
        (u.to_cm, 1200, u.LengthUnit.MM, 120.0),
        (u.to_cm, 13.6, u.LengthUnit.M, 1360.0),
        (u.to_cm, 1, u.LengthUnit.INCH, 2.54),
        (u.to_cm, 1, u.LengthUnit.FOOT, 30.48),
        (u.from_cm, 254.0, u.LengthUnit.INCH, 100.0),
        (u.to_kg, 2.5, u.MassUnit.TONNE, 2500.0),
        (u.to_kg, 500, u.MassUnit.G, 0.5),
        (u.to_kg, 1, u.MassUnit.POUND, 0.45359237),
        (u.to_newton, 500, u.ForceUnit.DAN, 5000.0),
        (u.to_newton, 2, u.ForceUnit.KN, 2000.0),
        (u.to_newton, 1, u.ForceUnit.KGF, 9.80665),
        (u.to_newton, 1, u.ForceUnit.LBF, 4.4482216152605),
    ],
)
def test_known_values(
    convert: Callable[..., float], value: float, unit: StrEnum, expected: float
) -> None:
    assert math.isclose(convert(value, unit), expected, rel_tol=1e-15)


def test_internal_units_are_the_identity() -> None:
    assert u.to_cm(12.3, u.LengthUnit.CM) == 12.3
    assert u.to_kg(12.3, u.MassUnit.KG) == 12.3
    assert u.to_newton(12.3, u.ForceUnit.N) == 12.3


def test_units_are_accepted_by_their_symbol() -> None:
    assert u.to_cm(1, "mm") == 0.1  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="is not a valid LengthUnit"):
        u.to_cm(1, "furlong")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad", [math.nan, math.inf, -math.inf, True, "12", None, pytest.param(10**400, id="huge-int")]
)
@pytest.mark.parametrize(("_units", "to_internal", "from_internal"), QUANTITIES)
def test_non_numbers_are_rejected(
    bad: object,
    _units: type[StrEnum],
    to_internal: Callable[..., float],
    from_internal: Callable[..., float],
) -> None:
    unit = next(iter(_units))
    with pytest.raises(u.UnitConversionError):
        to_internal(bad, unit)
    with pytest.raises(u.UnitConversionError):
        from_internal(bad, unit)


def test_overflow_is_an_error_not_infinity() -> None:
    with pytest.raises(u.UnitConversionError, match="out of range"):
        u.to_cm(1e308, u.LengthUnit.M)
