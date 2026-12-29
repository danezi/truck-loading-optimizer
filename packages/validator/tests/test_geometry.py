"""Tests for tlo_validator.geometry (plan step P1.09).

Acceptance criteria: random overlapping and out-of-bounds plans are always detected (property
tests); a unit larger than the door opening is reported.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_validator.geometry import check_geometry, extents

INTERIOR = {"length_cm": 1200, "width_cm": 240, "height_cm": 260}


def container(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": "Container", "kind": "container", "body_type": "container",
        "interior": INTERIOR,
        "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
        "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900, "payload_kg": 26100},
    }  # fmt: skip
    data.update(overrides)
    return data


def box_article(size: tuple[float, float, float], **extra: Any) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "B", "designation": "Box", "gross_mass_kg": 20,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low"}, **extra}  # fmt: skip


def plan(
    items: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    vehicle: dict[str, Any] | None = None,
    rotation: str = "+L+W+H",
    articles: list[dict[str, Any]] | None = None,
    openings: tuple[str, ...] | None = ("rear", "left", "right", "top"),
) -> LoadPlan:
    """One line per item; each item is ((x, y, z), (length, width, height))."""
    lines, placements = [], []
    for i, (position, size) in enumerate(items):
        article = articles[i] if articles else box_article(size)
        lines.append({"id": f"L{i}", "article": article})
        placements.append({"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": rotation,
                           "position": dict(zip(("x_cm", "y_cm", "z_cm"), position,
                                                strict=True))})  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle or container(),
        "load_list": {"name": "l", "lines": lines, "loading_openings": openings},
        "placements": placements,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def codes(found: tuple[Any, ...]) -> list[ViolationCode]:
    return [v.code for v in found]


# --- Overlaps ------------------------------------------------------------------------------

sizes = st.integers(min_value=10, max_value=200).map(float)
coordinates = st.integers(min_value=0, max_value=600).map(float)
small = st.integers(min_value=0, max_value=60).map(float)
item = st.tuples(st.tuples(coordinates, small, small), st.tuples(sizes, sizes, sizes))


def _overlap(a: Any, b: Any) -> bool:
    (pa, sa), (pb, sb) = a, b
    return all(min(pa[i] + sa[i], pb[i] + sb[i]) - max(pa[i], pb[i]) > 0 for i in range(3))


@pytest.mark.req("FL-02", "QL-02")
@given(items=st.lists(item, min_size=1, max_size=12))
def test_every_overlap_is_detected_and_only_overlaps(items: list[Any]) -> None:
    found = check_geometry(plan(items))
    reported = {tuple(v.unit_ids) for v in found if v.code is ViolationCode.OVERLAP}
    expected = {
        tuple(sorted((f"L{i}/1", f"L{j}/1")))
        for i in range(len(items))
        for j in range(i + 1, len(items))
        if _overlap(items[i], items[j])
    }
    assert reported == expected


@pytest.mark.req("FL-02")
def test_touching_boxes_do_not_overlap() -> None:
    items = [((0, 0, 0), (100, 100, 100)), ((100, 0, 0), (100, 100, 100)),
             ((0, 0, 100), (100, 100, 100))]  # fmt: skip
    assert check_geometry(plan(items)) == ()


# --- Bounds --------------------------------------------------------------------------------


@pytest.mark.req("FL-02", "QL-02")
@given(
    position=st.tuples(st.integers(-50, 1300), st.integers(-50, 300), st.integers(-50, 300)),
    size=st.tuples(st.integers(10, 300), st.integers(10, 200), st.integers(10, 200)),
)
def test_every_unit_outside_the_cargo_space_is_detected(
    position: tuple[int, int, int], size: tuple[int, int, int]
) -> None:
    pos = tuple(float(v) for v in position)
    dims = tuple(float(v) for v in size)
    limits = (INTERIOR["length_cm"], INTERIOR["width_cm"], INTERIOR["height_cm"])
    outside = any(pos[i] < 0 or pos[i] + dims[i] > limits[i] for i in range(3))
    found = codes(check_geometry(plan([(pos, dims)])))  # type: ignore[list-item]
    assert (ViolationCode.OUT_OF_BOUNDS in found) == outside


@pytest.mark.req("FL-02")
def test_rotation_changes_the_placed_size() -> None:
    long_box = [((1100, 0, 0), (200, 100, 50))]
    assert codes(check_geometry(plan(long_box))) == [ViolationCode.OUT_OF_BOUNDS]
    # Turned on the floor it is 100 long and fits.
    turned = plan(long_box, rotation="-W+L+H")
    assert check_geometry(turned) == ()
    assert extents(turned)[0].high == (1200, 200, 50)


# --- Doors (LO-04) -------------------------------------------------------------------------


@pytest.mark.req("LO-04", "FL-02")
def test_a_unit_larger_than_the_door_is_reported() -> None:
    found = check_geometry(plan([((0, 0, 0), (300, 239, 255))]))
    assert codes(found) == [ViolationCode.DOOR]
    assert "rear 230 x 250" in found[0].message


@pytest.mark.req("LO-04")
def test_a_unit_passes_in_its_placed_pose_turned_about_the_vertical_axis() -> None:
    # 240 x 240 x 200 standing does not pass 230 x 250; lying (+L-H+W: 240 x 200 x 240) it does.
    assert codes(check_geometry(plan([((0, 0, 0), (240, 240, 200))]))) == [ViolationCode.DOOR]
    assert check_geometry(plan([((0, 0, 0), (240, 240, 200))], rotation="+L-H+W")) == ()
    # Turning about the vertical axis is allowed: 100 x 240 passes with the 100 side across.
    assert check_geometry(plan([((0, 0, 0), (100, 240, 200))])) == ()


@pytest.mark.req("LO-04", "MA-04")
def test_a_lying_coil_is_not_stood_on_end_to_pass_the_door() -> None:
    coil = {"reference": "C", "designation": "Coil", "gross_mass_kg": 500,
            "shape": {"kind": "cylinder", "diameter_cm": 240, "length_cm": 50,
                      "axis": "longitudinal"}}  # fmt: skip
    vehicle = container(openings=[{"wall": "rear", "width_cm": 238, "height_cm": 200}])
    found = check_geometry(plan([((0, 0, 0), (50, 240, 240))], vehicle=vehicle,
                                articles=[coil]))  # fmt: skip
    assert codes(found) == [ViolationCode.DOOR]
    assert "50 x 240 x 240 cm as placed" in found[0].message
    assert found[0].requirement_ids == ("FL-02", "LO-04")


@pytest.mark.req("LO-04")
def test_a_side_opening_counts() -> None:
    vehicle = container(kind="container", openings=[
        {"wall": "rear", "width_cm": 100, "height_cm": 100},
        {"wall": "right", "width_cm": 600, "height_cm": 250}])  # fmt: skip
    assert check_geometry(plan([((0, 0, 0), (500, 200, 200))], vehicle=vehicle)) == ()


# --- Zones (FL-07) -------------------------------------------------------------------------


def zone(forbidden: bool, **extra: Any) -> dict[str, Any]:
    return {"label": "wheel arch", "kind": "wheel_arch", "forbidden": forbidden,
            "region": {"origin": {"x_cm": 500, "y_cm": 0, "z_cm": 0},
                       "size": {"length_cm": 100, "width_cm": 30, "height_cm": 40}},
            **extra}  # fmt: skip


@pytest.mark.req("FL-07")
def test_nothing_may_overlap_a_forbidden_zone() -> None:
    vehicle = container(zones=[zone(True)])
    assert codes(check_geometry(plan([((450, 0, 0), (100, 100, 100))], vehicle=vehicle))) == [
        ViolationCode.ZONE
    ]
    # Above the wheel arch is fine; touching it too.
    assert check_geometry(plan([((450, 0, 40), (100, 100, 100))], vehicle=vehicle)) == ()


@pytest.mark.req("FL-07")
def test_a_reduced_zone_limits_the_load() -> None:
    reduced = zone(False, kind="other", label="soft floor", max_load_kg=30)
    vehicle = container(zones=[reduced])
    one = [((500, 0, 0), (50, 50, 50))]
    assert check_geometry(plan(one, vehicle=vehicle)) == ()  # 20 kg
    two = [((500, 0, 0), (50, 50, 50)), ((550, 0, 0), (50, 50, 50))]
    found = check_geometry(plan(two, vehicle=vehicle))
    assert codes(found) == [ViolationCode.ZONE]
    assert (found[0].measured, found[0].limit, found[0].unit_of_measure) == (40, 30, "kg")


@pytest.mark.req("FL-07")
def test_units_standing_above_a_reduced_zone_count_too() -> None:
    reduced = zone(False, kind="other", label="soft floor", max_load_kg=30)
    reduced["region"]["size"]["height_cm"] = 1
    stacked = [((500, 0, 0), (50, 50, 50)), ((500, 0, 50), (50, 50, 50))]
    found = check_geometry(plan(stacked, vehicle=container(zones=[reduced])))
    assert codes(found) == [ViolationCode.ZONE]
    assert found[0].measured == 40


def test_findings_carry_requirement_ids_and_are_errors() -> None:
    found = check_geometry(plan([((0, 0, 0), (100, 100, 100)), ((50, 0, 0), (100, 100, 100))]))
    assert found[0].requirement_ids == ("CA-01", "QL-02")
    assert all(v.severity == "error" for v in found)


@pytest.mark.req("OP-05")
def test_the_result_does_not_depend_on_the_order_of_placements() -> None:
    items = [((0, 0, 0), (100, 100, 100)), ((50, 0, 0), (100, 100, 100)),
             ((60, 0, 0), (100, 100, 100)), ((1150, 0, 0), (100, 100, 100))]  # fmt: skip
    first = plan(items)
    shuffled = first.model_copy(update={"placements": tuple(reversed(first.placements))})
    assert check_geometry(first) == check_geometry(shuffled)
    assert len(check_geometry(first)) == 4  # 3 overlaps and 1 out of bounds


# --- Rotations and tolerance -----------------------------------------------------------------


@pytest.mark.req("FL-02", "QL-02")
@given(
    rotation=st.sampled_from(list(Rotation)),
    size=st.tuples(st.integers(10, 120), st.integers(10, 120), st.integers(10, 120)),
)
def test_placed_boxes_agree_with_the_domain_for_every_rotation(
    rotation: Rotation, size: tuple[int, int, int]
) -> None:
    dims = tuple(float(v) for v in size)
    checked = plan([((10, 10, 10), dims)], rotation=rotation.value)  # type: ignore[list-item]
    box = extents(checked)[0]
    domain = checked.placed_box(checked.placements[0])
    assert box.low == domain.origin.as_tuple()
    assert box.high == domain.max_corner_cm


@pytest.mark.req("FL-02")
@pytest.mark.parametrize(("depth", "reported"), [(5e-5, False), (2e-4, True)])
def test_overlap_tolerance(depth: float, reported: bool) -> None:
    items = [((0, 0, 0), (100, 100, 100)), ((100 - depth, 0, 0), (100, 100, 100))]
    assert (ViolationCode.OVERLAP in codes(check_geometry(plan(items)))) == reported


@pytest.mark.req("FL-02")
@pytest.mark.parametrize(("excess", "reported"), [(5e-5, False), (2e-4, True)])
def test_bounds_tolerance(excess: float, reported: bool) -> None:
    items = [((1100 + excess, 0, 0), (100, 100, 100))]
    assert (ViolationCode.OUT_OF_BOUNDS in codes(check_geometry(plan(items)))) == reported
