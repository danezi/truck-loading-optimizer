"""Validator tests for the bulkhead masses in the figures (plan step P2.85, ADR-0071).

Acceptance criteria: every declared bulkhead mass is listed with the part of it that takes
payload, and the free-space check refuses a remaining payload that forgets it.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from test_securing import BOX, RULES, box, plan, unit
from tlo_domain.free_space import FreeSpaceReport
from tlo_domain.plan import LoadPlan
from tlo_domain.vehicle import Vehicle
from tlo_validator.compartments import BulkheadMassShare, bulkhead_masses, bulkhead_payload_kg
from tlo_validator.free_space import check_free_spaces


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


def report_with(remaining_kg: float) -> FreeSpaceReport:
    """A free-space report whose remaining payload is ``remaining_kg`` (the rest is not checked)."""
    body, unit = 600.0 * 240 * 240, 100.0**3
    return FreeSpaceReport.model_validate({
        "min_usable_cm": 10.0, "spaces": (),
        "body_volume_cm3": body, "loaded_volume_cm3": unit, "free_volume_cm3": body - unit,
        "remaining_volume_cm3": 0.0, "unusable_volume_cm3": body - unit,
        "too_small_volume_cm3": body - unit, "inaccessible_volume_cm3": 0.0,
        "remaining_weight_kg": remaining_kg, "axle_loads_checked": False,
    })  # fmt: skip


@pytest.mark.req("RE-01", "TE-02", "CF-06")
def test_the_free_space_check_refuses_a_remaining_payload_that_forgets_the_bulkhead() -> None:
    data = plan([unit(box((100, 100, 100), 200), 0, 70)], BOX).model_dump(mode="json")
    data["vehicle"] = three_bulkheads({"mass_kg": 100, "in_tare": False}).model_dump(mode="json")
    data["bulkhead_positions_cm"] = [150]
    p = LoadPlan.model_validate(data)
    payload = p.vehicle.weights.payload_kg

    def weight_problems(remaining_kg: float) -> list[str]:
        return [m for m in check_free_spaces(p, report_with(remaining_kg), RULES)
                if m.startswith("remaining weight")]  # fmt: skip

    # The goods (200 kg) and the bulkhead outside the tare (100 kg) take payload.
    assert weight_problems(payload - 300) == []
    assert weight_problems(payload - 200) == [
        f"remaining weight: {payload - 200:.6g} kg stated, {payload - 300:.6g} kg computed"
    ]
