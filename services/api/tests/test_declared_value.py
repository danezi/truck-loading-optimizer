"""Tests for the declared value figures of a plan (plan step P2.39, MA-08, ADR-0065)."""

from __future__ import annotations

from typing import Any

import pytest
from tlo_api.figures import StopValue, plan_figures, plan_values
from tlo_api.planning import Checked, PlanStatus
from tlo_domain.plan import LoadPlan

VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True, "tare_load_kg": 1300},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2000,
                  "tare_load_kg": 1000}],
}  # fmt: skip


def article(reference: str) -> dict[str, Any]:
    return {"reference": reference, "designation": reference, "gross_mass_kg": 10,
            "shape": {"kind": "box", "size": {"length_cm": 40, "width_cm": 40,
                                              "height_cm": 40}}}  # fmt: skip


def plan(placed: list[str], left_out: list[str], currency: str | None = "EUR") -> LoadPlan:
    lines = [
        {"id": "a", "article": article("A"), "quantity": 2, "value": 100.0, "stop_id": "S2",
         "priority": "optional"},
        {"id": "b", "article": article("B"), "value": 500.0, "stop_id": "S1",
         "priority": "optional",
         "dismantled_parts": [{"article": article("P"), "quantity": 2}]},
        {"id": "c", "article": article("C"), "stop_id": "S1"},
    ]  # fmt: skip
    load_list: dict[str, Any] = {"name": "l", "lines": lines,
                                 "stops": [{"id": "S1", "sequence": 1},
                                           {"id": "S2", "sequence": 2}]}  # fmt: skip
    if currency is not None:
        load_list["currency"] = currency
    placements = [{"unit_id": u, "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": 40.0 * i, "y_cm": 0, "z_cm": 0}}
                  for i, u in enumerate(placed)]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": VAN, "load_list": load_list, "dismantled_lines": ["b"],
        "placements": placements,
        "unplaced": [{"unit_id": u, "reason": "no_space"} for u in left_out],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


@pytest.mark.req("MA-08")
def test_the_loaded_value_counts_complete_objects_per_stop() -> None:
    values = plan_values(plan(["b/1/1/1", "b/1/1/2", "a/1", "c/1"], ["a/2"]))
    assert values is not None
    assert (values.currency, values.total, values.loaded) == ("EUR", 700.0, 600.0)
    assert values.by_stop == [StopValue(stop_id="S1", loaded=500.0),
                              StopValue(stop_id="S2", loaded=100.0)]  # fmt: skip


@pytest.mark.req("MA-08")
def test_a_partly_loaded_dismantled_object_counts_nothing() -> None:
    values = plan_values(plan(["b/1/1/1", "a/1", "a/2", "c/1"], ["b/1/1/2"], currency=None))
    assert values is not None
    assert (values.currency, values.total, values.loaded) == (None, 700.0, 200.0)
    assert values.by_stop == [StopValue(stop_id="S1", loaded=0.0),
                              StopValue(stop_id="S2", loaded=200.0)]  # fmt: skip


@pytest.mark.req("MA-08")
def test_a_list_without_values_has_no_value_figures() -> None:
    bare = plan(["b/1/1/1", "b/1/1/2", "a/1", "a/2", "c/1"], [])
    lines = [line.model_copy(update={"value": None}) for line in bare.load_list.lines]
    stripped = bare.model_copy(update={"load_list": bare.load_list.model_copy(
        update={"lines": tuple(lines)})})  # fmt: skip
    assert plan_values(stripped) is None


@pytest.mark.req("MA-08", "CF-06")
def test_the_plan_figures_carry_the_values() -> None:
    checked = plan(["b/1/1/1", "b/1/1/2", "a/1", "c/1"], ["a/2"])
    figures = plan_figures(Checked(checked, PlanStatus.INCOMPLETE, ()))
    assert figures.values == plan_values(checked)
    assert figures.model_dump()["values"]["currency"] == "EUR"
