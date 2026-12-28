"""Tests for the engine's floor rule (plan step P2.33, ST-02, FL-05, ADR-0059).

The engine counts the full mass of every unit above a floor unit against the floor rating
(conservative); the validator's own check (``tlo_validator.floor``) must accept every plan.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import TRUCK, box, build, errors, reasons
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.plan import LoadPlan, UnplacedReason, ViolationCode
from tlo_validator import check_floor

Line = tuple[tuple[float, float, float], float, int]


def rated(per_m2: float) -> dict[str, Any]:
    vehicle = copy.deepcopy(TRUCK)
    vehicle["floor"] = {"max_load_kg_per_m2": per_m2}
    return vehicle


def floor_errors(plan: LoadPlan) -> list[str]:
    return [v.message for v in check_floor(plan) if v.code is ViolationCode.FLOOR_LOAD]


@pytest.mark.req("ST-02")
@pytest.mark.req("FL-05")
def test_a_unit_too_heavy_for_the_floor_is_left_out_with_its_reason() -> None:
    # 260 kg on 0.25 m² is 1040 kg/m²; 240 kg is 960 kg/m².
    plan = build([{"article": box((50, 50, 50), 260)}, {"article": box((50, 50, 50), 240)}],
                 vehicle=rated(1000))  # fmt: skip
    assert reasons(plan) == {"L0/1": UnplacedReason.FLOOR_LOAD}
    assert [p.unit_id for p in plan.placements] == ["L1/1"]
    assert floor_errors(plan) == []


@pytest.mark.req("ST-02")
@pytest.mark.req("EM-03")
def test_the_engine_does_not_stack_above_the_floor_rating() -> None:
    # Two 400 kg boxes of 1 m² fit side by side at 700 kg/m², not on each other.
    plan = build([{"article": box((100, 100, 60), 400, stacking={"max_levels": 3}),
                   "quantity": 2}], vehicle=rated(700))  # fmt: skip
    assert len(plan.placements) == 2
    assert all(p.position.z_cm == 0 for p in plan.placements)
    assert floor_errors(plan) == []


@pytest.mark.req("ST-02")
def test_without_a_rating_the_engine_does_not_limit_the_floor() -> None:
    plan = build([{"article": box((20, 20, 20), 500)}])
    assert len(plan.placements) == 1
    found = check_floor(plan)
    assert [v.code for v in found] == [ViolationCode.FLOOR_NOT_CHECKED]


@pytest.mark.req("ST-02")
@pytest.mark.req("QL-02")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    per_m2=st.floats(200, 3000),
    lines=st.lists(st.tuples(st.sampled_from([(40, 40, 40), (60, 40, 50), (80, 60, 40),
                                              (120, 80, 60)]),
                             st.floats(5, 400), st.integers(1, 6)),
                   min_size=1, max_size=4),
)  # fmt: skip
def test_every_engine_plan_passes_the_validators_floor_check(
        per_m2: float, lines: list[Line]) -> None:  # fmt: skip
    articles = [{"article": box(size, mass, stacking={"max_levels": 4}), "quantity": count}
                for size, mass, count in lines]  # fmt: skip
    plan = build(articles, vehicle=rated(per_m2))
    assert floor_errors(plan) == []
    assert errors(plan) == []


def pallet(size: tuple[float, float, float], mass: float) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "P", "designation": "Pallet", "gross_mass_kg": mass,
            "shape": {"kind": "pallet", "pallet_type": "eur",
                      "size": {"length_cm": length, "width_cm": width, "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


def drum(mass: float) -> dict[str, Any]:
    return {"reference": "D", "designation": "Drum", "gross_mass_kg": mass,
            "shape": {"kind": "cylinder", "diameter_cm": 58.5, "length_cm": 40,
                      "axis": "vertical"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


@pytest.mark.req("ST-02")
@pytest.mark.req("QL-02")
@pytest.mark.parametrize(
    ("article", "placed"),
    [
        (pallet((120, 80, 60), 960 * (1 - 2e-9)), True),
        (pallet((120, 80, 60), 960 * (1 + 2e-9)), False),
        (pallet((130, 90, 60), 1100), False),  # on its 0.96 m² base, not the 1.17 m² load
        (drum(268), True),
        (drum(280), False),
    ],
)  # fmt: skip
def test_the_engine_uses_the_same_contact_areas_as_the_validator(article: dict[str, Any],
                                                                 placed: bool) -> None:  # fmt: skip
    plan = build([{"article": article}], vehicle=rated(1000))
    assert bool(plan.placements) is placed
    if not placed:
        assert reasons(plan) == {"L0/1": UnplacedReason.FLOOR_LOAD}
    assert floor_errors(plan) == []


@pytest.mark.req("ST-02")
def test_a_unit_too_heavy_for_the_floor_is_named_so_in_a_loaded_vehicle() -> None:
    # Raised positions on the light boxes refuse it for support or stacking; the cause is the
    # floor rating, so that is the reason given (explainability).
    lines = [{"article": box((60, 40, 40), 10, stacking={"max_levels": 4}), "quantity": 30},
             {"article": box((50, 50, 50), 400)}]  # fmt: skip
    plan = build(lines, vehicle=rated(1000))
    assert reasons(plan)["L1/1"] is UnplacedReason.FLOOR_LOAD


@pytest.mark.req("ST-02")
@pytest.mark.req("QL-02")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    per_m2=st.one_of(st.none(), st.floats(300, 3000)),
    pallets=st.lists(st.floats(100, 1500), max_size=4),
    drums=st.lists(st.floats(50, 400), max_size=4),
    boxes=st.lists(st.floats(5, 300), max_size=6),
)  # fmt: skip
def test_mixed_loads_pass_the_validator(
        per_m2: float | None, pallets: list[float], drums: list[float],
        boxes: list[float]) -> None:  # fmt: skip
    stackable = {"max_levels": 3}
    lines = ([{"article": pallet((130, 90, 60), m)} for m in pallets]
             + [{"article": drum(m)} for m in drums]
             + [{"article": box((60, 40, 40), m, stacking=stackable)} for m in boxes])  # fmt: skip
    if not lines:
        return
    vehicle = rated(per_m2) if per_m2 is not None else TRUCK
    plan = build(lines, vehicle=vehicle)
    assert errors(plan) == []
