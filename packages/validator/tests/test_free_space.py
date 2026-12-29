"""Tests for tlo_validator.free_space (plan step P1.21; CF-04, CF-05, CF-06; ADR-0022).

The validator never imports the engine (ADR-0004): reports are written by hand here, then
spoiled one way at a time; each fault must be reported.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_domain.free_space import FreeSpace, FreeSpaceReport, SpaceFloor
from tlo_domain.geometry import Box
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.rules import load_default_rule_sets
from tlo_validator.free_space import check_free_spaces, disjoint_volume

DEFAULTS = load_default_rule_sets()["TLO-DEFAULTS"]

VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2300}],
}  # fmt: skip

BODY = 420 * 175 * 190
UNIT = 100 * 100 * 100


def box_article(size: tuple[float, float, float], mass: float = 50) -> dict[str, Any]:
    return {"reference": "B", "designation": "Box", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": size[0], "width_cm": size[1],
                                              "height_cm": size[2]}},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


def corner_plan(**article: Any) -> LoadPlan:
    """One 100 cm cube of 50 kg in the front left corner of the van."""
    return LoadPlan.model_validate({
        "name": "p", "vehicle": VAN,
        "load_list": LoadList.model_validate({"name": "l", "lines": [
            {"id": "L0", "article": {**box_article((100, 100, 100)), **article}}]}),
        "placements": [{"unit_id": "L0/1", "loading_rank": 1, "rotation": "+L+W+H",
                        "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0}}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def box(low: tuple[float, float, float], high: tuple[float, float, float]) -> Box:
    return Box.model_validate({
        "origin": {"x_cm": low[0], "y_cm": low[1], "z_cm": low[2]},
        "size": {"length_cm": high[0] - low[0], "width_cm": high[1] - low[1],
                 "height_cm": high[2] - low[2]}})  # fmt: skip


def space(low: tuple[float, float, float], high: tuple[float, float, float], rank: int,
          kg: float = 0.0, area: Box | None = None, **extra: Any) -> FreeSpace:  # fmt: skip
    data: dict[str, Any] = {
        "box": box(low, high), "large_enough": True, "hops": 0,
        "floor": SpaceFloor.FLOOR if low[2] == 0 else SpaceFloor.ON_TOP,
        "supported_fraction": 1.0, "admissible_load_kg": kg, "load_area": area, "rank": rank,
    }  # fmt: skip
    data.update(extra)
    return FreeSpace.model_validate(data)


def corner_report(**changes: Any) -> FreeSpaceReport:
    """The right report for :func:`corner_plan`; ``changes`` spoil it."""
    floor = box((100, 0, 0), (420, 175, 190))
    data: dict[str, Any] = {
        "min_usable_cm": 10.0,
        "spaces": (
            space((100, 0, 0), (420, 175, 190), 1, 1000.0, floor),
            space((0, 0, 100), (420, 175, 190), 2, 30.0, box((0, 0, 100), (100, 100, 190)),
                  supported_fraction=100 * 100 / (420 * 175)),
            space((0, 100, 0), (420, 175, 190), 3),
        ),
        "body_volume_cm3": BODY, "loaded_volume_cm3": UNIT, "free_volume_cm3": BODY - UNIT,
        "remaining_volume_cm3": BODY - UNIT, "unusable_volume_cm3": 0.0,
        "too_small_volume_cm3": 0.0, "inaccessible_volume_cm3": 0.0,
        "remaining_weight_kg": 1150.0, "axle_loads_checked": True,
    }  # fmt: skip
    data.update(changes)
    return FreeSpaceReport.model_validate(data)


def problems(**changes: Any) -> tuple[str, ...]:
    return check_free_spaces(corner_plan(), corner_report(**changes), DEFAULTS)


@pytest.mark.req("CF-04", "CF-05", "CF-06")
def test_a_right_report_has_no_problem() -> None:
    assert problems() == ()


@pytest.mark.req("CF-04")
def test_a_space_that_could_grow_is_not_maximal() -> None:
    spaces = list(corner_report().spaces)
    spaces[2] = space((0, 100, 0), (420, 175, 180), 3)
    found = problems(spaces=tuple(spaces))
    assert "space 3 is not maximal: it can grow along axis 2" in found


@pytest.mark.req("CF-04")
def test_a_space_through_a_unit_or_outside_the_body_is_reported() -> None:
    spaces = list(corner_report().spaces)
    spaces[2] = space((0, 50, 0), (420, 175, 190), 3)
    assert "space 3 intersects a placed unit or a forbidden zone" in problems(spaces=tuple(spaces))
    spaces[2] = space((0, 100, 0), (430, 175, 190), 3)
    assert "space 3 is outside the cargo space" in problems(spaces=tuple(spaces))


@pytest.mark.req("CF-04", "CF-06")
def test_a_missing_space_leaves_empty_space_uncovered() -> None:
    spaces = corner_report().spaces
    found = problems(spaces=(spaces[0], spaces[1]))
    assert any(p.startswith("free spaces cover the empty space") for p in found)


@pytest.mark.req("CF-05")
def test_wrong_hops_and_a_wrong_order_are_reported() -> None:
    spaces = list(corner_report().spaces)
    spaces[2] = spaces[2].model_copy(update={"hops": 1})
    assert "space 3: hops 1, expected 0" in problems(spaces=tuple(spaces))
    spaces = list(corner_report().spaces)
    swapped = (spaces[1].model_copy(update={"rank": 1}), spaces[0].model_copy(update={"rank": 2}),
               spaces[2])  # fmt: skip
    assert "space 2 is ranked before a better one" in problems(spaces=swapped)


@pytest.mark.req("CF-06")
@pytest.mark.parametrize("field", ["body_volume_cm3", "loaded_volume_cm3", "free_volume_cm3",
                                   "remaining_volume_cm3", "unusable_volume_cm3",
                                   "too_small_volume_cm3", "inaccessible_volume_cm3",
                                   "forbidden_volume_cm3"])  # fmt: skip
def test_every_wrong_volume_is_reported(field: str) -> None:
    stated = corner_report().model_dump()[field]
    assert problems(**{field: stated + 1000.0}) != ()


@pytest.mark.req("CF-06")
def test_a_wrong_remaining_weight_is_reported() -> None:
    assert problems(remaining_weight_kg=1200.0) == (
        "remaining weight: 1200 kg stated, 1150 kg computed",)  # fmt: skip


@pytest.mark.req("CF-04")
def test_loads_stay_within_the_payload_and_on_usable_supported_floors() -> None:
    spaces = list(corner_report().spaces)
    spaces[0] = spaces[0].model_copy(update={"admissible_load_kg": 1200.0})
    assert "space 1 takes more than the remaining payload" in problems(spaces=tuple(spaces))
    spaces = list(corner_report().spaces)
    spaces[1] = spaces[1].model_copy(update={"load_area": box((0, 0, 100), (150, 100, 190))})
    assert "space 2: the load area does not rest fully on the floor or boxes" in problems(
        spaces=tuple(spaces))  # fmt: skip
    spaces[1] = spaces[1].model_copy(update={"load_area": box((0, 0, 120), (100, 100, 190))})
    assert "space 2: the load area is not at the space's floor" in problems(spaces=tuple(spaces))
    spaces = list(corner_report().spaces)
    spaces[2] = spaces[2].model_copy(update={"large_enough": False, "hops": None,
                                             "admissible_load_kg": 5.0,
                                             "load_area": spaces[2].box})  # fmt: skip
    found = problems(spaces=tuple(spaces))
    assert "space 3 is not usable but takes a load" in found
    assert "space 3: large_enough does not match its size" in found


def test_the_domain_model_keeps_reports_consistent() -> None:
    with pytest.raises(ValueError, match="rank order"):
        corner_report(spaces=tuple(reversed(corner_report().spaces)))
    with pytest.raises(ValueError, match="only a large-enough space"):
        space((0, 0, 0), (5, 5, 5), 1, large_enough=False)
    with pytest.raises(ValueError, match="load area goes with"):
        space((0, 0, 0), (50, 50, 50), 1, kg=10.0)
    with pytest.raises(ValueError, match="inside the free space"):
        space((0, 0, 0), (50, 50, 50), 1, kg=10.0, area=box((0, 0, 0), (60, 50, 50)))
    assert not space((0, 0, 0), (50, 50, 50), 1, hops=None).usable


coordinate = st.integers(0, 6).map(lambda v: v * 5.0)
cubes = st.lists(st.tuples(coordinate, coordinate, coordinate, st.integers(1, 4)), max_size=6)


@settings(max_examples=200, deadline=None)
@given(raw=cubes)
def test_the_disjoint_volume_matches_a_voxel_count(raw: list[tuple[float, float, float, int]]
                                                   ) -> None:  # fmt: skip
    boxes = [((x, y, z), (x + 5.0 * s, y + 5.0 * s, z + 5.0 * s)) for x, y, z, s in raw]
    voxels = {(i, j, k) for (x, y, z), (xh, _, _) in boxes
              for i in range(int(x // 5), int(xh // 5))
              for j in range(int(y // 5), int(y // 5) + int((xh - x) // 5))
              for k in range(int(z // 5), int(z // 5) + int((xh - x) // 5))}  # fmt: skip
    assert disjoint_volume(boxes) == pytest.approx(len(voxels) * 125.0)


@pytest.mark.req("CF-04", "MA-05")
def test_no_load_area_on_a_unit_that_takes_nothing_on_top() -> None:
    fragile = corner_plan(stacking={"nothing_on_top": True})
    assert "space 2: the load area does not rest fully on the floor or boxes" in (
        check_free_spaces(fragile, corner_report(), DEFAULTS))  # fmt: skip
