"""Tests for objectives, priorities and unplaced reasons (plan step P1.17, ADR-0019)."""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, VAN, box, errors, load_list
from tlo_domain.plan import LoadPlan, UnplacedReason
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, Objective, build_plan

CRATE = {"type": "wooden_crate"}


def build(lines: list[dict[str, Any]], objective: Objective) -> LoadPlan:
    return build_plan(load_list(lines), Vehicle.model_validate(VAN), RULES, COMPAT, ADR, seed=1,
                      parameters=EngineParameters(objective=objective))  # fmt: skip


def heavy_and_light() -> list[dict[str, Any]]:
    """Two 500 kg crates worth 1000 each and ten 100 kg boxes worth 50 each, all optional."""
    return [{"article": box((100, 80, 80), 500, packaging=CRATE), "quantity": 2,
             "priority": "optional", "value": 1000.0},
            {"article": box((40, 40, 40), 100, packaging=CRATE), "quantity": 10,
             "priority": "optional", "value": 50.0}]  # fmt: skip


def totals(plan: LoadPlan, lines: list[dict[str, Any]]) -> tuple[int, float, float]:
    by_line = {f"L{i}": line for i, line in enumerate(lines)}
    loaded = [by_line[p.unit_id.split("/")[0]] for p in plan.placements]
    return (len(loaded), sum(ln["article"]["gross_mass_kg"] for ln in loaded),
            sum(ln["value"] for ln in loaded))  # fmt: skip


@pytest.mark.req("CA-04")
def test_the_objective_decides_what_the_payload_carries() -> None:
    lines = heavy_and_light()
    count = totals(build(lines, Objective.COUNT), lines)
    weight = totals(build(lines, Objective.WEIGHT), lines)
    value = totals(build(lines, Objective.VALUE), lines)
    assert count[0] > weight[0]
    assert weight[1] >= count[1]
    assert value[2] > count[2]
    for objective in Objective:
        assert errors(build(lines, objective)) == []


@pytest.mark.req("CA-04")
@pytest.mark.req("CA-06")
def test_units_the_payload_cannot_carry_are_left_out_with_the_payload_reason() -> None:
    plan = build(heavy_and_light(), Objective.COUNT)
    payload = [u for u in plan.unplaced if u.reason is UnplacedReason.PAYLOAD]
    assert payload
    assert all("kg of payload left" in (u.detail or "") for u in payload)


@pytest.mark.req("CA-04")
def test_the_objective_is_recorded_in_the_provenance() -> None:
    plan = build(heavy_and_light(), Objective.VALUE)
    assert plan.provenance.objective == "value"
    assert {p.name: p.value for p in plan.provenance.parameters}["objective"] == "value"


@pytest.mark.req("SA-06")
def test_a_mandatory_unit_goes_first_whatever_its_place_in_the_list() -> None:
    lines = [
        {"article": box((40, 40, 40), 50, packaging=CRATE), "quantity": 30, "priority": "optional"},
        {"article": box((400, 170, 100), 300, packaging=CRATE), "priority": "mandatory"},
    ]
    plan = build(lines, Objective.COUNT)
    assert "L1/1" in {p.unit_id for p in plan.placements}
    assert not plan.has_errors
    assert errors(plan) == []


@pytest.mark.req("SA-06")
def test_desired_units_go_before_optional_ones() -> None:
    lines = [
        {
            "article": box((100, 80, 80), 500, packaging=CRATE),
            "quantity": 2,
            "priority": "optional",
        },
        {"article": box((100, 80, 80), 500, packaging=CRATE), "quantity": 2, "priority": "desired"},
    ]
    plan = build(lines, Objective.VOLUME)
    loaded = {p.unit_id for p in plan.placements}
    assert {"L1/1", "L1/2"} <= loaded
    assert {u.reason for u in plan.unplaced} == {UnplacedReason.PAYLOAD}


@pytest.mark.req("CA-06")
def test_a_refused_unit_lists_what_refused_it() -> None:
    plan = build(
        [
            {
                "article": box((40, 40, 180), 30, orientation={"this_side_up": True}),
                "priority": "optional",
            }
        ],
        Objective.COUNT,
    )
    assert plan.unplaced[0].reason is UnplacedReason.TIPPING
    detail = plan.unplaced[0].detail or ""
    assert detail.startswith("candidate positions refused: tipping")


@pytest.mark.req("SA-06")
def test_an_optional_later_stop_never_blocks_a_mandatory_unit() -> None:
    from engine_scenarios import SIDE_DOOR_VAN

    lines = [{"article": box((60, 40, 40), 20, packaging=CRATE), "stop_id": "S1",
              "priority": "mandatory"},
             {"article": box((60, 40, 40), 20, packaging=CRATE), "stop_id": "S2",
              "priority": "optional"}]  # fmt: skip
    plan = build_plan(load_list(lines, stops=2), Vehicle.model_validate(SIDE_DOOR_VAN), RULES,
                      COMPAT, ADR, seed=1)  # fmt: skip
    alone = build_plan(load_list(lines[:1], stops=2), Vehicle.model_validate(SIDE_DOOR_VAN),
                       RULES, COMPAT, ADR, seed=1)  # fmt: skip
    assert "L0/1" in {p.unit_id for p in plan.placements}
    assert [p.model_dump() for p in plan.placements if p.unit_id == "L0/1"] == [
        p.model_dump() for p in alone.placements
    ]
    assert errors(plan) == []


@pytest.mark.req("CA-04")
def test_an_objective_given_as_text_is_checked_and_missing_values_are_counted() -> None:
    assert EngineParameters(objective="count").objective is Objective.COUNT  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="cheapest"):
        EngineParameters(objective="cheapest")  # type: ignore[arg-type]
    lines = heavy_and_light()
    del lines[1]["value"]
    plan = build(lines, Objective.VALUE)
    assert {p.name: p.value for p in plan.provenance.parameters}["units_without_value"] == "10"
