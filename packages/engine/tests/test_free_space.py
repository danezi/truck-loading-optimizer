"""Tests for tlo_engine.free_space (plan step P1.21; CF-04, CF-05, CF-06; ADR-0022).

Acceptance criteria: free spaces never intersect placed units and are maximal (property test);
remaining volume = body volume - loaded volume - unusable volume (test). Every report is also
checked by the independent validator (``tlo_validator.free_space``).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, EVERY_SIDE, RULES, TRUCK, VAN, box, build
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import instances
from test_speed import STACKED
from tlo_domain.free_space import FreeSpaceReport, SpaceFloor
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, UnplacedReason
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine.axles import AxleModel
from tlo_engine.free_space import (
    DEFAULT_MIN_USABLE_CM,
    Corners,
    analyse_free_space,
    maximal_spaces,
    union_volume,
)
from tlo_engine.geometry import Placed, placed_size
from tlo_engine.hold import Hold
from tlo_engine.openings import OpeningsInUse
from tlo_validator.free_space import check_free_spaces, disjoint_volume

F_DYN = RULES.accelerations.vertical_dynamic_factor
assert F_DYN is not None
F_DYN_VALUE = F_DYN.value


def plan_of(units: list[tuple[dict[str, Any], tuple[float, float, float]]],
            vehicle: dict[str, Any] = VAN,
            openings: tuple[str, ...] | None = EVERY_SIDE) -> LoadPlan:  # fmt: skip
    """A plan with these units at these positions (no rotation), or one unit left out.

    ``openings`` are the sides open at loading; every side by default, as before ADR-0067.
    """
    if not units:
        return LoadPlan.model_validate({
            "name": "p", "vehicle": vehicle,
            "load_list": LoadList.model_validate({"name": "l", "loading_openings": openings,
                "lines": [{"id": "L0", "article": box((10, 10, 10)), "priority": "optional"}]}),
            "unplaced": [{"unit_id": "L0/1", "reason": "no_space"}],
            "provenance": {"engine_version": "0.1.0", "seed": 1},
        })  # fmt: skip
    lines = [{"id": f"L{i}", "article": article} for i, (article, _) in enumerate(units)]
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": x, "y_cm": y, "z_cm": z}}
                  for i, (_, (x, y, z)) in enumerate(units)]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines,
                                              "loading_openings": openings}),
        "placements": placements, "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def crate(size: tuple[float, float, float], mass: float, on_top_kg: float) -> dict[str, Any]:
    return box(
        size,
        mass,
        packaging={"type": "wooden_crate"},
        stacking={"max_levels": 4, "max_load_on_top_kg": on_top_kg},
    )


def analyse(plan: LoadPlan, **kwargs: Any) -> FreeSpaceReport:
    report = analyse_free_space(plan, RULES, COMPAT, ADR, **kwargs)
    assert check_free_spaces(plan, report, RULES) == ()
    return report


def corners(space: Any) -> Corners:
    return (space.box.origin.as_tuple(), space.box.max_corner_cm)


def assert_balance(report: FreeSpaceReport) -> None:
    """The final indicators add up (CF-06)."""
    assert report.remaining_volume_cm3 == pytest.approx(
        report.body_volume_cm3 - report.loaded_volume_cm3 - report.unusable_volume_cm3
    )
    assert report.unusable_volume_cm3 == pytest.approx(
        report.too_small_volume_cm3 + report.inaccessible_volume_cm3
        + report.forbidden_volume_cm3)  # fmt: skip


# --- maximal empty boxes -----------------------------------------------------------------------


@pytest.mark.req("CF-04")
def test_an_empty_vehicle_is_one_free_space_limited_by_the_axles() -> None:
    report = analyse(plan_of([]))
    (space,) = report.spaces
    assert corners(space) == ((0.0, 0.0, 0.0), (420.0, 175.0, 190.0))
    assert (space.hops, space.floor, space.supported_fraction) == (0, SpaceFloor.FLOOR, 1.0)
    assert space.load_area == space.box
    # The figure holds anywhere in the space: at the headboard the front axle (550 kg left,
    # 62.5 % of a load at x = 0) allows about 880 kg of the 1200 kg payload (RE-01).
    assert 870 <= space.admissible_load_kg <= 1200 * 0.75
    assert probe_reasons(plan_of([]), space.load_area, space.admissible_load_kg) == [None, None]
    assert report.remaining_volume_cm3 == report.free_volume_cm3 == report.body_volume_cm3
    assert report.unusable_volume_cm3 == 0
    assert report.remaining_weight_kg == 1200
    assert report.axle_loads_checked is True


@pytest.mark.req("CF-04", "CF-06")
def test_one_unit_in_a_corner_leaves_three_maximal_spaces() -> None:
    report = analyse(plan_of([(box((100, 100, 100), 50), (0, 0, 0))]))
    assert sorted(corners(s) for s in report.spaces) == [
        ((0.0, 0.0, 100.0), (420.0, 175.0, 190.0)),
        ((0.0, 100.0, 0.0), (420.0, 175.0, 190.0)),
        ((100.0, 0.0, 0.0), (420.0, 175.0, 190.0)),
    ]
    assert report.loaded_volume_cm3 == 1e6
    assert report.free_volume_cm3 == report.body_volume_cm3 - 1e6
    assert report.remaining_volume_cm3 == pytest.approx(report.free_volume_cm3)
    assert report.remaining_weight_kg == 1150
    assert_balance(report)


@pytest.mark.req("CF-04")
def test_a_space_on_top_takes_load_only_on_the_top_face_of_a_unit() -> None:
    # A crate taking 50 kg static on top: divided by the dynamic factor (EM-05), as in the
    # engine's stacking check.
    report = analyse(plan_of([(crate((100, 100, 100), 50, 50), (0, 0, 0))]))
    top = next(s for s in report.spaces if s.floor is SpaceFloor.ON_TOP)
    assert top.supported_fraction == pytest.approx(100 * 100 / (420 * 175))
    assert top.load_area is not None
    assert (top.load_area.origin.as_tuple(), top.load_area.max_corner_cm) == (
        (0.0, 0.0, 100.0), (100.0, 100.0, 190.0))  # fmt: skip
    assert 50 / F_DYN_VALUE - 0.1 <= top.admissible_load_kg <= 50 / F_DYN_VALUE


@pytest.mark.req("CF-04", "MA-05")
def test_nothing_goes_on_a_unit_that_takes_nothing_on_top() -> None:
    fragile = box((100, 100, 100), 50, stacking={"nothing_on_top": True})
    report = analyse(plan_of([(fragile, (0, 0, 0))]))
    top = next(s for s in report.spaces if s.floor is SpaceFloor.ON_TOP)
    assert (top.admissible_load_kg, top.load_area) == (0.0, None)


@pytest.mark.req("CF-04", "ST-02")
def test_the_floor_rating_limits_what_a_space_may_take() -> None:
    # 100 kg/m² over the empty van's 7.35 m² floor is 735 kg, below the axle limit (~880 kg).
    rated = copy.deepcopy(VAN)
    rated["floor"] = {"max_load_kg_per_m2": 100}
    report = analyse(plan_of([], rated))
    (space,) = report.spaces
    assert 734.9 <= space.admissible_load_kg <= 735
    # On top of a 50 kg unit of 1 m²: the floor under it takes 100 kg, so 50 kg more.
    loaded = analyse(plan_of([(crate((100, 100, 50), 50, 1000), (0, 0, 0))], rated))
    top = next(s for s in loaded.spaces if s.floor is SpaceFloor.ON_TOP)
    assert 49.9 <= top.admissible_load_kg <= 50
    # The validator rejects a report that promises more than the rating on a floor space.
    floor_space = next(s for s in loaded.spaces if s.floor is SpaceFloor.FLOOR and s.usable)
    inflated = floor_space.model_copy(update={"admissible_load_kg": 1000.0})
    spaces = tuple(inflated if s is floor_space else s for s in loaded.spaces)
    problems = check_free_spaces(plan_of([(crate((100, 100, 50), 50, 1000), (0, 0, 0))], rated),
                                 loaded.model_copy(update={"spaces": spaces}), RULES)  # fmt: skip
    assert any("floor rating" in p for p in problems)


@pytest.mark.req("CF-04", "EM-03")
def test_the_load_on_top_counts_what_already_rests_on_the_unit() -> None:
    base = crate((100, 100, 50), 50, 100)
    report = analyse(plan_of([(base, (0, 0, 0)), (crate((100, 100, 50), 30, 30), (0, 0, 50))]))
    on_upper = next(s for s in report.spaces if s.box.origin.z_cm == 100)
    assert on_upper.load_area is not None
    # The upper crate takes 30 kg; the base 100 kg, of which the upper crate already uses 30.
    expected = min(30 / F_DYN_VALUE, 100 / F_DYN_VALUE - 30)
    assert expected - 0.1 <= on_upper.admissible_load_kg <= expected


# --- reachability and ranking (CF-05) ----------------------------------------------------------


def blocked_van(gap_cm: float) -> LoadPlan:
    """A full-height block at the doors, leaving a strip of ``gap_cm`` along the right wall."""
    return plan_of([(box((120, 175 - gap_cm, 190), 50), (300, 0, 0))])


@pytest.mark.req("CF-05", "CF-06")
def test_a_passage_narrower_than_the_minimum_makes_the_space_behind_inaccessible() -> None:
    narrow = analyse(blocked_van(DEFAULT_MIN_USABLE_CM - 0.01))
    front = next(s for s in narrow.spaces if s.box.max_corner_cm[0] == 300)
    assert front.large_enough
    assert front.hops is None
    assert not front.usable
    assert front.admissible_load_kg == 0
    assert narrow.inaccessible_volume_cm3 == pytest.approx(300 * 175 * 190)
    assert narrow.too_small_volume_cm3 > 0
    assert_balance(narrow)

    wide = analyse(blocked_van(DEFAULT_MIN_USABLE_CM + 0.01))
    front = next(s for s in wide.spaces if s.box.max_corner_cm[0] == 300)
    assert front.hops == 1
    assert front.usable
    assert wide.inaccessible_volume_cm3 == 0
    assert_balance(wide)


@pytest.mark.req("CF-05")
def test_spaces_are_ranked_by_reachability_then_size() -> None:
    report = analyse(blocked_van(DEFAULT_MIN_USABLE_CM + 0.01))
    keys = [(s.hops is None, s.hops or 0, -s.box.size.volume_cm3) for s in report.spaces]
    assert keys == sorted(keys)
    assert [s.rank for s in report.spaces] == list(range(1, len(report.spaces) + 1))


@pytest.mark.req("CF-05")
def test_a_side_opening_makes_spaces_reachable_from_the_side() -> None:
    # The truck has a full-length left opening: the front space is reached from the side.
    unit = box((120, 245, 260), 50)
    report = analyse(plan_of([(unit, (600, 0, 0))], TRUCK))
    front = next(s for s in report.spaces if s.box.max_corner_cm[0] == 600)
    assert front.hops == 0
    no_side = copy.deepcopy(TRUCK)
    no_side["openings"] = [o for o in TRUCK["openings"] if o["wall"] == "rear"]
    report = analyse(plan_of([(unit, (600, 0, 0))], no_side))
    front = next(s for s in report.spaces if s.box.max_corner_cm[0] == 600)
    assert front.hops is None


@pytest.mark.req("CF-05")
@pytest.mark.req("ST-05")
def test_a_side_opening_not_open_at_loading_reaches_no_space() -> None:
    # The same truck with its left opening, but only the rear declared open (ADR-0067).
    unit = box((120, 245, 260), 50)
    for openings in (None, ("rear",)):
        report = analyse(plan_of([(unit, (600, 0, 0))], TRUCK, openings))
        front = next(s for s in report.spaces if s.box.max_corner_cm[0] == 600)
        assert front.hops is None


def region(origin: tuple[float, float, float], size: tuple[float, float, float]
           ) -> dict[str, Any]:  # fmt: skip
    return {"origin": {"x_cm": origin[0], "y_cm": origin[1], "z_cm": origin[2]},
            "size": {"length_cm": size[0], "width_cm": size[1], "height_cm": size[2]}}  # fmt: skip


# --- zones and missing data --------------------------------------------------------------------


@pytest.mark.req("CF-04", "CF-06", "FL-07")
def test_a_forbidden_zone_is_never_free_and_counts_as_unusable() -> None:
    van = copy.deepcopy(VAN)
    van["zones"] = [{"label": "arch", "kind": "wheel_arch", "forbidden": True,
                     "region": region((250, 0, 0), (100, 25, 30))}]  # fmt: skip
    report = analyse(plan_of([], van))
    assert report.forbidden_volume_cm3 == 100 * 25 * 30
    assert report.free_volume_cm3 == report.body_volume_cm3 - 100 * 25 * 30
    assert len(report.spaces) == 4
    assert_balance(report)


@pytest.mark.req("CF-04", "FL-07")
def test_a_reduced_zone_limits_the_load_of_the_spaces_over_it() -> None:
    van = copy.deepcopy(VAN)
    van["zones"] = [{"label": "soft", "kind": "other", "forbidden": False, "max_load_kg": 30,
                     "region": region((0, 0, 0), (420, 175, 190))}]  # fmt: skip
    report = analyse(plan_of([(box((50, 50, 50), 10), (0, 0, 0))], van))
    assert {round(s.admissible_load_kg, 6) for s in report.spaces if s.floor is SpaceFloor.FLOOR
            } == {20.0}  # fmt: skip


@pytest.mark.req("CF-04")
def test_without_axle_data_no_space_takes_any_load() -> None:
    van = copy.deepcopy(VAN)
    for support in van["supports"]:
        support.pop("tare_load_kg")
    report = analyse(plan_of([], van))
    assert report.axle_loads_checked is False
    assert all(s.admissible_load_kg == 0 and s.load_area is None for s in report.spaces)


def test_the_minimum_size_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        analyse_free_space(plan_of([]), RULES, COMPAT, ADR, min_usable_cm=0)


def test_the_report_is_the_same_every_time() -> None:
    plan = build(*STACKED[0][:1], STACKED[0][1])
    first = analyse_free_space(plan, RULES, COMPAT, ADR)
    assert first.model_dump_json() == analyse_free_space(plan, RULES, COMPAT, ADR).model_dump_json()


# --- properties --------------------------------------------------------------------------------

grid = st.integers(0, 10).map(lambda v: v * 10.0)
obstacles = st.lists(st.tuples(grid, grid, grid, grid, grid, grid), max_size=8).map(
    lambda raw: [((min(a, d), min(b, e), min(c, f)), (max(a, d), max(b, e), max(c, f)))
                 for a, b, c, d, e, f in raw if a != d and b != e and c != f])  # fmt: skip


def blocked(space: Corners, axis: int, upper: bool, limits: tuple[float, float, float],
            boxes: list[Corners]) -> bool:  # fmt: skip
    """Brute force: a thin slab beyond the face is not empty (or the face is on a wall)."""
    plane = space[1][axis] if upper else space[0][axis]
    if plane == (limits[axis] if upper else 0.0):
        return True
    low, high = list(space[0]), list(space[1])
    low[axis], high[axis] = (plane, plane + 1e-3) if upper else (plane - 1e-3, plane)
    return any(all(min(high[k], b[1][k]) > max(low[k], b[0][k]) for k in range(3)) for b in boxes)


@pytest.mark.req("CF-04")
@settings(max_examples=200, deadline=None)
@given(boxes=obstacles)
def test_maximal_spaces_are_empty_maximal_and_cover_all_empty_space(boxes: list[Corners]) -> None:
    limits = (100.0, 100.0, 100.0)
    spaces = maximal_spaces(limits, boxes)
    for s in spaces:
        assert all(0 <= s[0][k] < s[1][k] <= limits[k] for k in range(3))
        assert not any(all(min(s[1][k], b[1][k]) > max(s[0][k], b[0][k]) for k in range(3))
                       for b in boxes)  # fmt: skip
        assert all(blocked(s, axis, upper, limits, boxes)
                   for axis in range(3) for upper in (False, True))  # fmt: skip
    assert len(set(spaces)) == len(spaces)
    empty = 1e6 - disjoint_volume(boxes)
    assert union_volume(spaces) == pytest.approx(empty, abs=1e-6)
    assert disjoint_volume(spaces) == pytest.approx(empty, abs=1e-6)


@settings(max_examples=200, deadline=None)
@given(boxes=obstacles)
def test_the_sweep_and_the_validator_give_the_same_union_volume(boxes: list[Corners]) -> None:
    assert union_volume(boxes) == pytest.approx(disjoint_volume(boxes), abs=1e-6)


@pytest.mark.req("CF-04", "CF-05", "CF-06")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances())
def test_every_engine_plan_gets_a_report_the_validator_accepts(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, tractor=tractor)
    report = analyse(plan)
    assert_balance(report)
    for space in report.spaces:
        assert 0 <= space.admissible_load_kg <= max(0.0, report.remaining_weight_kg)


@pytest.mark.req("CF-04", "EM-03")
@pytest.mark.parametrize("instance", STACKED, ids=["bridges", "crates", "overloaded"])
def test_stacked_plans_get_a_report_the_validator_accepts(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
) -> None:
    lines, vehicle, _, tractor = instance
    report = analyse(build(lines, vehicle, tractor=tractor))
    assert any(s.load_area is not None and s.floor is SpaceFloor.ON_TOP for s in report.spaces)
    assert_balance(report)


# --- the admissible load against the engine's full check ---------------------------------------

#: Reasons that the admissible load covers; any other (tipping of the probe, ...) is not its job.
LOAD_REASONS = {
    UnplacedReason.STACKING, UnplacedReason.PACKAGING_STRENGTH, UnplacedReason.ZONE,
    UnplacedReason.AXLE_LOAD, UnplacedReason.PAYLOAD, UnplacedReason.SUPPORT,
}  # fmt: skip


def hold_of(plan: LoadPlan) -> Hold:
    vehicle = plan.vehicle
    hold = Hold(vehicle, plan.tractor, RULES, COMPAT, ADR, AxleModel(vehicle, plan.tractor, RULES),
                {}, openings=OpeningsInUse.of(plan.load_list))  # fmt: skip
    for placement in plan.loading_sequence():
        unit = plan.unit(placement.unit_id)
        hold.info(unit)
        hold.place(Placed(unit.id, unit.article, placement.rotation,
                          placement.position.as_tuple(),
                          placed_size(unit.article, placement.rotation), unit.stop_sequence,
                          placement.loading_rank))  # fmt: skip
    return hold


def probe_reasons(plan: LoadPlan, area: Any, mass_kg: float) -> list[UnplacedReason | None]:
    """The engine's verdict on a 10 cm crate of this mass at both x ends of the load area."""
    side = 10.0
    line = {"id": "PROBE", "article": crate((side, side, side), mass_kg, 0)}
    unit = LoadList.model_validate({"name": "probe", "lines": [line]}).expand()[0]
    (x0, y0, z0), (x1, _, _) = area.origin.as_tuple(), area.max_corner_cm
    hold = hold_of(plan)
    return [hold.reason(unit, Rotation.PL_PW_PH, (x, y0, z0)) for x in (x0, x1 - side)]


