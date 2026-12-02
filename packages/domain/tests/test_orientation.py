"""Tests for tlo_domain.orientation (plan step P1.01).

Acceptance criterion: the 6 axis-aligned orientations are generated without duplicates for any
dimensions (property test).
"""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain import Dimensions, Orientation, distinct_orientations, rotate

# A small pool of values makes equal dimensions (cubes, square bases) frequent.
sizes = st.one_of(
    st.sampled_from([10.0, 40.0, 60.0]),
    st.floats(min_value=0.1, max_value=2000, allow_nan=False, allow_infinity=False),
)
dimensions = st.builds(Dimensions, length_cm=sizes, width_cm=sizes, height_cm=sizes)
orientation_sets = st.sets(st.sampled_from(list(Orientation)))


def test_there_are_six_orientations_covering_every_permutation() -> None:
    assert len(Orientation) == 6
    assert {o.axis_sources for o in Orientation} == set(itertools.permutations(range(3)))
    assert Orientation.LWH.axis_sources == (0, 1, 2)
    assert next(iter(Orientation)) is Orientation.LWH


def test_upright_orientations() -> None:
    upright = {o for o in Orientation if o.keeps_height_vertical}
    assert upright == {Orientation.LWH, Orientation.WLH}


def test_rotate_example() -> None:
    d = Dimensions(length_cm=60, width_cm=40, height_cm=30)
    assert rotate(d, Orientation.LWH) == d
    assert rotate(d, Orientation.WLH).as_tuple() == (40.0, 60.0, 30.0)
    assert rotate(d, Orientation.HWL).as_tuple() == (30.0, 40.0, 60.0)


@given(d=dimensions)
def test_rotation_is_a_permutation_and_keeps_the_volume(d: Dimensions) -> None:
    for o in Orientation:
        placed = rotate(d, o)
        assert sorted(placed.as_tuple()) == sorted(d.as_tuple())
        assert placed.volume_cm3 == pytest.approx(d.volume_cm3, rel=1e-12)


@given(d=dimensions)
def test_orientations_have_no_duplicates_and_cover_every_distinct_size(d: Dimensions) -> None:
    result = distinct_orientations(d)
    placed = [p.as_tuple() for _, p in result]
    assert len(placed) == len(set(placed))
    assert set(placed) == set(itertools.permutations(d.as_tuple()))
    assert result[0] == (Orientation.LWH, d)


@pytest.mark.parametrize(
    ("size", "count"),
    [((50, 50, 50), 1), ((40, 40, 30), 3), ((40, 30, 40), 3), ((30, 40, 40), 3), ((60, 40, 30), 6)],
)
def test_number_of_distinct_orientations(size: tuple[int, int, int], count: int) -> None:
    d = Dimensions(length_cm=size[0], width_cm=size[1], height_cm=size[2])
    assert len(distinct_orientations(d)) == count


@given(d=dimensions, allowed=orientation_sets)
def test_only_allowed_orientations_are_returned(d: Dimensions, allowed: set[Orientation]) -> None:
    result = distinct_orientations(d, allowed)
    assert {o for o, _ in result} <= allowed
    placed = [p.as_tuple() for _, p in result]
    assert len(placed) == len(set(placed))
    assert set(placed) == {rotate(d, o).as_tuple() for o in allowed}


def test_upright_only_for_a_square_base() -> None:
    d = Dimensions(length_cm=40, width_cm=40, height_cm=30)
    upright = [o for o in Orientation if o.keeps_height_vertical]
    assert distinct_orientations(d, upright) == ((Orientation.LWH, d),)
    assert distinct_orientations(d, []) == ()


@pytest.mark.req("OP-05")
@given(d=dimensions, allowed=st.permutations(list(Orientation)))
def test_order_is_canonical_whatever_the_order_of_allowed(
    d: Dimensions, allowed: list[Orientation]
) -> None:
    result = distinct_orientations(d, allowed)
    assert result == distinct_orientations(d, reversed(allowed))
    assert result == distinct_orientations(d)
    canonical = list(Orientation)
    indices = [canonical.index(o) for o, _ in result]
    assert indices == sorted(indices)


def test_orientations_are_accepted_by_name() -> None:
    d = Dimensions(length_cm=60, width_cm=40, height_cm=30)
    assert rotate(d, "HWL").as_tuple() == (30.0, 40.0, 60.0)  # type: ignore[arg-type]
    assert distinct_orientations(d, ["WLH"]) == ((Orientation.WLH, rotate(d, Orientation.WLH)),)  # type: ignore[list-item]


def test_a_single_string_is_not_a_list_of_orientations() -> None:
    d = Dimensions(length_cm=60, width_cm=40, height_cm=30)
    with pytest.raises(TypeError, match="not a str"):
        distinct_orientations(d, "LWH")
