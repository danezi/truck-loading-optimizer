"""The API's plan check runs the validator's floor rule (plan step P2.33, ST-02, ADR-0059)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from tlo_api.planning import PlanStatus, check
from tlo_domain.vehicle import Floor

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "scenarios"))
import golden


@pytest.mark.req("ST-02")
@pytest.mark.req("OP-07")
def test_a_plan_over_the_floor_rating_is_refused() -> None:
    scenario = golden.load_scenario(golden.SCENARIO_DIR / "truck-7t5-mixed.json")
    plan = golden.run(scenario)
    assert check(plan, scenario.rules).status is not PlanStatus.REFUSED
    # The same plan in a vehicle whose floor takes only 10 kg/m².
    weak = plan.vehicle.model_copy(update={"floor": Floor(max_load_kg_per_m2=10)})
    checked = check(plan.model_copy(update={"vehicle": weak}), scenario.rules)
    assert checked.status is PlanStatus.REFUSED
    assert "floor_load" in {v.code.value for v in checked.findings}
