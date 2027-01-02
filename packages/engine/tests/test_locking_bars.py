"""Tests of the locking bars the engine lists (plan step P2.94, ADR-0084).

Acceptance criteria (property tests against the validator's own derivation): no rails, no bar
(a bar count alone is not enough); a void at the threshold gets no bar; a row below the lowest
rail gets none; a row a top-over strap holds still gets its bar; every bar the validator
requires is listed, each listed bar can be set, and removing one fails the plan.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, box, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import articles
from test_strapping import MODE, STRONG, railed
from tlo_domain.load_list import LoadLine
from tlo_domain.plan import EquipmentItem, EquipmentKind, LoadPlan
from tlo_engine.fill import add_item, suggest_positions
from tlo_engine.recompute import recompute
from tlo_validator.bars import LockingBar, listed_bars, required_locking_bars

#: Upright, as it must stand.
UPRIGHT: dict[str, Any] = {"this_side_up": True, "allowed": ["LWH"]}
#: A 120 cm wooden crate of 300 kg, standing upright.
CRATE = box((120, 100, 120), 300, packaging={"type": "wooden_crate"}, orientation=UPRIGHT)


def box_body(heights: Sequence[float] | None = (95.0,), rails: bool = True,
             count: int = 4) -> dict[str, Any]:  # fmt: skip
    """The 720 cm truck as a box body with rails at ``heights`` and ``count`` bars on board."""
    data = copy.deepcopy(TRUCK)
    data.update({"body_type": "box", "openings": [{"wall": "rear", "width_cm": 245,
                                                   "height_cm": 260}]})  # fmt: skip
    equipment: dict[str, Any] = {"body_certification": "EN12642_L", "has_rails": rails,
                                 "locking_bar_count": count}  # fmt: skip
    if rails and heights:
        equipment["rail_heights_cm"] = list(heights)
    data["equipment"] = equipment
    return data


def bars_of(plan: LoadPlan) -> tuple[EquipmentItem, ...]:
    """The plan's locking bars."""
    return tuple(e for e in plan.equipment if e.kind is EquipmentKind.LOCKING_BAR)


def without(plan: LoadPlan, index: int) -> LoadPlan:
    """The plan with its ``index``-th locking bar taken off the list."""
    data = plan.model_dump(mode="json")
    bars = [i for i, e in enumerate(data["equipment"]) if e["kind"] == "locking_bar"]
    del data["equipment"][bars[index]]
    return LoadPlan.model_validate(data)


def check_against_the_validator(plan: LoadPlan) -> None:
    """The engine lists every bar the validator requires, and the validator accepts each."""
    required = required_locking_bars(plan, RULES).covered
    listed = {u for e in bars_of(plan) for u in e.unit_ids}
    assert required <= listed
    assert errors(plan) == []


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_crates_at_the_headboard_get_a_bar_the_validator_accepts() -> None:
    plan = build([{"article": CRATE, "quantity": 4}], box_body())
    assert bars_of(plan)
    assert all(e.reason.startswith("locking bar behind ") for e in bars_of(plan))
    assert "(AR-06, AR-03)" in bars_of(plan)[0].reason
    check_against_the_validator(plan)
    for index in range(len(bars_of(plan))):
        assert any("no locking bar listed behind" in e for e in errors(without(plan, index)))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.parametrize("count", [0, 3])
def test_without_rails_no_bar_whatever_is_on_board(count: int) -> None:
    plan = build([{"article": CRATE, "quantity": 4}], box_body(rails=False, count=count))
    assert bars_of(plan) == ()
    assert errors(plan) == []


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_row_below_the_lowest_rail_gets_no_bar() -> None:
    plan = build([{"article": CRATE, "quantity": 4}], box_body([240.0]))
    assert bars_of(plan) == ()
    assert errors(plan) == []


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_void_at_the_threshold_gets_no_bar_just_above_it_does() -> None:
    # One crate filling the body up to a 30 cm void (the dunnage band): no bar; 30.5 cm: a bar.
    at = build([{"article": box((690, 100, 120), 300, packaging={"type": "wooden_crate"},
                     orientation=UPRIGHT),
                 "quantity": 1}], box_body())  # fmt: skip
    above = build([{"article": box((689.5, 100, 120), 300, packaging={"type": "wooden_crate"},
                        orientation=UPRIGHT),
                    "quantity": 1}], box_body())  # fmt: skip
    assert bars_of(at) == ()
    assert [e.unit_ids for e in bars_of(above)] == [("L0/1",)]
    check_against_the_validator(at)
    check_against_the_validator(above)


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-05")
def test_a_row_a_strap_holds_still_gets_its_bar() -> None:
    # A top-over strap is not a rear stop (ADR-0084 section 3): the bar is still listed.
    tall = {**STRONG, "gross_mass_kg": 200,
            "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80, "height_cm": 200}},
            "orientation": {"this_side_up": True, "allowed": ["LWH"]}}  # fmt: skip
    plan = build([{"article": tall, "quantity": 2}], railed(box_body([95.0, 150.0])),
                 securing=MODE)  # fmt: skip
    assert plan.straps
    strapped = {s.credited_to for s in plan.straps}
    barred = {u for e in bars_of(plan) for u in e.unit_ids}
    assert strapped & barred
    check_against_the_validator(plan)


