"""Pinned bulkhead positions in the plan request (P2.76, TE-02, FL-07, ADR-0062).

A dispatcher who has already set the movable bulkheads pins their front faces: the plan keeps
them exactly, or the request is refused with the reason before the engine runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tlo_api.errors import ApiError
from tlo_api.planning import Planner, pinned_bulkheads, require_bulkheads, rules_for
from tlo_api.plans import PlanRequest
from tlo_domain.load_list import LoadList
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters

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
