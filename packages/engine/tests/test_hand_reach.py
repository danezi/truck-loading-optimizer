"""Tests for the engine's hand-reach model and loading sequence (plan step P2.74, ADR-0068).

A unit carried by hand reaches its place through a rear opening only from a free lane, within
the loader's reach and a bounded sideways shift; forks reach a declared or assumed distance from
a side wall. The validator implements the same rules on its own (ADR-0004): every plan the
engine returns must pass it.
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import RULES, SIDE_DOOR_VAN, TRUCK, VAN, box, build, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.plan import Severity, ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine.geometry import TOLERANCE_CM, Placed
from tlo_engine.hold import Hold
from tlo_engine.openings import reach_notices
from tlo_engine.reach import (
    DEFAULT_FORK_SIDE_REACH_CM,
    SHIFT_CM,
    Box,
    lane_width_cm,
    reach_allowance_cm,
    rear_way_free,
)

BODY = (420.0, 175.0, 190.0)
DOOR = [(0.0, 175.0)]


def unit(x: float, y: float, size: tuple[float, float, float], z: float = 0.0) -> Box:
    return (x, y, z), (x + size[0], y + size[1], z + size[2])


@pytest.mark.req("ST-03")
@pytest.mark.parametrize(
    ("depth", "bottom", "hands", "team", "expected"),
    [
        (60.0, 0.0, 30.0, False, 60.0),  # pushed on the floor: 60 cm to the near face
        (60.0, 0.0, 30.0, True, 60.0),  # a team pushes too
        (40.0, 40.0, 60.0, False, 20.0),  # held: 40 cm to the centre
        (100.0, 40.0, 60.0, False, 0.0),  # never below zero
        (40.0, 40.0, 60.0, True, 0.0),  # a team never holds a unit at reach
        (40.0, 120.0, 140.0, False, 10.0),  # above the shoulder: 30 cm to the centre
        (40.0, 120.0, 140.0, True, 0.0),  # a team, even above the shoulder
    ],
)
def test_the_reach_allowance_follows_the_posture(
    depth: float, bottom: float, hands: float, team: bool, expected: float
) -> None:
    assert reach_allowance_cm(depth, bottom, hands, 130.0, team=team) == expected


@pytest.mark.req("ST-03")
def test_the_lane_is_wide_enough_to_walk_and_hold_the_unit() -> None:
    assert lane_width_cm(30.0, team=False) == 60.0 + TOLERANCE_CM
    assert lane_width_cm(80.0, team=False) == 95.0 + TOLERANCE_CM
    assert lane_width_cm(80.0, team=True) == 120.0 + TOLERANCE_CM
    assert lane_width_cm(170.0, team=True) == 185.0 + TOLERANCE_CM


@pytest.mark.req("ST-03")
@given(width=st.floats(1, 300))
def test_a_team_never_gets_a_narrower_lane_than_one_loader(width: float) -> None:
    assert lane_width_cm(width, team=True) >= lane_width_cm(width, team=False)


@pytest.mark.req("ST-03")
def test_a_raised_ergonomic_threshold_does_not_lengthen_the_reach() -> None:
    # A client may raise the placing height of ADR-0060 up to 175 cm: not a person's shoulder.
    assert reach_allowance_cm(40.0, 120.0, 140.0, 175.0) == 10.0


@pytest.mark.req("ST-03", "LI-04")
def test_a_shift_beside_the_last_stretch_of_the_unit_is_checked() -> None:
    # Domain review counter-example: the unit U on a support, a neighbour E beside its place
    # and a unit C behind it. The band to the standing line (20 cm) is empty, but while U
    # travels its own 40 cm depth it must clear both C and E: no rigid path without a lift.
    body = (400.0, 240.0, 200.0)
    target = unit(0, 50, (40, 40, 40), 40)
    neighbour = unit(0, 90, (40, 30, 80))
    behind = unit(60, 50, (140, 20, 80))
    lane = lane_width_cm(40.0, team=False)
    standing = 40.0 + reach_allowance_cm(40.0, 40.0, 60.0, 130.0)
    assert standing == 60.0
    assert not rear_way_free(target, [neighbour, behind], body, [(0.0, 240.0)], standing, lane)
    assert rear_way_free(target, [neighbour], body, [(0.0, 240.0)], standing, lane)


@pytest.mark.req("ST-03", "AD-04")
@pytest.mark.parametrize(("gap", "free"), [(59.0, False), (61.0, True)])
def test_a_lane_narrower_than_60_cm_closes_the_way(gap: float, free: bool) -> None:
    # The unit at the front wall, behind it a wall of units with one gap at the left.
    target = unit(0, 0, (40, 40, 40))
    wall = [unit(200, gap, (40, 175 - gap, 190))]
    lane = lane_width_cm(40.0, team=False)
    assert rear_way_free(target, wall, BODY, DOOR, 40.0 + 60.0, lane) is free


@pytest.mark.req("ST-03")
@pytest.mark.parametrize(("offset", "free"), [(SHIFT_CM - 1, True), (SHIFT_CM + 1, False)])
def test_the_unit_is_shifted_sideways_by_at_most_25_cm(offset: float, free: bool) -> None:
    # The lane is the free strip y in [0, 61] behind a wall; the unit stands beyond it by
    # ``offset``, so the loader must shift it that far from the lane's edge.
    lane = lane_width_cm(40.0, team=False)
    width = 40.0
    y = lane - width + offset
    target = unit(0, y, (40, width, 40))
    wall = [unit(200, 61, (40, 114, 190))]
    assert rear_way_free(target, wall, BODY, DOOR, 100.0, lane) is free


@pytest.mark.req("ST-03")
def test_a_unit_in_front_of_the_target_at_its_height_closes_the_way() -> None:
    target = unit(0, 60, (40, 40, 40))
    blocker = unit(60, 60, (40, 40, 40))  # in the band between the standing line and the unit
    lane = lane_width_cm(40.0, team=False)
    assert rear_way_free(target, [], BODY, DOOR, 100.0, lane)
    assert not rear_way_free(target, [blocker], BODY, DOOR, 100.0, lane)


@pytest.mark.req("ST-03")
def test_a_low_unit_in_the_lane_is_not_lifted_over() -> None:
    # Lift over is deferred (ADR-0068): the lane is free from floor to roof.
    target = unit(0, 0, (40, 175, 40))
    low = unit(300, 0, (40, 175, 10))
    lane = lane_width_cm(40.0, team=False)
    assert not rear_way_free(target, [low], BODY, DOOR, 100.0, lane)


boxes = st.builds(
    lambda x, y, z, dx, dy, dz: unit(x, y, (dx, dy, dz), z),
    st.integers(0, 380),
    st.integers(0, 150),
    st.integers(0, 150),
    st.integers(10, 120),
    st.integers(10, 120),
    st.integers(10, 120),
)


@pytest.mark.req("ST-03", "AD-04")
@given(target=boxes, others=st.lists(boxes, max_size=5), extra=boxes,
       reach=st.sampled_from([0.0, 20.0, 60.0]))  # fmt: skip
@settings(max_examples=300, deadline=None)
def test_one_more_obstacle_never_opens_a_way(
    target: Box, others: list[Box], extra: Box, reach: float
) -> None:
    lane = lane_width_cm(target[1][1] - target[0][1], team=False)
    standing = target[1][0] + reach
    with_extra = rear_way_free(target, [*others, extra], BODY, DOOR, standing, lane)
    assert not with_extra or rear_way_free(target, others, BODY, DOOR, standing, lane)


def mirror(b: Box) -> Box:
    (x0, y0, z0), (x1, y1, z1) = b
    return (x0, BODY[1] - y1, z0), (x1, BODY[1] - y0, z1)


@pytest.mark.req("ST-03")
@given(target=boxes, others=st.lists(boxes, max_size=5))
@settings(max_examples=300, deadline=None)
def test_the_way_is_the_same_in_the_mirrored_van(target: Box, others: list[Box]) -> None:
    lane = lane_width_cm(target[1][1] - target[0][1], team=False)
    standing = target[1][0] + 60.0
    straight = rear_way_free(target, others, BODY, DOOR, standing, lane)
    mirrored = rear_way_free(mirror(target), [mirror(o) for o in others], BODY, DOOR,
                             standing, lane)  # fmt: skip
    assert straight is mirrored


#: A van with its rear doors and a full-length left side door.
SIDE_VAN: dict[str, Any] = {
    **VAN, "name": "Side van",
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190},
                 {"wall": "left", "width_cm": 420, "height_cm": 190}],
}  # fmt: skip


@pytest.mark.req("ST-05", "DM-03")
def test_a_side_opening_at_loading_says_which_reaches_are_assumed() -> None:
    vehicle = Vehicle.model_validate(SIDE_VAN)
    line = [{"article": box((40, 40, 40))}]
    undeclared = reach_notices(load_list(line, openings=("rear", "left")), vehicle)
    assert [v.code for v in undeclared] == [ViolationCode.REACH_ASSUMED] * 2
    assert all(v.severity is Severity.WARNING for v in undeclared)
    assert f"{DEFAULT_FORK_SIDE_REACH_CM:g} cm" in undeclared[0].message
    declared = reach_notices(load_list(line, openings=("rear", "left"), fork_reach=180), vehicle)
    assert len(declared) == 1
    assert "60 cm" in declared[0].message
    assert reach_notices(load_list(line, openings=("rear",)), vehicle) == []
    assert reach_notices(load_list(line, openings=("rear", "right")), vehicle) == []


@pytest.mark.req("ST-05")
def test_the_plan_carries_the_reach_notices() -> None:
    plan = build([{"article": box((40, 40, 40))}], SIDE_VAN, openings=("rear", "left"))
    assert ViolationCode.REACH_ASSUMED in {v.code for v in plan.violations}
    assert errors(plan) == []


CRATE = {"packaging": {"type": "wooden_crate"}, "orientation": {"this_side_up": True}}

#: Only the left side open: every unit comes in from there.
LEFT_ONLY: dict[str, Any] = {
    **TRUCK, "name": "Left only",
    "openings": [{"wall": "left", "width_cm": 720, "height_cm": 260}],
}  # fmt: skip


@pytest.mark.req("ST-05")
@pytest.mark.parametrize(("reach", "far_cm"), [(None, 120.0), (200.0, 200.0)])
def test_forks_set_units_no_farther_than_their_reach(reach: float | None, far_cm: float) -> None:
    plan = build([{"article": box((80, 80, 80), 300, **CRATE), "quantity": 12}], LEFT_ONLY,
                 openings=("left",), fork_reach=reach)  # fmt: skip
    assert plan.placements
    assert errors(plan) == []
    for p in plan.placements:
        b = plan.placed_box(p)
        assert b.origin.y_cm + b.size.width_cm <= far_cm + TOLERANCE_CM


@pytest.mark.req("ST-03", "ST-05")
def test_hand_units_through_a_side_door_stay_within_reach_of_the_wall() -> None:
    plan = build([{"article": box((40, 40, 40)), "quantity": 20}], SIDE_DOOR_VAN,
                 openings=("right",))  # fmt: skip
    assert plan.placements
    assert errors(plan) == []
    for p in plan.placements:
        b = plan.placed_box(p)
        # The near face within 60 cm pushed on the floor, 40 - 20 = 20 cm held above it.
        reach = 60.0 if b.origin.z_cm <= TOLERANCE_CM else 20.0
        assert 175 - (b.origin.y_cm + b.size.width_cm) <= reach + TOLERANCE_CM


sizes = st.tuples(st.integers(20, 90), st.integers(20, 90), st.integers(15, 80))

#: Vehicles and the openings declared for them: rear only, a side door by hand, forks from
#: the side of a curtainsider.
LAYOUTS: list[tuple[dict[str, Any], tuple[str, ...] | None]] = [
    (VAN, None), (SIDE_VAN, ("rear", "left")), (SIDE_DOOR_VAN, ("right",)),
    (TRUCK, ("rear", "left")),
]  # fmt: skip


@pytest.mark.req("ST-03", "ST-04", "ST-05", "LI-04", "RP-01")
@given(lines=st.lists(st.tuples(sizes, st.integers(1, 80), st.integers(1, 4)), min_size=1,
                      max_size=4), seed=st.integers(0, 3), layout=st.sampled_from(LAYOUTS),
       stops=st.integers(0, 2), fork_reach=st.sampled_from([None, 180.0]))  # fmt: skip
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_every_plan_with_hand_units_passes_the_validator(
    lines: list[tuple[tuple[int, int, int], int, int]], seed: int,
    layout: tuple[dict[str, Any], tuple[str, ...] | None], stops: int, fork_reach: float | None,
) -> None:  # fmt: skip
    # The validator's lane model is the independent check of the engine's (ADR-0004): the
    # loading sequence the engine builds by insertion must give every unit a free way, by hand
    # (one loader or a team: masses across the 25 kg reference) or by forks, and keep the
    # delivery order of the stops.
    vehicle, openings = layout
    entries = []
    for i, (size, mass, quantity) in enumerate(lines):
        entry: dict[str, Any] = {"article": box(size, mass), "quantity": quantity}
        if stops:
            entry["stop_id"] = f"S{i % stops + 1}"
        entries.append(entry)
    plan = build(entries, vehicle, stops=stops, seed=seed, openings=openings,
                 fork_reach=fork_reach)  # fmt: skip
    assert errors(plan) == []
    ranks = sorted(p.loading_rank for p in plan.placements)
    assert ranks == list(range(1, len(ranks) + 1))


@pytest.mark.req("ST-03", "RP-01")
def test_a_unit_is_inserted_before_units_already_on_board(monkeypatch: pytest.MonkeyPatch) -> None:
    # Small cartons built after the large ones go into gaps near the front: they are loaded
    # before the large ones behind them, and every unit keeps its way (ADR-0068 section 4).
    found: list[tuple[str, int | None, int]] = []
    original = Hold._insertion

    def spy(self: Hold, c: Placed) -> int | None:
        position = original(self, c)
        found.append((c.unit_id, position, len(self.placed)))
        return position

    monkeypatch.setattr(Hold, "_insertion", spy)
    lines = [{"article": box((60, 60, 60)), "quantity": 10},
             {"article": box((30, 30, 30)), "quantity": 10}]  # fmt: skip
    plan = build(lines, VAN, openings=None)
    inserted = [unit_id for unit_id, position, count in found
                if position is not None and position < count]  # fmt: skip
    assert inserted
    assert errors(plan) == []
    rank = {p.unit_id: p.loading_rank for p in plan.placements}
    assert sorted(rank.values()) == list(range(1, len(rank) + 1))
    # An inserted carton is loaded before at least one large carton built before it.
    assert any(rank[u] < max(r for k, r in rank.items() if k.startswith("L0/")) for u in inserted)


@pytest.mark.req("TE-02", "RP-01")
def test_movable_bulkheads_keep_the_order_of_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    # A bulkhead is set between two ranks: no unit is inserted across it (ADR-0068 section 4).
    from test_bulkheads import reefer

    calls: list[str] = []
    original = Hold._insertion

    def spy(self: Hold, c: Placed) -> int | None:
        calls.append(c.unit_id)
        return original(self, c)

    monkeypatch.setattr(Hold, "_insertion", spy)
    lines = [{"article": box((60, 60, 60)), "quantity": 10},
             {"article": box((30, 30, 30)), "quantity": 10}]  # fmt: skip
    plan = build(lines, reefer(), openings=None)
    assert plan.placements
    assert calls == []


@pytest.mark.req("ST-03", "AD-04")
@given(target=boxes, others=st.lists(boxes, max_size=6))
@settings(max_examples=400, deadline=None)
def test_a_way_the_engine_finds_is_one_the_validator_finds(target: Box, others: list[Box]) -> None:
    # The engine widens the lane and narrows the shift by the tolerance (ADR-0004): it is never
    # more lenient than the validator's own reading of the same definition.
    from tlo_domain.article import Article
    from tlo_validator.geometry import Extent
    from tlo_validator.reach import lane_cm, rear_lane_free, standing_depth_cm

    (x0, y0, z0), (x1, y1, z1) = target
    article = Article.model_validate(box((x1 - x0, y1 - y0, z1 - z0)))
    allowance = reach_allowance_cm(x1 - x0, z0, z0 + (z1 - z0) / 2, 130.0)
    engine = rear_way_free(target, others, BODY, DOOR, x1 + allowance,
                           lane_width_cm(y1 - y0, team=False))  # fmt: skip
    if engine:
        depth = standing_depth_cm(x1 - x0, z0, z1 - z0, article, RULES)
        assert depth == allowance
        assert rear_lane_free(Extent("u", *target), [Extent("o", *o) for o in others], BODY,
                              DOOR, depth, lane_cm(y1 - y0, article, RULES))  # fmt: skip
