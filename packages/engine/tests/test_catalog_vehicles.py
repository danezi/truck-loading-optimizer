"""The engine plans with a vehicle built from the catalogue (plan step P1.23; FL-08)."""

from __future__ import annotations

import pytest
from engine_scenarios import ADR, COMPAT, RULES, box, errors, load_list
from tlo_domain.catalog import load_default_catalog, to_vehicle
from tlo_engine import build_plan


@pytest.mark.req("FL-08")
@pytest.mark.parametrize("entry_id", ["container-20-gp", "container-40-gp", "container-40-hc"])
def test_a_catalogue_container_takes_a_load_the_validator_accepts(entry_id: str) -> None:
    vehicle = to_vehicle(load_default_catalog().entry(entry_id), accept_unverified=True)
    crate = box((120, 100, 100), 300, packaging={"type": "wooden_crate"})
    plan = build_plan(load_list([{"article": crate, "quantity": 8}]), vehicle, RULES, COMPAT, ADR,
                      seed=1)  # fmt: skip
    assert len(plan.placements) == 8
    assert errors(plan) == []
