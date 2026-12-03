"""Tests for tlo_validator.stacking (plan step P1.10).

Acceptance criteria: a unit with support below the configured ratio is reported (property
test); a unit resting on a "nothing on top" unit is reported; a unit placed before its supports
in the sequence is reported.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_domain.rules import load_default_rule_sets
from tlo_validator.stacking import check_stacking

RULES = load_default_rule_sets()["TLO-DEFAULTS"]  # minimum support 80 %
COMPAT = load_default_compatibility()


def box(size: tuple[float, float, float], **extra: Any) -> dict[str, Any]:
    length, width, height = size
    data: dict[str, Any] = {
        "reference": "B",
        "designation": "Box",
        "gross_mass_kg": 10,
        "shape": {
            "kind": "box",
            "size": {"length_cm": length, "width_cm": width, "height_cm": height},
        },
        "contents": {"fragility": "low", "categories": ["general"]},
    }
    data.update(extra)
    return data


def cylinder(diameter: float, length: float, axis: str, **extra: Any) -> dict[str, Any]:
    return {"reference": "C", "designation": "Drum", "gross_mass_kg": 50,
            "shape": {"kind": "cylinder", "diameter_cm": diameter, "length_cm": length,
                      "axis": axis},
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def pallet(size: tuple[float, float, float]) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "P", "designation": "Pallet", "gross_mass_kg": 300,
            "shape": {"kind": "pallet", "pallet_type": "eur",
                      "size": {"length_cm": length, "width_cm": width, "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]},
            "stacking": {"max_levels": 3}}  # fmt: skip


def plan(units: list[dict[str, Any]]) -> LoadPlan:
    """Each unit: position (x, y, z), article, optional rank and rotation."""
    lines, placements = [], []
    for i, unit in enumerate(units):
        lines.append({"id": f"L{i}", "article": unit["article"]})
        x, y, z = unit["position"]
        placements.append({"unit_id": f"L{i}/1", "loading_rank": unit.get("rank", i + 1),
                           "rotation": unit.get("rotation", "+L+W+H"),
                           "position": {"x_cm": x, "y_cm": y, "z_cm": z}})  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p",
        "vehicle": {"name": "C", "kind": "container", "body_type": "container",
                    "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
                    "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
                    "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900,
                                "payload_kg": 26100}},
        "load_list": {"name": "l", "lines": lines}, "placements": placements,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def check(units: list[dict[str, Any]]) -> tuple[Any, ...]:
    return check_stacking(plan(units), RULES, COMPAT)


def codes(found: tuple[Any, ...]) -> list[ViolationCode]:
    return [v.code for v in found]


def messages(found: tuple[Any, ...]) -> str:
    return " | ".join(v.message for v in found)


# --- ST-01: support ------------------------------------------------------------------------


@pytest.mark.req("ST-01")
@given(offset=st.integers(min_value=0, max_value=99))
def test_support_below_the_configured_ratio_is_reported(offset: int) -> None:
    found = check([{"position": (0, 0, 0), "article": box((100, 100, 50))},
                   {"position": (offset, 0, 50), "article": box((100, 100, 50))}])  # fmt: skip
    supported = (100 - offset) / 100
    reported = [v for v in found if v.code is ViolationCode.SUPPORT]
    assert bool(reported) == (supported < 0.8)
    if reported:
        assert reported[0].measured == pytest.approx(supported)


def _covered_share(
    top: tuple[int, int, int, int], supports: list[tuple[int, int, int, int]]
) -> float:
    """Independent oracle: count 1 cm cells of the top footprint lying on a support."""
    x0, x1, y0, y1 = top
    cells = sum(
        1
        for x in range(x0, x1)
        for y in range(y0, y1)
        if any(s[0] <= x < s[1] and s[2] <= y < s[3] for s in supports)
    )
    return cells / ((x1 - x0) * (y1 - y0))


@pytest.mark.req("ST-01")
@given(
    supports=st.lists(
        st.tuples(st.integers(0, 60), st.integers(0, 60), st.integers(5, 60), st.integers(5, 60)),
        min_size=1, max_size=4,
    )
)  # fmt: skip
def test_support_ratio_matches_a_grid_estimate(supports: list[tuple[int, int, int, int]]) -> None:
    # Supports may overlap each other: only the union counts (no double counting).
    rects = [(x, x + w, y, y + d) for x, y, w, d in supports]
    units = [{"position": (x, y, 0), "article": box((w, d, 50))} for x, y, w, d in supports]
    units.append({"position": (0, 0, 50), "article": box((60, 60, 20))})
    found = check(units)
    expected = _covered_share((0, 60, 0, 60), rects)
    reported = [v for v in found if v.code is ViolationCode.SUPPORT and v.measured is not None]
    assert bool(reported) == (expected < 0.8 - 1e-9)
    if reported:
        assert reported[-1].measured == pytest.approx(expected, abs=1e-6)


@pytest.mark.req("ST-01")
def test_support_from_several_units_adds_up() -> None:
    assert check([{"position": (0, 0, 0), "article": box((50, 100, 50))},
                  {"position": (50, 0, 0), "article": box((50, 100, 50))},
                  {"position": (0, 0, 50), "article": box((100, 100, 50))}]) == ()  # fmt: skip


@pytest.mark.req("ST-01")
def test_floating_and_just_above_the_tolerance() -> None:
    found = check([{"position": (0, 0, 20), "article": box((100, 100, 50))}])
    assert codes(found) == [ViolationCode.SUPPORT]
    assert found[0].measured == 0
    gap = check([{"position": (0, 0, 0), "article": box((100, 100, 50))},
                 {"position": (0, 0, 50.0002), "article": box((100, 100, 50))}])  # fmt: skip
    assert ViolationCode.SUPPORT in codes(gap)


@pytest.mark.req("ST-01")
def test_a_missing_ratio_is_a_blocking_gap() -> None:
    no_ratio = RULES.model_copy(update={"stowage": type(RULES.stowage)()})
    found = check_stacking(plan([{"position": (0, 0, 0), "article": box((100, 100, 50))},
                                 {"position": (0, 0, 50), "article": box((100, 100, 50))}]),
                           no_ratio, COMPAT)  # fmt: skip
    assert "no minimum support ratio" in found[0].message


@pytest.mark.req("ST-01")
def test_a_rigid_load_needs_all_four_corners_supported() -> None:
    crate = box((100, 100, 50), packaging={"type": "wooden_crate"})
    found = check([{"position": (0, 0, 0), "article": box((100, 90, 50))},
                   {"position": (0, 0, 50), "article": crate}])  # fmt: skip
    assert "four corners" in messages(found)  # two corners overhang the 90 cm support
    assert check([{"position": (0, 0, 0), "article": box((100, 90, 50))},
                  {"position": (0, 0, 50), "article": box((100, 100, 50))}]) == ()  # fmt: skip


@pytest.mark.req("ST-01")
def test_bags_need_full_support() -> None:
    bag = {"reference": "S", "designation": "Bag", "gross_mass_kg": 25,
           "shape": {"kind": "bag", "size": {"length_cm": 100, "width_cm": 100,
                                             "height_cm": 30}},
           "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    found = check([{"position": (0, 0, 0), "article": box((100, 95, 50))},
                   {"position": (0, 0, 50), "article": bag}])  # fmt: skip
    assert found[0].limit == 1.0


@pytest.mark.req("ST-01")
def test_long_goods_need_several_supports() -> None:
    profile = {"reference": "T", "designation": "Profile", "gross_mass_kg": 30,
               "shape": {"kind": "long_goods", "size": {"length_cm": 300, "width_cm": 20,
                                                        "height_cm": 10}},
               "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    one = check([{"position": (0, 0, 0), "article": box((260, 20, 50))},
                 {"position": (0, 0, 50), "article": profile}])  # fmt: skip
    assert "long goods on 1 support" in messages(one)
    two = check([{"position": (0, 0, 0), "article": box((130, 20, 50))},
                 {"position": (140, 0, 0), "article": box((130, 20, 50))},
                 {"position": (0, 0, 50), "article": profile}])  # fmt: skip
    assert "long goods" not in messages(two)


# --- ST-01: cylinders and pallets ----------------------------------------------------------


@pytest.mark.req("ST-01")
def test_a_lying_cylinder_bears_nothing() -> None:
    roll = cylinder(60, 100, "longitudinal")  # bounding box 100 x 60 x 60
    found = check([{"position": (0, 0, 0), "article": roll},
                   {"position": (0, 0, 60), "article": box((100, 60, 30))}])  # fmt: skip
    assert found[0].measured == 0


@pytest.mark.req("ST-01")
def test_a_lying_cylinder_on_other_units_needs_a_cradle() -> None:
    found = check(
        [
            {"position": (0, 0, 0), "article": box((120, 100, 50))},
            {"position": (0, 0, 50), "article": cylinder(60, 100, "longitudinal")},
        ]
    )
    assert "needs a cradle or chocks" in messages(found)


@pytest.mark.req("ST-01")
def test_a_standing_cylinder_bears_its_inscribed_square_only() -> None:
    # A box of side d on one drum of diameter d: about half of the box base is borne.
    found = check([{"position": (0, 0, 0), "article": cylinder(60, 90, "vertical")},
                   {"position": (0, 0, 90), "article": box((60, 60, 20))}])  # fmt: skip
    assert found[0].measured == pytest.approx(0.5)


@pytest.mark.req("ST-01")
def test_a_standing_cylinder_needs_its_disc_supported() -> None:
    drum = cylinder(60, 90, "vertical")
    assert check([{"position": (0, 0, 0), "article": box((60, 60, 50))},
                  {"position": (0, 0, 50), "article": drum}]) == ()  # fmt: skip
    corners_only = [{"position": (x, y, 0), "article": box((10, 10, 50))}
                    for x in (0, 50) for y in (0, 50)]  # fmt: skip
    found = check([*corners_only, {"position": (0, 0, 50), "article": drum}])
    assert any(v.measured is not None and v.measured < 0.1 for v in found)


@pytest.mark.req("ST-01")
def test_a_pallet_is_supported_under_its_base() -> None:
    # EUR base 120 x 80 centred under a 130 x 90 load.
    overhanging = pallet((130, 90, 100))
    assert check([{"position": (5, 5, 0), "article": box((120, 80, 50))},
                  {"position": (0, 0, 50), "article": overhanging}]) == ()  # fmt: skip
    shifted = check([{"position": (11, 5, 0), "article": box((120, 80, 50))},
                     {"position": (0, 0, 50), "article": overhanging}])  # fmt: skip
    assert "four corners" in messages(shifted)


@pytest.mark.req("ST-01")
def test_a_pallet_load_overhang_bears_nothing() -> None:
    found = check([{"position": (0, 0, 0), "article": pallet((140, 80, 100))},
                   {"position": (130, 0, 100), "article": box((10, 80, 20))}])  # fmt: skip
    assert found[0].measured == 0


# --- ST-03: loading order ------------------------------------------------------------------


@pytest.mark.req("ST-03")
def test_a_unit_placed_before_its_support_is_reported() -> None:
    found = check(
        [
            {"position": (0, 0, 0), "article": box((100, 100, 50)), "rank": 2},
            {"position": (0, 0, 50), "article": box((100, 100, 50)), "rank": 1},
        ]
    )
    assert messages(found) == "L1/1 is loaded before L0/1, which is below it"
    assert found[0].requirement_ids == ("ST-01", "ST-03")


@pytest.mark.req("ST-03")
def test_a_unit_slid_under_a_bridge_later_is_reported() -> None:
    found = check([
        {"position": (0, 0, 0), "article": box((50, 100, 60)), "rank": 1},
        {"position": (150, 0, 0), "article": box((50, 100, 60)), "rank": 2},
        {"position": (0, 0, 60), "article": box((200, 100, 20)), "rank": 3},
        {"position": (60, 0, 0), "article": box((80, 100, 40)), "rank": 4},
    ])  # fmt: skip
    assert "L2/1 is loaded before L3/1" in messages(found)


@pytest.mark.req("ST-01")
def test_engine_support_claims_are_ignored() -> None:
    checked = plan([{"position": (0, 0, 0), "article": box((100, 100, 50))},
                    {"position": (300, 0, 50), "article": box((100, 100, 50))}])  # fmt: skip
    claimed = checked.model_copy(update={"placements": (
        checked.placements[0],
        checked.placements[1].model_copy(update={"supported_by": ("L0/1",)}),
    )})  # fmt: skip
    assert codes(check_stacking(claimed, RULES, COMPAT)) == [ViolationCode.SUPPORT]


# --- MA-04: orientation --------------------------------------------------------------------


@pytest.mark.req("MA-04")
@pytest.mark.parametrize(
    ("article", "rotation", "reason"),
    [
        (box((100, 80, 50), orientation={"this_side_up": True}), "+L-W-H", "H axis pointing up"),
        (box((100, 80, 50), orientation={"this_side_up": True}), "-L+H+W", "H axis pointing up"),
        (box((100, 80, 50), orientation={"allowed": ["LWH"]}), "-W+L+H", "allows only LWH"),
        (pallet((120, 80, 100)), "-L+H+W", "does not admit"),
        (pallet((120, 80, 100)), "+L-W-H", "H axis pointing up"),
        (cylinder(60, 90, "vertical"), "-L+H+W", "does not admit"),
        (box((100, 80, 50), contents={"categories": ["glass"], "fragility": "low"}), "+L-W-H",
         "H axis pointing up"),
    ],
)  # fmt: skip
def test_inadmissible_rotations_are_reported(
    article: dict[str, Any], rotation: str, reason: str
) -> None:
    found = check([{"position": (0, 0, 0), "article": article, "rotation": rotation}])
    assert codes(found) == [ViolationCode.ROTATION]
    assert reason in found[0].message


@pytest.mark.req("MA-04", "AD-04")
def test_a_liquid_drum_must_stand_on_its_end() -> None:
    drum = cylinder(60, 90, "any", packaging={"type": "drum"})  # derived liquid: upright
    lying = check([{"position": (0, 0, 0), "article": drum, "rotation": "+L+W+H"}])
    assert "L axis pointing up" in messages(lying)
    assert check([{"position": (0, 0, 0), "article": drum, "rotation": "+W+H+L"}]) == ()


@pytest.mark.req("MA-04")
def test_a_lying_only_drum_that_must_stay_upright_cannot_be_placed() -> None:
    drum = cylinder(60, 90, "longitudinal", packaging={"type": "drum"})
    found = check([{"position": (0, 0, 0), "article": drum}])
    assert codes(found) == [ViolationCode.ROTATION]


@pytest.mark.req("MA-04")
def test_an_unrestricted_carton_may_lie_on_its_side() -> None:
    assert check([{"position": (0, 0, 0), "article": box((100, 80, 50)),
                   "rotation": "-L+H+W"}]) == ()  # fmt: skip


# --- MA-05: stacking limits ----------------------------------------------------------------


@pytest.mark.req("MA-05")
def test_a_unit_resting_on_a_nothing_on_top_unit_is_reported() -> None:
    fragile = box((100, 100, 50), stacking={"nothing_on_top": True})
    found = check([{"position": (0, 0, 0), "article": fragile},
                   {"position": (0, 0, 50), "article": box((100, 100, 50))}])  # fmt: skip
    assert codes(found) == [ViolationCode.NOTHING_ON_TOP]
    assert found[0].unit_ids == ("L0/1", "L1/1")


@pytest.mark.req("MA-05", "MA-02")
def test_category_defaults_count_for_nothing_on_top() -> None:
    glass = box((100, 100, 50), contents={"categories": ["glass"], "fragility": "low"})
    found = check([{"position": (0, 0, 0), "article": glass},
                   {"position": (0, 0, 50), "article": box((100, 100, 50))}])  # fmt: skip
    assert codes(found) == [ViolationCode.NOTHING_ON_TOP]


@pytest.mark.req("MA-05")
@pytest.mark.parametrize("stacking", [{"max_load_on_top_kg": 0}, {"max_levels": 1}])
def test_declared_zero_load_or_one_level_means_nothing_on_top(stacking: dict[str, Any]) -> None:
    found = check([{"position": (0, 0, 0), "article": box((100, 100, 50), stacking=stacking)},
                   {"position": (0, 0, 50), "article": box((100, 100, 50))}])  # fmt: skip
    assert codes(found) == [ViolationCode.NOTHING_ON_TOP]


@pytest.mark.req("MA-05")
def test_loads_passed_on_through_an_overhang_count() -> None:
    fragile = box((100, 100, 50), stacking={"nothing_on_top": True})
    found = check([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (100, 0, 0), "article": fragile},
        {"position": (50, 0, 50), "article": box((100, 100, 20))},
        {"position": (0, 0, 70), "article": box((100, 100, 20))},  # outside the fragile footprint
    ])  # fmt: skip
    carried = next(v for v in found if v.code is ViolationCode.NOTHING_ON_TOP)
    assert carried.unit_ids == ("L1/1", "L2/1", "L3/1")


@pytest.mark.req("MA-05", "DM-03")
@pytest.mark.parametrize(
    ("levels", "tiers", "side_by_side", "reported"),
    [(2, 1, False, False), (2, 2, False, True), (2, 1, True, False), (3, 2, False, False)],
)
def test_level_limits_count_tiers(
    levels: int, tiers: int, side_by_side: bool, reported: bool
) -> None:
    bottom = box((100, 100, 50), stacking={"max_levels": levels})
    units = [{"position": (0, 0, 0), "article": bottom}]
    for tier in range(1, tiers + 1):
        if side_by_side:
            units += [{"position": (0, 0, 50 * tier), "article": box((50, 100, 50))},
                      {"position": (50, 0, 50 * tier), "article": box((50, 100, 50))}]  # fmt: skip
        else:
            units.append({"position": (0, 0, 50 * tier), "article": box((100, 100, 50))})
    found = [v for v in check(units) if v.unit_ids[0] == "L0/1"]
    assert (ViolationCode.STACK_LEVELS in codes(tuple(found))) == reported


@pytest.mark.req("MA-05")
def test_shape_defaults_of_roll_cages_ibcs_and_machines() -> None:
    cage = {"reference": "R", "designation": "Roll cage", "gross_mass_kg": 80,
            "shape": {"kind": "roll_cage", "size": {"length_cm": 80, "width_cm": 70,
                                                    "height_cm": 160}},
            "contents": {"fragility": "low", "categories": ["general"]},
            "stacking": {"nothing_on_top": False, "may_rest_on_others": True}}  # fmt: skip
    assert codes(check([{"position": (0, 0, 0), "article": cage},
                        {"position": (0, 0, 160), "article": box((80, 70, 20))}])) == [
        ViolationCode.NOTHING_ON_TOP
    ]  # fmt: skip
    ibc = {"reference": "I", "designation": "IBC", "gross_mass_kg": 1000,
           "shape": {"kind": "ibc", "size": {"length_cm": 120, "width_cm": 100,
                                             "height_cm": 116}},
           "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    found = check([{"position": (0, 0, 0), "article": box((120, 100, 50),
                                                          stacking={"max_levels": 5})},
                   {"position": (0, 0, 50), "article": ibc}])  # fmt: skip
    assert "may not rest on other units" in messages(found)
    machine = {"reference": "M", "designation": "Machine", "gross_mass_kg": 400,
               "shape": {"kind": "machine", "size": {"length_cm": 120, "width_cm": 100,
                                                     "height_cm": 100}},
               "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    assert codes(check([{"position": (0, 0, 0), "article": machine},
                        {"position": (0, 0, 100), "article": box((100, 100, 20))}])) == [
        ViolationCode.NOTHING_ON_TOP
    ]  # fmt: skip


@pytest.mark.req("MA-05", "DM-03")
def test_known_fragility_without_limits_and_without_strength_model_is_limited() -> None:
    crate = box((100, 100, 50), packaging={"type": "wooden_crate"})
    units = [{"position": (0, 0, 0), "article": crate}] + [
        {"position": (0, 0, 50 * i), "article": box((100, 100, 50))} for i in (1, 2)
    ]
    assert ViolationCode.STACK_LEVELS in codes(check(units))


def test_a_valid_stack_has_no_violation() -> None:
    assert check([{"position": (0, 0, 0), "article": box((100, 100, 50))},
                  {"position": (0, 0, 50), "article": box((100, 100, 50))},
                  {"position": (100, 0, 0), "article": box((60, 80, 40)),
                   "rotation": "-W+L+H"}]) == ()  # fmt: skip


@pytest.mark.req("OP-05")
def test_the_result_does_not_depend_on_the_order_of_placements() -> None:
    first = plan(
        [
            {"position": (0, 0, 0), "article": box((100, 100, 50)), "rank": 2},
            {"position": (0, 0, 50), "article": box((100, 100, 50)), "rank": 1},
            {"position": (40, 0, 100), "article": box((100, 100, 50)), "rank": 3},
        ]
    )
    shuffled = first.model_copy(update={"placements": tuple(reversed(first.placements))})
    assert check_stacking(first, RULES, COMPAT) == check_stacking(shuffled, RULES, COMPAT)
