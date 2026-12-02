"""Tests for tlo_domain.rotation (plan step P1.05, ADR-0009)."""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.geometry import Dimensions, Point3
from tlo_domain.orientation import Orientation, rotate
from tlo_domain.rotation import HeightAxis, MirrorRotationError, Rotation, place_point


def _det(m: tuple[tuple[int, int, int], ...]) -> int:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


@pytest.mark.req("MA-04", "MA-06")
def test_there_are_exactly_the_24_proper_rotations() -> None:
    assert len(Rotation) == 24
    matrices = {r.matrix for r in Rotation}
    assert len(matrices) == 24
    assert all(_det(m) == 1 for m in matrices)
    for orientation in Orientation:
        assert sum(r.orientation is orientation for r in Rotation) == 4


@pytest.mark.req("MA-04")
def test_mirror_images_are_rejected() -> None:
    accepted, rejected = 0, 0
    for orientation in Orientation:
        for signs in itertools.product((1, -1), repeat=3):
            try:
                rotation = Rotation.of(orientation, signs)
            except MirrorRotationError:
                rejected += 1
                continue
            accepted += 1
            assert (rotation.axis_signs, rotation.orientation) == (signs, orientation)
    assert (accepted, rejected) == (24, 24)
    with pytest.raises(ValueError, match="three values"):
        Rotation.of(Orientation.LWH, (2, 1, 1))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="three values"):
        Rotation.of(Orientation.LWH, (1, 1))  # type: ignore[arg-type]


@pytest.mark.req("MA-04", "OP-05")
def test_canonical_order_and_canonical_rotations() -> None:
    # The full order is part of the plan format and the engine's tie-break (ADR-0009, OP-05).
    assert [r.value for r in Rotation] == [
        "+L+W+H", "-L-W+H", "-L+W-H", "+L-W-H", "-W+L+H", "+W-L+H", "+W+L-H", "-W-L-H",
        "-L+H+W", "+L-H+W", "+L+H-W", "-L-H-W", "+H+L+W", "-H-L+W", "-H+L-W", "+H-L-W",
        "+W+H+L", "-W-H+L", "-W+H-L", "+W-H-L", "-H+W+L", "+H-W+L", "+H+W-L", "-H-W-L",
    ]  # fmt: skip
    for orientation in Orientation:
        assert Rotation.canonical(orientation).is_canonical
        assert Rotation.canonical(orientation.value) is Rotation.canonical(orientation)  # type: ignore[arg-type]
    canonical = [r for r in Rotation if r.is_canonical]
    assert [r.value for r in canonical] == ["+L+W+H", "-W+L+H", "-L+H+W", "+H+L+W", "+W+H+L",
                                            "-H+W+L"]  # fmt: skip
    assert [r.orientation for r in canonical] == list(Orientation)
    assert next(iter(Rotation)) is Rotation.PL_PW_PH


@pytest.mark.req("MA-04")
def test_height_axis() -> None:
    assert Rotation.PL_PW_PH.height_axis is HeightAxis.UPRIGHT
    assert Rotation.MW_PL_PH.height_axis is HeightAxis.UPRIGHT
    assert Rotation.PL_MW_MH.height_axis is HeightAxis.UPSIDE_DOWN
    assert Rotation.ML_PH_PW.height_axis is HeightAxis.LYING
    upright = [r for r in Rotation if r.height_axis is HeightAxis.UPRIGHT]
    assert {r.orientation for r in upright} == {Orientation.LWH, Orientation.WLH}
    assert len(upright) == 4


sizes = st.floats(min_value=1, max_value=500)


@pytest.mark.req("MA-06")
@given(
    rotation=st.sampled_from(list(Rotation)),
    dims=st.builds(Dimensions, length_cm=sizes, width_cm=sizes, height_cm=sizes),
    fx=st.floats(0, 1),
    fy=st.floats(0, 1),
    fz=st.floats(0, 1),
)
def test_place_point_stays_in_the_placed_box_and_matches_the_matrix(
    rotation: Rotation, dims: Dimensions, fx: float, fy: float, fz: float
) -> None:
    point = Point3(x_cm=dims.length_cm * fx, y_cm=dims.width_cm * fy, z_cm=dims.height_cm * fz)
    offset = place_point(point, dims, rotation)
    placed = rotate(dims, rotation.orientation).as_tuple()
    assert all(0 <= o <= s for o, s in zip(offset, placed, strict=True))
    # Independent form: R · p + t, where t moves the rotated box back to the positive octant.
    p, d = point.as_tuple(), dims.as_tuple()
    for row, o in zip(rotation.matrix, offset, strict=True):
        rotated = sum(r * v for r, v in zip(row, p, strict=True))
        shift = sum(-r * v for r, v in zip(row, d, strict=True) if r < 0)
        assert rotated + shift == o


@pytest.mark.req("MA-06")
def test_place_point_example_off_centre_machine() -> None:
    dims = Dimensions(length_cm=200, width_cm=100, height_cm=50)
    cog = Point3(x_cm=150, y_cm=20, z_cm=10)
    # The four rotations of one permutation put the centre of gravity in four places.
    offsets = {place_point(cog, dims, r) for r in Rotation if r.orientation is Orientation.LWH}
    assert offsets == {(150, 20, 10), (50, 80, 10), (50, 20, 40), (150, 80, 40)}


def _multiply(
    a: tuple[tuple[int, ...], ...], b: tuple[tuple[int, ...], ...]
) -> tuple[tuple[int, ...], ...]:
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3)
    )


def test_rotations_are_closed_under_composition() -> None:
    matrices = {r.matrix for r in Rotation}
    for a in Rotation:
        for b in Rotation:
            assert _multiply(a.matrix, b.matrix) in matrices


@pytest.mark.req("MA-06")
@given(
    rotation=st.sampled_from(list(Rotation)),
    dims=st.builds(Dimensions, length_cm=sizes, width_cm=sizes, height_cm=sizes),
)
def test_corners_map_to_corners_and_distances_are_kept(
    rotation: Rotation, dims: Dimensions
) -> None:
    corners = [Point3(x_cm=x, y_cm=y, z_cm=z) for x in (0, dims.length_cm)
               for y in (0, dims.width_cm) for z in (0, dims.height_cm)]  # fmt: skip
    placed = rotate(dims, rotation.orientation).as_tuple()
    mapped = {place_point(c, dims, rotation) for c in corners}
    expected = {(x, y, z) for x in (0, placed[0]) for y in (0, placed[1]) for z in (0, placed[2])}
    assert mapped == expected
    a, b = corners[0], corners[-1]
    pa, pb = place_point(a, dims, rotation), place_point(b, dims, rotation)
    original = sum((u - v) ** 2 for u, v in zip(a.as_tuple(), b.as_tuple(), strict=True))
    moved = sum((u - v) ** 2 for u, v in zip(pa, pb, strict=True))
    assert moved == pytest.approx(original)


@pytest.mark.req("QL-03")
def test_every_rotation_round_trips_through_json() -> None:
    from pydantic import TypeAdapter

    adapter = TypeAdapter(Rotation)
    for rotation in Rotation:
        assert adapter.validate_json(adapter.dump_json(rotation)) is rotation
