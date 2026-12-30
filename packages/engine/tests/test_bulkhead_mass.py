"""Engine tests for the mass of movable bulkheads (plan step P2.82, ADR-0069 section 3).

Acceptance criteria: the engine's axle model follows the bulkheads' mass at each layout (a pure
moment when it is in the tare, payload when it is not, the worse end of the cargo space when
its tare position is unknown, both cases when its inclusion is unknown, ADR-0071), and every plan
it builds with declared masses passes the validator.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRACTOR, TRAILER, TRUCK, box, build, errors
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import LoadLine
from tlo_domain.plan import UnplacedReason, UnplacedUnit
from tlo_domain.vehicle import Vehicle
from tlo_engine.axles import AxleModel
from tlo_engine.fill import suggest_positions
from tlo_engine.free_space import analyse_free_space
from tlo_engine.geometry import placed_from_plan
from tlo_validator.free_space import check_free_spaces


def reefer(bulkheads: int = 1, **extra: Any) -> dict[str, Any]:
    """A rear-loaded reefer truck (defined here: the validator's tests share module names)."""
    data = copy.deepcopy(TRUCK)
    data.update({"name": "Reefer", "body_type": "reefer", "atp_class": "FRC",
                 "body_temperature_min_c": -20, "body_temperature_max_c": 12,
                 "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260}]})  # fmt: skip
    bands = [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
             {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6},
             {"label": "fresh", "temperature_min_c": 8, "temperature_max_c": 10}]  # fmt: skip
    data["multi_temperature"] = {
        "bulkheads": [{"label": f"B{k + 1}", "min_x_cm": 100, "max_x_cm": 600, "step_cm": 10,
                       "thickness_cm": 6, "rigid": True} for k in range(bulkheads)],
        "bands": bands[: bulkheads + 1],
    }  # fmt: skip
    data.update(extra)
    return data


def goods(low: float | None, high: float | None, size: tuple[float, float, float] = (
        120, 80, 100), mass: float = 150) -> dict[str, Any]:  # fmt: skip
    """A crated unit with a temperature range (this side up, so it never tips)."""
    article = box(size, mass, ("food",), packaging={"type": "wooden_crate"},
                  orientation={"this_side_up": True})  # fmt: skip
    article["contents"].update({"temperature_min_c": low, "temperature_max_c": high})
    return article


FROZEN, CHILLED = goods(-25, -18), goods(0, 8)


def massive(mass: dict[str, Any] | None, bulkheads: int = 1, **extra: Any) -> dict[str, Any]:
    """The reefer with the given mass on every bulkhead."""
    data = reefer(bulkheads=bulkheads, **extra)
    for bulkhead in data["multi_temperature"]["bulkheads"]:
        if mass is not None:
            bulkhead["mass"] = mass
    return data


def weights(payload: float) -> dict[str, float]:
    return {"gross_vehicle_weight_kg": 18000, "tare_kg": 8000, "payload_kg": payload}


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_outside_the_tare_takes_its_share_of_the_payload() -> None:
    # Four 150 kg crates fit 650 kg of payload; with a 100 kg bulkhead only three do.
    lines = [{"article": FROZEN, "quantity": 2}, {"article": CHILLED, "quantity": 2}]
    free = build(lines, massive(None, weights=weights(650)))
    assert len(free.placements) == 4
    loaded = build(lines, massive({"mass_kg": 100, "in_tare": False}, weights=weights(650)))
    assert len(loaded.placements) == 3
    assert errors(loaded) == []
    inside = build(lines, massive({"mass_kg": 100, "in_tare": True}, weights=weights(650)))
    assert len(inside.placements) == 4


@pytest.mark.req("RE-01", "TE-02")
def test_the_model_follows_the_bulkheads_to_each_layout() -> None:
    lines = [{"article": FROZEN, "quantity": 2}, {"article": CHILLED, "quantity": 2}]
    plan = build(lines, massive(None, weights=weights(700)))
    units = placed_from_plan(plan)
    goods_kg = sum(u.mass_high_kg for u in units)
    at = plan.bulkhead_positions_cm

    def model(mass_kg: float) -> AxleModel:
        data = massive({"mass_kg": mass_kg, "in_tare": False}, weights=weights(700))
        return AxleModel(Vehicle.model_validate(data), None, RULES)

    heavy = model(700 - goods_kg + 1)
    # Without positions a declared mass acts nowhere: the model refuses the units (fail closed).
    assert heavy.check(units) == "bulkhead positions unknown"
    assert heavy.at_bulkheads(at).check(units) == "payload"
    assert model(700 - goods_kg - 1).at_bulkheads(at).check(units) is None


@pytest.mark.req("RE-01", "TE-02")
def test_a_moment_in_the_tare_can_unload_the_steering_axle() -> None:
    # A very heavy bulkhead weighed at the front of its rail and set far back takes load off
    # the steering axle: the engine sees it, as the validator does.
    lines = [{"article": goods(0, 8), "quantity": 1}]
    light = massive({"mass_kg": 1, "in_tare": True, "tare_cog_x_cm": 103})
    heavy = massive({"mass_kg": 4000, "in_tare": True, "tare_cog_x_cm": 103})
    plan = build(lines, light)
    units = placed_from_plan(plan)
    at = (600.0,)
    assert AxleModel(Vehicle.model_validate(light), None, RULES).at_bulkheads(at).check(
        units) is None  # fmt: skip
    problem = AxleModel(Vehicle.model_validate(heavy), None, RULES).at_bulkheads(at).check(units)
    assert problem is not None
    assert "steering" in problem or "underload" in problem
    unknown = massive({"mass_kg": 4000, "in_tare": True})
    assert AxleModel(Vehicle.model_validate(unknown), None, RULES).at_bulkheads(at).check(
        units) is not None  # fmt: skip


MASSES = st.one_of(
    st.none(),
    st.builds(lambda m: {"mass_kg": m, "in_tare": False}, st.floats(1, 300)),
    st.builds(lambda m: {"mass_kg": m, "in_tare": True}, st.floats(1, 300)),
    st.builds(lambda m: {"mass_kg": m}, st.floats(1, 300)),
    st.builds(lambda m, x: {"mass_kg": m, "in_tare": True, "tare_cog_x_cm": x},
              st.floats(1, 300), st.floats(0, 700)),
)  # fmt: skip


@given(
    frozen=st.integers(0, 6),
    chilled=st.integers(0, 6),
    bulkheads=st.integers(1, 2),
    mass=MASSES,
    payload=st.sampled_from([600, 1500, 10000]),
    seed=st.integers(0, 2),
)
@settings(max_examples=30, deadline=None)
@pytest.mark.req("RE-01", "TE-02")
def test_every_plan_with_bulkhead_masses_passes_the_validator(
    frozen: int, chilled: int, bulkheads: int, mass: dict[str, Any] | None, payload: float,
    seed: int,
) -> None:  # fmt: skip
    small = (60, 40, 50)
    lines = [{"article": goods(-25, -18, small, 120), "quantity": frozen},
             {"article": goods(0, 8, small, 120), "quantity": chilled}]  # fmt: skip
    lines = [line for line in lines if line["quantity"]] or [lines[0] | {"quantity": 1}]
    vehicle = massive(mass, bulkheads, weights=weights(payload))
    plan = build(lines, vehicle, seed=seed)
    assert errors(plan) == []


def reefer_trailer(mass: dict[str, Any] | None) -> dict[str, Any]:
    """The semi-trailer as a two-compartment reefer with a bulkhead rail 200 to 1200 cm."""
    data = copy.deepcopy(TRAILER)
    data.update({"body_type": "reefer", "atp_class": "FRC", "body_temperature_min_c": -20,
                 "body_temperature_max_c": 12})  # fmt: skip
    bulkhead: dict[str, Any] = {"label": "B1", "min_x_cm": 200, "max_x_cm": 1200,
                                "step_cm": 20, "thickness_cm": 6, "rigid": True}  # fmt: skip
    if mass is not None:
        bulkhead["mass"] = mass
    data["multi_temperature"] = {
        "bulkheads": [bulkhead],
        "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
                  {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
    }  # fmt: skip
    return data


@given(frozen=st.integers(0, 8), chilled=st.integers(0, 8),
       mass=st.one_of(MASSES, st.builds(lambda m: {"mass_kg": m}, st.floats(500, 3000))),
       seed=st.integers(0, 1))  # fmt: skip
@settings(max_examples=15, deadline=None)
@pytest.mark.req("RE-01", "TE-02")
def test_every_semi_trailer_plan_with_a_bulkhead_mass_passes_the_validator(
    frozen: int, chilled: int, mass: dict[str, Any] | None, seed: int
) -> None:
    lines = [{"article": goods(-25, -18, mass=900), "quantity": frozen},
             {"article": goods(0, 8, mass=900), "quantity": chilled}]  # fmt: skip
    lines = [line for line in lines if line["quantity"]] or [lines[0] | {"quantity": 1}]
    plan = build(lines, reefer_trailer(mass), seed=seed, tractor=TRACTOR)
    assert errors(plan) == []


@pytest.mark.req("RE-01", "TE-02")
def test_a_container_counts_a_bulkhead_outside_the_tare_in_its_payload() -> None:
    lines = [{"article": FROZEN, "quantity": 2}, {"article": CHILLED, "quantity": 2}]

    def container(mass: dict[str, Any] | None) -> dict[str, Any]:
        data = massive(mass, kind="container", body_type="container", supports=[],
                       weights=weights(650))  # fmt: skip
        data.pop("equipment", None)
        return data

    assert len(build(lines, container(None)).placements) == 4
    loaded = build(lines, container({"mass_kg": 100, "in_tare": False}))
    assert len(loaded.placements) == 3
    assert errors(loaded) == []
    unknown = build(lines, container({"mass_kg": 100}))
    assert len(unknown.placements) == 3


@pytest.mark.req("RE-01", "TE-02", "RP-01")
def test_fill_refuses_a_plan_without_a_bulkhead_layout_with_the_reason() -> None:
    plan = build([{"article": FROZEN, "quantity": 1}], massive({"mass_kg": 100}))
    blank = plan.model_copy(update={"placements": (), "bulkhead_positions_cm": ()})
    extra = LoadLine.model_validate({"id": "X", "article": FROZEN, "quantity": 1})
    found = suggest_positions(blank, extra, RULES, COMPAT, ADR)
    assert isinstance(found, UnplacedUnit)
    assert found.reason is UnplacedReason.MISSING_DATA
    assert found.detail == "the plan has no bulkhead layout: compute a new plan"


@given(
    frozen=st.integers(0, 8),
    chilled=st.integers(0, 8),
    bulkheads=st.integers(1, 2),
    seed=st.integers(0, 2),
)
@settings(max_examples=30, deadline=None)
@pytest.mark.req("AR-04", "TE-02")
def test_no_engine_plan_leans_a_unit_on_a_bulkhead(
    frozen: int, chilled: int, bulkheads: int, seed: int
) -> None:
    # The engine keeps every unit stable by itself (hold.py): a unit that would tip is left
    # out, so no plan leans one on a bulkhead, which holds nothing (P2.84, ADR-0069 section
    # 4). Units next to the faces are placed; the validator, run here as the oracle, finds no
    # tipping, while the face warnings say they need their own securing.
    stable, tall = (60, 60, 70), (50, 50, 160)
    lines = [{"article": goods(-25, -18, stable, 80), "quantity": frozen},
             {"article": goods(0, 8, stable, 80), "quantity": chilled},
             {"article": goods(0, 8, tall, 80), "quantity": 1}]  # fmt: skip
    lines = [line for line in lines if line["quantity"]]
    plan = build(lines, reefer(bulkheads=bulkheads), seed=seed)
    assert errors(plan) == []
    # The tall unit is the last line: it tips by itself, so it is never placed.
    assert f"L{len(lines) - 1}/1" not in {pl.unit_id for pl in plan.placements}


@pytest.mark.parametrize("bulkheads", [1, 2])
@pytest.mark.req("AR-04", "TE-02")
def test_a_unit_that_tips_is_refused_for_stability_not_only_its_band(bulkheads: int) -> None:
    # Chilled goods only: the layout has a chilled compartment, so the tall unit is refused by
    # the stability rule too, never leaned on a bulkhead.
    lines = [{"article": goods(0, 8, (60, 60, 70), 80), "quantity": 3},
             {"article": goods(0, 8, (50, 50, 160), 80), "quantity": 1}]  # fmt: skip
    plan = build(lines, reefer(bulkheads=bulkheads), seed=0)
    [tall_unit] = plan.unplaced
    assert tall_unit.unit_id == "L1/1"
    assert "tipping" in (tall_unit.detail or "")
    assert errors(plan) == []


@given(mass=MASSES, bulkheads=st.integers(1, 2), chilled=st.integers(1, 4))
@settings(max_examples=20, deadline=None)
@pytest.mark.req("RE-01", "TE-02")
def test_the_remaining_payload_never_overstates_what_is_left(
    mass: dict[str, Any] | None, bulkheads: int, chilled: int
) -> None:
    # A bulkhead outside the tare, or of unknown inclusion, takes payload wherever it stands
    # (P2.85, ADR-0071); the validator confirms the engine's figure with its own code.
    vehicle = massive(mass, bulkheads, weights=weights(1500))
    plan = build([{"article": goods(0, 8, (60, 40, 50), 120), "quantity": chilled}], vehicle)
    report = analyse_free_space(plan, RULES, COMPAT, ADR, with_loads=False)
    loaded = sum(placed.mass_high_kg for placed in placed_from_plan(plan))
    taken = 0.0 if mass is None or mass.get("in_tare") is True else mass["mass_kg"] * bulkheads
    assert report.remaining_weight_kg == pytest.approx(1500 - loaded - taken)
    assert check_free_spaces(plan, report, RULES) == ()
