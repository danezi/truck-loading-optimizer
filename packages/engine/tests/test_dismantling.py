"""Tests for objects taken apart by the engine (plan step P2.40, LI-05, ADR-0066).

``build_plan(..., dismantle=True)`` takes apart a line only when its assembled form can never
be loaded in the vehicle and every part can, never a directed line (MA-08) nor one whose
parts are lighter or less strict than the object (DM-03). Every object travels with all its
parts or none; the validator's ``partial_object`` warning is the independent check.
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, VAN, box, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import LoadLine, LoadList, OpeningSide
from tlo_domain.plan import LoadPlan, UnplacedReason, ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, build_plan
from tlo_engine.fill import ProposalKind, minimal_changes
from tlo_engine.geometry import static_fit
from tlo_engine.recompute import recompute
from tlo_validator.objects import check_objects

REAR = (OpeningSide.REAR,)

CRATE = {"type": "wooden_crate"}
UPRIGHT = {"this_side_up": True}
PARTS = [{"article": box((150, 60, 20), 15, packaging=CRATE), "quantity": 4}]


def shelf(length: float = 500, parts: list[dict[str, Any]] | None = None, **extra: Any
          ) -> dict[str, Any]:  # fmt: skip
    return {"article": box((length, 60, 80), 60, packaging=CRATE),
            "dismantled_parts": PARTS if parts is None else parts, **extra}  # fmt: skip


def plan_of(lines: list[dict[str, Any]], vehicle: dict[str, Any] = VAN, dismantle: bool = True,
            seed: int = 1) -> LoadPlan:  # fmt: skip
    return build_plan(load_list(lines), Vehicle.model_validate(vehicle), RULES, COMPAT, ADR,
                      seed=seed, dismantle=dismantle)  # fmt: skip


def notices(plan: LoadPlan) -> list[str]:
    return [v.message for v in plan.violations if v.code is ViolationCode.DISMANTLING_NEEDED]


@pytest.mark.req("LI-05")
def test_an_object_too_long_for_the_van_travels_taken_apart_and_the_plan_says_so() -> None:
    plan = plan_of([shelf(), {"article": box((60, 40, 40), 20, packaging=CRATE), "quantity": 5}])
    assert plan.dismantled_lines == ("L0",)
    assert notices(plan) == ["line L0 must be dismantled to be loaded: assembled, it is larger "
                             "than the cargo space in every allowed orientation"]  # fmt: skip
    assert sum(p.unit_id.startswith("L0/1/") for p in plan.placements) == 4
    assert errors(plan) == []
    assert check_objects(plan, COMPAT) == []


@pytest.mark.req("LI-05")
def test_an_object_that_fits_assembled_is_never_taken_apart() -> None:
    fits = plan_of([shelf(420)])
    assert fits.dismantled_lines == ()
    assert [p.unit_id for p in fits.placements] == ["L0/1"]
    assert plan_of([shelf(420.1)]).dismantled_lines == ("L0",)


@pytest.mark.req("LI-05", "LO-04")
def test_an_object_that_passes_no_door_is_taken_apart() -> None:
    low_door = {**VAN, "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 120}]}
    wardrobe = {"article": box((100, 60, 180), 60, packaging=CRATE, orientation=UPRIGHT),
                "dismantled_parts": [{"article": box((180, 60, 10), 15, packaging=CRATE),
                                      "quantity": 4}]}  # fmt: skip
    plan = plan_of([wardrobe], low_door)
    assert plan.dismantled_lines == ("L0",)
    assert "passes no opening" in notices(plan)[0]
    assert errors(plan) == []


@pytest.mark.req("LI-05", "MA-08", "DM-03")
@pytest.mark.parametrize(("line", "taken_apart"), [
    (shelf(customer_requirements={"travel_axis": "L"}), False),  # directed (MA-08)
    (shelf(parts=[{"article": box((150, 60, 20), 5, packaging=CRATE), "quantity": 4}]),
     False),  # parts lighter than the object
    (shelf(parts=[{"article": box((450, 60, 20), 15, packaging=CRATE), "quantity": 4}]),
     False),  # a part too long itself
    (shelf(parts=[{"article": box((150, 60, 20), 15, packaging=CRATE,
                                  contents={"fragility": "high", "categories": ["general"]}),
                   "quantity": 4}]), True),  # stricter parts are fine
])  # fmt: skip
def test_an_object_stays_whole_when_taking_it_apart_would_hide_a_rule(
        line: dict[str, Any], taken_apart: bool) -> None:  # fmt: skip
    plan = plan_of([line])
    assert plan.dismantled_lines == (("L0",) if taken_apart else ())
    if not taken_apart:
        assert [u.reason for u in plan.unplaced] == [UnplacedReason.DOES_NOT_FIT_VEHICLE]


@pytest.mark.req("LI-05", "DM-03", "TE-01")
def test_parts_that_drop_a_temperature_range_keep_the_object_whole() -> None:
    cold = box((500, 60, 80), 60, packaging=CRATE,
               contents={"fragility": "low", "categories": ["general"],
                         "temperature_min_c": 2, "temperature_max_c": 8})  # fmt: skip
    assert plan_of([{"article": cold, "dismantled_parts": PARTS}]).dismantled_lines == ()


@pytest.mark.req("LI-05")
def test_an_object_travels_with_all_its_parts_or_none() -> None:
    big = [{"article": box((400, 170, 90), 60, packaging=CRATE), "quantity": 2}]
    plan = plan_of([shelf(500, parts=big, quantity=2)])
    assert plan.dismantled_lines == ("L0",)
    placed = {p.unit_id for p in plan.placements}
    assert placed in ({"L0/1/1/1", "L0/1/1/2"}, set())
    assert check_objects(plan, COMPAT) == []
    left = [u for u in plan.unplaced if u.unit_id.startswith("L0/2/")]
    assert len(left) == 2
    assert errors(plan) == []


@pytest.mark.req("LI-05")
def test_without_the_flag_nothing_is_taken_apart() -> None:
    plan = plan_of([shelf()], dismantle=False)
    assert plan.dismantled_lines == ()
    assert notices(plan) == []


@pytest.mark.req("LI-05", "CA-07")
def test_a_line_added_on_recompute_is_taken_apart_when_it_needs_it() -> None:
    small = {"article": box((60, 40, 40), 20, packaging=CRATE), "quantity": 3}
    first = plan_of([small])
    changed = LoadList.model_validate({"name": "l", "lines": [
        {"id": "L0", **small}, {"id": "S", **shelf()}]})  # fmt: skip
    after = recompute(first, changed, RULES, COMPAT, ADR)
    assert after.dismantled_lines == ("S",)
    assert any("line S must be dismantled" in m for m in notices(after))
    assert errors(after) == []


@st.composite
def object_lists(draw: st.DrawFn) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for _ in range(draw(st.integers(1, 3))):
        length = draw(st.sampled_from([300, 419.9, 420.1, 500, 700]))
        part = (draw(st.sampled_from([120, 200, 430])), 60, draw(st.sampled_from([20, 60])))
        parts = [{"article": box(part, 20, packaging=CRATE), "quantity": draw(st.integers(1, 4))}]
        lines.append(shelf(length, parts=parts, quantity=draw(st.integers(1, 2))))
    return lines


@pytest.mark.req("LI-05")
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(object_lists())
def test_objects_are_taken_apart_only_when_needed_and_never_split(
        lines: list[dict[str, Any]]) -> None:  # fmt: skip
    plan = plan_of(lines)
    vehicle = plan.vehicle
    for line in plan.load_list.lines:
        if line.id in plan.dismantled_lines:
            assert static_fit(line.article, vehicle, COMPAT, None, REAR) is not None
            assert all(static_fit(p.article, vehicle, COMPAT, None, REAR) is None
                       for p in line.dismantled_parts or ())  # fmt: skip
            assert any(line.id in v.line_ids for v in plan.violations
                       if v.code is ViolationCode.DISMANTLING_NEEDED)  # fmt: skip
    assert check_objects(plan, COMPAT) == []
    assert errors(plan) == []
    assert plan_of(lines) == plan


# --- review of P2.40: safety of every path, reproducibility ---------------------------------


def _parts_of(mass_each: float, **extra: Any) -> list[dict[str, Any]]:
    return [{"article": box((150, 60, 20), mass_each, packaging=CRATE, **extra), "quantity": 4}]


@pytest.mark.req("LI-05", "SA-05")
@pytest.mark.parametrize(("each_kg", "taken_apart"), [(14.7, True), (14.6975, False)])
def test_parts_may_weigh_at_most_the_tolerance_less_than_the_object(
        each_kg: float, taken_apart: bool) -> None:  # fmt: skip
    # 60 kg object: max(1 kg, 2 %) = 1.2 kg; four parts of 14.7 kg weigh 58.8 kg.
    plan = plan_of([shelf(parts=_parts_of(each_kg))])
    assert (plan.dismantled_lines == ("L0",)) is taken_apart


@pytest.mark.req("LI-05", "DM-03")
def test_an_upright_rule_from_the_contents_must_stay_on_the_parts() -> None:
    upright = {"this_side_up": True, "source": "compressor inside"}
    whole = box((500, 60, 80), 60, packaging=CRATE, handling_overrides=upright)
    plan = plan_of([{"article": whole, "dismantled_parts": PARTS}])
    assert plan.dismantled_lines == ()


@pytest.mark.req("LI-05")
def test_an_incomplete_object_is_left_out_whole_with_the_reason_of_its_missing_part() -> None:
    # 400 cm long: the loader stands on the floor at the doors to set a part on top (ADR-0068);
    # 155 cm wide, so two people find a lane of 155 + 15 cm in the 175 cm van.
    floor = {"article": box((400, 175, 100), 300, packaging=CRATE), "priority": "mandatory"}
    big = [{"article": box((400, 155, 90), 30, packaging=CRATE), "quantity": 2}]
    plan = plan_of([floor, shelf(500, parts=big, priority="optional")])
    assert plan.dismantled_lines == ("L1",)
    assert [p.unit_id for p in plan.placements] == ["L0/1"]
    left = {u.unit_id: u for u in plan.unplaced}
    assert set(left) == {"L1/1/1/1", "L1/1/1/2"}
    assert all("object L1/1 incomplete" in (u.detail or "") for u in left.values())
    assert len({u.reason for u in left.values()}) == 1
    parameters = {p.name: p.value for p in plan.provenance.parameters}
    assert parameters["dismantle_rounds"] == "2"
    assert "none of its parts is loaded" in notices(plan)[0]
    assert errors(plan) == []


@pytest.mark.req("LI-05", "OP-05")
def test_the_recorded_work_rebuilds_a_plan_with_rounds_without_the_clock() -> None:
    floor = {"article": box((420, 175, 100), 300, packaging=CRATE), "priority": "mandatory"}
    big = [{"article": box((400, 170, 90), 30, packaging=CRATE), "quantity": 2}]
    lines = load_list([floor, shelf(500, parts=big, priority="optional"),
                       {"article": box((60, 40, 40), 10, packaging=CRATE), "quantity": 6,
                        "priority": "optional"}])  # fmt: skip
    ticks = iter(range(10_000))
    timed = build_plan(lines, Vehicle.model_validate(VAN), RULES, COMPAT, ADR, seed=3,
                       dismantle=True, clock=lambda: float(next(ticks)),
                       parameters=EngineParameters(starts=4, iterations=200,
                                                   time_budget_s=30.0))  # fmt: skip
    ran = {p.name: p.value for p in timed.provenance.parameters}
    again = build_plan(lines, Vehicle.model_validate(VAN), RULES, COMPAT, ADR, seed=3,
                       dismantle=True,
                       parameters=EngineParameters(
                           starts=int(ran["starts_run"]),
                           iterations=int(ran["iterations_run"])))  # fmt: skip
    assert again.placements == timed.placements
    assert again.unplaced == timed.unplaced


@pytest.mark.req("LI-05", "CA-07", "DM-03")
def test_recompute_takes_a_line_out_of_parts_when_its_parts_became_unsafe() -> None:
    plan = plan_of([shelf()])
    assert plan.dismantled_lines == ("L0",)
    light = LoadList.model_validate({"name": "l", "lines": [
        {"id": "L0", **shelf(parts=_parts_of(5))}]})  # fmt: skip
    after = recompute(plan, light, RULES, COMPAT, ADR)
    assert after.dismantled_lines == ()
    assert notices(after) == []
    whole = LoadList.model_validate({"name": "l", "lines": [
        {"id": "L0", "article": box((500, 60, 80), 60, packaging=CRATE)}]})  # fmt: skip
    assert recompute(plan, whole, RULES, COMPAT, ADR).dismantled_lines == ()


@pytest.mark.req("LI-05", "RP-03", "DM-03")
def test_no_proposal_takes_apart_an_object_whose_parts_are_unsafe() -> None:
    plan = plan_of([{"article": box((100, 100, 100), 50, packaging=CRATE)}])
    light = LoadLine.model_validate({"id": "X", **shelf(parts=_parts_of(5))})
    assert minimal_changes(plan, light, RULES, COMPAT, ADR) == ()


@pytest.mark.req("LI-05", "RP-03")
def test_a_plan_with_an_object_taken_apart_still_gets_a_larger_vehicle_proposal() -> None:
    plan = plan_of([shelf(), {"article": box((400, 170, 100), 100, packaging=CRATE)}])
    assert plan.dismantled_lines == ("L0",)
    item = LoadLine.model_validate({"id": "X", "article": box((300, 170, 150), 50,
                                                              packaging=CRATE)})  # fmt: skip
    proposals = minimal_changes(plan, item, RULES, COMPAT, ADR,
                                vehicles=[Vehicle.model_validate(TRUCK)])  # fmt: skip
    assert [p.kind for p in proposals] == [ProposalKind.LARGER_VEHICLE]
    larger = proposals[0].plan
    # The truck carries the shelf assembled: nobody has to take it apart.
    assert larger.dismantled_lines == ()
    assert errors(larger) == []
