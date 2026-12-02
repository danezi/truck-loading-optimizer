"""Tests for tlo_domain.geometry and the strict base model (plan step P1.01)."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain import Box, Dimensions, Point3

sizes = st.floats(min_value=0.1, max_value=5000, allow_nan=False, allow_infinity=False)
coords = st.floats(min_value=-5000, max_value=5000, allow_nan=False, allow_infinity=False)
dimensions = st.builds(Dimensions, length_cm=sizes, width_cm=sizes, height_cm=sizes)
points = st.builds(Point3, x_cm=coords, y_cm=coords, z_cm=coords)
boxes = st.builds(Box, origin=points, size=dimensions)


def test_dimensions_properties() -> None:
    d = Dimensions(length_cm=120, width_cm=80, height_cm=150)
    assert d.as_tuple() == (120.0, 80.0, 150.0)
    assert d.volume_cm3 == 1_440_000.0
    assert d.footprint_cm2 == 9_600.0


@pytest.mark.parametrize("bad", [0, -1, 1_000_001, math.nan, math.inf, "120", True, None])
@pytest.mark.parametrize("field", ["length_cm", "width_cm", "height_cm"])
def test_dimensions_must_be_positive_finite_numbers(field: str, bad: object) -> None:
    values: dict[str, object] = {"length_cm": 1, "width_cm": 1, "height_cm": 1, field: bad}
    with pytest.raises(ValidationError):
        Dimensions.model_validate(values)


@pytest.mark.parametrize("bad", [math.nan, math.inf, 1e7, -1e7, "0", False])
def test_points_must_be_finite_numbers(bad: object) -> None:
    with pytest.raises(ValidationError):
        Point3.model_validate({"x_cm": 0, "y_cm": 0, "z_cm": bad})


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Dimensions.model_validate({"length_cm": 1, "width_cm": 1, "height_cm": 1, "depth": 1})


def test_models_are_immutable() -> None:
    d = Dimensions(length_cm=1, width_cm=1, height_cm=1)
    with pytest.raises(ValidationError, match="frozen"):
        d.length_cm = 2  # type: ignore[misc]


def test_points_may_be_negative_offsets() -> None:
    assert Point3(x_cm=-5, y_cm=0, z_cm=0).as_tuple() == (-5.0, 0.0, 0.0)
    assert Point3.origin().as_tuple() == (0.0, 0.0, 0.0)


@given(box=boxes)
def test_box_corners_and_centre(box: Box) -> None:
    low, high, mid = box.origin.as_tuple(), box.max_corner_cm, box.center_cm
    for a, b, c in zip(low, high, mid, strict=True):
        assert a < b
        assert a <= c <= b
    assert box.volume_cm3 == box.size.volume_cm3


@pytest.mark.req("OP-05")
@given(box=boxes)
def test_json_round_trip_is_lossless_and_byte_identical(box: Box) -> None:
    text = box.model_dump_json()
    again = Box.model_validate_json(text)
    assert again == box
    assert again.model_dump_json() == text


def test_json_input_accepts_integers_but_not_strings() -> None:
    raw = '{"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0}, "size": '
    assert Box.model_validate_json(raw + '{"length_cm": 1, "width_cm": 2, "height_cm": 3}}')
    with pytest.raises(ValidationError):
        Box.model_validate_json(raw + '{"length_cm": "1", "width_cm": 2, "height_cm": 3}}')


def test_largest_box_has_finite_corners() -> None:
    big = Box(
        origin=Point3(x_cm=1e6, y_cm=1e6, z_cm=1e6),
        size=Dimensions(length_cm=1e6, width_cm=1e6, height_cm=1e6),
    )
    assert big.max_corner_cm == (2e6, 2e6, 2e6)
    assert big.center_cm == (1.5e6, 1.5e6, 1.5e6)