def check_loads_against_the_engine(plan: LoadPlan, report: FreeSpaceReport) -> None:
    for space in report.spaces:
        area = space.load_area
        if area is None or min(area.size.length_cm, area.size.width_cm) < 10:
            continue
        assert not set(probe_reasons(plan, area, space.admissible_load_kg)) & LOAD_REASONS


@pytest.mark.req("CF-04", "RE-01")
def test_the_rear_axle_can_limit_the_load_of_a_space() -> None:
    van = copy.deepcopy(VAN)
    van["supports"][1]["max_load_kg"] = 1500
    plan = plan_of([], van)
    (space,) = analyse(plan).spaces
    assert 0 < space.admissible_load_kg < 1200 - 100
    assert space.load_area is not None
    assert probe_reasons(plan, space.load_area, space.admissible_load_kg) == [None, None]
    # The probe's centre is 4.5 cm inside the axle probe's, so it may carry a little more.
    heavier = probe_reasons(plan, space.load_area, space.admissible_load_kg * 1.02)
    assert UnplacedReason.AXLE_LOAD in heavier


@pytest.mark.req("CF-04", "EM-03")
@pytest.mark.parametrize("instance", STACKED, ids=["bridges", "crates", "overloaded"])
def test_the_engine_accepts_the_admissible_load_on_stacked_plans(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
) -> None:
    lines, vehicle, _, tractor = instance
    plan = build(lines, vehicle, tractor=tractor)
    check_loads_against_the_engine(plan, analyse(plan))


@pytest.mark.req("CF-04")
@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances())
def test_the_engine_accepts_the_admissible_load_on_random_plans(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, tractor=tractor)
    if Vehicle.model_validate(vehicle).kind.value == "semi_trailer" and tractor is None:
        return
    check_loads_against_the_engine(plan, analyse(plan))
