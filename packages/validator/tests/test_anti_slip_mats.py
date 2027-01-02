"""Tests of the validator's reading of anti-slip mats (plan step P2.30, ADR-0082 rules 3, 5-7).

The validator credits a mat only under a floor unit the plan lists it under, with the mats input
on; it refuses a mat it cannot use and states every mat as a condition of the plan.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from test_securing import RULES, box
from test_straps import CRATE, Y, findings, protected, strapped, unit, vehicle
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_validator.securing import check_securing

MATS = {"anti_slip_mats": True}
STRONG = {**CRATE, "stacking": {"max_levels": 3, "max_load_on_top_kg": 6000}}


def listed(plan: LoadPlan, *unit_ids: str) -> LoadPlan:
    """The plan with a mat under each unit."""
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    data["equipment"] = [{"kind": "anti_slip_mat", "unit_ids": [u], "reason": "mat"}
                         for u in unit_ids]  # fmt: skip
    return protected(LoadPlan.model_validate(data))


@pytest.mark.req("AR-06")
def test_a_listed_mat_raises_the_floor_friction_of_the_count() -> None:
    bare = strapped([unit(CRATE, 250, Y)], securing=MATS)
    matted = listed(bare, "L0/1")
    (before,) = findings(bare, ViolationCode.LASHING_REQUIRED)
    (after,) = findings(matted, ViolationCode.LASHING_REQUIRED)
    assert after.limit is not None
    assert before.limit is not None
    assert after.limit < before.limit  # 2 instead of 3: friction decides this crate
    (warning,) = findings(matted, ViolationCode.ANTI_SLIP_REQUIRED)
    assert warning.unit_ids == ("L0/1",)
    assert warning.message.startswith("Valid only with an anti-slip mat at most 1 cm thick")
    assert "at most 1 cm thick under the whole footprint of L0/1, in one layer" in warning.message
    assert "re-tension the straps after the first kilometres (AR-06)" in warning.message
    assert findings(matted, ViolationCode.EQUIPMENT) == []


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_straps_that_hold_only_with_an_unlisted_mat_are_refused_with_the_hint() -> None:
    heavy = {**STRONG, "gross_mass_kg": 500}
    bare = strapped([unit(heavy, 250, Y)], securing=MATS)
    found = [v.message for v in findings(bare, ViolationCode.TIPPING)]
    assert found
    assert all("an anti-slip mat under L0/1 (friction at least 0.6) would let the straps hold "
               "it; the plan does not list one" in m for m in found)  # fmt: skip
    assert findings(listed(bare, "L0/1"), ViolationCode.TIPPING) == []
    # The hint never advises a mat the equipment check would refuse: here a cooled body.
    reefer = vehicle()
    reefer["body_type"] = "reefer"
    cold = strapped([unit(heavy, 250, Y)], vehicle_data=reefer, securing=MATS)
    assert not any("anti-slip mat" in v.message for v in findings(cold, ViolationCode.TIPPING))
    (error,) = findings(listed(cold, "L0/1"), ViolationCode.EQUIPMENT)
    assert "the body is temperature-controlled" in error.message


@pytest.mark.req("AR-06")
def test_a_mat_under_a_stack_another_stack_shares_or_another_strap_crosses_is_an_error() -> None:
    base = box((200, 100, 40), 200, underside_material="wood", packaging={"type": "wooden_crate"})
    top = box((200, 180, 40), 20, underside_material="wood")
    # The top unit rests on both floor units: a mat under one would take its support away.
    bridged = strapped([unit(base, 250, 20), unit(base, 250, 125), unit(top, 250, 20, 40)],
                       xs=(), securing=MATS)  # fmt: skip
    (error,) = findings(listed(bridged, "L0/1"), ViolationCode.EQUIPMENT)
    assert "L2/1 also rest(s) outside its stack" in error.message
    # The strap credited to L0/1 crosses L1/1 beside it: no mat under L1/1.
    side = strapped([unit(STRONG, 250, Y), unit(base, 250, 160)], securing=MATS)
    (error,) = findings(listed(side, "L1/1"), ViolationCode.EQUIPMENT)
    assert "a strap credited to L0/1 crosses it" in error.message


@pytest.mark.req("AR-06")
def test_another_stacks_strap_over_an_upper_unit_sticking_out_is_a_crossing() -> None:
    # Floor unit 80 cm long, the unit on it 120 cm, 40 cm further toward the doors; the strap of
    # the crate beside it crosses only those 40 cm.
    floor_unit = box((80, 60, 40), 100, underside_material="wood",
                     packaging={"type": "wooden_crate"})  # fmt: skip
    upper = box((120, 60, 40), 20, underside_material="wood")
    plan = strapped([unit(STRONG, 330, Y), unit(floor_unit, 250, 170),
                     unit(upper, 250, 170, 40)], xs=(350.0,), securing=MATS)  # fmt: skip
    (error,) = findings(listed(plan, "L1/1"), ViolationCode.EQUIPMENT)
    assert "a strap credited to L0/1 crosses it" in error.message


@pytest.mark.req("AR-06")
def test_mats_on_in_a_cooled_body_are_said_to_count_for_nothing() -> None:
    reefer = vehicle()
    reefer["body_type"] = "reefer"
    plan = strapped([unit(STRONG, 250, Y)], vehicle_data=reefer, securing=MATS)
    notes = [v.message for v in findings(plan, ViolationCode.LASHING)]
    assert any("anti-slip mats are not counted in a temperature-controlled body" in m
               for m in notes)  # fmt: skip


@pytest.mark.req("AR-06")
def test_a_mat_under_a_unit_on_another_unit_is_an_error() -> None:
    base = box((200, 100, 40), 200, underside_material="wood", packaging={"type": "wooden_crate"})
    small = box((100, 60, 40), 20, underside_material="wood")
    plan = strapped([unit(base, 250, 70), unit(small, 300, 90, 40)], xs=(), securing=MATS)
    (error,) = findings(listed(plan, "L1/1"), ViolationCode.EQUIPMENT)
    assert error.severity.value == "error"
    assert "does not stand on the floor" in error.message


@pytest.mark.req("AR-06")
def test_a_mat_that_lifts_the_stack_above_the_strap_clearance_is_an_error() -> None:
    data = vehicle()
    clearance = RULES.lashing.strap_min_top_clearance_cm
    assert clearance is not None
    data = copy.deepcopy(data)
    # The crate's top 0.5 cm below the clearance: a 1 cm mat lifts it 0.5 cm into it.
    data["interior"]["height_cm"] = 200 + clearance.value + 0.5
    for opening in data.get("openings", []):
        opening["height_cm"] = min(opening["height_cm"], data["interior"]["height_cm"])
    plan = listed(strapped([unit(CRATE, 250, Y)], vehicle_data=data, securing=MATS), "L0/1")
    (error,) = findings(plan, ViolationCode.EQUIPMENT)
    assert "lifts its stack by 1 cm to 201.0 cm, above the strap's top clearance" in error.message
    assert findings(plan, ViolationCode.ANTI_SLIP_REQUIRED) == []


@pytest.mark.req("AR-06")
def test_a_mat_without_its_rule_values_is_an_error() -> None:
    securing = RULES.securing.model_copy(update={"anti_slip_mat_thickness_cm": None})
    rules = RULES.model_copy(update={"securing": securing})
    plan = listed(strapped([unit(CRATE, 250, Y)], securing=MATS), "L0/1")
    found = [v for v in check_securing(plan, rules).violations
             if v.code is ViolationCode.EQUIPMENT]  # fmt: skip
    assert len(found) == 1
    assert "rule set lacks securing.anti_slip_mat_thickness_cm" in found[0].message


@pytest.mark.req("AR-06")
def test_a_declared_anti_slip_floor_is_a_condition_of_a_strapped_plan() -> None:
    data: dict[str, Any] = vehicle()
    data["floor"] = {"material": "anti_slip"}
    plan = strapped([unit(CRATE, 250, Y)], vehicle_data=data)
    (warning,) = findings(plan, ViolationCode.ANTI_SLIP_REQUIRED)
    assert warning.unit_ids == ()
    assert "intact, clean, dry anti-slip floor surface" in warning.message
    # Without straps the plan relies on no friction credit: no such warning.
    loose = strapped([unit(CRATE, 250, Y)], vehicle_data=data, mode=False)
    assert findings(loose, ViolationCode.ANTI_SLIP_REQUIRED) == []
