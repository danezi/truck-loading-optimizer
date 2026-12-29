"""Tests for the loading-access rule and the roof openings (plan step P2.35, ADR-0061).

Acceptance criteria: property tests; at its loading rank every unit has a free way in from an
opening (rear, left, right or roof), and the roof never counts for AD-04.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_cargo import ADR, BOX_VAN, COMPAT, CURTAIN, T, box, check, dg, of, plan, unit
from tlo_domain.plan import ViolationCode
from tlo_domain.rules import load_default_rule_sets
from tlo_validator.cargo import check_cargo, ways_in
from tlo_validator.geometry import check_geometry

#: A curtainsider with its rear portal closed: both sides open over the full length.
SIDES: dict[str, Any] = {
    **CURTAIN, "name": "Sides",
    "openings": [{"wall": "left", "width_cm": 600, "height_cm": 240},
                 {"wall": "right", "width_cm": 600, "height_cm": 240}],
}  # fmt: skip

#: Only the left side opens, between x = 100 and x = 300.
LEFT_SPAN: dict[str, Any] = {
    **CURTAIN, "name": "Left span",
    "openings": [{"wall": "left", "offset_cm": 100, "width_cm": 200, "height_cm": 240}],
}  # fmt: skip

#: An open-top container: a low rear door and a roof opening over the front 300 cm.
OPEN_TOP: dict[str, Any] = {
    **BOX_VAN, "name": "Open top",
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 30}],
    "roof_openings": [{"offset_x_cm": 0, "offset_y_cm": 0, "length_cm": 300, "width_cm": 240}],
}  # fmt: skip

PALLET = {"reference": "P", "designation": "Pallet", "gross_mass_kg": 300,
          "shape": {"kind": "pallet", "pallet_type": "eur",
                    "size": {"length_cm": 120, "width_cm": 80, "height_cm": 100}},
          "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


DEFAULTS = load_default_rule_sets()["TLO-DEFAULTS"]  # manual handling reference 25 kg


def access(units: list[dict[str, Any]], vehicle: dict[str, Any], *, rules: bool = False
           ) -> list[tuple[str, ...]]:  # fmt: skip
    """Unit identifiers of each loading-access error (without a rule set unless asked)."""
    found = check_cargo(plan(units, vehicle), COMPAT, ADR, DEFAULTS if rules else None)
    return [v.unit_ids for v in of(found, ViolationCode.LOADING_ACCESS)]


@pytest.mark.req("ST-03")
def test_a_unit_loaded_behind_an_earlier_one_has_no_way_in() -> None:
    assert access([unit(box(), 0)], BOX_VAN) == []
    # Rank 1 at the doors, rank 2 at the headboard behind it: it cannot get there.
    assert access([unit(box(), 200), unit(box(), 0)], BOX_VAN) == [("L1/1", "L0/1")]
    found = of(check([unit(box(), 200), unit(box(), 0)], BOX_VAN), ViolationCode.LOADING_ACCESS)
    assert found[0].message.startswith("L1/1 cannot be loaded at step 2: every way in (rear)")
    # Front to back is how a rear door is loaded.
    assert access([unit(box(), 0), unit(box(), 200)], BOX_VAN) == []
    # Beside it, the rear way is free.
    assert access([unit(box(), 200, 100), unit(box(), 0)], BOX_VAN) == []


@pytest.mark.req("ST-03")
def test_a_unit_placed_under_an_earlier_one_cannot_be_loaded() -> None:
    found = of(check([unit(box(), 0, 0, 50), unit(box(), 0)], BOX_VAN),
               ViolationCode.LOADING_ACCESS)  # fmt: skip
    assert [v.unit_ids for v in found] == [("L1/1", "L0/1")]
    assert "placed earlier is above it" in found[0].message


@pytest.mark.req("ST-03")
@pytest.mark.req("ST-05")
def test_a_forklift_needs_the_rear_way_free_down_to_the_floor() -> None:
    low = box((50, 20, 40))
    base = box((120, 80, 50))
    carton = box((120, 80, 50), 10)
    # A pallet on a base, with a narrow low box placed before it between the pallet and the doors.
    lifted = [unit(base, 0), unit(low, 300), unit(PALLET, 0, 0, 50)]
    assert access(lifted, BOX_VAN) == [("L2/1", "L1/1")]
    # A carton carried by hand passes beside it: the lane is free past the low box (ADR-0068).
    assert access([unit(base, 0), unit(low, 300), unit(carton, 0, 0, 50)], BOX_VAN) == []


@pytest.mark.req("ST-05")
def test_a_side_way_needs_the_unit_within_the_opening_span() -> None:
    assert access([unit(box(), 100)], LEFT_SPAN) == []
    assert access([unit(box(), 250)], LEFT_SPAN) == []
    assert access([unit(box(), 100 - T / 2)], LEFT_SPAN) == []
    assert access([unit(box(), 99.9)], LEFT_SPAN) == [("L0/1",)]
    assert access([unit(box(), 260)], LEFT_SPAN) == [("L0/1",)]
    message = of(check([unit(box(), 0)], LEFT_SPAN), ViolationCode.LOADING_ACCESS)[0].message
    assert "no opening lets it in at its place" in message


@pytest.mark.req("ST-05")
def test_a_middle_unit_comes_in_from_the_side_still_open() -> None:
    # Forklift loads whose forks reach 200 cm from the side wall (ADR-0068).
    narrow = box((50, 80, 50), 200)
    left, middle, right = unit(narrow, 0, 0), unit(narrow, 0, 80), unit(narrow, 0, 160)

    def found(units: list[dict[str, Any]]) -> list[tuple[str, ...]]:
        checked = check_cargo(plan(units, SIDES, fork_reach=200), COMPAT, ADR, None)
        return [v.unit_ids for v in of(checked, ViolationCode.LOADING_ACCESS)]

    assert found([left, middle, right]) == []
    assert found([left, right, middle]) == [("L2/1", "L0/1", "L1/1")]
    plan_ = plan([left, middle, right], SIDES, fork_reach=200)
    assert ways_in(plan_) == {"L0/1": ("left",), "L1/1": ("right",),
                              "L2/1": ("right",)}  # fmt: skip
    # With the default 120 cm reach, the middle unit is out of reach from both sides.
    assert ways_in(plan([left, middle, right], SIDES))["L1/1"] == ()


@pytest.mark.req("ST-05")
def test_a_unit_too_high_for_the_door_comes_in_through_the_roof() -> None:
    tall = box((50, 50, 150))
    assert access([unit(tall, 0)], OPEN_TOP) == []
    assert ways_in(plan([unit(tall, 0)], OPEN_TOP)) == {"L0/1": ("top",)}
    assert check_geometry(plan([unit(tall, 0)], OPEN_TOP)) == ()
    # Outside the roof opening, and too high for the rear door: no way in at its place.
    assert access([unit(tall, 400)], OPEN_TOP) == [("L0/1",)]
    # An earlier unit above its footprint closes the roof.
    shelf = box((50, 50, 20))
    assert access([unit(shelf, 0, 0, 200), unit(tall, 0)], OPEN_TOP) == [("L1/1", "L0/1")]


@pytest.mark.req("ST-05")
def test_both_sides_of_the_footprint_must_fit_the_roof_opening() -> None:
    narrow_roof = {**OPEN_TOP, "roof_openings": [{"length_cm": 140, "width_cm": 100}]}
    # 150 x 90: the short side fits the 100 cm width, but the long side not the 140 cm length.
    long_box = box((150, 90, 100))
    found = check_geometry(plan([unit(long_box, 0)], narrow_roof))
    assert [v.code for v in found] == [ViolationCode.DOOR]
    assert "roof 140 x 100" in found[0].message
    # Turned about the vertical axis it may go in: 90 along x, 130 along y.
    assert check_geometry(plan([unit(box((130, 90, 100)), 0)], narrow_roof)) == ()


@pytest.mark.req("AD-04")
@pytest.mark.req("ST-05")
def test_the_roof_never_counts_as_a_way_out_for_dangerous_goods() -> None:
    toxic = dg("1230", "3", ("3", "6.1"), size=(50, 50, 50))
    found = of(check([unit(toxic, 0)], OPEN_TOP), ViolationCode.DANGEROUS_GOODS, "accessible")
    assert [v.unit_ids for v in found] == [("L0/1",)]
    # The same unit loaded through the roof is fine for the loading access.
    assert access([unit(toxic, 0)], OPEN_TOP) == []


# --- properties ----------------------------------------------------------------------------


@st.composite
def grids(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Units on a grid of 50 cm cells, in a random loading order."""
    cells = draw(st.lists(st.tuples(st.integers(0, 11), st.integers(0, 3), st.integers(0, 1)),
                          min_size=1, max_size=12, unique=True))  # fmt: skip
    return [unit(box(), i * 50, j * 60, k * 50) for i, j, k in cells]


