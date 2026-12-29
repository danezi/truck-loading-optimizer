"""Tests for tlo_engine.fill (plan step P1.22; RP-01, RP-02, RP-03; ADR-0023).

Acceptance criteria: every suggested position passes the validator together with the existing
plan (property test); no placed unit moves when adding an item.
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, VAN, box, build, errors
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st
from test_construct import instances
from tlo_domain.load_list import LoadLine, LoadList
from tlo_domain.plan import LoadPlan, UnplacedReason, UnplacedUnit, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine.fill import (
    FILL_PARAMETER,
    ProposalKind,
    Suggestion,
    add_item,
    minimal_changes,
    pending_items,
    suggest_positions,
    what_fits,
)
from tlo_engine.hold import Hold

CRATE = {"type": "wooden_crate"}


def line(line_id: str, size: tuple[float, float, float], mass: float = 20, **extra: Any
         ) -> LoadLine:  # fmt: skip
    data = {"id": line_id, "article": box(size, mass, packaging=CRATE), "quantity": 1, **extra}
    return LoadLine.model_validate(data)


def hand_plan(units: list[tuple[dict[str, Any], tuple[float, float, float]]],
              vehicle: dict[str, Any] = VAN,
              unplaced: tuple[dict[str, Any], ...] = ()) -> LoadPlan:  # fmt: skip
    """Units at these positions (no rotation), plus optional units left out."""
    lines = [{"id": f"L{i}", "article": a} for i, (a, _) in enumerate(units)]
    lines += [{"id": f"U{i}", "article": a, "priority": "optional"} for i, a in enumerate(unplaced)]
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines}),
        "placements": [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                        "position": {"x_cm": x, "y_cm": y, "z_cm": z}}
                       for i, (_, (x, y, z)) in enumerate(units)],
        "unplaced": [{"unit_id": f"U{i}/1", "reason": "lower_priority"}
                     for i in range(len(unplaced))],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def suggestions(plan: LoadPlan, item: Any, limit: int = 5) -> tuple[Suggestion, ...]:
    result = suggest_positions(plan, item, RULES, COMPAT, ADR, limit=limit)
    assert not isinstance(result, UnplacedUnit), result
    return result


def same_units(before: LoadPlan, after: LoadPlan) -> None:
    """Every unit of ``before`` keeps its position, rotation and loading rank (RP-01)."""
    old = {p.unit_id: p for p in before.placements}
    new = {p.unit_id: p for p in after.placements}
    for unit_id, placement in old.items():
        assert new[unit_id] == placement


def codes(found: list[str]) -> set[str]:
    return {f.split(":")[0] for f in found}


# --- RP-01: suggestions ------------------------------------------------------------------------

MIXED = [{"article": box((120, 80, 100), 200, packaging=CRATE), "quantity": 6},
         {"article": box((60, 40, 40), 15, packaging=CRATE), "quantity": 10}]  # fmt: skip


@pytest.mark.req("RP-01")
def test_suggestions_are_ranked_checked_and_keep_every_placed_unit() -> None:
    plan = build(MIXED)
    extra = line("X", (80, 60, 50), 30)
    found = suggestions(plan, extra)
    assert [s.rank for s in found] == list(range(1, len(found) + 1))
    keys = [(s.hops, s.position[2]) for s in found]
    assert keys == sorted(keys)
    for suggestion in found[:3]:
        after = add_item(plan, extra, suggestion, RULES, COMPAT, ADR)
        same_units(plan, after)
        added = next(p for p in after.placements if p.unit_id == "X/1")
        assert added.loading_rank == len(plan.placements) + 1
        assert added.position.as_tuple() == suggestion.position
        assert codes(errors(after)) <= codes(errors(plan))
        assert {p.name: p.value for p in after.provenance.parameters}[FILL_PARAMETER] == "1"


@pytest.mark.req("RP-01")
def test_an_unplaced_unit_of_the_plan_can_be_loaded_afterwards() -> None:
    plan = hand_plan([(box((100, 100, 100), 50), (0, 0, 0))],
                     unplaced=(box((50, 50, 50), 10, packaging=CRATE),))  # fmt: skip
    assert pending_items(plan) == ("U0/1",)
    (best, *_) = suggestions(plan, "U0/1")
    after = add_item(plan, "U0/1", best, RULES, COMPAT, ADR)
    assert after.unplaced == ()
    same_units(plan, after)
    assert errors(after) == []


@pytest.mark.req("RP-01", "CA-06")
def test_an_item_that_fits_nowhere_gets_a_reason() -> None:
    plan = hand_plan([(box((400, 175, 190), 300, packaging=CRATE), (0, 0, 0))])
    no_space = suggest_positions(plan, line("X", (60, 60, 60)), RULES, COMPAT, ADR)
    assert isinstance(no_space, UnplacedUnit)
    assert no_space.reason is UnplacedReason.NO_SPACE
    too_big = suggest_positions(plan, line("Y", (500, 200, 200)), RULES, COMPAT, ADR)
    assert isinstance(too_big, UnplacedUnit)
    assert too_big.reason is UnplacedReason.DOES_NOT_FIT_VEHICLE


def test_items_are_checked_at_the_boundary() -> None:
    plan = hand_plan([(box((100, 100, 100), 50), (0, 0, 0))])
    with pytest.raises(ValueError, match="quantity 1"):
        suggest_positions(plan, line("X", (10, 10, 10), quantity=2), RULES, COMPAT, ADR)
    with pytest.raises(ValueError, match="already in the load list"):
        suggest_positions(plan, line("L0", (10, 10, 10)), RULES, COMPAT, ADR)
    with pytest.raises(ValueError, match="not an unplaced unit"):
        suggest_positions(plan, "L0/1", RULES, COMPAT, ADR)
    with pytest.raises(ValueError, match="limit"):
        suggest_positions(plan, line("X", (10, 10, 10)), RULES, COMPAT, ADR, limit=0)


def test_a_stale_suggestion_is_refused() -> None:
    plan = hand_plan([(box((100, 100, 100), 50), (0, 0, 0))])
    (best, *_) = suggestions(plan, line("X", (50, 50, 50)))
    inside = Suggestion(1, (10.0, 10.0, 0.0), best.rotation, best.size, 0)
    with pytest.raises(ValueError, match="refused"):
        add_item(plan, line("X", (50, 50, 50)), inside, RULES, COMPAT, ADR)


def test_without_axle_data_nothing_is_suggested() -> None:
    van = {**VAN, "supports": [{k: v for k, v in s.items() if k != "tare_load_kg"}
                               for s in VAN["supports"]]}  # fmt: skip
    plan = hand_plan([(box((100, 100, 100), 50), (0, 0, 0))], van)
    result = suggest_positions(plan, line("X", (50, 50, 50)), RULES, COMPAT, ADR)
    assert isinstance(result, UnplacedUnit)
    assert result.reason is UnplacedReason.MISSING_DATA
    missing = minimal_changes(plan, line("X", (50, 50, 50)), RULES, COMPAT, ADR)
    assert isinstance(missing, UnplacedUnit)
    assert missing.reason is UnplacedReason.MISSING_DATA
    with pytest.raises(ValueError, match="axle"):
        add_item(plan, line("X", (50, 50, 50)),
                 Suggestion(1, (200.0, 0.0, 0.0), Rotation.PL_PW_PH, (50.0, 50.0, 50.0), 0),
                 RULES, COMPAT, ADR)  # fmt: skip


extra_boxes = st.builds(
    lambda length, width, height, mass: line("EXTRA", (length, width, height), mass),
    st.integers(10, 150),
    st.integers(10, 120),
    st.integers(10, 120),
    st.integers(1, 300),
)


@pytest.mark.req("RP-01", "QL-02")
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), extra=extra_boxes)
def test_every_suggestion_passes_the_validator_with_the_plan(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    extra: LoadLine,
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, tractor=tractor)
    if stops:
        extra = extra.model_copy(update={"stop_id": "S1"})
    result = suggest_positions(plan, extra, RULES, COMPAT, ADR, limit=3)
    if isinstance(result, UnplacedUnit):
        return
    assume(errors(plan) == [])
    for suggestion in result:
        after = add_item(plan, extra, suggestion, RULES, COMPAT, ADR)
        same_units(plan, after)
        assert errors(after) == []


# --- RP-02: what still fits --------------------------------------------------------------------


@pytest.mark.req("RP-02")
def test_what_fits_answers_each_waiting_or_catalogue_item_on_its_own() -> None:
    plan = hand_plan([(box((300, 175, 190), 300, packaging=CRATE), (0, 0, 0))],
                     unplaced=(box((50, 50, 50), 10, packaging=CRATE),))  # fmt: skip
    catalogue = [line("small", (100, 100, 100), 40), line("large", (200, 175, 190), 40)]
    answers = what_fits(plan, [*pending_items(plan), *catalogue], RULES, COMPAT, ADR)
    assert [a.item for a in answers] == ["U0/1", "small", "large"]
    assert answers[0].suggestion is not None
    assert answers[1].suggestion is not None
    assert (answers[2].suggestion, answers[2].reason) == (None, UnplacedReason.NO_SPACE)


# --- RP-03: minimal changes --------------------------------------------------------------------


@pytest.mark.req("RP-03")
def test_moving_one_unit_makes_room_and_keeps_the_others_in_place() -> None:
    # A small box in the middle of the floor splits it: the long crate fits on neither side.
    plan = hand_plan([(box((50, 50, 50), 20, packaging=CRATE), (200, 0, 0))])
    long_crate = line("X", (300, 175, 100), 100)
    assert isinstance(suggest_positions(plan, long_crate, RULES, COMPAT, ADR), UnplacedUnit)
    result = minimal_changes(plan, long_crate, RULES, COMPAT, ADR)
    assert not isinstance(result, UnplacedUnit)
    (proposal,) = result
    assert proposal.kind is ProposalKind.MOVE_UNIT
    assert proposal.moved_units == ("L0/1",)
    after = proposal.plan
    assert {p.unit_id for p in after.placements} == {"L0/1", "X/1"}
    assert [p.unit_id for p in after.loading_sequence()] == ["X/1", "L0/1"]
    assert errors(after) == []


@pytest.mark.req("RP-03", "LI-05")
def test_an_item_too_long_for_the_van_can_travel_dismantled_or_in_a_larger_vehicle() -> None:
    plan = hand_plan([(box((100, 100, 100), 50, packaging=CRATE), (0, 0, 0))])
    parts = [{"article": box((150, 60, 20), 15, packaging=CRATE), "quantity": 4}]
    shelf = line("shelf", (500, 60, 80), 60, dismantled_parts=parts)
    truck = Vehicle.model_validate(TRUCK)
    proposals = minimal_changes(plan, shelf, RULES, COMPAT, ADR,
                                vehicles=[Vehicle.model_validate(VAN), truck])  # fmt: skip
    assert not isinstance(proposals, UnplacedUnit)
    assert [p.kind for p in proposals] == [ProposalKind.DISMANTLE, ProposalKind.LARGER_VEHICLE]
    dismantled, larger = proposals
    assert dismantled.plan.dismantled_lines == ("shelf",)
    assert sum(p.unit_id.startswith("shelf/") for p in dismantled.plan.placements) == 4
    same_units(plan, dismantled.plan)
    assert any(v.code is ViolationCode.DISMANTLING_NEEDED for v in dismantled.plan.violations)
    assert errors(dismantled.plan) == []
    assert larger.vehicle == "Truck"
    assert {p.unit_id for p in larger.plan.placements} == {"L0/1", "shelf/1"}
    assert errors(larger.plan) == []


@pytest.mark.req("RP-03")
def test_no_change_is_proposed_when_the_item_already_fits_or_nothing_helps() -> None:
    plan = hand_plan([(box((100, 100, 100), 50), (0, 0, 0))])
    assert minimal_changes(plan, line("X", (50, 50, 50)), RULES, COMPAT, ADR) == ()
    huge = line("H", (500, 300, 300))
    assert minimal_changes(plan, huge, RULES, COMPAT, ADR,
                           vehicles=[Vehicle.model_validate(TRUCK)]) == ()  # fmt: skip


@pytest.mark.req("RP-01", "AR-03")
def test_the_best_position_is_flush_against_the_unit_ahead() -> None:
    plan = hand_plan([(box((100, 175, 100), 50, packaging=CRATE), (0, 0, 0))])
    (best, *_) = suggestions(plan, line("X", (60, 60, 60)))
    assert best.position == (100.0, 0.0, 0.0)


@pytest.mark.req("RP-03")
def test_a_unit_boxed_in_behind_others_is_not_moved() -> None:
    # The small box at the headboard carries nothing but cannot be taken out: a full wall of
    # crates stands between it and the doors. Nothing else can move, so no proposal is made.
    wall = box((60, 175, 190), 100, packaging=CRATE)
    plan = hand_plan([(box((50, 50, 50), 20, packaging=CRATE), (100, 0, 0)), (wall, (200, 0, 0)),
                      (wall, (260, 0, 0)), (wall, (320, 0, 0))])  # fmt: skip
    assert minimal_changes(plan, line("X", (150, 175, 100), 50), RULES, COMPAT, ADR) == ()


def test_proposals_are_the_same_every_time() -> None:
    plan = hand_plan([(box((50, 50, 50), 20, packaging=CRATE), (200, 0, 0))])
    item = line("X", (300, 175, 100), 100)
    first = minimal_changes(plan, item, RULES, COMPAT, ADR)
    second = minimal_changes(plan, item, RULES, COMPAT, ADR)
    assert not isinstance(first, UnplacedUnit)
    assert not isinstance(second, UnplacedUnit)
    assert [p.plan.to_json() for p in first] == [p.plan.to_json() for p in second]


@pytest.mark.req("RP-03", "MA-05")
def test_moving_a_unit_keeps_every_loading_rank_unique(monkeypatch: pytest.MonkeyPatch) -> None:
    # The stacking checks key units by rank: a repeated rank would hide a carrier.
    original = Hold.reason

    def checked(self: Hold, unit: Any, rotation: Any, low: Any) -> Any:
        ranks = [p.rank for p in self.placed]
        assert len(set(ranks)) == len(ranks)
        assert len(ranks) + 1 not in ranks
        return original(self, unit, rotation, low)

    monkeypatch.setattr(Hold, "reason", checked)
    small = box((50, 50, 50), 20, packaging=CRATE)
    # Only the middle box blocks the crate, and it is not the last loaded: taking it out
    # leaves a gap in the ranks.
    plan = hand_plan([(small, (0, 0, 0)), (small, (200, 0, 0)), (small, (0, 125, 0))])
    upright = LoadLine.model_validate(
        {
            "id": "X",
            "article": box(
                (250, 150, 100), 100, packaging=CRATE, orientation={"this_side_up": True}
            ),
        }
    )
    result = minimal_changes(plan, upright, RULES, COMPAT, ADR)
    assert not isinstance(result, UnplacedUnit)
    assert result
    assert all(errors(p.plan) == [] for p in result)


big_items = st.builds(
    lambda length, width, height: line("BIG", (length, width, height), 80),
    st.integers(150, 400),
    st.integers(100, 240),
    st.integers(60, 200),
)


@pytest.mark.req("RP-03", "QL-02")
@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), extra=big_items)
def test_every_proposal_passes_the_validator(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    extra: LoadLine,
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, tractor=tractor)
    assume(errors(plan) == [])
    if stops:
        extra = extra.model_copy(update={"stop_id": "S1"})
    result = minimal_changes(plan, extra, RULES, COMPAT, ADR, move_trials=5)
    if isinstance(result, UnplacedUnit):
        return
    for proposal in result:
        assert errors(proposal.plan) == []


@pytest.mark.req("RP-01")
def test_a_pocket_behind_a_wall_is_never_suggested() -> None:
    # A full-height wall of crates leaves a pocket at the headboard that only a small item
    # could reach over the top; the large crate would have to pass through the wall.
    wall = box((60, 175, 150), 100, packaging=CRATE)
    plan = hand_plan([(wall, (150, 0, 0)), (wall, (210, 0, 0))])
    item = line("X", (150, 150, 100), 50)
    for suggestion in suggestions(plan, item):
        assert suggestion.position[0] >= 270
    inside = Suggestion(1, (0.0, 0.0, 0.0), Rotation.PL_PW_PH, (150.0, 150.0, 100.0), 0)
    with pytest.raises(ValueError, match="refused"):
        add_item(plan, item, inside, RULES, COMPAT, ADR)


@pytest.mark.req("RP-03", "LI-05")
def test_no_larger_vehicle_is_proposed_when_a_line_was_taken_apart_only_for_space() -> None:
    # The shelf fits the van assembled, but not beside the block: taking it apart was the
    # user's choice on a proposal, which a new plan would not repeat (ADR-0066).
    plan = hand_plan([(box((270, 175, 190), 50, packaging=CRATE), (0, 0, 0))])
    parts = [{"article": box((150, 40, 20), 15, packaging=CRATE), "quantity": 4}]
    shelf = line("shelf", (300, 60, 80), 60, dismantled_parts=parts)
    result = minimal_changes(plan, shelf, RULES, COMPAT, ADR)
    assert not isinstance(result, UnplacedUnit)
    assert result[0].kind is ProposalKind.DISMANTLE
    dismantled = result[0].plan
    another = line("bed", (500, 60, 80), 60)
    again = minimal_changes(dismantled, another, RULES, COMPAT, ADR,
                            vehicles=[Vehicle.model_validate(TRUCK)])  # fmt: skip
    assert not isinstance(again, UnplacedUnit)
    assert all(p.kind is not ProposalKind.LARGER_VEHICLE for p in again)
