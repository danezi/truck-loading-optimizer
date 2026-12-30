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


# --- cooling per compartment (P2.75, ADR-0069) ----------------------------------------------


def evaporator(label: str = "E2", x: float = 600, length: float = 60, drop: float = 25
               ) -> dict[str, Any]:  # fmt: skip
    """A remote evaporator under the ceiling."""
    return {"label": label, "x_cm": x, "length_cm": length, "drop_cm": drop}


@pytest.mark.req("TE-02", "TE-03", "TE-01")
def test_evaporators_return_gaps_and_band_classes_are_optional_and_round_trip() -> None:
    old = v.Vehicle.model_validate(layered())
    assert old.multi_temperature is not None
    assert old.multi_temperature.bands[0].evaporator is None
    assert old.multi_temperature.bands[0].atp_class is None
    assert old.multi_temperature.bulkheads[0].return_gap_cm is None
    host, remote = evaporator("host", 0, 0, 0), evaporator()
    data = layered(bulkheads=[bulkhead(return_gap_cm=10)],
                   bands=[FROZEN | {"evaporator": host},
                          CHILLED | {"evaporator": remote, "atp_class": "F R A"}])  # fmt: skip
    vehicle = v.Vehicle.model_validate(data)
    assert v.Vehicle.model_validate_json(vehicle.model_dump_json()) == vehicle


@pytest.mark.req("TE-02", "TE-03", "TE-01")
@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ({"bands": [FROZEN, CHILLED | {"evaporator": evaporator(x=600, length=0)}]},
         "a remote evaporator needs a length"),
        ({"bands": [FROZEN | {"evaporator": evaporator("E1", 100)},
                    CHILLED | {"evaporator": evaporator("E1", 600)}]},
         "evaporator labels must be unique"),
        ({"bands": [FROZEN | {"evaporator": evaporator("E1", 600)},
                    CHILLED | {"evaporator": evaporator("E2", 100)}]},
         "evaporators must follow their bands"),
        ({"bands": [FROZEN, CHILLED | {"evaporator": evaporator(x=1300, length=60)}]},
         "evaporator E2 lies outside the cargo space"),
        ({"bands": [FROZEN, CHILLED | {"evaporator": evaporator(drop=500)}]},
         "evaporator E2 lies outside the cargo space"),
        ({"bands": [FROZEN, CHILLED | {"atp_class": "FRX"}]}, "not an ATP marking"),
        ({"bands": [FROZEN, CHILLED | {"atp_class": "frozen"}]}, "not an ATP marking"),
        # The chilled evaporator stands where the bulkhead's back face would have to go.
        ({"bands": [FROZEN, CHILLED | {"evaporator": evaporator(x=205)}]},
         "no admissible bulkhead layout"),
        ({"bands": [FROZEN | {"evaporator": evaporator("E1", 450, 60)}, CHILLED]},
         "no admissible bulkhead layout"),
    ],
)  # fmt: skip
def test_evaporators_and_classes_are_checked_at_the_boundary(layout: dict[str, Any],
                                                            message: str) -> None:  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(layered(**layout))


@pytest.mark.req("TE-02", "TE-03")
def test_the_foremost_layout_keeps_each_evaporator_in_its_compartment() -> None:
    data = layered(bands=[FROZEN | {"evaporator": evaporator("E1", 100, 160)},
                          CHILLED | {"evaporator": evaporator()}])  # fmt: skip
    layout = v.Vehicle.model_validate(data).multi_temperature
    assert layout is not None
    # The frozen evaporator ends at 260 cm: the first grid position at or behind it is 300.
    assert layout.foremost() == (300,)
    assert layout.evaporator_bounds(0) == (260, 600)
    touching = layered(bands=[FROZEN | {"evaporator": evaporator("E1", 100, 150)}, CHILLED])
    touched = v.Vehicle.model_validate(touching).multi_temperature
    assert touched is not None
    assert touched.foremost() == (250,)


@pytest.mark.req("TE-02")
def test_an_evaporator_name_may_not_be_taken_by_a_fixed_zone() -> None:
    data = layered(bands=[FROZEN, CHILLED | {"evaporator": evaporator()}])
    data["zones"] = [{"label": "evaporator E2", "kind": "other", "forbidden": True,
                      "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                                 "size": {"length_cm": 10, "width_cm": 10,
                                          "height_cm": 10}}}]  # fmt: skip
    with pytest.raises(ValidationError, match="zone evaporator E2 has the name"):
        v.Vehicle.model_validate(data)


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_mass_is_optional_and_round_trips() -> None:
    weighed = bulkhead(mass={"mass_kg": 75, "in_tare": True, "tare_cog_x_cm": 203})
    vehicle = v.Vehicle.model_validate(layered(bulkheads=[weighed]))
    assert vehicle.multi_temperature is not None
    mass = vehicle.multi_temperature.bulkheads[0].mass
    assert mass == v.BulkheadMass(mass_kg=75, in_tare=True, tare_cog_x_cm=203)
    assert v.Vehicle.model_validate_json(vehicle.model_dump_json()) == vehicle
    plain = v.Vehicle.model_validate(layered()).multi_temperature
    assert plain is not None
    assert plain.bulkheads[0].mass is None
    assert v.BulkheadMass(mass_kg=75, tare_cog_x_cm=203).in_tare is None


@pytest.mark.req("RE-01", "TE-02")
@pytest.mark.parametrize(
    ("mass", "message"),
    [
        ({"mass_kg": 0, "in_tare": True}, "greater than 0"),
        ({"mass_kg": 75, "in_tare": False, "tare_cog_x_cm": 203}, "only for a bulkhead that may"),
        ({"mass_kg": 75, "in_tare": True, "tare_cog_x_cm": -1}, "greater than or equal to 0"),
        ({"mass_kg": 75, "in_tare": True, "tare_cog_x_cm": 5000}, "lies outside the cargo space"),
    ],
)
def test_a_bulkhead_mass_is_checked_at_the_boundary(mass: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(layered(bulkheads=[bulkhead(mass=mass)]))