def errors(units: list[dict[str, Any]], vehicle: dict[str, Any]) -> set[str]:
    return {v.unit_ids[0] for v in of(check(units, vehicle), ViolationCode.LOADING_ACCESS)}


@pytest.mark.req("ST-03")
@given(units=grids(), extra=st.tuples(st.integers(0, 11), st.integers(0, 3), st.integers(0, 2)))
def test_a_unit_loaded_later_never_blocks_an_earlier_one(
    units: list[dict[str, Any]], extra: tuple[int, int, int]
) -> None:
    i, j, k = extra
    later = unit(box(), i * 50, j * 60, k * 50)
    if any(u["position"] == later["position"] for u in units):
        return
    before = errors(units, CURTAIN)
    after = errors([*units, later], CURTAIN)
    assert after - {f"L{len(units)}/1"} == before


@pytest.mark.req("ST-05")
@given(units=grids())
def test_closing_openings_never_turns_an_error_into_a_pass(units: list[dict[str, Any]]) -> None:
    every = errors(units, CURTAIN)
    assert every <= errors(units, BOX_VAN)
    assert every <= errors(units, SIDES)


@pytest.mark.req("ST-05")
@given(units=grids())
def test_mirroring_left_and_right_gives_the_same_errors(units: list[dict[str, Any]]) -> None:
    only_left = {**CURTAIN, "openings": [{"wall": "left", "width_cm": 600, "height_cm": 240}]}
    only_right = {**CURTAIN, "openings": [{"wall": "right", "width_cm": 600, "height_cm": 240}]}
    mirrored = [
        {**u, "position": (u["position"][0], 240 - u["position"][1] - 50, u["position"][2])}
        for u in units
    ]
    assert errors(units, only_left) == errors(mirrored, only_right)


