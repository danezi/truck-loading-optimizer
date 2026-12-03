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


def codes(found: tuple[Any, ...]) -> list[ViolationCode]:
    return [v.code for v in found]


# --- ST-01: support ------------------------------------------------------------------------


@pytest.mark.req("ST-01")
@given(offset=st.integers(min_value=0, max_value=99))
def test_support_below_the_configured_ratio_is_reported(offset: int) -> None:
    # A 100 x 100 box on a 100 x 100 box, shifted by ``offset`` cm: support (100 - offset) %.
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (offset, 0, 50), "article": box((100, 100, 50))},
    ]), RULES)  # fmt: skip
    supported = (100 - offset) / 100
    reported = [v for v in found if v.code is ViolationCode.SUPPORT]
    assert bool(reported) == (supported < 0.8)
    if reported:
        assert reported[0].measured == pytest.approx(supported)
        assert reported[0].limit == 0.8


@pytest.mark.req("ST-01")
def test_support_from_several_units_adds_up() -> None:
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((50, 100, 50))},
        {"position": (50, 0, 0), "article": box((50, 100, 50))},
        {"position": (0, 0, 50), "article": box((100, 100, 50))},
    ]), RULES)  # fmt: skip
    assert found == ()


@pytest.mark.req("ST-01")
def test_a_floating_unit_has_no_support() -> None:
    found = check_stacking(plan([{"position": (0, 0, 20), "article": box((100, 100, 50))}]), RULES)
    assert codes(found) == [ViolationCode.SUPPORT]
    assert found[0].measured == 0


@pytest.mark.req("ST-01")
def test_a_missing_ratio_is_a_blocking_gap() -> None:
    no_ratio = RULES.model_copy(update={"stowage": type(RULES.stowage)()})
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (0, 0, 50), "article": box((100, 100, 50))},
    ]), no_ratio)  # fmt: skip
    assert "no minimum support ratio" in found[0].message


@pytest.mark.req("ST-01")
def test_a_rigid_load_needs_all_four_corners_supported() -> None:
    crate = box((100, 100, 50), packaging={"type": "wooden_crate"})
    # 90 % supported, but one corner hangs over a gap between two supports.
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 90, 50))},
        {"position": (0, 0, 50), "article": crate},
    ]), RULES)  # fmt: skip
    assert any("four corners" in v.message for v in found)
    soft = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 90, 50))},
        {"position": (0, 0, 50), "article": box((100, 100, 50))},
    ]), RULES)  # fmt: skip
    assert soft == ()


# --- ST-03: loading order ------------------------------------------------------------------


@pytest.mark.req("ST-03")
def test_a_unit_placed_before_its_support_is_reported() -> None:
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50)), "rank": 2},
        {"position": (0, 0, 50), "article": box((100, 100, 50)), "rank": 1},
    ]), RULES)  # fmt: skip
    messages = [v.message for v in found if v.code is ViolationCode.SUPPORT]
    assert messages == ["L1/1 is loaded before its support L0/1"]
    assert found[0].requirement_ids == ("ST-01", "ST-03")


@pytest.mark.req("ST-03")
def test_engine_support_claims_are_ignored() -> None:
    checked = plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (300, 0, 50), "article": box((100, 100, 50))},
    ])  # fmt: skip
    claimed = checked.model_copy(update={"placements": (
        checked.placements[0],
        checked.placements[1].model_copy(update={"supported_by": ("L0/1",)}),
    )})  # fmt: skip
    assert codes(check_stacking(claimed, RULES)) == [ViolationCode.SUPPORT]


# --- MA-04: orientation --------------------------------------------------------------------


