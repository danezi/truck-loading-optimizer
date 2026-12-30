"""Validator tests for movable bulkheads (plan step P2.36, TE-02, FL-07, ADR-0062).

Acceptance criteria: property tests and a validator counterpart of the engine rule. The validator
derives the compartments itself from the layout and the plan's positions, checks the positions,
and treats a bulkhead as an obstacle once a unit lies behind it.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_cargo import ADR, BOX_VAN, COMPAT, DEFAULTS, box, chilled, of, plan, unit
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_validator import compartments
from tlo_validator.airflow import check_airflow
from tlo_validator.cargo import check_cargo
from tlo_validator.geometry import TOLERANCE_CM, check_geometry

TOXIC = box(categories=(), dangerous_goods={"un_number": "2810", "adr_class": "6.1",
                                            "labels": ["6.1"]})  # fmt: skip
FOOD = box(categories=("food",))
FROZEN_ITEM = chilled(-25, -18)
CHILLED_ITEM = chilled(2, 6)


def reefer(rigid: bool = False, **extra: Any) -> dict[str, Any]:
    """The box van as a reefer: frozen in front, chilled behind, one bulkhead 200 to 400 cm."""
    data = copy.deepcopy(BOX_VAN)
    data.update({"body_type": "reefer", "atp_class": "FRC", "body_temperature_min_c": -25,
                 "body_temperature_max_c": 12})  # fmt: skip
    data["multi_temperature"] = {
        "bulkheads": [{"label": "B1", "min_x_cm": 200, "max_x_cm": 400, "step_cm": 50,
                       "thickness_cm": 6, "rigid": rigid}],
        "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
                  {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
    }  # fmt: skip
    data.update(extra)
    return data


def bplan(units: list[dict[str, Any]], vehicle: dict[str, Any] | None = None,
          at: float = 200) -> LoadPlan:  # fmt: skip
    """A plan of the units in the reefer with its bulkhead at ``at``."""
    data = plan(units, BOX_VAN).model_dump(mode="json")
    data["vehicle"] = reefer() if vehicle is None else vehicle
    data["bulkhead_positions_cm"] = [at]
    return LoadPlan.model_validate(data)


def cargo(units: list[dict[str, Any]], vehicle: dict[str, Any] | None = None,
          at: float = 200) -> Any:  # fmt: skip
    return check_cargo(bplan(units, vehicle, at), COMPAT, ADR, DEFAULTS)


def positions(found: Any) -> list[str]:
    return [v.message for v in of(found, ViolationCode.BULKHEAD_POSITION)]


@pytest.mark.req("TE-02", "FL-07")
def test_an_admissible_position_gives_only_the_setting_cooling_and_mass_warnings() -> None:
    found = check_geometry(bplan([unit(box(), 0)], at=350))
    assert [(v.code, v.severity) for v in found] == [
        (ViolationCode.ESTIMATED_DATA, Severity.WARNING)
    ] * 3
    assert "set bulkhead B1 at 350 cm after loading" in found[0].message
    assert "cooling of each compartment is not verified" in found[1].message
    assert "mass of bulkhead B1 not declared" in found[2].message


@pytest.mark.req("TE-02", "FL-07")
def test_the_warning_tells_the_loader_before_which_step_to_set_the_bulkhead() -> None:
    # Ranks follow the list: the unit at 0 cm is step 1, the one behind the bulkhead step 2.
    found = of(check_geometry(bplan([unit(box(), 0), unit(box(), 300)])),
               ViolationCode.ESTIMATED_DATA)  # fmt: skip
    assert "set bulkhead B1 at 200 cm before loading step 2" in found[0].message


@pytest.mark.req("TE-02", "FL-07")
@pytest.mark.parametrize(
    ("vehicle", "at", "message"),
    [
        (None, 225, "not on its 50 cm grid"),
        (None, 450, "outside its range 200 to 400 cm"),
        (None, 200 - 0.02, "outside its range"),
        (reefer(openings=[{"wall": "rear", "width_cm": 240, "height_cm": 240},
                          {"wall": "left", "offset_cm": 0, "width_cm": 230, "height_cm": 240}]),
         200, "stands in the left door"),
        (reefer(zones=[{"label": "arch", "kind": "wheel_arch", "forbidden": True,
                        "region": {"origin": {"x_cm": 240, "y_cm": 0, "z_cm": 0},
                                   "size": {"length_cm": 100, "width_cm": 30,
                                            "height_cm": 30}}}]),
         250, "crosses zone arch"),
        (reefer(zones=[{"label": "door", "kind": "door_clearance", "forbidden": False,
                        "max_load_kg": 0,
                        "region": {"origin": {"x_cm": 395, "y_cm": 0, "z_cm": 0},
                                   "size": {"length_cm": 205, "width_cm": 240,
                                            "height_cm": 240}}}]),
         400, "crosses zone door"),
    ],
)  # fmt: skip
def test_inadmissible_positions_are_errors(vehicle: dict[str, Any] | None, at: float,
                                           message: str) -> None:  # fmt: skip
    found = positions(check_geometry(bplan([unit(box(), 0)], vehicle, at)))
    assert len(found) == 1
    assert message in found[0]
    assert found[0].startswith(f"bulkhead B1 at {at:g} cm")


@pytest.mark.req("TE-02", "FL-07")
def test_a_bulkhead_may_cross_the_air_gap_under_the_ceiling() -> None:
    vehicle = reefer(zones=[{"label": "air", "kind": "airflow_clearance", "forbidden": True,
                             "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 220},
                                        "size": {"length_cm": 600, "width_cm": 240,
                                                 "height_cm": 20}}}])  # fmt: skip
    assert positions(check_geometry(bplan([unit(box(), 0)], vehicle))) == []


@pytest.mark.req("TE-02", "FL-07")
def test_a_unit_across_the_bulkhead_is_in_a_forbidden_zone() -> None:
    found = of(check_geometry(bplan([unit(box(), 160)])), ViolationCode.ZONE)
    assert [(v.unit_ids, v.message) for v in found] == [(("L0/1",), "L0/1 in forbidden zone "
                                                         "bulkhead B1")]  # fmt: skip
    assert of(check_geometry(bplan([unit(box(), 150 + TOLERANCE_CM / 2)])),
              ViolationCode.ZONE) == []  # fmt: skip


@pytest.mark.req("TE-02", "TE-01")
def test_each_unit_travels_in_the_band_of_its_compartment() -> None:
    assert of(cargo([unit(FROZEN_ITEM, 0), unit(CHILLED_ITEM, 300)]),
              ViolationCode.TEMPERATURE) == []  # fmt: skip
    found = of(cargo([unit(CHILLED_ITEM, 0), unit(FROZEN_ITEM, 300)]), ViolationCode.TEMPERATURE)
    assert [v.unit_ids for v in found] == [("L0/1",), ("L1/1",)]
    assert "compartment frozen keeps -20 to -18" in found[0].message
    # Moving the bulkhead moves the compartment border.
    assert of(cargo([unit(FROZEN_ITEM, 300)], at=400), ViolationCode.TEMPERATURE) == []


@pytest.mark.req("TE-02", "TE-01")
def test_unranged_goods_below_freezing_are_flagged() -> None:
    found = of(cargo([unit(box(), 0), unit(box(), 300)]), ViolationCode.ESTIMATED_DATA,
               "freezing")  # fmt: skip
    assert [v.unit_ids for v in found] == [("L0/1",)]
    assert found[0].severity is Severity.WARNING


@pytest.mark.req("TE-02", "AD-02")
def test_only_a_rigid_bulkhead_separates_toxic_goods_from_food() -> None:
    units = [unit(TOXIC, 150), unit(FOOD, 206)]
    assert of(cargo(units, reefer(rigid=True)), ViolationCode.FOOD_SEPARATION) == []
    assert of(cargo(units, reefer(rigid=False)), ViolationCode.FOOD_SEPARATION)


@pytest.mark.req("TE-02", "ST-03")
def test_a_bulkhead_set_behind_the_front_compartment_closes_the_rear_way_to_it() -> None:
    behind, front = unit(box(), 300, 150), unit(box(), 0)
    found = of(cargo([behind, front]), ViolationCode.LOADING_ACCESS)
    assert [v.unit_ids for v in found] == [("L1/1",)]
    assert "blocked by bulkhead B1 placed or set earlier" in found[0].message
    # Front compartment first, then the bulkhead, then the rear compartment.
    assert of(cargo([front, behind]), ViolationCode.LOADING_ACCESS) == []
    # A side door over the front compartment is still a way in.
    side = reefer(
        openings=[
            {"wall": "rear", "width_cm": 240, "height_cm": 240},
            {"wall": "left", "offset_cm": 0, "width_cm": 190, "height_cm": 240},
        ]
    )
    assert of(cargo([behind, front], side), ViolationCode.LOADING_ACCESS) == []


@pytest.mark.req("TE-02", "LI-04")
def test_a_bulkhead_cannot_be_opened_past_units_that_stay_on_board() -> None:
    first = unit(box(), 0, stop=1)
    found = of(cargo([first, unit(box(), 300, 150, stop=2)]), ViolationCode.DELIVERY_ORDER)
    assert [v.unit_ids for v in found] == [("L0/1",)]
    assert "blocked by bulkhead B1 of later stops" in found[0].message
    # Only units of the same stop behind it: the crew unloads them and opens the bulkhead.
    assert of(cargo([first, unit(box(), 300, 150, stop=1)]), ViolationCode.DELIVERY_ORDER) == []


@pytest.mark.req("TE-02", "AD-04")
def test_a_unit_to_keep_accessible_is_closed_in_by_a_bulkhead() -> None:
    chemical = box(categories=("chemical",))
    found = of(cargo([unit(chemical, 0), unit(box(), 300, 150)]), ViolationCode.DANGEROUS_GOODS,
               "(AD-04)")  # fmt: skip
    assert [v.unit_ids for v in found] == [("L0/1",)]
    assert of(cargo([unit(chemical, 0), unit(box(), 100, 150)]), ViolationCode.DANGEROUS_GOODS,
              "(AD-04)") == []  # fmt: skip


@pytest.mark.req("TE-02")
def test_the_derivation_is_idempotent_and_a_plan_without_a_layout_is_unchanged() -> None:
    p = bplan([unit(FROZEN_ITEM, 0)])
    once = compartments.effective_plan(p)
    assert compartments.effective_plan(once) is once
    assert [z.label for z in once.vehicle.zones] == ["frozen", "bulkhead B1", "chilled"]
    assert check_cargo(once, COMPAT, ADR, DEFAULTS) == check_cargo(p, COMPAT, ADR, DEFAULTS)
    assert check_geometry(once) == check_geometry(p)
    plain = plan([unit(box(), 0)], BOX_VAN)
    assert compartments.effective_plan(plain) is plain


def test_the_tolerances_agree() -> None:
    assert compartments._TOLERANCE_CM == TOLERANCE_CM


@pytest.mark.req("TE-02", "FL-07", "TE-01")
@given(st.integers(0, 4), st.integers(0, 11), st.booleans(), st.data())
def test_any_bulkhead_position_and_unit_are_judged_consistently(
    step: int, cell: int, frozen: bool, data: st.DataObject
) -> None:
    at = 200 + 50 * step
    x = cell * 50.0
    unit_ = unit(FROZEN_ITEM if frozen else CHILLED_ITEM, x)
    found = (*check_geometry(bplan([unit_], at=at)), *cargo([unit_], at=at))
    assert positions(found) == []
    across = x < at + 6 and x + 50 > at
    assert bool(of(found, ViolationCode.ZONE)) is across
    in_front = x + 50 <= at
    behind = x >= at + 6
    wrong = (frozen and behind) or (not frozen and in_front) or across
    assert bool(of(found, ViolationCode.TEMPERATURE)) is wrong
    # Moving the bulkhead by one grid step never makes a check raise.
    shifted = at + data.draw(st.sampled_from([-50, 50]))
    if 200 <= shifted <= 400:
        check_geometry(bplan([unit_], at=shifted))


@pytest.mark.req("TE-02", "TE-01")
def test_a_band_reaching_below_freezing_is_flagged_too() -> None:
    cold = reefer()
    cold["multi_temperature"]["bands"][1] = {"label": "chilled", "temperature_min_c": -2,
                                             "temperature_max_c": 2}  # fmt: skip
    found = of(cargo([unit(box(), 300)], cold), ViolationCode.ESTIMATED_DATA, "freezing")
    assert [v.unit_ids for v in found] == [("L0/1",)]


@pytest.mark.req("TE-02", "FL-07")
def test_a_plan_with_the_wrong_number_of_positions_is_refused() -> None:
    # Fail closed: only a plan built around the domain's checks gets here.
    broken = bplan([unit(box(), 0)]).model_copy(update={"bulkhead_positions_cm": ()})
    with pytest.raises(compartments.BulkheadDataError, match="0 bulkhead positions for 1"):
        check_geometry(broken)
    with pytest.raises(compartments.BulkheadDataError):
        compartments.check_bulkheads(broken)


@pytest.mark.req("TE-02", "FL-07")
def test_derived_zones_that_do_not_match_the_positions_are_refused() -> None:
    effective = compartments.effective_plan(bplan([unit(box(), 0)], at=200))
    moved = effective.model_copy(update={"bulkhead_positions_cm": (300.0,)})
    with pytest.raises(compartments.BulkheadDataError, match="do not match"):
        check_geometry(moved)
    assert compartments.effective_plan(effective) is effective


@pytest.mark.req("TE-02", "FL-07")
def test_a_plan_without_a_layout_and_without_units_is_not_an_error() -> None:
    # No admissible layout: the engine records no positions and places nothing (ADR-0062).
    data = bplan([unit(box(), 0)]).model_dump(mode="json")
    data.update(
        {
            "placements": [],
            "bulkhead_positions_cm": [],
            "unplaced": [
                {"unit_id": "L0/1", "reason": "zone", "detail": "no admissible bulkhead layout"}
            ],
            "violations": [
                {
                    "code": "mandatory_not_loaded",
                    "severity": "error",
                    "message": "not loaded",
                    "unit_ids": ["L0/1"],
                }
            ],
        }
    )
    empty = LoadPlan.model_validate(data)
    assert compartments.effective_plan(empty) is empty
    assert list(check_geometry(empty)) == []
    assert list(check_cargo(empty, COMPAT, ADR, DEFAULTS)) == []


# --- cooling per compartment (P2.75, ADR-0069) ----------------------------------------------

#: A remote evaporator of the chilled compartment, 25 cm deep under the ceiling.
REMOTE = {"label": "E2", "x_cm": 400, "length_cm": 60, "drop_cm": 25}


def cooled(frozen: dict[str, Any] | None = None, chilled_: dict[str, Any] | None = None,
           gap: float | None = None, **extra: Any) -> dict[str, Any]:  # fmt: skip
    """The reefer with evaporators, band fields and a declared return-air gap."""
    data = reefer(**extra)
    bands = data["multi_temperature"]["bands"]
    bands[0].update(frozen or {})
    bands[1].update(chilled_ or {})
    data["multi_temperature"]["bulkheads"][0]["return_gap_cm"] = gap
    return data


def air(units: list[dict[str, Any]], vehicle: dict[str, Any], at: float = 200) -> Any:
    return check_airflow(bplan(units, vehicle, at), DEFAULTS)


def zone(x0: float, x1: float, y0: float = 0, y1: float = 240, z0: float = 0,
         z1: float = 240) -> dict[str, Any]:  # fmt: skip
    """A forbidden air-flow clearance zone of the box van."""
    return {"label": "air", "kind": "airflow_clearance", "forbidden": True,
            "region": {"origin": {"x_cm": x0, "y_cm": y0, "z_cm": z0},
                       "size": {"length_cm": x1 - x0, "width_cm": y1 - y0,
                                "height_cm": z1 - z0}}}  # fmt: skip


@pytest.mark.req("TE-03", "TE-02", "FL-07")
@pytest.mark.parametrize(
    ("clearance", "crosses"),
    [
        (zone(0, 600, z0=220), False),  # the full ceiling layer
        (zone(0, 600, y1=10), False),  # a wall channel
        (zone(0, 600, y0=230), False),  # the other wall channel
        (zone(150, 250, z0=1), True),  # a return-air gap from 1 cm to the ceiling
        (zone(150, 250, z0=210), True),  # a local ceiling layer
        (zone(0, 400, z0=220), True),  # a ceiling layer that stops short
        (zone(206, 300), False),  # touching the back face
        (zone(206 - 0.01, 300), True),  # 0.01 cm into the slab
        (zone(0, 600), True),  # the whole body is no channel
        (zone(0, 600, y1=120), True),  # half the width is no channel
        (zone(0, 600, y0=0.00005), True),  # both walls within the tolerance: no channel
    ],
)
def test_a_bulkhead_crosses_only_the_ceiling_layer_and_wall_channels(
    clearance: dict[str, Any], crosses: bool
) -> None:
    found = positions(check_geometry(bplan([unit(box(), 0)], reefer(zones=[clearance]))))
    assert bool(found) is crosses
    assert all("crosses zone air" in message for message in found)


@pytest.mark.req("TE-03", "TE-02")
def test_a_bulkhead_in_the_front_or_rear_air_gap_is_an_error() -> None:
    data = reefer()
    data["multi_temperature"]["bulkheads"][0].update({"min_x_cm": 5, "step_cm": 5})
    front = of(air([unit(box(), 300)], data, at=5), ViolationCode.BULKHEAD_POSITION)
    assert [v.message for v in front] == [
        "bulkhead B1 at 5 cm: stands in the front air gap of 10 cm (TE-03)"
    ]
    data["multi_temperature"]["bulkheads"][0]["max_x_cm"] = 585
    rear = of(air([unit(box(), 0)], data, at=585), ViolationCode.BULKHEAD_POSITION)
    assert [v.message for v in rear] == [
        "bulkhead B1 at 585 cm: stands in the rear air gap of 10 cm (TE-03)"
    ]
    assert of(air([unit(box(), 0)], data, at=400), ViolationCode.BULKHEAD_POSITION) == []


@pytest.mark.req("TE-02", "TE-03")
@pytest.mark.parametrize(
    ("frozen", "chilled_", "at", "message"),
    [
        (None, REMOTE, 350, None),
        (None, REMOTE | {"x_cm": 356}, 350, None),  # the back face touches the evaporator
        (None, REMOTE | {"x_cm": 355.99}, 350, "leaves evaporator E2 of compartment chilled"),
        ({"label": "E1", "x_cm": 100, "length_cm": 150}, None, 250, None),
        ({"label": "E1", "x_cm": 100, "length_cm": 150}, None, 200,
         "leaves evaporator E1 of compartment frozen"),
    ],
)  # fmt: skip
def test_each_compartment_holds_its_evaporator(
    frozen: dict[str, Any] | None, chilled_: dict[str, Any] | None, at: float, message: str | None
) -> None:
    data = cooled({"evaporator": frozen} if frozen else None,
                  {"evaporator": chilled_} if chilled_ else None)  # fmt: skip
    data["multi_temperature"]["bulkheads"][0]["step_cm"] = 50
    if chilled_ is not None and chilled_["x_cm"] < 400:
        data["multi_temperature"]["bulkheads"][0]["max_x_cm"] = 350
    found = positions(check_geometry(bplan([unit(box(), 0)], data, at)))
    assert found == ([] if message is None else [f"bulkhead B1 at {at:g} cm: {message} outside "
                                                 "it (TE-02, FL-07)"])  # fmt: skip


@pytest.mark.req("TE-03", "TE-02")
def test_no_unit_enters_the_air_under_an_evaporator() -> None:
    data = cooled(chilled_={"evaporator": REMOTE}, gap=10)
    # Ceiling gap 22.5 cm (default) + 25 cm drop: the layer starts at 192.5 cm.
    blocked = of(air([unit(box(), 400, z=150)], data), ViolationCode.AIRFLOW)
    assert [(v.unit_ids, v.message) for v in blocked] == [
        (("L0/1",), "L0/1 block the air under evaporator E2 of 47.5 cm (TE-03)")
    ]
    assert of(air([unit(box(), 400, z=142.5)], data), ViolationCode.AIRFLOW) == []
    assert of(air([unit(box(), 340, z=150)], data), ViolationCode.AIRFLOW) == []


@pytest.mark.req("TE-03", "TE-02")
def test_the_return_air_at_each_bulkhead_face_stays_free() -> None:
    data = reefer()
    front = of(air([unit(box(), 150)], data), ViolationCode.AIRFLOW)
    assert [v.message for v in front] == ["L0/1 block the return-air gap at the front face of "
                                          "bulkhead B1 of 10 cm (TE-03)"]  # fmt: skip
    rear = of(air([unit(box(), 210)], data), ViolationCode.AIRFLOW)
    assert [v.message for v in rear] == ["L0/1 block the return-air gap at the rear face of "
                                         "bulkhead B1 of 10 cm (TE-03)"]  # fmt: skip
    # Touching a gap passes; 0.01 cm into it does not.
    assert of(air([unit(box(), 140), unit(box(), 216)], data), ViolationCode.AIRFLOW) == []
    assert of(air([unit(box(), 140.01)], data), ViolationCode.AIRFLOW) != []


@pytest.mark.req("TE-03", "TE-02")
def test_a_declared_return_gap_replaces_the_default_and_is_flagged_below_it() -> None:
    data = cooled(gap=0)
    found = air([unit(box(), 150)], data)
    assert of(found, ViolationCode.AIRFLOW) == []
    assert [v.message for v in of(found, ViolationCode.ESTIMATED_DATA, "return-air gap")] == [
        "declared return-air gap of bulkhead B1 0 cm is below the default 10 cm: check the body "
        "(TE-03)"
    ]
    assert of(air([unit(box(), 125)], cooled(gap=30)), ViolationCode.AIRFLOW) != []


@pytest.mark.req("TE-03", "TE-02")
def test_a_body_without_a_rear_gap_still_keeps_the_default_return_gap() -> None:
    data = reefer(airflow={"rear_cm": 0})
    assert [v.message for v in of(air([unit(box(), 150)], data), ViolationCode.AIRFLOW)] == [
        "L0/1 block the return-air gap at the front face of bulkhead B1 of 10 cm (TE-03)"
    ]
    # A larger rear gap of the body is kept at the bulkhead too.
    wide = of(air([unit(box(), 130)], reefer(airflow={"rear_cm": 25})), ViolationCode.AIRFLOW)
    assert [v.message for v in wide] == [
        "L0/1 block the return-air gap at the front face of bulkhead B1 of 25 cm (TE-03)"
    ]


@pytest.mark.req("TE-02", "TE-03")
def test_the_cooling_warning_disappears_only_when_every_evaporator_and_gap_is_declared() -> None:
    host = {"label": "host", "x_cm": 0, "length_cm": 0}

    def cooling(data: dict[str, Any]) -> list[str]:
        return [v.message for v in check_geometry(bplan([unit(box(), 0)], data, at=300))
                if "cooling" in v.message]  # fmt: skip

    assert cooling(reefer()) == [
        "the cooling of each compartment is not verified: no evaporator declared for "
        "compartments frozen, chilled; no return-air gap declared for bulkhead B1 (the larger of "
        "the rear-door air gap and the rule-set default is kept at each face) (TE-02, TE-03)"
    ]
    assert "compartment chilled (" in cooling(cooled({"evaporator": host}, gap=10))[0]
    assert "bulkhead B1" in cooling(cooled({"evaporator": host}, {"evaporator": REMOTE}))[0]
    assert cooling(cooled({"evaporator": host}, {"evaporator": REMOTE}, gap=10)) == []


def chilled_front() -> dict[str, Any]:
    """The reefer the other way round: chilled in front, frozen behind the bulkhead."""
    data = reefer()
    bands = data["multi_temperature"]["bands"]
    bands.reverse()
    return data


@pytest.mark.req("TE-01", "TE-02")
def test_a_frozen_compartment_behind_a_bulkhead_needs_its_own_atp_class() -> None:
    found = of(cargo([unit(CHILLED_ITEM, 0), unit(FROZEN_ITEM, 300)], chilled_front()),
               ViolationCode.TEMPERATURE)  # fmt: skip
    assert [(v.unit_ids, v.message) for v in found] == [
        (("L1/1",), "L1/1 needs -25 to -18 °C; compartment frozen has no ATP class: a remote "
                    "evaporator may only reach class A (TE-01, TE-02)")
    ]  # fmt: skip
    classed = chilled_front()
    classed["multi_temperature"]["bands"][1]["atp_class"] = "FRC"
    assert of(cargo([unit(FROZEN_ITEM, 300)], classed), ViolationCode.TEMPERATURE) == []
    weak = chilled_front()
    weak["multi_temperature"]["bands"][1]["atp_class"] = "frb"
    assert (
        "the ATP class frb reaches only -10 °C"
        in of(cargo([unit(FROZEN_ITEM, 300)], weak), ViolationCode.TEMPERATURE)[0].message
    )


@pytest.mark.req("TE-01", "TE-02")
def test_the_vehicle_class_covers_only_the_front_compartment() -> None:
    found = cargo([unit(FROZEN_ITEM, 0), unit(CHILLED_ITEM, 300)])
    assert of(found, ViolationCode.TEMPERATURE) == []
    (unverified,) = of(found, ViolationCode.ESTIMATED_DATA, "no ATP class applies")
    assert unverified.unit_ids == ("L1/1",)
    assert "compartment chilled" in unverified.message
    assert of(found, ViolationCode.ESTIMATED_DATA, "certificate") == []
    # A band's own class replaces the vehicle's, and the assumption behind it is stated.
    data = cooled(chilled_={"atp_class": "FRA"})
    found = cargo([unit(FROZEN_ITEM, 0), unit(CHILLED_ITEM, 300)], data)
    assert of(found, ViolationCode.ESTIMATED_DATA, "no ATP class") == []
    assert len(of(found, ViolationCode.ESTIMATED_DATA, "check the certificate")) == 1
    # Without a vehicle class, a band class still verifies its compartment.
    data = cooled(chilled_={"atp_class": "FRA"}, atp_class=None)
    (unverified,) = of(cargo([unit(FROZEN_ITEM, 0), unit(CHILLED_ITEM, 300)], data),
                       ViolationCode.ESTIMATED_DATA, "no ATP class applies")  # fmt: skip
    assert unverified.unit_ids == ("L0/1",)


@pytest.mark.req("TE-02", "TE-03")
@given(st.integers(0, 4), st.integers(0, 30), st.integers(4, 9))
def test_any_evaporator_and_bulkhead_position_are_judged_by_containment(
    step: int, gap_tenths: int, start: int
) -> None:
    at = 200 + 50 * step
    x = start * 50 + gap_tenths / 10
    data = cooled(chilled_={"evaporator": {"label": "E2", "x_cm": x, "length_cm": 40}})
    if x < 206:  # no admissible layout: the domain refuses the vehicle
        return
    found = positions(check_geometry(bplan([unit(box(), 0)], data, at)))
    assert bool(found) is (at + 6 > x + TOLERANCE_CM)


@pytest.mark.req("TE-01", "TE-02")
def test_the_vehicle_class_does_not_cover_a_front_compartment_with_its_own_remote_evaporator() -> (
    None
):
    remote = {"evaporator": {"label": "E1", "x_cm": 60, "length_cm": 40}}
    found = of(cargo([unit(FROZEN_ITEM, 0)], cooled(remote)), ViolationCode.TEMPERATURE)
    assert [v.unit_ids for v in found] == [("L0/1",)]
    assert "compartment frozen has no ATP class" in found[0].message
    host = {"evaporator": {"label": "host", "x_cm": 0, "length_cm": 0}}
    assert of(cargo([unit(FROZEN_ITEM, 0)], cooled(host)), ViolationCode.TEMPERATURE) == []