@pytest.mark.req("ST-03")
@given(units=grids())
def test_front_to_back_and_bottom_up_always_loads_through_the_rear(
    units: list[dict[str, Any]],
) -> None:
    # Front to back by rows and bottom up: a rear door can always load that order.
    ordered = sorted(units, key=lambda u: (u["position"][0], u["position"][2]))
    assert errors(ordered, BOX_VAN) == set()


# --- review findings -------------------------------------------------------------------------


def blocked_lift(article: dict[str, Any]) -> list[dict[str, Any]]:
    """The article on a base at the headboard, with a narrow low box loaded before it at the
    doors: in a forklift's way, beside a loader's lane (ADR-0068)."""
    return [unit(box((120, 80, 50)), 0), unit(box((50, 20, 40)), 300), unit(article, 0, 0, 50)]


@pytest.mark.req("ST-03")
@pytest.mark.req("ST-05")
def test_a_unit_too_heavy_for_two_people_needs_the_floor_free_like_a_pallet() -> None:
    crate = box((120, 80, 50), 300)
    assert access(blocked_lift(crate), BOX_VAN, rules=True) == [("L2/1", "L1/1")]
    drum = {
        **box((60, 60, 90), 250),
        "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 90, "axis": "vertical"},
    }
    # The drum is shorter than its base: the base itself stands in the forklift's way too.
    assert access(blocked_lift(drum), BOX_VAN, rules=True) == [("L2/1", "L0/1", "L1/1")]
    # Up to twice the 25 kg reference two people carry it past the low box.
    assert access(blocked_lift(box((120, 80, 50), 50)), BOX_VAN, rules=True) == []
    # Without the reference only units up to 15 kg count as carried (DM-03).
    assert access(blocked_lift(box((120, 80, 50), 15)), BOX_VAN) == []
    assert access(blocked_lift(box((120, 80, 50), 20)), BOX_VAN) == [("L2/1", "L1/1")]


@pytest.mark.req("ST-05")
def test_a_forklift_cannot_lift_a_pallet_above_the_rear_door_frame() -> None:
    low_door = {**BOX_VAN, "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 150}]}
    raised = [unit(box((120, 80, 100)), 0), unit(PALLET, 0, 0, 100)]
    assert access(raised, low_door) == [("L1/1",)]
    carton = box((120, 80, 100), 10)
    assert access([unit(box((120, 80, 100)), 0), unit(carton, 0, 0, 100)], low_door) == []


@pytest.mark.req("ST-05")
def test_a_side_opening_above_a_sill_takes_only_units_above_it() -> None:
    sill = {**CURTAIN, "openings": [{"wall": "left", "sill_cm": 30, "width_cm": 600,
                                     "height_cm": 200}]}  # fmt: skip
    assert access([unit(box(), 0)], sill) == [("L0/1",)]
    assert access([unit(box((50, 50, 30)), 100), unit(box(), 100, 0, 30)], sill) == [("L0/1",)]
    assert ways_in(plan([unit(box(), 0, 0, 30 - T / 2)], sill)) == {"L0/1": ("left",)}


@pytest.mark.req("LO-04")
def test_a_unit_that_passes_no_opening_is_reported_only_by_the_door_check() -> None:
    huge = box((250, 245, 245))
    assert access([unit(huge, 0)], BOX_VAN) == []
    assert [v.code for v in check_geometry(plan([unit(huge, 0)], BOX_VAN))] == [
        ViolationCode.OUT_OF_BOUNDS, ViolationCode.DOOR]  # fmt: skip


@pytest.mark.req("LI-04")
@pytest.mark.req("ST-05")
def test_a_unit_reached_only_through_the_roof_can_be_delivered_first() -> None:
    tall = box((50, 50, 150))
    found = check([unit(tall, 0, stop=1), unit(box((50, 50, 20)), 300, stop=2)], OPEN_TOP)
    assert of(found, ViolationCode.DELIVERY_ORDER) == []


@pytest.mark.req("ST-03")
def test_a_message_names_a_few_blockers_and_counts_the_rest() -> None:
    row = [unit(box((50, 10, 50)), 300, j * 10) for j in range(24)]
    found = of(check([*row, unit(box((50, 240, 50)), 0)], BOX_VAN), ViolationCode.LOADING_ACCESS)
    assert len(found) == 1
    assert found[0].message.count("L") < 12
    assert "and 19 more placed earlier" in found[0].message
    assert len(found[0].unit_ids) == 25
