"""Tests of the anti-slip mats in the lashing mode (plan step P2.30, ADR-0082).

Acceptance criteria: with the mats input on, the engine counts a floor unit on a mat only where
it lowers the strap count or alone lets the straps hold, and lists every mat it relies on; the
validator flags a plan whose strap count assumes a mat the plan does not list; with the input off
nothing changes.
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, build, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import instances
from test_strapping import MODE, STRONG, box, railed
from tlo_domain.load_list import LoadLine
from tlo_domain.plan import EquipmentItem, EquipmentKind, LoadPlan, ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine.construct import build_plan
from tlo_engine.fill import add_item, suggest_positions
from tlo_engine.recompute import recompute
from tlo_validator.securing import check_securing

MATS = {**MODE, "anti_slip_mats": True}

#: A crate too heavy for the straps its 240 cm allow on the plywood floor (5 > 4), light enough
#: with the friction of a mat: the friction term governs (ADR-0082 rule 4).
HEAVY = {**STRONG, "gross_mass_kg": 400,
         "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80, "height_cm": 200}},
         "orientation": {"this_side_up": True, "allowed": ["LWH"]}}  # fmt: skip


def mats_of(plan: LoadPlan) -> tuple[EquipmentItem, ...]:
    """The plan's anti-slip mats (its edge protectors are ADR-0083's)."""
    return tuple(e for e in plan.equipment if e.kind is EquipmentKind.ANTI_SLIP_MAT)


def _codes(plan: LoadPlan) -> list[ViolationCode]:
    return [v.code for v in check_securing(plan, RULES).violations]


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_a_mat_lets_the_straps_hold_and_is_listed_under_the_floor_unit() -> None:
    bare = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MODE)
    matted = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MATS)
    assert bare.straps == ()
    assert len(bare.unplaced) == 2
    assert errors(matted) == []
    assert matted.unplaced == ()
    assert [e.unit_ids for e in mats_of(matted)] == [("L0/1",), ("L0/2",)]
    assert {s.credited_to for s in matted.straps} == {"L0/1", "L0/2"}
    assert "counted with friction 0.6 instead of" in mats_of(matted)[0].reason
    assert _codes(matted).count(ViolationCode.ANTI_SLIP_REQUIRED) == 2


@pytest.mark.req("AR-06")
def test_a_mat_is_used_where_it_lowers_the_count() -> None:
    light = {**HEAVY, "gross_mass_kg": 300}
    bare = build([{"article": light, "quantity": 2}], railed(TRUCK), securing=MODE)
    matted = build([{"article": light, "quantity": 2}], railed(TRUCK), securing=MATS)
    assert mats_of(bare) == ()
    assert len(matted.straps) < len(bare.straps)
    assert len(mats_of(matted)) == 2
    assert errors(matted) == []


@pytest.mark.req("AR-06")
def test_no_mat_where_it_does_not_lower_the_count() -> None:
    # The light reference crate: the minimum count decides, friction does not.
    light = {**HEAVY, "gross_mass_kg": 80}
    bare = build([{"article": light, "quantity": 2}], railed(TRUCK), securing=MODE)
    matted = build([{"article": light, "quantity": 2}], railed(TRUCK), securing=MATS)
    assert bare.straps
    assert mats_of(matted) == ()
    assert matted.straps == bare.straps


@pytest.mark.req("AR-06")
def test_no_mat_in_a_cooled_body() -> None:
    data = railed(TRUCK)
    data["body_type"] = "reefer"
    plan = build([{"article": HEAVY, "quantity": 2}], data, securing=MATS)
    assert mats_of(plan) == ()
    assert errors(plan) == []


@pytest.mark.req("AR-06")
def test_no_mat_on_a_floor_declared_anti_slip() -> None:
    # The floor already gives the mat's friction: a mat would not lower the count.
    data = railed(TRUCK)
    data["floor"] = {**data.get("floor", {}), "material": "anti_slip"}
    plan = build([{"article": HEAVY, "quantity": 2}], data, securing=MATS)
    assert mats_of(plan) == ()
    assert plan.straps
    assert errors(plan) == []
    found = [v for v in check_securing(plan, RULES).violations
             if v.code is ViolationCode.ANTI_SLIP_REQUIRED]  # fmt: skip
    assert [v.unit_ids for v in found] == [()]
    assert "anti-slip floor surface under every bearing face" in found[0].message


@pytest.mark.req("AR-06")
def test_a_mat_that_lifts_the_crate_into_the_strap_clearance_is_not_used() -> None:
    clearance = RULES.lashing.strap_min_top_clearance_cm
    assert clearance is not None
    height = TRUCK["interior"]["height_cm"] - clearance.value - 0.5  # 1 cm mat: 0.5 too high
    tall = {**HEAVY, "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80,
                                                       "height_cm": height}}}  # fmt: skip
    plan = build([{"article": tall, "quantity": 1}], railed(TRUCK), securing=MATS)
    assert mats_of(plan) == ()
    assert plan.straps == ()
    assert errors(plan) == []


@pytest.mark.req("AR-06")
def test_without_a_rule_value_no_mat_is_counted() -> None:
    securing = RULES.securing.model_copy(update={"anti_slip_mat_thickness_cm": None})
    rules = RULES.model_copy(update={"securing": securing})
    lines = load_list([{"article": HEAVY, "quantity": 2}], securing=MATS)
    plan = build_plan(lines, Vehicle.model_validate(railed(TRUCK)), rules, COMPAT, ADR, seed=7)
    assert mats_of(plan) == ()
    assert plan.straps == ()  # too heavy without the mat


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_the_validator_flags_straps_that_need_a_mat_the_plan_does_not_list() -> None:
    matted = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MATS)
    data = matted.model_dump(mode="json")
    data["equipment"] = [e for e in data.get("equipment", []) if e["kind"] != "anti_slip_mat"]
    found = errors(LoadPlan.model_validate(data))
    assert found
    assert all(e.startswith("tipping: ") for e in found)
    assert all("an anti-slip mat under L0/" in e and "the plan does not list one" in e
               for e in found)  # fmt: skip
    assert not any("turn on anti-slip mats" in e for e in found)
    # With the input off, the hint says where to turn it on.
    data["load_list"]["securing"] = MODE
    off = errors(LoadPlan.model_validate(data))
    assert off
    assert all("turn on anti-slip mats in the load list" in e for e in off)


@pytest.mark.req("AR-06")
def test_recompute_and_adding_a_unit_keep_the_mats() -> None:
    plan = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MATS)
    again = recompute(plan, plan.load_list, RULES, COMPAT, ADR)
    assert [e.unit_ids for e in mats_of(again)] == [e.unit_ids for e in mats_of(plan)]
    assert errors(again) == []
    item = LoadLine.model_validate(
        {"id": "N", "quantity": 1, "article": box((60, 60, 60), 40, underside_material="wood")}
    )
    found = suggest_positions(plan, item, RULES, COMPAT, ADR, limit=5)
    assert isinstance(found, tuple)
    assert found
    after = add_item(plan, item, found[0], RULES, COMPAT, ADR)
    assert [e.unit_ids for e in mats_of(after)] == [e.unit_ids for e in mats_of(plan)]
    assert errors(after) == []


@pytest.mark.req("AR-06")
def test_mats_are_deterministic() -> None:
    first = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MATS, seed=3)
    again = build([{"article": HEAVY, "quantity": 2}], railed(TRUCK), securing=MATS, seed=3)
    assert first.to_json() == again.to_json()


#: Random instances with the mats input on (derandomized: the same every run).
MAT_INSTANCES = 300


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_random_instances_with_mats_pass_the_validator() -> None:
    listed: list[int] = []

    @settings(max_examples=MAT_INSTANCES, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])  # fmt: skip
    @given(instance=instances(), seed=st.integers(0, 2**31), step=st.sampled_from([10, 20, 40]))
    def check(instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
              seed: int, step: int) -> None:  # fmt: skip
        lines, data, stops, tractor = instance
        plan = build(lines, railed(data, step), stops, seed, tractor, securing=MATS)
        assert errors(plan) == []
        credited = {s.credited_to for s in plan.straps}
        mats = [uid for e in mats_of(plan) for uid in e.unit_ids]
        assert set(mats) <= credited  # a mat only under a strapped floor unit
        heights = {p.unit_id: p.position.z_cm for p in plan.placements}
        assert all(heights[uid] == 0 for uid in mats)
        warned = [v.unit_ids for v in check_securing(plan, RULES).violations
                  if v.code is ViolationCode.ANTI_SLIP_REQUIRED and v.unit_ids]  # fmt: skip
        assert sorted(warned) == sorted((uid,) for uid in mats)
        listed.append(len(mats))

    check()
    # The general instances are light and rarely need a mat: this gate shows the input never
    # makes a plan invalid; the heavy-crate property below exercises the mats themselves.
    assert len(listed) == MAT_INSTANCES


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_heavy_crates_with_mats_pass_and_fail_without_the_listed_mats() -> None:
    matted: list[int] = []

    @settings(max_examples=60, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow])  # fmt: skip
    @given(mass=st.integers(400, 700), quantity=st.integers(1, 3),
           step=st.sampled_from([10, 20]), seed=st.integers(0, 2**31))  # fmt: skip
    def check(mass: int, quantity: int, step: int, seed: int) -> None:
        crate = {**HEAVY, "gross_mass_kg": mass}
        plan = build([{"article": crate, "quantity": quantity}], railed(TRUCK, step), seed=seed,
                     securing=MATS)  # fmt: skip
        assert errors(plan) == []
        credited = {s.credited_to for s in plan.straps}
        mats = [uid for e in mats_of(plan) for uid in e.unit_ids]
        assert set(mats) == credited  # none of these crates holds bare
        if not mats:
            return
        matted.append(len(mats))
        # The acceptance criterion: without its listed mats the plan is refused, saying why.
        data = plan.model_dump(mode="json")
        data["equipment"] = [e for e in data.get("equipment", []) if e["kind"] != "anti_slip_mat"]
        found = errors(LoadPlan.model_validate(data))
        assert found
        assert any("the plan does not list one" in e for e in found)

    check()
    assert len(matted) > 30  # most instances do rely on mats: the property is exercised
