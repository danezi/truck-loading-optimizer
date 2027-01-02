"""Tests of the engine's lashing mode (plan steps P2.87 and P2.89, ADR-0079 and ADR-0080).

The validator judges every plan the engine builds (ADR-0004): with the mode on, a plan has no
validator error, the straps it lists are credited, and with the mode off nothing changes.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import instances
from tlo_domain.load_list import LoadLine, LoadList
from tlo_domain.plan import LoadPlan, UnplacedReason, ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine.fill import add_item, suggest_positions
from tlo_engine.geometry import placed_from_plan
from tlo_engine.hold import Hold, hold_for_plan
from tlo_engine.openings import OpeningsInUse
from tlo_engine.recompute import recompute
from tlo_engine.strapping import assign_straps, lashing_possible
from tlo_validator.securing import check_securing

sys.path.insert(0, str(Path(__file__).parents[2] / "validator" / "tests"))
from test_securing import box
from test_straps import CRATE, Y, strapped, unit, vehicle
from tlo_engine.axles import AxleModel

MODE = {"top_over_lashing": True}

#: The reference crate with a declared load limit: the clamp of its straps (3 x 10 kN, about
#: 3 t with the dynamic factor) is above the 300 kg default for undeclared limits (DM-03).
STRONG = {**CRATE, "stacking": {"max_levels": 3, "max_load_on_top_kg": 6000}}


def railed(data: dict[str, Any], step: int = 20, capacity: float = 20_000.0) -> dict[str, Any]:
    """The vehicle with outer-rail lashing points every ``step`` cm on both sides."""
    found = copy.deepcopy(data)
    length = found["interior"]["length_cm"]
    width = found["interior"]["width_cm"]
    points = []
    for x in range(step // 2, int(length), step):
        for y in (-5.0, width + 5.0):
            points.append({"position": {"x_cm": float(x), "y_cm": y, "z_cm": 0.0},
                           "capacity_n": capacity})  # fmt: skip
    found["equipment"] = {**found.get("equipment", {}), "lashing_points": points}
    return found


def _assigned(plan: LoadPlan) -> LoadPlan:
    """The plan with the straps the engine assigns to it."""
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, plan.tractor, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    data["straps"] = list(result.straps)
    data["equipment"] = list(result.equipment)
    return LoadPlan.model_validate(data)


@pytest.mark.req("AR-05")
def test_the_mode_needs_its_switch_rails_and_no_van() -> None:
    lines = LoadList.model_validate({"name": "l", "lines": [{"id": "C", "article": CRATE}],
                                     "securing": MODE})  # fmt: skip
    off = LoadList.model_validate({"name": "l", "lines": [{"id": "C", "article": CRATE}]})
    rails = Vehicle.model_validate(railed(TRUCK))
    assert lashing_possible(lines, rails, RULES)
    assert not lashing_possible(off, rails, RULES)
    assert not lashing_possible(lines, Vehicle.model_validate(TRUCK), RULES)  # no points
    weak = Vehicle.model_validate(railed(TRUCK, capacity=10_000.0))
    assert not lashing_possible(lines, weak, RULES)
    van = railed(TRUCK)
    van["equipment"]["body_certification"] = "ISO_27956"
    assert not lashing_possible(lines, Vehicle.model_validate(van), RULES)
    declared = LoadList.model_validate({"name": "l", "lines": [{"id": "C", "article": CRATE}],
                                        "securing": {**MODE, "strap_lc_n": 5000.0}})  # fmt: skip
    assert not lashing_possible(declared, rails, RULES)


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_the_engine_straps_a_centred_crate_and_the_validator_credits_them() -> None:
    plan = _assigned(strapped([unit(STRONG, 250, Y)], xs=()))
    assert len(plan.straps) >= 3  # the validator's count is 3; the engine reads stricter
    assert {s.credited_to for s in plan.straps} == {"L0/1"}
    assert all(s.after_rank == 1 for s in plan.straps)
    assert errors(plan) == []
    found = check_securing(plan, RULES).violations
    assert [v for v in found if v.code is ViolationCode.LASHING_REQUIRED]


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_a_crate_that_cannot_take_the_clamp_force_is_not_strapped() -> None:
    plan = strapped([unit(CRATE, 250, Y)], xs=())
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed == {"L0/1": "the clamp force of its straps overloads L0/1"}


@pytest.mark.req("AR-04")
def test_a_crate_at_the_rail_is_not_strapped_its_legs_are_uneven() -> None:
    data = vehicle()
    plan = strapped([unit(STRONG, 250, 0)], xs=(), vehicle_data=data)
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed == {"L0/1": "straps cannot hold it (angle, uneven legs or friction)"}
    assert result.members == frozenset({"L0/1"})


@pytest.mark.req("AR-04")
def test_the_engine_never_lists_a_strap_the_validator_would_refuse() -> None:
    # A neighbour as high flattens the inner legs: no strap for either crate.
    plan = _assigned(strapped([unit(STRONG, 250, Y), unit(STRONG, 250, Y + 70)], xs=()))
    assert plan.straps == ()
    found = errors(plan)  # no hidden credit: the validator still finds both crates tipping
    assert {e.split(" can tip")[0] for e in found} == {"tipping: L0/1", "tipping: L1/1"}


@pytest.mark.req("AR-04")
def test_with_the_mode_off_the_plan_does_not_change() -> None:
    lines = [{"article": {**CRATE, "gross_mass_kg": 80}, "quantity": 6}]
    plain = build(lines, railed(TRUCK))
    off = build(lines, railed(TRUCK), securing={"top_over_lashing": False})
    on = build(lines, railed(TRUCK), securing=MODE)
    for plan in (off, on):
        assert plan.placements == plain.placements
        assert plan.violations == plain.violations
    assert off.unplaced == plain.unplaced
    # With the mode on the same units stay out, each saying why straps could not hold it.
    assert [(u.unit_id, u.reason) for u in on.unplaced] == [
        (u.unit_id, u.reason) for u in plain.unplaced
    ]
    assert plain.straps == ()
    assert [p.name for p in plain.provenance.parameters] == [
        p.name for p in off.provenance.parameters
    ]
    assert "lashing_rounds" in {p.name for p in on.provenance.parameters}


@pytest.mark.req("AR-04")
def test_the_lashing_mode_is_deterministic() -> None:
    lines = [{"article": CRATE, "quantity": 3}, {"article": {**CRATE, "reference": "D"}}]
    first = build(lines, railed(TRUCK), securing=MODE, seed=3)
    again = build(lines, railed(TRUCK), securing=MODE, seed=3)
    assert first.to_json() == again.to_json()


#: A wide strong base the tall crate stands on (200 x 200 x 40 cm), and a low box beside it.
BASE = box(
    (200, 200, 40),
    300,
    underside_material="wood",
    packaging={"type": "wooden_crate"},
    stacking={"max_levels": 3, "max_load_on_top_kg": 6000},
)
LOW = box((200, 40, 40), 50, underside_material="wood", packaging={"type": "wooden_crate"})


def _branching() -> LoadPlan:
    """The crate on the base, let stand for straps, and a low box beside it on the base."""
    return strapped([unit(BASE, 250, 20), unit(STRONG, 250, Y, 40), unit(LOW, 250, 25, 40)],
                    xs=())  # fmt: skip


@pytest.mark.req("AR-04")
def test_a_stack_that_is_no_column_is_refused_not_left_unstrapped() -> None:
    # Review finding (P2.87): the crate tips sideways about the base; with the low box beside
    # it the stack branches, so no strap set may hold it. It must be refused, not skipped.
    plan = _branching()
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed == {"L0/1": "it tips and is no single column straps could hold"}
    assert result.members == frozenset({"L0/1", "L1/1", "L2/1"})
    assert set(result.reasons.values()) == {result.failed["L0/1"]}


@pytest.mark.req("AR-04")
def test_the_hold_keeps_a_stack_let_stand_for_straps_a_column() -> None:
    plan = _branching()
    hold = Hold(plan.vehicle, None, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES), {},
                openings=OpeningsInUse.of(plan.load_list), check_positions=False,
                strap_credit=frozenset())  # fmt: skip
    base, crate, low = placed_from_plan(plan)
    for placed in (base, crate):
        hold.info(plan.unit(placed.unit_id))
        hold.place(placed)
    assert hold.unheld_tips(base) == frozenset({2, 3})  # let stand: straps are to hold it
    assert hold.reason(plan.unit("L2/1"), low.rotation, low.low) is UnplacedReason.TIPPING


@pytest.mark.req("AR-04")
def test_a_column_that_tips_forward_is_never_strapped() -> None:
    narrow = {**STRONG, "shape": {"kind": "box", "size": {"length_cm": 60, "width_cm": 60,
                                                         "height_cm": 200}}}  # fmt: skip
    plan = strapped([unit(narrow, 300, Y)], xs=())
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed == {
        "L0/1": "it tips forward or rearward, which top-over straps do not hold"
    }


@pytest.mark.req("AR-05")
def test_a_roll_cage_is_never_strapped() -> None:
    cage = {**STRONG, "shape": {"kind": "roll_cage", "size": {"length_cm": 200, "width_cm": 60,
                                                             "height_cm": 200}}}  # fmt: skip
    plan = strapped([unit(cage, 250, Y)], xs=())
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed["L0/1"].startswith("a unit of it may not be strapped")


@pytest.mark.req("AR-05")
@pytest.mark.req("RP-01")
def test_adding_a_unit_keeps_the_listed_straps_and_their_columns() -> None:
    plan = _assigned(strapped([unit(STRONG, 250, Y)], xs=()))
    article = box((60, 60, 60), 40, underside_material="wood")
    item = LoadLine.model_validate({"id": "N", "quantity": 1, "article": article})
    found = suggest_positions(plan, item, RULES, COMPAT, ADR, limit=20)
    assert isinstance(found, tuple)
    assert found
    margin = RULES.lashing.strap_edge_margin_cm
    assert margin is not None
    zones = [(s.x_cm - margin.value, s.x_cm + margin.value) for s in plan.straps]
    for spot in found:  # never under a strap, never on the strapped crate
        x0, x1 = spot.position[0], spot.position[0] + 60
        assert all(x1 <= lo or x0 >= hi for lo, hi in zones)
    after = add_item(plan, item, found[0], RULES, COMPAT, ADR)
    assert after.straps == plan.straps  # the crate keeps rank 1
    assert errors(after) == []


@pytest.mark.req("AR-05")
def test_nothing_may_rest_on_a_unit_a_listed_strap_holds() -> None:
    plan = _assigned(strapped([unit(STRONG, 250, Y)], xs=()))
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    (crate,) = hold.placed
    assert not hold.can_take_out(crate)
    extra = strapped([unit(STRONG, 250, Y), unit(LOW, 440, Y, 200)], xs=())
    on_top = extra.unit("L1/1")
    hold.info(on_top)
    # Beyond the strap zone along x, but resting on the strapped crate.
    assert hold.reason(on_top, placed_from_plan(extra)[1].rotation, (440.0, Y, 200.0)) in (
        UnplacedReason.ZONE,
        UnplacedReason.NO_SPACE,
    )


@pytest.mark.req("AR-05")
@pytest.mark.req("CA-07")
def test_recompute_assigns_the_straps_again() -> None:
    plan = _assigned(strapped([unit(STRONG, 250, Y)], xs=()))
    again = recompute(plan, plan.load_list, RULES, COMPAT, ADR)
    assert [p.unit_id for p in again.placements] == ["L0/1"]
    assert len(again.straps) >= 3
    assert {p.name: p.value for p in again.provenance.parameters}["lashing_rounds"] == "1"
    assert errors(again) == []


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_tall_crates_go_to_strap_slots_and_the_validator_credits_their_straps() -> None:
    # P2.87 put them at the wall, where their straps could not hold them; ADR-0080 centres
    # each one between the rails (a strap slot), and the validator credits every strap.
    data = railed(TRUCK)
    tall = {**STRONG, "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 140,
                                                       "height_cm": 250}},
            "orientation": {"this_side_up": True, "allowed": ["LWH"]}}  # fmt: skip
    plan = build([{"article": tall, "quantity": 2}], data, securing=MODE)
    assert errors(plan) == []
    assert plan.unplaced == ()
    assert [p.position.y_cm for p in plan.placements] == [52.5, 52.5]  # (-5 + 250) / 2 - 70
    assert {s.credited_to for s in plan.straps} == {"L0/1", "L0/2"}


@pytest.mark.req("AR-05")
def test_a_refused_credit_is_explained_on_the_unplaced_unit() -> None:
    # Too heavy for the straps a crate's length allows: the slot's column is refused by the
    # strap assignment, and the next round leaves the crates out saying why (ADR-0079 §8).
    data = railed(TRUCK)
    heavy = {**STRONG, "gross_mass_kg": 400,
             "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80,
                                               "height_cm": 200}},
             "orientation": {"this_side_up": True, "allowed": ["LWH"]}}  # fmt: skip
    plan = build([{"article": heavy, "quantity": 2}], data, securing=MODE)
    assert errors(plan) == []
    assert plan.straps == ()
    details = [u.detail or "" for u in plan.unplaced]
    assert details
    assert all("top-over lashing refused: it needs 5 straps" in d for d in details)


# --- the gate: 1 000 random instances with the mode on (ADR-0079 Confirmation) ---------------

#: The same 1 000 instances every run (derandomize): reproducible, about a minute.
GATE_INSTANCES = 1000


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_thousand_random_instances_with_the_mode_on_pass_the_validator() -> None:
    built: list[int] = []

    @settings(max_examples=GATE_INSTANCES, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])  # fmt: skip
    @given(instance=instances(), seed=st.integers(0, 2**31), step=st.sampled_from([10, 20, 40]),
           capacity=st.sampled_from([15_000.0, 20_000.0, 40_000.0]),
           anti_slip=st.booleans())  # fmt: skip
    def check(instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
              seed: int, step: int, capacity: float, anti_slip: bool) -> None:  # fmt: skip
        lines, data, stops, tractor = instance
        vehicle_data = railed(data, step, capacity)
        if anti_slip:  # where the friction term lets straps hold (ADR-0080 section 8)
            vehicle_data["floor"] = {**vehicle_data.get("floor", {}), "material": "anti_slip"}
        plan = build(lines, vehicle_data, stops, seed, tractor, securing=MODE)
        assert errors(plan) == []
        built.append(len(plan.straps))

    check()
    assert len(built) == GATE_INSTANCES
