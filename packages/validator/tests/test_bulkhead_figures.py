"""Validator tests for the bulkhead masses in the figures (plan step P2.85, ADR-0071).

Acceptance criteria: every declared bulkhead mass is listed with the part of it that takes
payload, and the free-space check refuses a remaining payload that forgets it.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from test_securing import BOX
from tlo_domain.vehicle import Vehicle
from tlo_validator.compartments import BulkheadMassShare, bulkhead_masses, bulkhead_payload_kg


def three_bulkheads(*masses: dict[str, Any] | None) -> Vehicle:
    """A 600 cm reefer box with one bulkhead per mass (defined here: module names clash)."""
    data = copy.deepcopy(BOX)
    data.update({"body_type": "reefer", "atp_class": "FRC", "body_temperature_min_c": -25,
                 "body_temperature_max_c": 12})  # fmt: skip
    bulkheads = []
    for index, mass in enumerate(masses):
        bulkhead: dict[str, Any] = {"label": f"B{index + 1}", "min_x_cm": 100 + 150 * index,
                                    "max_x_cm": 200 + 150 * index, "step_cm": 50,
                                    "thickness_cm": 6, "rigid": True}  # fmt: skip
        if mass is not None:
            bulkhead["mass"] = mass
        bulkheads.append(bulkhead)
    bands = [{"label": f"band{k}", "temperature_min_c": -20 + 6 * k,
              "temperature_max_c": -18 + 6 * k} for k in range(len(masses) + 1)]  # fmt: skip
    data["multi_temperature"] = {"bulkheads": bulkheads, "bands": bands}
    return Vehicle.model_validate(data)


@pytest.mark.req("RE-01", "TE-02")
def test_each_declared_mass_is_listed_with_its_payload_share() -> None:
    vehicle = three_bulkheads({"mass_kg": 50, "in_tare": True}, {"mass_kg": 60, "in_tare": False},
                              {"mass_kg": 70})  # fmt: skip
    assert bulkhead_masses(vehicle) == (
        BulkheadMassShare("B1", 50.0, True, 0.0),
        BulkheadMassShare("B2", 60.0, False, 60.0),
        BulkheadMassShare("B3", 70.0, None, 70.0),
    )
    # In the tare it only shifts mass; outside it, or unknown, it takes payload (ADR-0071).
    assert bulkhead_payload_kg(vehicle) == pytest.approx(130.0)


@pytest.mark.req("RE-01", "TE-02")
def test_an_undeclared_mass_or_no_layout_counts_nothing() -> None:
    assert bulkhead_masses(three_bulkheads(None)) == ()
    assert bulkhead_payload_kg(Vehicle.model_validate(BOX)) == 0.0