@pytest.mark.req("MA-04")
@pytest.mark.parametrize(
    ("article", "rotation", "reason"),
    [
        (box((100, 80, 50), orientation={"this_side_up": True}), "+L-W-H", "upside_down"),
        (box((100, 80, 50), orientation={"this_side_up": True}), "-L+H+W", "lying"),
        (box((100, 80, 50), orientation={"allowed": ["LWH"]}), "-W+L+H", "allows only LWH"),
        ({"reference": "P", "designation": "Pallet", "gross_mass_kg": 300,
          "shape": {"kind": "pallet", "pallet_type": "eur",
                    "size": {"length_cm": 120, "width_cm": 80, "height_cm": 100}}},
         "-L+H+W", "does not admit"),
        (box((100, 80, 50), contents={"categories": ["glass"], "fragility": "low"}), "+L-W-H",
         "upside_down"),
    ],
)  # fmt: skip
def test_inadmissible_rotations_are_reported(
    article: dict[str, Any], rotation: str, reason: str
) -> None:
    found = check_stacking(plan([{"position": (0, 0, 0), "article": article,
                                  "rotation": rotation}]), RULES, COMPAT)  # fmt: skip
    assert codes(found) == [ViolationCode.ROTATION]
    assert reason in found[0].message


@pytest.mark.req("MA-04")
def test_an_unrestricted_carton_may_lie_on_its_side() -> None:
    found = check_stacking(plan([{"position": (0, 0, 0), "article": box((100, 80, 50)),
                                  "rotation": "-L+H+W"}]), RULES, COMPAT)  # fmt: skip
    assert found == ()


# --- MA-05: stacking limits ----------------------------------------------------------------


@pytest.mark.req("MA-05")
def test_a_unit_resting_on_a_nothing_on_top_unit_is_reported() -> None:
    fragile = box((100, 100, 50), stacking={"nothing_on_top": True})
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": fragile},
        {"position": (0, 0, 50), "article": box((100, 100, 50))},
    ]), RULES)  # fmt: skip
    assert codes(found) == [ViolationCode.NOTHING_ON_TOP]
    assert found[0].unit_ids == ("L0/1", "L1/1")


@pytest.mark.req("MA-05", "MA-02")
def test_category_defaults_count_for_nothing_on_top() -> None:
    glass = box((100, 100, 50), contents={"categories": ["glass"], "fragility": "low"})
    units = [{"position": (0, 0, 0), "article": glass},
             {"position": (0, 0, 50), "article": box((100, 100, 50))}]  # fmt: skip
    assert codes(check_stacking(plan(units), RULES, COMPAT)) == [ViolationCode.NOTHING_ON_TOP]
    assert check_stacking(plan(units), RULES) == ()  # without content data, only declarations


@pytest.mark.req("MA-05")
def test_anything_higher_counts_as_above_not_only_direct_contact() -> None:
    fragile = box((100, 100, 50), stacking={"nothing_on_top": True})
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": fragile},
        {"position": (100, 0, 0), "article": box((100, 100, 50))},
        {"position": (50, 0, 50), "article": box((100, 100, 50))},
    ]), RULES)  # fmt: skip
    assert ViolationCode.NOTHING_ON_TOP in codes(found)


@pytest.mark.req("MA-05", "DM-03")
@pytest.mark.parametrize(("levels", "stack", "reported"), [(2, 2, False), (2, 3, True),
                                                           (None, 3, True)])  # fmt: skip
def test_level_limits(levels: int | None, stack: int, reported: bool) -> None:
    bottom = box((100, 100, 50), stacking={"max_levels": levels},
                 contents={"fragility": None if levels is None else "low"})  # fmt: skip
    units = [{"position": (0, 0, 0), "article": bottom}] + [
        {"position": (0, 0, 50 * i), "article": box((100, 100, 50))} for i in range(1, stack)
    ]
    found = [v for v in check_stacking(plan(units), RULES) if v.unit_ids[0] == "L0/1"]
    assert (ViolationCode.STACK_LEVELS in codes(tuple(found))) == reported


@pytest.mark.req("MA-05")
def test_a_unit_that_may_not_rest_on_others_stays_on_the_floor() -> None:
    cage = box((100, 100, 50), stacking={"may_rest_on_others": False})
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (0, 0, 50), "article": cage},
    ]), RULES)  # fmt: skip
    assert any("may not rest on other units" in v.message for v in found)


def test_a_valid_stack_has_no_violation() -> None:
    found = check_stacking(plan([
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (0, 0, 50), "article": box((100, 100, 50))},
        {"position": (100, 0, 0), "article": box((60, 80, 40)), "rotation": "-W+L+H"},
    ]), RULES, COMPAT)  # fmt: skip
    assert found == ()
