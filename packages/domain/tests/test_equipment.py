"""Tests of the securing equipment list of a plan and the mats input (plan step P2.30, ADR-0082).

Acceptance criteria: a plan lists an anti-slip mat only with the load list's mats input, under a
placed unit, once, in loading order; plans without equipment keep their bytes.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError
from test_plan import LOAD_LIST, VAN, plan_data
from tlo_domain import plan as pl
from tlo_domain.load_list import LoadList, SecuringOptions
from tlo_domain.vehicle import Vehicle

MATS = {"top_over_lashing": True, "anti_slip_mats": True}


def mat(*unit_ids: str) -> dict[str, Any]:
    """An anti-slip mat record under the units."""
    return {"kind": "anti_slip_mat", "unit_ids": list(unit_ids), "reason": "friction 0.6"}


def edge(unit_id: str, *straps: int, purpose: str = "packaging") -> dict[str, Any]:
    """An edge protector record on the unit under the straps (ADR-0083)."""
    return {"kind": "edge_protector", "unit_ids": [unit_id], "reason": "cartons",
            "straps": list(straps), "purpose": purpose}  # fmt: skip


def with_mats(equipment: list[dict[str, Any]], securing: dict[str, Any] | None = None
              ) -> dict[str, Any]:  # fmt: skip
    """The test plan with the mats input on (or ``securing``) and the equipment list."""
    load_list = {**LOAD_LIST, "securing": MATS if securing is None else securing}
    return plan_data(load_list=load_list, equipment=equipment)


@pytest.mark.req("AR-06")
def test_mats_are_an_input_of_the_lashing_mode_only() -> None:
    assert SecuringOptions.model_validate(MATS).anti_slip_mats
    with pytest.raises(ValidationError, match="only in the top-over lashing mode"):
        SecuringOptions.model_validate({"top_over_lashing": False, "anti_slip_mats": True})
    with pytest.raises(ValidationError):
        SecuringOptions.model_validate({"top_over_lashing": True, "anti_slip_mats": 1})
    # Written only when true: a load list stored before P2.30 keeps its bytes.
    off = LoadList.model_validate({**LOAD_LIST, "securing": {"top_over_lashing": True}})
    assert "anti_slip_mats" not in off.model_dump_json()
    on = LoadList.model_validate({**LOAD_LIST, "securing": MATS})
    assert '"anti_slip_mats":true' in on.model_dump_json()


@pytest.mark.req("AR-06")
def test_a_plan_without_equipment_keeps_its_bytes() -> None:
    plan = pl.LoadPlan.model_validate(plan_data())
    assert plan.equipment == ()
    assert '"equipment":[' not in plan.to_json()  # the vehicle's own equipment is an object
    listed = pl.LoadPlan.model_validate(with_mats([mat("boxes/1")]))
    assert '"equipment":[{"kind":"anti_slip_mat"' in listed.to_json()
    assert listed.equipment[0].requirement == "AR-06"
    assert pl.LoadPlan.model_validate_json(listed.to_json()) == listed


@pytest.mark.req("AR-06")
@pytest.mark.parametrize(("equipment", "securing", "message"), [
    ([mat("boxes/1")], {"top_over_lashing": True}, "does not confirm them"),
    ([mat("boxes/1", "boxes/2")], None, "exactly one floor unit"),
    ([mat("bed/1")], None, "bed/1, which is not placed"),
    ([mat("boxes/1"), mat("boxes/1")], None, "listed twice for boxes/1"),
    ([mat("boxes/2"), mat("boxes/1")], None, "sorted by kind, stop, loading rank"),
    ([{**mat("boxes/1"), "kind": "edge_protector"}], None, "names its straps and its purpose"),
    ([edge("boxes/1", 1)], None, "names strap 1 of 0 listed"),
    ([{**mat("boxes/1"), "reason": ""}], None, "at least 1 character"),
    ([{**mat()}], None, "at least 1 item"),
])  # fmt: skip
def test_inconsistent_equipment_is_rejected(equipment: list[dict[str, Any]],
                                            securing: dict[str, Any] | None,
                                            message: str) -> None:  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(with_mats(equipment, securing))


@pytest.mark.req("AR-06")
def test_equipment_codes_trace_to_requirements_and_the_mat_is_a_required_action() -> None:
    assert pl.VIOLATION_REQUIREMENTS[pl.ViolationCode.EQUIPMENT] == ("AR-06", "AR-05")
    assert "AR-06" in pl.VIOLATION_REQUIREMENTS[pl.ViolationCode.ANTI_SLIP_REQUIRED]
    assert pl.ViolationCode.EQUIPMENT in pl.HARD_CONSTRAINT_CODES
    assert pl.ViolationCode.ANTI_SLIP_REQUIRED in pl.REQUIRED_ACTION_CODES


@pytest.mark.req("AR-06")
@pytest.mark.parametrize(("record", "message"), [
    ({**edge("boxes/1", 1), "unit_ids": ["boxes/1", "boxes/2"]}, "exactly one unit"),
    ({**edge("boxes/1", 1), "purpose": None}, "names its straps and its purpose"),
    (edge("boxes/1"), "names its straps and its purpose"),
    (edge("boxes/1", 2, 1), "sorted without repeats"),
    (edge("boxes/1", 1, 1), "sorted without repeats"),
    (edge("boxes/1", 0), "greater than or equal to 1"),
    ({**mat("boxes/1"), "straps": [1]}, "takes no straps and no purpose"),
    ({**mat("boxes/1"), "purpose": "strap"}, "takes no straps and no purpose"),
    (edge("boxes/1", 1, purpose="cut"), "packaging"),
])  # fmt: skip
def test_an_edge_protector_item_names_one_unit_its_straps_and_purpose(
        record: dict[str, Any], message: str) -> None:  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        pl.EquipmentItem.model_validate(record)


@pytest.mark.req("AR-06")
def test_edge_protector_fields_are_left_out_of_a_mat_and_round_trip() -> None:
    item = pl.EquipmentItem.model_validate(edge("boxes/1", 1, 3, purpose="strap"))
    assert item.straps == (1, 3)
    assert item.purpose is pl.EdgePurpose.STRAP
    assert pl.EquipmentItem.model_validate_json(item.model_dump_json()) == item
    dumped = pl.EquipmentItem.model_validate(mat("boxes/1")).model_dump_json()
    assert "straps" not in dumped
    assert "purpose" not in dumped
    assert pl.ViolationCode.EDGE_PROTECTOR_REQUIRED in pl.REQUIRED_ACTION_CODES
    assert pl.VIOLATION_REQUIREMENTS[pl.ViolationCode.EDGE_PROTECTOR_REQUIRED] == ("AR-06", "AR-07")


# --- locking bars and rail heights (plan step P2.94, ADR-0084) -------------------------------


def railed(heights: list[float] | None = None, **equipment: Any) -> dict[str, Any]:
    """The test van with rails (and declared heights)."""
    rails: dict[str, Any] = {"has_rails": True, **equipment}
    if heights is not None:
        rails["rail_heights_cm"] = heights
    return {**VAN, "equipment": rails}


def bar(*unit_ids: str) -> dict[str, Any]:
    """A locking bar record behind the units."""
    return {"kind": "locking_bar", "unit_ids": list(unit_ids), "reason": "60 cm void"}


@pytest.mark.req("AR-06")
@pytest.mark.parametrize(("equipment", "message"), [
    ({"rail_heights_cm": [40.0]}, "no rails"),
    ({"has_rails": True, "rail_heights_cm": [80.0, 40.0]}, "strictly ascending"),
    ({"has_rails": True, "rail_heights_cm": [40.0, 40.0]}, "strictly ascending"),
    ({"has_rails": True, "rail_heights_cm": [40.0, 200.0]}, "above the interior height"),
    ({"has_rails": True, "rail_heights_cm": [float(VAN["interior"]["height_cm"])]},
     "at or above the interior height"),
    ({"has_rails": True, "rail_heights_cm": [float(h) for h in range(1, 22)]}, "at most 20"),
])  # fmt: skip
def test_rail_heights_are_declared_only_with_rails_and_in_order(equipment: dict[str, Any],
                                                                message: str) -> None:  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        Vehicle.model_validate({**VAN, "equipment": equipment})


@pytest.mark.req("AR-06")
def test_rail_heights_round_trip_and_are_left_out_when_empty() -> None:
    declared = Vehicle.model_validate(railed([40.0, 95.0]))
    assert declared.equipment.rail_heights_cm == (40.0, 95.0)
    assert Vehicle.model_validate_json(declared.model_dump_json()) == declared
    assert "rail_heights_cm" not in Vehicle.model_validate(railed()).model_dump_json()


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.parametrize(("vehicle", "equipment", "message"), [
    (VAN, [bar("boxes/1")], "vehicle has no rails"),
    (railed(locking_bar_count=2), [bar("boxes/2", "boxes/1")], "sorted by loading rank"),
    (railed(), [bar("boxes/1", "boxes/1")], "sorted by loading rank"),
    (railed(), [bar("boxes/1"), bar("boxes/1", "boxes/2")], "listed twice for boxes/1"),
    (railed(), [{**bar("boxes/1"), "straps": [1]}], "takes no straps and no purpose"),
    (railed(), [bar("bed/1")], "bed/1, which is not placed"),
])  # fmt: skip
def test_inconsistent_locking_bars_are_rejected(vehicle: dict[str, Any],
                                                equipment: list[dict[str, Any]],
                                                message: str) -> None:  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(plan_data(vehicle=vehicle, equipment=equipment))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_locking_bar_names_its_row_and_is_a_required_action() -> None:
    plan = pl.LoadPlan.model_validate(plan_data(vehicle=railed([95.0]),
                                                equipment=[bar("boxes/1", "boxes/2")]))  # fmt: skip
    assert plan.equipment[0].kind is pl.EquipmentKind.LOCKING_BAR
    assert pl.LoadPlan.model_validate_json(plan.to_json()) == plan
    assert pl.ViolationCode.LOCKING_BAR_REQUIRED in pl.REQUIRED_ACTION_CODES
    assert pl.VIOLATION_REQUIREMENTS[pl.ViolationCode.LOCKING_BAR_REQUIRED] == (
        "AR-06", "AR-03", "AR-07")  # fmt: skip
    assert pl.MAX_EQUIPMENT == 30_000


# --- locking bars after each stop (plan step P2.95, ADR-0084 section 9) ----------------------

STOPPED = {**LOAD_LIST,
           "stops": [{"id": "s1", "sequence": 1}, {"id": "s2", "sequence": 2}],
           "lines": [{**LOAD_LIST["lines"][0], "stop_id": "s2"},
                     {**LOAD_LIST["lines"][1], "stop_id": "s1"}]}  # fmt: skip


def after(stop: str, *unit_ids: str) -> dict[str, Any]:
    """A locking bar set after unloading at ``stop``."""
    return {**bar(*unit_ids), "stop_id": stop}


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_after_a_stop_round_trips_and_sorts_after_the_loading_bars() -> None:
    equipment = [bar("boxes/1", "boxes/2"), after("s1", "boxes/1", "boxes/2")]
    plan = pl.LoadPlan.model_validate(plan_data(vehicle=railed([95.0]), load_list=STOPPED,
                                                equipment=equipment))  # fmt: skip
    assert [e.stop_id for e in plan.equipment] == [None, "s1"]
    assert pl.LoadPlan.model_validate_json(plan.to_json()) == plan
    # A bar set during loading keeps its bytes: no stop_id in the JSON.
    assert '"stop_id"' not in plan.equipment[0].model_dump_json()


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
@pytest.mark.parametrize(("equipment", "message"), [
    ([after("zz", "boxes/1")], "stop zz, which is not in the load list"),
    ([after("s2", "boxes/1")], "names boxes/1, which is unloaded by then"),
    ([after("s1", "boxes/1"), after("s1", "boxes/1", "boxes/2")],
     "listed twice for boxes/1 after stop s1"),
    ([after("s1", "boxes/1"), bar("boxes/2")], "sorted by kind, stop, loading rank"),
    ([{**mat("boxes/1"), "stop_id": "s1"}], "anti_slip_mat takes no stop_id"),
])  # fmt: skip
def test_inconsistent_bars_after_a_stop_are_rejected(equipment: list[dict[str, Any]],
                                                     message: str) -> None:  # fmt: skip
    load_list = {**STOPPED, "securing": MATS}
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(plan_data(vehicle=railed(), load_list=load_list,
                                             equipment=equipment))  # fmt: skip