@pytest.mark.req("AR-06")
def test_bars_are_deterministic_and_derived_again_by_recompute_and_a_fill() -> None:
    first = build([{"article": CRATE, "quantity": 3}], box_body())
    again = build([{"article": CRATE, "quantity": 3}], box_body())
    assert first.to_json() == again.to_json()
    moved = recompute(first, first.load_list, RULES, COMPAT, ADR)
    assert bars_of(moved) == bars_of(first)
    check_against_the_validator(moved)
    item = LoadLine.model_validate({"id": "N", "quantity": 1, "article": CRATE})
    found = suggest_positions(first, item, RULES, COMPAT, ADR, limit=5)
    assert isinstance(found, tuple)
    assert found
    after = add_item(first, item, found[0], RULES, COMPAT, ADR)
    check_against_the_validator(after)


@st.composite
def railed_instances(draw: st.DrawFn) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Random general lines on the box body with rails at random declared heights (or none)."""
    lines = [{"article": draw(articles()), "quantity": draw(st.integers(1, 6))}
             for _ in range(draw(st.integers(1, 6)))]  # fmt: skip
    heights = draw(st.one_of(st.none(), st.lists(st.sampled_from([40.0, 95.0, 130.0, 200.0]),
                                                 min_size=1, max_size=3, unique=True)))  # fmt: skip
    return lines, box_body(sorted(heights) if heights else None)


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=railed_instances())
def test_random_plans_on_a_body_with_rails_list_every_required_bar(
        instance: tuple[list[dict[str, Any]], dict[str, Any]]) -> None:  # fmt: skip
    lines, vehicle = instance
    plan = build(lines, vehicle)
    check_against_the_validator(plan)
    if bars_of(plan):
        assert any("no locking bar listed behind" in e for e in errors(without(plan, 0)))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_reefer_with_rails_and_no_admissible_layout_builds_without_bars() -> None:
    # The side door runs the whole length: no bulkhead can stand, so no position is recorded.
    side = copy.deepcopy(TRUCK)
    side.update({"name": "Reefer", "body_type": "reefer", "atp_class": "FRC",
                 "body_temperature_min_c": -20, "body_temperature_max_c": 12,
                 "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260},
                              {"wall": "left", "width_cm": 720, "height_cm": 260}],
                 "equipment": {"has_rails": True, "locking_bar_count": 2}})  # fmt: skip
    side["multi_temperature"] = {
        "bulkheads": [{"label": "B1", "min_x_cm": 100, "max_x_cm": 600, "step_cm": 10,
                       "thickness_cm": 6, "rigid": True}],
        "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
                  {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
    }  # fmt: skip
    frozen = box((120, 80, 100), 150, ("food",), packaging={"type": "wooden_crate"},
                 orientation={"this_side_up": True})  # fmt: skip
    frozen["contents"].update({"temperature_min_c": -25, "temperature_max_c": -18})
    plan = build([{"article": frozen, "quantity": 2}], side)
    assert plan.bulkhead_positions_cm == ()
    assert bars_of(plan) == ()
    assert errors(plan) == []


@pytest.mark.req("AR-06")
@pytest.mark.req("FL-07")
def test_a_forbidden_zone_in_the_bars_slab_gives_no_bar() -> None:
    body = box_body()
    free = build([{"article": CRATE, "quantity": 2}], body)
    [bar] = bars_of(free)
    x_bar = max(free.placed_box(p).max_corner_cm[0] for p in free.placements)
    # A wheel arch right behind the row, up to the rail: the bar cannot be set there.
    body["zones"] = [
        {
            "label": "arch",
            "kind": "wheel_arch",
            "forbidden": True,
            "region": {
                "origin": {"x_cm": x_bar + 2, "y_cm": 0, "z_cm": 0},
                "size": {"length_cm": 40, "width_cm": 30, "height_cm": 110},
            },
        }
    ]
    blocked = build([{"article": CRATE, "quantity": 2}], body)
    assert bars_of(blocked) == ()
    assert errors(blocked) == []
    assert bar.unit_ids


@pytest.mark.req("AR-06")
@pytest.mark.req("OP-01")
def test_many_long_unit_names_stay_within_the_message_length() -> None:
    # 12 narrow crates of 60-character line ids side by side: the reason names five.
    small = box((40, 20, 30), 20, packaging={"type": "wooden_crate"}, orientation=UPRIGHT)
    lines = [{"id": f"{'x' * 57}{k:03d}", "article": small, "quantity": 1} for k in range(12)]
    plan = build(lines, box_body(heights=None))
    assert errors(plan) == []
    named = [e for e in bars_of(plan) if len(e.unit_ids) > 5]
    assert named
    assert all(" more at " in e.reason and len(e.reason) <= 1000 for e in named)


# --- after each stop (plan step P2.95, ADR-0084 section 9) -----------------------------------


#: A lower crate, so that a stop can leave rows of mixed heights and depths.
LOW = box((80, 100, 90), 200, packaging={"type": "wooden_crate"}, orientation=UPRIGHT)


def stopped(counts: list[int], heights: Sequence[float] | None = (95.0,),
            low: Sequence[int] = ()) -> LoadPlan:  # fmt: skip
    """Crates for stops S1, S2, ... (``counts[i]`` for stop ``i + 1``, and ``low[i]`` lower
    crates) in the box body."""
    lines = [{"article": CRATE, "quantity": n, "stop_id": f"S{i + 1}"}
             for i, n in enumerate(counts) if n]  # fmt: skip
    lines += [{"article": LOW, "quantity": n, "stop_id": f"S{i + 1}"}
              for i, n in enumerate(low) if n]  # fmt: skip
    return build(lines, box_body(None if heights is None else list(heights)),
                 stops=max(len(counts), len(low)))  # fmt: skip


def check_states_against_the_validator(plan: LoadPlan) -> None:
    """The plan passes, every listed bar can be set in its state, and none is listed twice
    while it is still in place."""
    assert errors(plan) == []
    readings = listed_bars(plan, RULES)
    assert all(isinstance(r.bar, LockingBar) for r in readings)
    seen: dict[tuple[str, ...], int] = {}
    for index, reading in enumerate(readings):
        assert isinstance(reading.bar, LockingBar)
        earlier = seen.get(reading.bar.unit_ids)
        if earlier is not None:
            assert readings[earlier].ended_at is not None
        seen[reading.bar.unit_ids] = index


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
def test_the_row_left_after_a_stop_gets_its_own_bar() -> None:
    plan = stopped([2, 2])
    stops = [e.stop_id for e in bars_of(plan)]
    assert stops[0] is None
    assert "S1" in stops
    [after] = [e for e in bars_of(plan) if e.stop_id == "S1"]
    assert after.reason.startswith("after unloading at stop S1: locking bar behind ")
    assert all(plan.unit(u).stop_id == "S2" for u in after.unit_ids)
    check_states_against_the_validator(plan)
    index = stops.index("S1")
    assert any(e.startswith("equipment: after stop S1: no locking bar listed behind")
               for e in errors(without(plan, index)))  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_the_bar_list_is_rejected_beyond_the_equipment_limit(monkeypatch: pytest.MonkeyPatch
                                                             ) -> None:  # fmt: skip
    import tlo_engine.bars as engine_bars

    monkeypatch.setattr(engine_bars, "MAX_EQUIPMENT", 1)
    with pytest.raises(engine_bars.EquipmentLimitError, match="more than 1 equipment items"):
        stopped([2, 2])


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_beyond_the_stop_state_limit_only_the_full_load_is_barred(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tlo_engine.bars as engine_bars

    monkeypatch.setattr(engine_bars, "MAX_STOP_STATE_UNITS", 0)
    plan = stopped([2, 2])
    assert bars_of(plan)
    assert all(e.stop_id is None for e in bars_of(plan))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(st.integers(0, 3), min_size=1, max_size=3).filter(any),
       st.lists(st.integers(0, 2), max_size=3),
       st.sampled_from([None, [95.0], [40.0, 110.0]]))  # fmt: skip
def test_every_rear_gap_after_each_stop_is_barred_as_the_validator_requires(
        counts: list[int], low: list[int], heights: list[float] | None) -> None:  # fmt: skip
    check_states_against_the_validator(stopped(counts, heights, low))
