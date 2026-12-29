"""Tests for the openings in use at loading and at each stop (plan step P2.73, ADR-0067).

The engine reads the sides a load list declares open (rear only when undeclared) and never uses
another side; every plan it returns must pass the validator, which reads the same sets on its
own (ADR-0004).
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, box, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import LoadList, OpeningSide
from tlo_domain.plan import LoadPlan, UnplacedReason, ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine import build_plan
from tlo_engine.fleet import FleetVehicle, split_load
from tlo_engine.openings import OpeningsInUse
from tlo_engine.recompute import recompute
from tlo_engine.rental import check_doors
from tlo_validator.cargo import ways_in

#: A truck open on every side: rear door, both sides over the full length, roof over the front.
OPEN_ALL: dict[str, Any] = {
    **TRUCK, "name": "Open all round",
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260},
                 {"wall": "left", "width_cm": 720, "height_cm": 260},
                 {"wall": "right", "width_cm": 720, "height_cm": 260}],
    "roof_openings": [{"length_cm": 300, "width_cm": 245}],
}  # fmt: skip

#: Both sides open over the full length, the rear portal closed.
SIDES: dict[str, Any] = {
    **TRUCK, "name": "Sides",
    "openings": [{"wall": "left", "width_cm": 720, "height_cm": 260},
                 {"wall": "right", "width_cm": 720, "height_cm": 260}],
}  # fmt: skip

CRATE = {"packaging": {"type": "wooden_crate"}, "orientation": {"this_side_up": True}}
SIDE_NAMES = [s.value for s in OpeningSide]


def notices(plan: LoadPlan) -> list[str]:
    return [v.message for v in plan.violations if v.code is ViolationCode.OPENINGS_ASSUMED]


@pytest.mark.req("ST-05")
def test_undeclared_openings_mean_the_rear_only_and_the_plan_says_so() -> None:
    plan = build([{"article": box((100, 100, 100), 50, **CRATE), "quantity": 6}], OPEN_ALL,
                 openings=None)  # fmt: skip
    assert len(plan.placements) == 6
    assert errors(plan) == []
    assert all(ways == ("rear",) for ways in ways_in(plan, RULES).values())
    assert notices(plan) == ["no openings declared for loading: only the rear is used; declare "
                             "the side or roof openings that can be opened (ST-05)"]  # fmt: skip


@pytest.mark.req("ST-05")
def test_a_vehicle_without_a_rear_door_loads_nothing_unless_its_sides_are_declared() -> None:
    lines = [{"article": box((100, 100, 100), 50, **CRATE), "quantity": 2}]
    closed = build(lines, SIDES, openings=None)
    assert closed.placements == ()
    assert {u.reason for u in closed.unplaced} == {UnplacedReason.DOES_NOT_FIT_DOOR}
    opened = build(lines, SIDES, openings=("left", "right"))
    assert len(opened.placements) == 2
    assert errors(opened) == []


@pytest.mark.req("ST-05")
def test_a_declared_side_the_vehicle_lacks_is_ignored_with_a_notice() -> None:
    plan = build([{"article": box((100, 100, 100), 50, **CRATE)}], SIDES,
                 openings=("rear", "left"))  # fmt: skip
    assert errors(plan) == []
    assert all(ways == ("left",) for ways in ways_in(plan, RULES).values())
    assert notices(plan) == ["the vehicle has no rear opening: ignored for loading (ST-05)"]


@pytest.mark.req("ST-05")
@pytest.mark.req("LI-04")
def test_each_stop_with_lines_and_no_declaration_gets_its_notice() -> None:
    plan = build([{"article": box((100, 100, 100), 50, **CRATE)}], OPEN_ALL, stops=2,
                 openings=None)  # fmt: skip
    # Only stop S1 has lines: S2 is not named. One notice for every undeclared place.
    assert notices(plan) == [
        "no openings declared for loading and stop S1: only the rear is "
        "used; declare the side or roof openings that can be opened (ST-05)"
    ]


@pytest.mark.req("ST-05")
@pytest.mark.req("AD-04")
def test_units_kept_accessible_use_the_sides_open_everywhere() -> None:
    load_list = LoadList.model_validate({
        "name": "l", "loading_openings": ["rear", "left", "top"],
        "lines": [{"id": "a", "article": box((50, 50, 50)), "stop_id": "S1"},
                  {"id": "b", "article": box((50, 50, 50)), "stop_id": "S2"},
                  {"id": "c", "article": box((50, 50, 50)), "stop_id": "S2"}],
        "stops": [{"id": "S1", "sequence": 1, "openings": ["left", "right"]},
                  {"id": "S2", "sequence": 2, "openings": ["left", "top"]},
                  {"id": "S3", "sequence": 3, "openings": ["right"]}],
    })  # fmt: skip
    sides = OpeningsInUse.of(load_list)
    assert sides.loading == {OpeningSide.REAR, OpeningSide.LEFT, OpeningSide.TOP}
    assert sides.at_stop(1) == {OpeningSide.LEFT, OpeningSide.RIGHT}
    assert sides.at_stop(4) == {OpeningSide.REAR}
    # S3 has no lines: it does not narrow the set.
    assert sides.access == {OpeningSide.LEFT}


@pytest.mark.req("ST-05")
@pytest.mark.req("ST-03")
@pytest.mark.req("LI-04")
@pytest.mark.req("AD-04")
@pytest.mark.req("MA-08")
@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    loading=st.lists(st.sampled_from(SIDE_NAMES), min_size=1, max_size=4, unique=True),
    first=st.lists(st.sampled_from(SIDE_NAMES), min_size=1, max_size=4, unique=True),
    second=st.lists(st.sampled_from(SIDE_NAMES), min_size=1, max_size=4, unique=True),
    sizes=st.lists(st.tuples(st.integers(40, 120), st.integers(40, 120), st.integers(30, 100)),
                   min_size=1, max_size=3),
    accessible=st.integers(0, 2),
    stops=st.booleans(),
    seed=st.integers(0, 3),
)  # fmt: skip
def test_a_plan_never_uses_a_side_that_is_not_declared(
    loading: list[str],
    first: list[str],
    second: list[str],
    sizes: list[tuple[int, int, int]],
    accessible: int,
    stops: bool,
    seed: int,
) -> None:
    stable = [(length, width, min(height, length, width)) for length, width, height in sizes]
    lines: list[dict[str, Any]] = [{"article": box(size, 40, **CRATE), "quantity": 3}
                                   for size in stable]  # fmt: skip
    # Units the customer needs within reach: the sides open at loading and at every stop.
    lines += [{"article": box((50, 50, 50), 20), "customer_requirements": {"accessible": True}}
              for _ in range(accessible)]  # fmt: skip
    data: dict[str, Any] = {
        "name": "l",
        "loading_openings": loading,
        "lines": [{"id": f"L{i}", **line, **({"stop_id": f"S{1 + i % 2}"} if stops else {})}
                  for i, line in enumerate(lines)],
    }  # fmt: skip
    if stops:
        data["stops"] = [{"id": "S1", "sequence": 1, "openings": first},
                         {"id": "S2", "sequence": 2, "openings": second}]  # fmt: skip
    load_list = LoadList.model_validate(data)
    plan = build_plan(load_list, Vehicle.model_validate(OPEN_ALL), RULES, COMPAT, ADR, seed=seed)
    # Every plan the engine returns passes the independent validator (ADR-0004).
    assert errors(plan) == []
    # Ways in only through a declared side (the acceptance criterion of P2.73).
    for ways in ways_in(plan, RULES).values():
        assert set(ways) <= set(loading)
    # No side open everywhere: no unit to keep accessible is placed.
    everywhere = set(loading) & (set(first) & set(second) if stops else set(loading))
    if not everywhere - {"top"}:
        assert not any(plan.unit(p.unit_id).customer_requirements for p in plan.placements)


@pytest.mark.req("ST-05")
def test_a_vehicle_with_no_opening_in_use_says_why_it_loads_nothing() -> None:
    plan = build([{"article": box((100, 100, 100), 50, **CRATE)}], SIDES, openings=("rear",))
    assert plan.placements == ()
    assert any("nothing can be loaded" in text and "the vehicle has: left and right" in text
               for text in notices(plan))  # fmt: skip


@pytest.mark.req("AD-04")
@pytest.mark.req("MA-08")
def test_units_to_keep_accessible_without_a_side_open_everywhere_are_explained() -> None:
    load_list = LoadList.model_validate({
        "name": "l", "loading_openings": ["left"],
        "lines": [{"id": "a", "article": box((50, 50, 50)), "stop_id": "S1",
                   "customer_requirements": {"accessible": True}}],
        "stops": [{"id": "S1", "sequence": 1, "openings": ["right"]}],
    })  # fmt: skip
    plan = build_plan(load_list, Vehicle.model_validate(OPEN_ALL), RULES, COMPAT, ADR, seed=1)
    assert plan.placements == ()
    assert plan.unplaced[0].reason is UnplacedReason.CUSTOMER_ACCESS
    assert any("units to keep accessible cannot be placed" in text for text in notices(plan))


@pytest.mark.req("ST-05")
def test_a_fleet_split_keeps_the_declared_openings() -> None:
    load_list = LoadList.model_validate({
        "name": "l", "loading_openings": ["left", "right"],
        "lines": [{"id": "a", "article": box((100, 100, 100), 50, **CRATE), "quantity": 2}],
    })  # fmt: skip
    split = split_load(load_list, [FleetVehicle("sides", Vehicle.model_validate(SIDES))], RULES,
                       COMPAT, ADR, seed=1)  # fmt: skip
    assert split.loads
    assert all(load.plan.load_list.loading_openings == (OpeningSide.LEFT, OpeningSide.RIGHT)
               for load in split.loads)  # fmt: skip
    assert all(errors(load.plan) == [] for load in split.loads)


@pytest.mark.req("ST-05")
@pytest.mark.req("LO-04")
def test_the_rental_door_check_uses_only_the_doors_open_at_loading() -> None:
    article = box((100, 100, 100), 50, **CRATE)
    declared = LoadList.model_validate({"name": "l", "loading_openings": ["left"],
                                        "lines": [{"id": "a", "article": article}]})  # fmt: skip
    undeclared = declared.model_copy(update={"loading_openings": None})
    vehicle = Vehicle.model_validate(SIDES)
    assert check_doors(declared, vehicle, COMPAT) == ()
    assert [c.status.value for c in check_doors(undeclared, vehicle, COMPAT)] == [
        "too_large_for_door"]  # fmt: skip


@pytest.mark.req("ST-05")
def test_a_recompute_rebuilds_the_notices_of_the_openings() -> None:
    plan = build([{"article": box((100, 100, 100), 50, **CRATE)}], OPEN_ALL, openings=None)
    assert len(notices(plan)) == 1
    declared = plan.load_list.model_copy(update={"loading_openings": (OpeningSide.REAR,)})
    again = recompute(plan, declared, RULES, COMPAT, ADR)
    assert notices(again) == []
    assert errors(again) == []
