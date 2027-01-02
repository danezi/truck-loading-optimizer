"""Tests of the placement tolerance of top-over straps (plan step P2.91, ADR-0081).

A crew places a strapped unit only to a few centimetres. The engine lists a strap set only when
it holds the unit moved by up to ``lashing.placement_tolerance_cm`` (5 cm, a project
assumption) across and along, and the validator credits it only then (ADR-0004: each in its own
code). The acceptance criterion of P2.91: a strap set credited at the planned position still
holds the unit at that position plus and minus the tolerance.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_strapping import MODE, STRONG, railed
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import Vehicle
from tlo_engine.axles import AxleModel
from tlo_engine.hold import hold_for_plan
from tlo_engine.recompute import recompute
from tlo_engine.strapping import assign_straps, lashing_possible
from tlo_validator.securing import check_securing
from tlo_validator.strapping import strap_paths, strap_values

sys.path.insert(0, str(Path(__file__).parents[2] / "validator" / "tests"))
from test_securing import box
from test_straps import Y, strapped, unit


def tolerance(t: float | None) -> RuleSet:
    """The rule set with ``lashing.placement_tolerance_cm`` at ``t`` cm, or without it."""
    value = None if t is None else SourcedValue(value=t, source="test", verified=False)
    return RULES.model_copy(update={
        "lashing": RULES.lashing.model_copy(update={"placement_tolerance_cm": value})})  # fmt: skip


def assigned(plan: LoadPlan, rules: RuleSet = RULES) -> LoadPlan:
    """The plan with the straps and edge protectors the engine assigns to it with ``rules``."""
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, plan.tractor, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, rules)
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    data["straps"] = list(result.straps)
    data["equipment"] = list(result.equipment)
    return LoadPlan.model_validate(data)


def sideways_errors(plan: LoadPlan, rules: RuleSet) -> list[str]:
    """The sideways tipping errors of the validator with ``rules``."""
    return [v.message for v in check_securing(plan, rules).violations
            if v.code is ViolationCode.TIPPING
            and (" can tip left" in v.message or " can tip right" in v.message)]  # fmt: skip


def moved(plan: LoadPlan, labels: set[str], axis: int, shift: float) -> LoadPlan:
    """The plan with the units ``labels`` moved by ``shift`` cm along x (0) or y (1)."""
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    key = ("x_cm", "y_cm")[axis]
    for placement in data["placements"]:
        if placement["unit_id"] in labels:
            placement["position"][key] += shift
    return LoadPlan.model_validate(data)


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_straps_that_hold_only_at_the_exact_position_are_refused_and_say_why() -> None:
    # The reference crate 25 cm off the centreline: its straps hold it where it stands (3 of
    # them), but not with it 5 cm further off, where the legs get too uneven.
    plan = strapped([unit(STRONG, 250, 115)], xs=())
    assert len(assigned(plan, tolerance(0.0)).straps) == 3
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    assert result.straps == ()
    assert result.failed["L0/1"].startswith(
        "its straps would hold it only if placed exactly; a placement error of up to 5 cm "
        "across or along could make them fail ("
    )
    assert result.failed["L0/1"].endswith("; placement tolerance)")


@pytest.mark.req("AR-05")
def test_the_mode_needs_the_placement_tolerance_in_the_rule_set() -> None:
    load_list = LoadList.model_validate({"name": "l", "securing": MODE, "lines": [
        {"id": "L0", "article": STRONG}]})  # fmt: skip
    vehicle = Vehicle.model_validate(railed(TRUCK))
    assert lashing_possible(load_list, vehicle, RULES)
    assert not lashing_possible(load_list, vehicle, tolerance(None))


@pytest.mark.req("AR-05")
@pytest.mark.req("OP-05")
def test_mode_on_plans_record_the_tolerance_used_and_mode_off_plans_do_not() -> None:
    crate = box((240, 80, 200), 300, underside_material="wood",
                packaging={"type": "wooden_crate"}, orientation={"this_side_up": True},
                stacking={"max_levels": 3, "max_load_on_top_kg": 6000})  # fmt: skip
    on = build([{"article": crate}], railed(TRUCK), securing=MODE)
    off = build([{"article": crate}], railed(TRUCK))
    names_on = {p.name: p.value for p in on.provenance.parameters}
    assert names_on["lashing_placement_tolerance_cm"] == "5"
    assert "lashing_placement_tolerance_cm" not in {p.name for p in off.provenance.parameters}


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_credited_strap_set_holds_the_unit_off_position_by_the_tolerance() -> None:
    """Acceptance criterion of P2.91, in the engine and in the validator.

    Random crates across a flatbed with rails. Every strap set the engine lists is credited by
    the validator with the tolerance (5 cm), and the same straps still hold the crate moved by
    -5, -2.5, 0, +2.5 and +5 cm across and along, judged at the moved position without any
    tolerance. The interior shifts check that the ends carry the worst case (ADR-0081 section
    3). Only the credit is asserted: a moved crate may stand where the plan would not put it.
    """
    strapped_count: list[int] = []
    exact = tolerance(0.0)
    t = 5.0

    @settings(max_examples=120, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow])  # fmt: skip
    @given(y=st.floats(40.0, 140.0), width=st.sampled_from([50, 60, 70, 80]),
           height=st.sampled_from([150, 180, 200, 220]), mass=st.sampled_from([150, 300, 450]),
           x=st.sampled_from([250.0, 253.0, 257.0]), gap=st.one_of(st.none(), st.floats(0.0, 10.0)),
           low_height=st.floats(20.0, 190.0))  # fmt: skip
    def check(y: float, width: int, height: int, mass: int, x: float, gap: float | None,
              low_height: float) -> None:  # fmt: skip
        article: dict[str, Any] = box(
            (200, width, height), mass, underside_material="wood",
            packaging={"type": "wooden_crate"},
            stacking={"max_levels": 3, "max_load_on_top_kg": 6000})  # fmt: skip
        y_cm = min(round(y, 1), 240.0 - width)
        units = [unit(article, x, y_cm)]
        # A low neighbour on the left, up to 2t away across (ADR-0081: neighbours stay fixed).
        low_y = None if gap is None else round(y_cm - gap - 20.0, 1)
        if low_y is not None and low_y >= 0:
            low = box((200, 20, round(low_height, 1)), 50, underside_material="wood",
                      packaging={"type": "wooden_crate"},
                      stacking={"max_levels": 3, "max_load_on_top_kg": 6000})  # fmt: skip
            units.append(unit(low, x, low_y))
        plan = assigned(strapped(units, xs=()))
        if not plan.straps:
            return
        strapped_count.append(1)
        # Credited by the validator with the tolerance. A tall narrow neighbour may tip on its
        # own (it is no part of the strapped column): only the crate's findings count.
        assert [e for e in errors(plan) if "L0/1" in e] == []
        values = strap_values(plan, RULES)
        assert not isinstance(values, str)
        union = {label for path in strap_paths(plan, values) for label in path.touched}
        for axis in (0, 1):
            for shift in (-t, -t / 2, 0.0, t / 2, t):
                shifted = moved(plan, {"L0/1"}, axis, shift)
                found = [m for m in sideways_errors(shifted, exact) if m.startswith("L0/1")]
                assert found == [], (axis, shift)
                if axis == 1:  # every unit touched off position is in the union
                    at = strap_values(shifted, exact)
                    assert not isinstance(at, str)
                    touched = {label for path in strap_paths(shifted, at)
                               for label in path.touched}  # fmt: skip
                    assert touched <= union, (shift, touched - union)

    check()
    assert len(strapped_count) >= 20  # the property is not vacuous


@pytest.mark.req("AR-05")
@pytest.mark.req("MA-05")
def test_the_engine_never_straps_over_a_fragile_top_the_strap_reaches_off_position() -> None:
    # A box that takes nothing on top, 133 cm high at y 60..70 beside the reference crate at
    # y 90..150: the strap clears it where the crate stands but reaches it with the crate 5 cm
    # further right, so the engine lists no strap.
    low = box((200, 10, 133), 50, underside_material="wood",
              packaging={"type": "wooden_crate"}, stacking={"nothing_on_top": True})  # fmt: skip
    plan = strapped([unit(STRONG, 250, Y), unit(low, 250, 60)], xs=())
    assert assigned(plan, tolerance(0.0)).straps
    assert assigned(plan).straps == ()


@pytest.mark.req("AR-05")
@pytest.mark.req("CA-07")
def test_recompute_records_the_tolerance_used() -> None:
    plan = assigned(strapped([unit(STRONG, 250, Y)], xs=()))
    again = recompute(plan, plan.load_list, RULES, COMPAT, ADR)
    assert again.straps
    assert {p.name: p.value for p in again.provenance.parameters}[
        "lashing_placement_tolerance_cm"] == "5"  # fmt: skip
