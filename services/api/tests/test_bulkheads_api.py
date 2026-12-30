"""Pinned bulkhead positions in the plan request (P2.76, TE-02, FL-07, ADR-0062).

Also the voids at a bulkhead face in the loading instructions (P2.84, ADR-0069 section 4).

A dispatcher who has already set the movable bulkheads pins their front faces: the plan keeps
them exactly, or the request is refused with the reason before the engine runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tlo_api.control import final_indicators
from tlo_api.errors import ApiError
from tlo_api.figures import plan_figures
from tlo_api.instructions import loading_instructions
from tlo_api.planning import Planner, check, pinned_bulkheads, require_bulkheads, rules_for
from tlo_api.plans import PlanRequest
from tlo_domain.load_list import LoadList
from tlo_domain.plan import ViolationCode
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters
from tlo_validator.securing import HintKind

ROOT = Path(__file__).resolve().parents[3]
SCENARIO: dict[str, Any] = json.loads(
    (ROOT / "tests" / "scenarios" / "multi-temperature.json").read_text("utf-8")
)
RULES = rules_for(tuple(SCENARIO["rule_sets"]))


def reefer() -> Vehicle:
    """The golden multi-temperature reefer: one bulkhead B1 from 200 to 1200 cm, step 10."""
    return Vehicle.model_validate(SCENARIO["vehicle"])


def plan(pinned: tuple[float, ...] | None) -> Any:
    tractor = Tractor.model_validate(SCENARIO["tractor"])
    return Planner().build(LoadList.model_validate(SCENARIO["load_list"]), reefer(), RULES,
                           seed=SCENARIO["seed"], tractor=tractor, parameters=EngineParameters(),
                           name="pinned", bulkhead_positions_cm=pinned)  # fmt: skip


@pytest.mark.req("TE-02")
def test_a_pinned_position_is_used_as_given() -> None:
    require_bulkheads((600.0,), reefer(), RULES)
    pinned = plan((600.0,))
    assert pinned.bulkhead_positions_cm == (600.0,)
    assert pinned.placements
    assert pinned_bulkheads(pinned)
    # The engine's own choice is not marked as pinned: a full recomputation may move it.
    assert not pinned_bulkheads(plan(None))


@pytest.mark.req("TE-02")
@pytest.mark.req("FL-07")
@pytest.mark.parametrize(
    ("positions", "reason"),
    [
        ((605.0,), "bulkhead B1 at 605 cm is not one of its positions"),
        ((100.0,), "bulkhead B1 at 100 cm is not one of its positions"),
        ((600.0, 900.0), "2 positions for 1 bulkheads"),
    ],
)
def test_a_position_the_vehicle_cannot_take_is_refused_with_the_reason(
    positions: tuple[float, ...], reason: str
) -> None:
    with pytest.raises(ApiError) as refused:
        require_bulkheads(positions, reefer(), RULES)
    assert refused.value.status == 422
    assert refused.value.message == f"bulkhead_positions_cm: {reason}"


@pytest.mark.req("TE-02")
def test_pinning_a_vehicle_without_bulkheads_is_refused() -> None:
    plain = Vehicle.model_validate({**SCENARIO["vehicle"], "multi_temperature": None})
    with pytest.raises(ApiError, match="the vehicle has no movable bulkheads"):
        require_bulkheads((600.0,), plain, RULES)
    require_bulkheads(None, plain, RULES)


@pytest.mark.req("TE-02")
def test_the_request_field_is_optional_and_bounded() -> None:
    ids = {"name": "p", "load_list_id": "00000000-0000-0000-0000-000000000001",
           "vehicle_id": "00000000-0000-0000-0000-000000000002"}  # fmt: skip
    assert PlanRequest.model_validate(ids).bulkhead_positions_cm is None
    assert PlanRequest.model_validate({**ids, "bulkhead_positions_cm": [560]}
                                      ).bulkhead_positions_cm == [560.0]  # fmt: skip
    for bad in ([], [-1], [float("inf")], [1.0] * 21):
        with pytest.raises(ValueError, match="bulkhead_positions_cm"):
            PlanRequest.model_validate({**ids, "bulkhead_positions_cm": bad})


@pytest.mark.req("AR-03", "TE-02")
def test_a_void_to_a_bulkhead_face_reaches_the_step_card_with_its_label() -> None:
    checked = check(plan((1000.0,)), RULES)
    instructions = loading_instructions(checked)
    assert instructions is not None
    hints = [h for step in instructions.steps for h in step.hints if h.bulkhead is not None]
    assert hints
    assert {h.bulkhead for h in hints} == {"B1"}
    assert all(h.wall is None and h.other_rank is None for h in hints)
    assert all(h.kind in (HintKind.LOCKING_BAR, HintKind.LASH_DIRECTLY) for h in hints)
    # The units against the bulkhead's back face are told it holds nothing.
    assert any(v.code is ViolationCode.BLOCKING_CAPACITY and "bulkhead B1" in v.message
               for v in checked.findings)  # fmt: skip


def massive_plan(mass: dict[str, Any]) -> Any:
    """The golden reefer with ``mass`` on B1, B1 pinned at 600 cm, checked."""
    data = json.loads(json.dumps(SCENARIO["vehicle"]))
    data["multi_temperature"]["bulkheads"][0]["mass"] = mass
    tractor = Tractor.model_validate(SCENARIO["tractor"])
    built = Planner().build(LoadList.model_validate(SCENARIO["load_list"]),
                            Vehicle.model_validate(data), RULES, seed=SCENARIO["seed"],
                            tractor=tractor, parameters=EngineParameters(), name="mass",
                            bulkhead_positions_cm=(600.0,))  # fmt: skip
    return check(built, RULES)


@pytest.mark.req("RE-01", "TE-02", "SI-05")
@pytest.mark.parametrize(
    ("in_tare", "payload_kg"),
    [(False, 80.0), (None, 80.0), (True, 0.0)],
)
def test_the_figures_name_each_bulkhead_mass_and_its_payload_share(
    in_tare: bool | None, payload_kg: float
) -> None:
    mass: dict[str, Any] = {"mass_kg": 80}
    if in_tare is not None:
        mass["in_tare"] = in_tare
    checked = massive_plan(mass)
    figures = plan_figures(checked)
    assert [b.model_dump() for b in figures.bulkheads] == [
        {"label": "B1", "mass_kg": 80.0, "in_tare": in_tare, "payload_kg": payload_kg}]  # fmt: skip
    assert figures.payload_used_kg == pytest.approx(figures.mass_kg + payload_kg)
    indicators = final_indicators(checked)
    assert indicators is not None
    # The remaining payload never overstates what is left (P2.85).
    assert indicators.remaining_weight_kg == pytest.approx(
        figures.payload_kg - figures.payload_used_kg
    )


@pytest.mark.req("RE-01", "TE-02")
def test_a_vehicle_without_bulkhead_masses_lists_none() -> None:
    figures = plan_figures(check(plan((600.0,)), RULES))
    assert figures.bulkheads == []
    assert figures.payload_used_kg == figures.mass_kg
