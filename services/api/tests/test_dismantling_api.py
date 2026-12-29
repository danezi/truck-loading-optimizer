"""The API's plans take objects apart when needed and report partial objects (P2.40, LI-05)."""

from __future__ import annotations

from typing import Any

import pytest
from tlo_api.planning import Planner, check, rules_for
from tlo_domain.load_list import LoadList
from tlo_domain.plan import ViolationCode
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters

VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True, "tare_load_kg": 1300},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2000,
                  "tare_load_kg": 1000}],
    "equipment": {"body_certification": "ISO_27956"},
}  # fmt: skip


def crate(size: tuple[float, float, float], mass: float) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "C", "designation": "Crate", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]},
            "packaging": {"type": "wooden_crate"}}  # fmt: skip


@pytest.mark.req("LI-05")
def test_a_plan_from_the_api_takes_apart_what_needs_it_and_checks_it() -> None:
    rules = rules_for(("EU-96-53", "TLO-DEFAULTS", "EN-12195-1"))
    load_list = LoadList.model_validate({"name": "l", "lines": [
        {"id": "shelf", "article": crate((500, 60, 80), 60), "priority": "optional",
         "dismantled_parts": [{"article": crate((150, 60, 20), 15), "quantity": 4}]}]})  # fmt: skip
    plan = Planner().build(load_list, Vehicle.model_validate(VAN), rules, seed=1, tractor=None,
                           parameters=EngineParameters(), name="p")  # fmt: skip
    assert plan.dismantled_lines == ("shelf",)
    # The list declares no openings: the rear only, said by a notice (ADR-0067).
    assert [v.code for v in plan.violations] == [
        ViolationCode.DISMANTLING_NEEDED,
        ViolationCode.OPENINGS_ASSUMED,
    ]
    assert not [f for f in check(plan, rules).findings if f.code is ViolationCode.PARTIAL_OBJECT]
    # One part taken out by hand: the API's check names the incomplete object.
    partial = plan.model_copy(update={
        "placements": plan.placements[:-1],
        "unplaced": (*plan.unplaced, {"unit_id": plan.placements[-1].unit_id,
                                      "reason": "no_space"}),
    })  # fmt: skip
    partial = type(plan).model_validate(partial.model_dump())
    found = [f for f in check(partial, rules).findings if f.code is ViolationCode.PARTIAL_OBJECT]
    assert [f.message.split(" ")[1] for f in found] == ["shelf/1"]
