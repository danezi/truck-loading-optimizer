"""Tests for the wall and layer builder and its selection (plan step P1.18, ADR-0020)."""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRACTOR, TRAILER, TRUCK, VAN, box, errors
from engine_scenarios import load_list as make_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import Priority
from tlo_domain.plan import LoadPlan
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import Builder, EngineParameters, Objective, build_plan
from tlo_engine.openings import OpeningsInUse
from tlo_engine.walls import choose_layout

CRATE = {"type": "wooden_crate"}

#: Homogeneous scenarios: lines, vehicle, tractor.
SCENARIOS: dict[str, tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any] | None]] = {
    "euro pallets in a semi-trailer": (
        [{"article": box((120, 80, 90), 400, packaging=CRATE, stacking={"nothing_on_top": True},
                         orientation={"this_side_up": True}), "quantity": 36}],
        TRAILER, TRACTOR,
    ),
    "moving cartons in a van": ([{"article": box((60, 40, 40), 8), "quantity": 50}], VAN, None),
    "crates in a truck": (
        [{"article": box((110, 70, 80), 60, packaging=CRATE), "quantity": 40}], TRUCK, None,
    ),
    "flat cartons in a truck": (
        [{"article": box((80, 60, 50), 15), "quantity": 40}], TRUCK, None,
    ),
}  # fmt: skip


def plan_for(name: str, builder: Builder, objective: Objective = Objective.VOLUME) -> LoadPlan:
    lines, vehicle, tractor = SCENARIOS[name]
    return build_plan(make_list(lines), Vehicle.model_validate(vehicle), RULES, COMPAT, ADR,
                      seed=3, tractor=Tractor.model_validate(tractor) if tractor else None,
                      parameters=EngineParameters(objective=objective,
                                                  builder=builder))  # fmt: skip


def fill_rate(plan: LoadPlan) -> float:
    """Loaded volume over the volume of the cargo space."""
    v = plan.vehicle.interior
    loaded = sum(plan.unit(p.unit_id).article.bounding_box().volume_cm3 for p in plan.placements)
    return loaded / (v.length_cm * v.width_cm * v.height_cm)


# --- the grid ---------------------------------------------------------------------------------


@pytest.mark.req("CA-01")
def test_the_grid_with_most_units_wins_and_fills_wall_by_wall() -> None:
    options = [(Rotation.PL_PW_PH, (120.0, 80.0, 150.0)), (Rotation.MW_PL_PH, (80.0, 120.0, 150.0))]
    layout = choose_layout(options, 0.0, (1360.0, 245.0, 270.0), 40, 1)
    assert layout is not None
    assert layout.rotation is Rotation.MW_PL_PH
    assert len(layout.positions) == 34
    assert layout.positions[:3] == ((0.0, 0.0, 0.0), (0.0, 120.0, 0.0), (80.0, 0.0, 0.0))


@pytest.mark.req("CA-01")
def test_a_wall_rises_tier_by_tier_up_to_the_stacking_limit() -> None:
    layout = choose_layout([(Rotation.PL_PW_PH, (60.0, 40.0, 40.0))], 100.0,
                           (420.0, 175.0, 190.0), 20, 2)  # fmt: skip
    assert layout is not None
    first_wall = [p for p in layout.positions if p[0] == 100.0]
    assert first_wall == [(100.0, y, z) for z in (0.0, 40.0) for y in (0.0, 40.0, 80.0, 120.0)]
    assert max(p[2] for p in layout.positions) == 40.0


@pytest.mark.req("CA-01")
def test_equal_grids_prefer_the_shorter_one_then_the_canonical_rotation() -> None:
    options = [(Rotation.PL_PW_PH, (100.0, 60.0, 50.0)), (Rotation.MW_PL_PH, (60.0, 100.0, 50.0))]
    layout = choose_layout(options, 0.0, (400.0, 200.0, 50.0), 4, None)
    assert layout is not None
    assert layout.rotation is Rotation.MW_PL_PH  # two walls 60 cm deep instead of 100 cm
    same = choose_layout([options[0], options[0]], 0.0, (400.0, 200.0, 50.0), 4, None)
    assert same is not None
    assert same.rotation is Rotation.PL_PW_PH


def test_no_grid_when_nothing_fits_behind_the_load() -> None:
    assert choose_layout([(Rotation.PL_PW_PH, (100.0, 50.0, 50.0))], 350.0,
                         (400.0, 200.0, 50.0), 3, None) is None  # fmt: skip


