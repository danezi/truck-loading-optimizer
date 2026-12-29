"""Tests for the engine's customer requirements (plan step P2.39, ADR-0065).

The engine only tries the rotations that give a required loading direction, reports
``loading_direction`` when none is left, keeps nothing on top of a unit the customer wants
accessible and keeps its way out free. Its own reading of a rotation (``meets_direction``)
must agree with the validator's matrix reading on every rotation (ADR-0004).
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, VAN, box, build, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import CustomerRequirements, LoadLine, LoadList
from tlo_domain.plan import LoadPlan, UnplacedReason, UnplacedUnit, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine import build_plan
from tlo_engine.fill import ProposalKind, add_item, minimal_changes, suggest_positions
from tlo_engine.fleet import FleetVehicle, split_load
from tlo_engine.geometry import meets_direction
from tlo_engine.recompute import recompute
from tlo_validator.cargo import check_cargo

ARTICLE = box((120, 80, 60), 40, orientation={"this_side_up": True})

#: Every consistent requirement with a loading direction.
WANTED = [
    CustomerRequirements.model_validate(data)
    for data in (
        *({"travel_axis": axis} for axis in ("L", "W")),
        *({"facing": {"face": face, "toward": toward}}
          for face in ("+L", "-L", "+W", "-W") for toward in ("rear", "front", "left", "right")),
    )
]  # fmt: skip


def _one_unit_plan(rotation: Rotation, wanted: CustomerRequirements) -> LoadPlan:
    lines = load_list([{"article": box((50, 50, 50)),
                        "customer_requirements": wanted.model_dump(mode="json")}])  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": TRUCK, "load_list": lines,
        "placements": [{"unit_id": "L0/1", "loading_rank": 1, "rotation": rotation.value,
                        "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0}}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


@pytest.mark.req("MA-08")
def test_the_engine_and_the_validator_read_every_rotation_alike() -> None:
    for rotation in Rotation:
        for wanted in WANTED:
            refused = any(v.code is ViolationCode.LOADING_DIRECTION
                          for v in check_cargo(_one_unit_plan(rotation, wanted), COMPAT, ADR,
                                               RULES))  # fmt: skip
            assert meets_direction(rotation, wanted) is not refused, (rotation, wanted)


@pytest.mark.req("MA-08")
def test_labels_to_the_rear_give_the_exact_signed_rotation() -> None:
    wanted = {"facing": {"face": "-W", "toward": "rear"}}
    plan = build([{"article": ARTICLE, "quantity": 12, "customer_requirements": wanted}])
    assert len(plan.placements) == 12
    assert errors(plan) == []
    # -W toward the rear: the own width lies along x, turned so that -W points to +x.
    assert {p.rotation.value for p in plan.placements} == {"-W+L+H"}


@pytest.mark.req("MA-08")
def test_a_travel_axis_fixes_the_footprint() -> None:
    plan = build([{"article": ARTICLE, "quantity": 12,
                   "customer_requirements": {"travel_axis": "W"}}])  # fmt: skip
    assert len(plan.placements) == 12
    assert errors(plan) == []
    assert all(p.rotation.value[1] == "W" for p in plan.placements)


@pytest.mark.req("MA-08")
def test_a_direction_no_allowed_orientation_gives_is_reported() -> None:
    article = box((120, 80, 100), 40, orientation={"this_side_up": True, "allowed": ["WLH"]})
    plan = build([{"article": article, "quantity": 2,
                   "customer_requirements": {"travel_axis": "L"}}])  # fmt: skip
    assert plan.placements == ()
    assert {u.reason for u in plan.unplaced} == {UnplacedReason.LOADING_DIRECTION}
    assert "MA-08" in (plan.unplaced[0].detail or "")


@pytest.mark.req("MA-08")
def test_an_accessible_unit_keeps_nothing_on_top_and_a_free_way_out() -> None:
    lines = [{"article": box((60, 40, 40), 30), "quantity": 20},
             {"article": box((60, 40, 40), 10), "quantity": 2,
              "customer_requirements": {"accessible": True}}]  # fmt: skip
    plan = build(lines, VAN)
    assert errors(plan) == []
    assert len(plan.placements) == 22
    # The validator's customer_access check (nothing above, a free way out) found nothing.
    assert {p.unit_id for p in plan.placements} >= {"L1/1", "L1/2"}


@st.composite
def requirement_lines(draw: st.DrawFn) -> list[dict[str, Any]]:
    lines = []
    for _ in range(draw(st.integers(1, 3))):
        size = (draw(st.sampled_from([60, 80, 120])), draw(st.sampled_from([40, 60, 80])),
                draw(st.sampled_from([40, 80])))  # fmt: skip
        wanted = draw(st.sampled_from([None, {"accessible": True}, {"travel_axis": "W"},
                                       {"facing": {"face": "+L", "toward": "left"}},
                                       {"facing": {"face": "-W", "toward": "rear"},
                                        "travel_axis": "W", "accessible": True}]))  # fmt: skip
        line: dict[str, Any] = {"article": box(size, 30), "quantity": draw(st.integers(1, 6))}
        if wanted is not None:
            line["customer_requirements"] = wanted
        lines.append(line)
    return lines


@pytest.mark.req("MA-08")
@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(requirement_lines())
def test_no_engine_plan_breaks_a_customer_requirement(lines: list[dict[str, Any]]) -> None:
    plan = build(lines, VAN)
    assert not [e for e in errors(plan)
                if e.startswith(("loading_direction", "customer_access"))]  # fmt: skip
    assert errors(plan) == []
    assert build(lines, VAN) == plan


# --- every engine path (code and domain review of P2.39) ------------------------------------

CRATE = {"type": "wooden_crate"}
CROSSWISE = box((120, 80, 60), 40, packaging=CRATE,
                orientation={"this_side_up": True, "allowed": ["WLH"]})  # fmt: skip


def _line(line_id: str, article: dict[str, Any], **extra: Any) -> LoadLine:
    return LoadLine.model_validate({"id": line_id, "article": article, **extra})


@pytest.mark.req("MA-08", "RP-01")
def test_a_suggestion_names_the_loading_direction_when_it_leaves_no_rotation() -> None:
    plan = build([{"article": box((60, 40, 40), 20, packaging=CRATE)}], VAN)
    found = suggest_positions(plan, _line("X", CROSSWISE, customer_requirements={
        "travel_axis": "L"}), RULES, COMPAT, ADR)  # fmt: skip
    assert isinstance(found, UnplacedUnit)
    assert found.reason is UnplacedReason.LOADING_DIRECTION


@pytest.mark.req("MA-08", "RP-01")
def test_an_item_never_goes_on_top_of_a_unit_the_customer_must_reach() -> None:
    floor = box((420, 175, 60), 100, packaging=CRATE)
    plan = build([{"article": floor, "customer_requirements": {"accessible": True}}], VAN)
    found = suggest_positions(plan, _line("X", box((50, 50, 50), 10, packaging=CRATE)),
                              RULES, COMPAT, ADR)  # fmt: skip
    assert isinstance(found, UnplacedUnit)
    # Near the doors the item is within reach and refused for the customer's access; deeper in,
    # over the crate, no loader reaches it (ADR-0068). The reason names the most frequent.
    assert found.reason is UnplacedReason.NO_WAY_IN


SHELF_PARTS = [{"article": box((150, 60, 20), 15, packaging=CRATE), "quantity": 4}]


@pytest.mark.req("MA-08", "LI-05", "RP-03")
def test_a_directed_line_is_never_proposed_dismantled() -> None:
    plan = build([{"article": box((100, 100, 100), 50, packaging=CRATE)}], VAN)
    plain = _line("shelf", box((500, 60, 80), 60, packaging=CRATE),
                  dismantled_parts=SHELF_PARTS)  # fmt: skip
    directed = plain.model_copy(
        update={"customer_requirements": CustomerRequirements.model_validate({"travel_axis": "L"})}
    )
    kinds = [p.kind for p in minimal_changes(plan, plain, RULES, COMPAT, ADR)]
    assert ProposalKind.DISMANTLE in kinds
    assert minimal_changes(plan, directed, RULES, COMPAT, ADR) == ()


@pytest.mark.req("MA-08", "LI-05", "CA-07")
def test_a_recomputed_line_that_gains_a_direction_travels_assembled() -> None:
    plan = build([{"article": box((100, 100, 100), 50, packaging=CRATE)}], VAN)
    shelf = _line("shelf", box((500, 60, 80), 60, packaging=CRATE), priority="optional",
                  dismantled_parts=SHELF_PARTS)  # fmt: skip
    (dismantled, *_) = minimal_changes(plan, shelf, RULES, COMPAT, ADR)
    assert dismantled.plan.dismantled_lines == ("shelf",)
    lines = [line if line.id != "shelf" else line.model_copy(update={
        "customer_requirements": CustomerRequirements.model_validate({"travel_axis": "L"})})
        for line in dismantled.plan.load_list.lines]  # fmt: skip
    changed = dismantled.plan.load_list.model_copy(update={"lines": tuple(lines)})
    after = recompute(dismantled.plan, changed, RULES, COMPAT, ADR)
    assert after.dismantled_lines == ()
    (left,) = [u for u in after.unplaced if u.unit_id == "shelf/1"]
    assert left.reason is UnplacedReason.DOES_NOT_FIT_VEHICLE
    assert errors(after) == []


@pytest.mark.req("MA-08", "OP-06")
def test_a_unit_too_large_only_in_the_required_direction_says_so() -> None:
    rail = box((400, 60, 60), 30, packaging=CRATE)
    plan = build([{"article": rail, "customer_requirements": {"travel_axis": "W"}}], VAN)
    (left,) = plan.unplaced
    assert left.reason is UnplacedReason.DOES_NOT_FIT_VEHICLE
    assert "loading direction the customer requires (MA-08)" in (left.detail or "")
    assert len(build([{"article": rail}], VAN).placements) == 1


@pytest.mark.req("MA-08")
def test_the_currency_survives_every_rebuilt_list() -> None:
    lines = [{"id": "a", "article": box((60, 40, 40), 20, packaging=CRATE), "quantity": 3,
              "value": 10.0}]  # fmt: skip
    source = LoadList.model_validate({"name": "l", "lines": lines, "currency": "EUR"})
    plan = build_plan(source, Vehicle.model_validate(VAN), RULES, COMPAT, ADR, seed=1)
    extra = _line("X", box((50, 50, 50), 10, packaging=CRATE))
    found = suggest_positions(plan, extra, RULES, COMPAT, ADR)
    assert not isinstance(found, UnplacedUnit)
    assert add_item(plan, extra, found[0], RULES, COMPAT, ADR).load_list.currency == "EUR"
    split = split_load(source, [FleetVehicle("v", Vehicle.model_validate(VAN))], RULES, COMPAT,
                       ADR, seed=1)  # fmt: skip
    assert {load.plan.load_list.currency for load in split.loads} == {"EUR"}
