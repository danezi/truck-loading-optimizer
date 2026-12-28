"""Tests of the multi-temperature layout and the plan's bulkhead positions (TE-02, ADR-0062)."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from test_plan import plan_data
from test_vehicle import reefer_data, van_data
from tlo_domain import plan as pl
from tlo_domain import vehicle as v


def bulkhead(label: str = "B1", min_x: float = 200, max_x: float = 500, step: float = 50,
             thickness: float = 6, **extra: Any) -> dict[str, Any]:  # fmt: skip
    """A movable bulkhead on a grid."""
    return {"label": label, "min_x_cm": min_x, "max_x_cm": max_x, "step_cm": step,
            "thickness_cm": thickness, **extra}  # fmt: skip


def band(label: str, low: float, high: float) -> dict[str, Any]:
    """The band one compartment keeps."""
    return {"label": label, "temperature_min_c": low, "temperature_max_c": high}


FROZEN, CHILLED, FRESH = band("frozen", -25, -18), band("chilled", 2, 6), band("fresh", 8, 12)


def layered(**layout: Any) -> dict[str, Any]:
    """The reefer with a layout in place of its fixed compartments."""
    data = reefer_data(zones=[])
    data["multi_temperature"] = {"bulkheads": [bulkhead()], "bands": [FROZEN, CHILLED]} | layout
    return data


@pytest.mark.req("TE-02", "FL-07")
def test_a_layout_is_accepted_and_round_trips() -> None:
    vehicle = v.Vehicle.model_validate(layered())
    assert vehicle.multi_temperature is not None
    assert vehicle.multi_temperature.foremost() == (200,)
    assert vehicle.multi_temperature.bulkheads[0].rigid is False
    assert v.Vehicle.model_validate_json(vehicle.model_dump_json()) == vehicle


@pytest.mark.req("TE-02")
def test_old_vehicle_json_without_a_layout_is_still_valid() -> None:
    assert v.Vehicle.model_validate(van_data()).multi_temperature is None


@pytest.mark.req("TE-02", "FL-07")
@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ({"bands": [FROZEN]}, "at least 2 items"),
        ({"bands": [FROZEN, CHILLED, FRESH]}, "one band more than bulkheads"),
        ({"bands": [FROZEN, band("frozen", 2, 6)]}, "band labels must be unique"),
        ({"bulkheads": [bulkhead(), bulkhead(min_x=300)], "bands": [FROZEN, CHILLED, FRESH]},
         "bulkhead labels must be unique"),
        ({"bulkheads": [bulkhead(min_x=300), bulkhead("B2", min_x=200)],
          "bands": [FROZEN, CHILLED, FRESH]}, "front to back"),
        ({"bulkheads": [bulkhead(max_x=480)]}, "not on its grid"),
        ({"bulkheads": [bulkhead(min_x=500, max_x=200)]}, "min_x_cm is above max_x_cm"),
        ({"bulkheads": [bulkhead(min_x=300, max_x=300), bulkhead("B2", min_x=300, max_x=300)],
          "bands": [FROZEN, CHILLED, FRESH]}, "no admissible bulkhead layout"),
        ({"bulkheads": [bulkhead(max_x=650, thickness=50)]}, "outside the cargo space"),
        ({"bulkheads": [bulkhead(min_x=0, max_x=0)]}, "no admissible bulkhead layout"),
        ({"bands": [FROZEN, band("hot", 2, 40)]}, "outside the body temperature range"),
        ({"bands": [FROZEN, band("odd", 6, 2)]}, "temperature_min_c is above"),
        ({"bulkheads": [bulkhead(min_x=1, max_x=2001, step=1)]}, "more than 2000 positions"),
        ({"bulkheads": [bulkhead("B" * 112)]}, "at most 111 characters"),
    ],
)  # fmt: skip
def test_inconsistent_layouts_are_rejected(layout: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(layered(**layout))


@pytest.mark.req("TE-02", "FL-07")
def test_a_layout_does_not_coexist_with_fixed_compartments() -> None:
    data = reefer_data()
    data["multi_temperature"] = {"bulkheads": [bulkhead()], "bands": [FROZEN, CHILLED]}
    with pytest.raises(ValidationError, match="replaces compartment"):
        v.Vehicle.model_validate(data)


@pytest.mark.req("TE-02", "FL-07")
@pytest.mark.parametrize("label", ["frozen", "bulkhead B1"])
def test_a_fixed_zone_may_not_take_the_name_of_a_derived_one(label: str) -> None:
    data = layered()
    data["zones"] = [{"label": label, "kind": "other", "forbidden": True,
                      "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                                 "size": {"length_cm": 10, "width_cm": 10,
                                          "height_cm": 10}}}]  # fmt: skip
    with pytest.raises(ValidationError, match=f"zone {label} has the name"):
        v.Vehicle.model_validate(data)


@pytest.mark.req("TE-02")
def test_two_bulkheads_on_one_rail_stand_one_behind_the_other() -> None:
    layout = v.MultiTemperatureLayout.model_validate({
        "bulkheads": [bulkhead(min_x=300, max_x=400), bulkhead("B2", min_x=300, max_x=400)],
        "bands": [FROZEN, CHILLED, FRESH],
    })  # fmt: skip
    assert layout.foremost() == (300, 350)
    at_the_headboard = layout.model_copy(
        update={
            "bulkheads": (
                v.MovableBulkhead.model_validate(bulkhead(min_x=0, max_x=400)),
                layout.bulkheads[1],
            )
        }
    )
    assert at_the_headboard.foremost() == (50, 300)


@pytest.mark.req("TE-02")
@given(st.integers(0, 40), st.floats(1, 100), st.integers(-3, 3), st.floats(-0.004, 0.004))
def test_grid_positions(start: int, step: float, k: int, noise: float) -> None:
    assert v.on_grid(start + k * step + noise, start, step) is (k >= 0)


@pytest.mark.req("TE-02")
def test_a_plan_records_one_position_per_bulkhead() -> None:
    data = plan_data(vehicle=layered(), placements=[], unplaced=[], violations=[])
    data["unplaced"] = [{"unit_id": u, "reason": "no_space"}
                        for u in ("boxes/1", "boxes/2", "boxes/3", "bed/1")]  # fmt: skip
    data["violations"] = [{"code": "mandatory_not_loaded", "severity": "error", "message": "left",
                           "unit_ids": ["boxes/1", "boxes/2", "boxes/3", "bed/1"]}]  # fmt: skip
    data["violations"].append({"code": "estimated_data", "severity": "warning", "message": "m",
                               "unit_ids": ["boxes/2"]})  # fmt: skip
    plan = pl.LoadPlan.model_validate(data | {"bulkhead_positions_cm": [250]})
    assert plan.bulkhead_positions_cm == (250,)
    # Nothing placed and no positions: no admissible layout was found (ADR-0062).
    assert pl.LoadPlan.model_validate(data | {"bulkhead_positions_cm": []}).placements == ()
    cases = (([694], "no room"), ([0], "no room"), ([250, 300], "2 bulkhead positions for 1"))
    for positions, message in cases:
        with pytest.raises(ValidationError, match=message):
            pl.LoadPlan.model_validate(data | {"bulkhead_positions_cm": positions})


@pytest.mark.req("TE-02", "FL-07")
def test_a_plan_that_places_units_records_every_position() -> None:
    data = plan_data(vehicle=layered())
    with pytest.raises(ValidationError, match="0 bulkhead positions for 1"):
        pl.LoadPlan.model_validate(data | {"bulkhead_positions_cm": []})


@pytest.mark.req("TE-02")
def test_a_plan_without_a_layout_has_no_positions() -> None:
    assert pl.LoadPlan.model_validate(plan_data()).bulkhead_positions_cm == ()
    with pytest.raises(ValidationError, match="1 bulkhead positions for 0"):
        pl.LoadPlan.model_validate(plan_data(bulkhead_positions_cm=[100]))
