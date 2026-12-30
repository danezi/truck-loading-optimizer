"""Engine tests for movable bulkheads (plan step P2.36, TE-02, FL-07, ADR-0062).

The engine chooses each bulkhead's position from its grid and derives the compartments on its
own; every plan it returns must pass the validator, which derives them independently
(ADR-0004).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, box, build, errors, load_list
from hypothesis import HealthCheck, given, reject, settings
from hypothesis import strategies as st
from tlo_domain.plan import UnplacedReason
from tlo_domain.vehicle import Vehicle
from tlo_engine import BULKHEADS_PINNED, build_plan
from tlo_engine.compartments import admissible, candidate_layouts, effective_vehicle
from tlo_engine.construct import EngineParameters
from tlo_engine.free_space import analyse_free_space
from tlo_engine.recompute import recompute


def reefer(step: float = 10, rigid: bool = True, bulkheads: int = 1,
           **extra: Any) -> dict[str, Any]:  # fmt: skip
    """A rear-loaded reefer truck: frozen in front, chilled behind (and fresh at the back)."""
    data = copy.deepcopy(TRUCK)
    data.update({"name": "Reefer", "body_type": "reefer", "atp_class": "FRC",
                 "body_temperature_min_c": -20, "body_temperature_max_c": 12,
                 "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260}]})  # fmt: skip
    bands = [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
             {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6},
             {"label": "fresh", "temperature_min_c": 8, "temperature_max_c": 10},
             {"label": "cool", "temperature_min_c": 10, "temperature_max_c": 12}]  # fmt: skip
    data["multi_temperature"] = {
        "bulkheads": [{"label": f"B{k + 1}", "min_x_cm": 100, "max_x_cm": 600, "step_cm": step,
                       "thickness_cm": 6, "rigid": rigid} for k in range(bulkheads)],
        "bands": bands[: bulkheads + 1],
    }  # fmt: skip
    data.update(extra)
    return data


def goods(low: float | None, high: float | None, size: tuple[float, float, float] = (
        120, 80, 100), mass: float = 150) -> dict[str, Any]:  # fmt: skip
    """A unit with a temperature range (crated, this side up, so it never tips)."""
    article = box(size, mass, ("food",), packaging={"type": "wooden_crate"},
                  orientation={"this_side_up": True})  # fmt: skip
    article["contents"].update({"temperature_min_c": low, "temperature_max_c": high})
    return article


FROZEN, CHILLED, DRY = goods(-25, -18), goods(0, 8), goods(None, None)


def compartment_of(plan: Any, unit_id: str) -> str:
    """The label of the derived compartment that wholly contains a placed unit."""
    vehicle = effective_vehicle(plan.vehicle, plan.bulkhead_positions_cm)
    box_ = plan.placed_box(next(p for p in plan.placements if p.unit_id == unit_id))
    low, high = box_.origin.as_tuple(), box_.max_corner_cm
    inside = [
        z.label
        for z in vehicle.zones
        if z.kind == "temperature_compartment"
        and all(
            z.region.origin.as_tuple()[i] - 1e-4 <= low[i]
            and high[i] <= z.region.max_corner_cm[i] + 1e-4
            for i in range(3)
        )
    ]
    assert len(inside) == 1, (unit_id, inside)
    return inside[0]


def parameter(plan: Any, name: str) -> str | None:
    return next((p.value for p in plan.provenance.parameters if p.name == name), None)


@pytest.mark.req("TE-02", "TE-01")
def test_a_mixed_load_is_split_between_the_compartments() -> None:
    plan = build([{"article": FROZEN, "quantity": 6}, {"article": CHILLED, "quantity": 6}],
                 reefer())  # fmt: skip
    assert errors(plan) == []
    assert len(plan.placements) == 12
    (x,) = plan.bulkhead_positions_cm
    assert admissible(plan.vehicle, (x,)) is None
    for p in plan.placements:
        expected = "frozen" if p.unit_id.startswith("L0/") else "chilled"
        assert compartment_of(plan, p.unit_id) == expected
    assert parameter(plan, "bulkhead_candidates") == "4"
    assert parameter(plan, "bulkhead_radius_steps") == "2"
    assert parameter(plan, "bulkhead_candidates_run") == "4"


@pytest.mark.req("TE-02")
def test_more_frozen_goods_move_the_bulkhead_back() -> None:
    few = build([{"article": FROZEN, "quantity": 2}, {"article": CHILLED, "quantity": 10}],
                reefer())  # fmt: skip
    many = build([{"article": FROZEN, "quantity": 10}, {"article": CHILLED, "quantity": 2}],
                 reefer())  # fmt: skip
    assert errors(few) == errors(many) == []
    assert few.bulkhead_positions_cm[0] < many.bulkhead_positions_cm[0]


@pytest.mark.req("TE-02", "ST-03")
def test_compartments_are_loaded_front_to_back_through_the_rear_door() -> None:
    plan = build([{"article": CHILLED, "quantity": 4}, {"article": FROZEN, "quantity": 4}],
                 reefer())  # fmt: skip
    assert errors(plan) == []
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    assert max(r for u, r in ranks.items() if u.startswith("L1/")) < min(
        r for u, r in ranks.items() if u.startswith("L0/")
    )


@pytest.mark.req("TE-02", "TE-01")
def test_unranged_goods_go_to_the_warmest_compartment() -> None:
    plan = build([{"article": FROZEN, "quantity": 3}, {"article": DRY, "quantity": 3}], reefer())
    assert errors(plan) == []
    assert {compartment_of(plan, p.unit_id) for p in plan.placements
            if p.unit_id.startswith("L1/")} == {"chilled"}  # fmt: skip


@pytest.mark.req("TE-02")
def test_pinned_positions_reproduce_the_plan_and_bad_ones_are_refused() -> None:
    lines = [{"article": FROZEN, "quantity": 4}, {"article": CHILLED, "quantity": 4}]
    chosen = build(lines, reefer())
    vehicle = Vehicle.model_validate(reefer())
    pinned = build_plan(load_list(lines), vehicle, RULES, COMPAT, ADR, seed=7,
                        bulkhead_positions_cm=chosen.bulkhead_positions_cm)  # fmt: skip
    assert pinned.placements == chosen.placements
    assert pinned.bulkhead_positions_cm == chosen.bulkhead_positions_cm
    assert parameter(pinned, "bulkhead_candidates_run") == "1"
    # Recorded, so that a full recomputation keeps the bulkheads the dispatcher set (P2.76).
    assert parameter(pinned, BULKHEADS_PINNED) == "true"
    assert parameter(chosen, BULKHEADS_PINNED) is None
    for bad in ((105.0,), (700.0,), (300.0, 400.0)):
        with pytest.raises(ValueError, match="bulkhead positions not admissible"):
            build_plan(load_list(lines), vehicle, RULES, COMPAT, ADR, seed=7,
                       bulkhead_positions_cm=bad)  # fmt: skip
    with pytest.raises(ValueError, match="no movable bulkheads"):
        build_plan(load_list(lines), Vehicle.model_validate(TRUCK), RULES, COMPAT, ADR, seed=7,
                   bulkhead_positions_cm=(300.0,))  # fmt: skip


@pytest.mark.req("TE-02")
def test_a_vehicle_without_bulkheads_records_no_bulkhead_parameters() -> None:
    plan = build([{"article": box((50, 50, 50)), "quantity": 2}])
    assert plan.bulkhead_positions_cm == ()
    assert not [p for p in plan.provenance.parameters if p.name.startswith("bulkhead")]


@pytest.mark.req("TE-02", "FL-07")
def test_no_admissible_layout_leaves_every_unit_out() -> None:
    # The side door runs the whole length: a bulkhead could stand nowhere.
    side = reefer(
        openings=[
            {"wall": "rear", "width_cm": 245, "height_cm": 260},
            {"wall": "left", "width_cm": 720, "height_cm": 260},
        ]
    )
    plan = build([{"article": FROZEN, "quantity": 2}], side)
    assert plan.placements == ()
    assert {(u.reason, u.detail) for u in plan.unplaced} == {
        (UnplacedReason.ZONE, "no admissible bulkhead layout")
    }
    # No positions are invented: the plan records none, and every consumer copes with that.
    assert plan.bulkhead_positions_cm == ()
    assert errors(plan) == []
    assert analyse_free_space(plan, RULES, COMPAT, ADR).spaces
    with pytest.raises(ValueError, match="no bulkhead layout"):
        recompute(plan, load_list([{"article": FROZEN, "quantity": 1}]), RULES, COMPAT, ADR)


@pytest.mark.req("TE-02", "FL-07")
def test_the_complete_scan_finds_a_layout_the_bounded_search_misses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tlo_engine import compartments

    vehicle = Vehicle.model_validate(reefer(bulkheads=2))
    units = load_list([{"article": FROZEN, "quantity": 2}]).expand()
    monkeypatch.setattr(compartments, "MAX_LAYOUT_PROBES", 0)
    monkeypatch.setattr(compartments, "MAX_POSITION_TRIES", 1)
    layouts = candidate_layouts(vehicle, units, 4, 0)
    assert layouts[0] == (100.0, 110.0)
    assert all(admissible(vehicle, xs) is None for xs in layouts)


@pytest.mark.req("TE-02")
def test_empty_pinned_positions_on_a_vehicle_without_bulkheads_pin_nothing() -> None:
    lines = [{"article": box((50, 50, 50)), "quantity": 2}]
    plan = build_plan(load_list(lines), Vehicle.model_validate(TRUCK), RULES, COMPAT, ADR, seed=7,
                      bulkhead_positions_cm=())  # fmt: skip
    assert plan.bulkhead_positions_cm == ()
    assert len(plan.placements) == 2


@pytest.mark.req("TE-02", "CA-07")
def test_a_recompute_keeps_the_bulkheads_where_they_are() -> None:
    plan = build([{"article": FROZEN, "quantity": 4}, {"article": CHILLED, "quantity": 4}],
                 reefer())  # fmt: skip
    smaller = load_list([{"article": FROZEN, "quantity": 4}, {"article": CHILLED, "quantity": 2}])
    again = recompute(plan, smaller, RULES, COMPAT, ADR)
    assert again.bulkhead_positions_cm == plan.bulkhead_positions_cm
    assert errors(again) == []


@pytest.mark.req("TE-02")
def test_candidate_layouts_are_admissible_and_ranked() -> None:
    vehicle = Vehicle.model_validate(reefer(bulkheads=2))
    units = load_list([{"article": FROZEN, "quantity": 3}, {"article": CHILLED, "quantity": 3},
                       {"article": goods(8, 12), "quantity": 3}]).expand()  # fmt: skip
    layouts = candidate_layouts(vehicle, units, 6, 2)
    assert len(layouts) == 6
    assert len(set(layouts)) == 6
    assert all(admissible(vehicle, xs) is None for xs in layouts)
    assert all(xs[0] < xs[1] for xs in layouts)


@pytest.mark.req("TE-02", "FL-07", "TE-01", "ST-03", "LI-04")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    frozen=st.integers(0, 5), chilled=st.integers(0, 5), dry=st.integers(0, 3),
    bulkheads=st.integers(1, 3), step=st.sampled_from([10, 25, 50]), rigid=st.booleans(),
    stops=st.integers(1, 2), seed=st.integers(0, 3), side_door=st.booleans(),
)  # fmt: skip
def test_every_plan_with_bulkheads_passes_the_validator(
    frozen: int,
    chilled: int,
    dry: int,
    bulkheads: int,
    step: int,
    rigid: bool,
    stops: int,
    seed: int,
    side_door: bool,
) -> None:
    small = (60, 40, 50)
    lines = [
        {"article": goods(-25, -18, small, 20), "quantity": frozen, "stop_id": "S1"},
        {"article": goods(0, 8, small, 20), "quantity": chilled, "stop_id": f"S{stops}"},
        {"article": goods(None, None, small, 20), "quantity": dry, "stop_id": "S1"},
    ]
    lines = [line for line in lines if line["quantity"]] or [lines[0] | {"quantity": 1}]
    vehicle = reefer(step=step, rigid=rigid, bulkheads=bulkheads)
    if side_door:
        # A side door over the front compartment: a second way in, in front of every bulkhead.
        vehicle["openings"].append({"wall": "left", "offset_cm": 0, "width_cm": 90,
                                    "height_cm": 200})  # fmt: skip
    plan = build(lines, vehicle, stops=stops, seed=seed)
    assert errors(plan) == []
    for p in plan.placements:
        compartment_of(plan, p.unit_id)
    again = build(lines, vehicle, stops=stops, seed=seed)
    assert again.to_json() == plan.to_json()


@pytest.mark.req("TE-02")
def test_the_number_of_layouts_built_is_bounded() -> None:
    lines = [{"article": FROZEN, "quantity": 2}, {"article": CHILLED, "quantity": 2}]
    plan = build_plan(load_list(lines), Vehicle.model_validate(reefer()), RULES, COMPAT, ADR,
                      seed=1, parameters=EngineParameters(bulkhead_candidates=2))  # fmt: skip
    assert parameter(plan, "bulkhead_candidates_run") == "2"
    with pytest.raises(ValueError, match="bulkhead_candidates"):
        EngineParameters(bulkhead_candidates=0)
    with pytest.raises(ValueError, match="bulkhead_radius_steps"):
        EngineParameters(bulkhead_radius_steps=11)


@pytest.mark.req("TE-02")
def test_a_fine_grid_on_a_long_rail_tries_a_bounded_number_of_positions() -> None:
    # A 1 cm grid over 5 m: 501 positions per bulkhead; only those near the ideal are tried.
    vehicle = Vehicle.model_validate(reefer(step=1, bulkheads=2))
    units = load_list([{"article": FROZEN, "quantity": 2}]).expand()
    layouts = candidate_layouts(vehicle, units, 4, 10)
    assert len(layouts) == 4
    assert all(admissible(vehicle, xs) is None for xs in layouts)


@pytest.mark.req("TE-02", "FL-07")
def test_the_layout_search_moves_an_earlier_bulkhead_back_when_a_later_one_has_no_room() -> None:
    from tlo_engine.compartments import _nearest_admissible

    door = {"label": "door", "kind": "door_clearance", "forbidden": False, "max_load_kg": 0,
            "region": {"origin": {"x_cm": 610, "y_cm": 0, "z_cm": 0},
                       "size": {"length_cm": 110, "width_cm": 245, "height_cm": 260}}}  # fmt: skip
    data = reefer(step=50, bulkheads=2, zones=[door])
    for b in data["multi_temperature"]["bulkheads"]:
        b["max_x_cm"] = 650
    vehicle = Vehicle.model_validate(data)
    # Greedy, B1 at 600 leaves B2 nowhere to stand (650 is in the door clearance).
    assert _nearest_admissible(vehicle, [600.0, 650.0]) == (550.0, 600.0)


# --- cooling per compartment (P2.75, ADR-0069) ----------------------------------------------


def cooled(evaporators: list[float | None], gap: float | None = None,
           classes: list[str | None] | None = None, **extra: Any) -> dict[str, Any]:  # fmt: skip
    """The reefer with an evaporator per band at x (``None``: not declared; 0: the host unit)."""
    data = reefer(bulkheads=len(evaporators) - 1, **extra)
    layout = data["multi_temperature"]
    for k, (band, x) in enumerate(zip(layout["bands"], evaporators, strict=True)):
        if x is not None:
            band["evaporator"] = {"label": f"E{k}", "x_cm": x, "length_cm": 0 if x == 0 else 50,
                                  "drop_cm": 0 if x == 0 else 25}  # fmt: skip
        if classes is not None and classes[k] is not None:
            band["atp_class"] = classes[k]
    for bulkhead in layout["bulkheads"]:
        bulkhead["return_gap_cm"] = gap
    return data


@pytest.mark.req("TE-02", "TE-03")
def test_the_bulkhead_stays_in_front_of_the_rear_compartment_evaporator() -> None:
    lines = [{"article": FROZEN, "quantity": 10}, {"article": CHILLED, "quantity": 2}]
    free = build(lines, reefer())
    (x,) = free.bulkhead_positions_cm
    # Many frozen goods push the bulkhead back; an evaporator just behind 300 cm stops it there.
    assert x > 300
    held = build(lines, cooled([0, 306], gap=10))
    (y,) = held.bulkhead_positions_cm
    assert y + 6 <= 306
    assert errors(held) == []
    vehicle = Vehicle.model_validate(cooled([0, 306]))
    assert admissible(vehicle, (310.0,)) == (
        "bulkhead B1 at 310 cm leaves an evaporator outside its compartment"
    )
    with pytest.raises(ValueError, match="leaves an evaporator outside"):
        build_plan(load_list(lines), vehicle, RULES, COMPAT, ADR, seed=7,
                   bulkhead_positions_cm=(310.0,))  # fmt: skip


@pytest.mark.req("TE-02", "TE-03")
def test_no_unit_is_placed_in_a_return_air_gap_or_under_an_evaporator() -> None:
    plan = build([{"article": FROZEN, "quantity": 6}, {"article": CHILLED, "quantity": 6}],
                 cooled([0, 500], gap=20))  # fmt: skip
    assert errors(plan) == []
    (x,) = plan.bulkhead_positions_cm
    for p in plan.placements:
        box_ = plan.placed_box(p)
        low, high = box_.origin.x_cm, box_.max_corner_cm[0]
        assert high <= x - 20 + 1e-4 or low >= x + 26 - 1e-4


@pytest.mark.req("TE-01", "TE-02")
def test_a_frozen_compartment_behind_a_bulkhead_needs_its_own_class() -> None:
    lines = [{"article": CHILLED, "quantity": 2}, {"article": FROZEN, "quantity": 2}]
    bands = [{"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6},
             {"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18}]  # fmt: skip
    data = reefer()
    data["multi_temperature"]["bands"] = bands
    plan = build(lines, data)
    assert errors(plan) == []
    assert {u.unit_id: u.reason for u in plan.unplaced} == {
        "L1/1": UnplacedReason.TEMPERATURE, "L1/2": UnplacedReason.TEMPERATURE
    }  # fmt: skip
    data["multi_temperature"]["bands"][1]["atp_class"] = "FRC"
    plan = build(lines, data)
    assert errors(plan) == []
    assert plan.unplaced == ()


@pytest.mark.req("TE-02", "TE-03", "TE-01")
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    frozen=st.integers(0, 5), chilled=st.integers(0, 5), bulkheads=st.integers(1, 2),
    evaporators=st.lists(st.one_of(st.none(), st.integers(0, 6)), min_size=3, max_size=3),
    gap=st.one_of(st.none(), st.sampled_from([0.0, 5.0, 30.0])), host=st.booleans(),
    classes=st.lists(st.sampled_from([None, "FRC", "FRA"]), min_size=3, max_size=3),
    frozen_behind=st.booleans(), seed=st.integers(0, 3),
)  # fmt: skip
def test_every_plan_with_evaporators_and_return_gaps_passes_the_validator(
    frozen: int,
    chilled: int,
    bulkheads: int,
    evaporators: list[int | None],
    gap: float | None,
    host: bool,
    classes: list[str | None],
    frozen_behind: bool,
    seed: int,
) -> None:
    from pydantic import ValidationError

    small = (60, 40, 50)
    lines = [{"article": goods(-25, -18, small, 20), "quantity": frozen},
             {"article": goods(0, 8, small, 20), "quantity": chilled}]  # fmt: skip
    lines = [line for line in lines if line["quantity"]] or [lines[0] | {"quantity": 1}]
    # Remote evaporators of the rear compartments, 50 cm long; each compartment's evaporator
    # lies in its own stretch of the rail, so most draws admit a layout.
    xs: list[float | None] = [0.0 if host else None]
    xs += [None if e is None else 120.0 + 250 * k + 20 * e
           for k, e in enumerate(evaporators[:bulkheads])]  # fmt: skip
    data = cooled(xs, gap, classes[: bulkheads + 1])
    if frozen_behind:
        # The frozen band behind a bulkhead: refused there unless it has a class of its own.
        bands = data["multi_temperature"]["bands"]
        for key in ("temperature_min_c", "temperature_max_c"):
            bands[0][key], bands[-1][key] = bands[-1][key], bands[0][key]
    try:
        vehicle = Vehicle.model_validate(data)
    except ValidationError:
        reject()  # evaporators out of order or leaving no layout: refused at the boundary
    plan = build(lines, vehicle.model_dump(mode="json"), seed=seed)
    assert errors(plan) == []
    layout = vehicle.multi_temperature
    assert layout is not None
    for k, x in enumerate(plan.bulkhead_positions_cm):
        front, back = layout.evaporator_bounds(k)
        assert front - 1e-6 <= x
        assert x + 6 <= back + 1e-6
    rear = layout.bands[-1]
    if frozen_behind and rear.atp_class is None and plan.bulkhead_positions_cm:
        # Every unit has a range: none travels in the classless frozen compartment at the back.
        assert all(compartment_of(plan, p.unit_id) != rear.label for p in plan.placements)