@pytest.mark.req("CA-01")
def test_the_expected_stack_height_follows_the_weakest_limit() -> None:
    from tlo_engine.axles import AxleModel
    from tlo_engine.hold import Hold

    vehicle = Vehicle.model_validate(TRUCK)
    hold = Hold(
        vehicle,
        None,
        RULES,
        COMPAT,
        ADR,
        AxleModel(vehicle, None, RULES),
        {},
        openings=OpeningsInUse.every(),
    )
    units = make_list([
        {"article": box((60, 40, 40), 10, stacking={"nothing_on_top": True})},
        {"article": box((60, 40, 40), 10, packaging=CRATE, stacking={"max_levels": 3})},
        {"article": box((60, 40, 40), 10, packaging=CRATE,
                        stacking={"max_load_on_top_kg": 25})},
        {"article": box((60, 40, 40), 10, packaging=CRATE)},
        {"article": box((60, 40, 40), 400, packaging={"type": "single_wall_carton"})},
    ]).expand()  # fmt: skip
    levels = [hold.expected_levels(u) for u in units]
    # Three levels give a mass limit of two units, and the hold counts f_dyn on it: two tiers.
    assert levels[:2] == [1, 2]
    assert levels[2] is not None
    assert 2 <= levels[2] <= 3  # 25 kg carries two units of 10 kg (less with f_dyn)
    assert levels[4] == 1  # a carton that cannot carry its own twin


# --- homogeneous scenarios --------------------------------------------------------------------


@pytest.mark.req("CA-01")
@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_on_homogeneous_loads_the_default_fills_at_least_as_much_as_extreme_points(
    name: str,
) -> None:
    extreme = plan_for(name, Builder.EXTREME_POINTS)
    best = plan_for(name, Builder.BEST)
    walls = plan_for(name, Builder.WALLS)
    assert fill_rate(best) >= fill_rate(extreme)
    assert fill_rate(best) == max(fill_rate(extreme), fill_rate(walls))
    for plan in (extreme, best, walls):
        assert errors(plan) == []


@pytest.mark.req("CA-01")
def test_walls_load_a_row_of_euro_pallets_more_in_a_semi_trailer() -> None:
    extreme = plan_for("euro pallets in a semi-trailer", Builder.EXTREME_POINTS)
    best = plan_for("euro pallets in a semi-trailer", Builder.BEST)
    assert (len(extreme.placements), len(best.placements)) == (33, 34)
    used = {p.name: p.value for p in best.provenance.parameters}
    assert used["builders_used"] == "mandatory:walls"
    assert used["builder"] == "best"
    assert len({p.rotation for p in best.placements}) == 1


@pytest.mark.req("OP-05")
def test_the_default_builder_is_deterministic() -> None:
    first = plan_for("crates in a truck", Builder.BEST)
    second = plan_for("crates in a truck", Builder.BEST)
    assert first.to_json() == second.to_json()


def test_a_builder_given_as_text_is_checked() -> None:
    assert EngineParameters(builder="walls").builder is Builder.WALLS  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="towers"):
        EngineParameters(builder="towers")  # type: ignore[arg-type]


@pytest.mark.req("SA-06")
def test_each_class_keeps_its_own_builder() -> None:
    lines = [
        {"article": box((120, 80, 90), 400, packaging=CRATE, stacking={"nothing_on_top": True},
                        orientation={"this_side_up": True}),
         "quantity": 30, "priority": "mandatory"},
        {"article": box((60, 40, 40), 8), "quantity": 5, "priority": "optional"},
    ]  # fmt: skip
    plan = build_plan(make_list(lines), Vehicle.model_validate(TRAILER), RULES, COMPAT, ADR,
                      seed=3, tractor=Tractor.model_validate(TRACTOR))  # fmt: skip
    used = {p.name: p.value for p in plan.provenance.parameters}["builders_used"]
    assert used.startswith(f"{Priority.MANDATORY.value}:")
    assert f"{Priority.OPTIONAL.value}:" in used
    assert errors(plan) == []


# --- property: never worse than the extreme points on homogeneous loads -----------------------


@st.composite
def homogeneous(draw: st.DrawFn) -> tuple[list[dict[str, Any]], dict[str, Any], Objective]:
    size = (draw(st.integers(30, 130)), draw(st.integers(30, 120)), draw(st.integers(20, 120)))
    mass = draw(st.integers(2, 120))
    extra: dict[str, Any] = draw(st.sampled_from(
        [{}, {"packaging": CRATE}, {"stacking": {"nothing_on_top": True}},
         {"stacking": {"max_levels": 2}}, {"orientation": {"this_side_up": True}}]))  # fmt: skip
    quantity = draw(st.integers(2, 40))
    vehicle = draw(st.sampled_from([VAN, TRUCK]))
    objective = draw(st.sampled_from(list(Objective)))
    return [{"article": box(size, mass, **extra), "quantity": quantity}], vehicle, objective


@pytest.mark.req("CA-01")
@pytest.mark.req("CA-04")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(homogeneous())
def test_the_default_builder_is_never_worse_than_extreme_points(
    case: tuple[list[dict[str, Any]], dict[str, Any], Objective],
) -> None:
    lines, vehicle, objective = case

    def run(builder: Builder) -> LoadPlan:
        return build_plan(make_list(lines), Vehicle.model_validate(vehicle), RULES, COMPAT, ADR,
                          seed=1, parameters=EngineParameters(objective=objective,
                                                              builder=builder))  # fmt: skip

    extreme, best = run(Builder.EXTREME_POINTS), run(Builder.BEST)
    assert len(best.placements) >= len(extreme.placements)
    assert fill_rate(best) >= fill_rate(extreme)
    assert errors(best) == []
