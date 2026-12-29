"""Tests for tlo_domain.vehicle (plan step P1.02).

Acceptance criteria: inconsistent vehicles are rejected (payload above GVW minus tare, door
larger than body, zone outside body); every field carries its unit in its name or type.
"""

from __future__ import annotations

import types
import typing
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError
from tlo_domain import vehicle as v
from tlo_domain.geometry import Box, Dimensions, Point3


def axle(label: str, x_cm: float, max_load_kg: float = 10000, **extra: Any) -> dict[str, Any]:
    """An axle group as plain data."""
    return {"label": label, "kind": "axle_group", "x_cm": x_cm, "max_load_kg": max_load_kg,
            **extra}  # fmt: skip


def van_data(**overrides: Any) -> dict[str, Any]:
    """A valid front-wheel-drive 3.5 t van as plain data (what the API or a file delivers)."""
    data: dict[str, Any] = {
        "name": "Van 3.5 t",
        "make": "Generic",
        "registration": "AB-123-CD",
        "kind": "van",
        "body_type": "box",
        "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
        "openings": [
            {"wall": "rear", "width_cm": 155, "height_cm": 180},
            {"wall": "right", "offset_cm": 20, "width_cm": 120, "height_cm": 170},
        ],
        "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200,
                    "tare_source": "weighed"},
        "supports": [
            axle("front", -150, 1850, steering=True, driven=True, min_load_kg=700,
                 min_load_fraction=0.25, tare_load_kg=1300),
            axle("rear", 250, 2300, tare_load_kg=1000),
        ],
        "operating_masses": [
            {"label": "fuel", "mass_min_kg": 5, "mass_max_kg": 60, "x_cm": 100},
            {"label": "driver", "mass_min_kg": 75, "mass_max_kg": 75, "x_cm": -120},
        ],
        "floor": {"max_load_kg_per_m2": 1500, "material": "plywood", "friction_coefficient": 0.3,
                  "floor_height_above_ground_cm": 60},
        "equipment": {
            "lashing_points": [
                {"position": {"x_cm": 50, "y_cm": 0, "z_cm": 5}, "capacity_n": 4000}
            ],
            "body_certification": "ISO_27956",
        },
        "zones": [
            {"label": "left wheel arch", "kind": "wheel_arch", "forbidden": True,
             "region": {"origin": {"x_cm": 200, "y_cm": 0, "z_cm": 0},
                        "size": {"length_cm": 90, "width_cm": 20, "height_cm": 30}}},
        ],
        "track_width_cm": 170,
    }  # fmt: skip
    data.update(overrides)
    return data


def trailer_data(**overrides: Any) -> dict[str, Any]:
    """A valid curtainsider semi-trailer with a tridem."""
    data: dict[str, Any] = {
        "name": "Standard trailer",
        "kind": "semi_trailer",
        "body_type": "curtainsider",
        "interior": {"length_cm": 1360, "width_cm": 248, "height_cm": 270},
        "openings": [{"wall": "rear", "width_cm": 248, "height_cm": 265}],
        "weights": {"gross_vehicle_weight_kg": 39000, "tare_kg": 7000, "payload_kg": 24000},
        "supports": [
            {"label": "kingpin", "kind": "kingpin", "x_cm": 120, "max_load_kg": 12000,
             "tare_load_kg": 2500},
            axle("tridem", 1000, 27000, axle_count=3, axle_spacing_cm=131, air_suspension=True,
                 tare_load_kg=4500),
        ],
        "load_curve": [
            {"x_cm": 0, "max_payload_kg": 8000},
            {"x_cm": 600, "max_payload_kg": 24000},
            {"x_cm": 1360, "max_payload_kg": 15000},
        ],
        "equipment": {"body_certification": "EN12642_XL", "has_rails": True,
                      "headboard_strength_n": 120000,
                      "lashing_points": [
                          {"position": {"x_cm": 100, "y_cm": 255, "z_cm": 0}, "capacity_n": 20000}
                      ]},
    }  # fmt: skip
    data.update(overrides)
    return data


def container_data(**overrides: Any) -> dict[str, Any]:
    """A valid 40' high-cube container (no supports of its own)."""
    data: dict[str, Any] = {
        "name": "40' HC",
        "kind": "container",
        "body_type": "container",
        "interior": {"length_cm": 1203, "width_cm": 235, "height_cm": 269},
        "openings": [{"wall": "rear", "width_cm": 234, "height_cm": 258}],
        "weights": {"gross_vehicle_weight_kg": 30480, "tare_kg": 3900, "payload_kg": 26580},
        "equipment": {"body_certification": "ISO_1496"},
    }
    data.update(overrides)
    return data


def reefer_data(**overrides: Any) -> dict[str, Any]:
    """A two-compartment reefer rigid truck."""
    data = van_data(
        name="Reefer 12 t",
        kind="rigid_truck",
        body_type="reefer",
        interior={"length_cm": 700, "width_cm": 245, "height_cm": 240},
        openings=[{"wall": "rear", "width_cm": 240, "height_cm": 230}],
        weights={"gross_vehicle_weight_kg": 12000, "tare_kg": 7000, "payload_kg": 5000},
        supports=[axle("front", -300, 4500, steering=True), axle("rear", 350, 8000, driven=True)],
        atp_class="FRC",
        body_temperature_min_c=-25,
        body_temperature_max_c=12,
        zones=[
            {"label": "frozen", "kind": "temperature_compartment", "forbidden": False,
             "temperature_min_c": -25, "temperature_max_c": -18,
             "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                        "size": {"length_cm": 400, "width_cm": 245, "height_cm": 240}}},
            {"label": "chilled", "kind": "temperature_compartment", "forbidden": False,
             "temperature_min_c": 2, "temperature_max_c": 6,
             "region": {"origin": {"x_cm": 400, "y_cm": 0, "z_cm": 0},
                        "size": {"length_cm": 300, "width_cm": 245, "height_cm": 240}}},
        ],
    )  # fmt: skip
    data["equipment"]["lashing_points"] = []
    data.update(overrides)
    return data


def centre_axle_data(**overrides: Any) -> dict[str, Any]:
    """A centre-axle trailer: drawbar coupling in front of a tandem."""
    data = container_data(
        name="Centre-axle trailer",
        kind="centre_axle_trailer",
        body_type="curtainsider",
        interior={"length_cm": 770, "width_cm": 248, "height_cm": 270},
        weights={"gross_vehicle_weight_kg": 18000, "tare_kg": 4000, "payload_kg": 14000},
        supports=[
            {"label": "coupling", "kind": "drawbar_coupling", "x_cm": -150, "max_load_kg": 1000},
            axle("tandem", 385, 18000, axle_count=2, axle_spacing_cm=131),
        ],
        equipment={},
    )
    data.update(overrides)
    return data


def drawbar_data(**overrides: Any) -> dict[str, Any]:
    """A drawbar trailer: turntable front axle (no steering minimum) and rear axle."""
    data = centre_axle_data(
        name="Drawbar trailer",
        kind="drawbar_trailer",
        supports=[axle("front", 100, 9000), axle("rear", 650, 9000)],
    )
    data.update(overrides)
    return data


def tractor_data(**overrides: Any) -> dict[str, Any]:
    """A 4x2 tractor unit."""
    data: dict[str, Any] = {
        "name": "Tractor 4x2",
        "tare_kg": 7500,
        "gross_vehicle_weight_kg": 18000,
        "gross_combination_weight_kg": 40000,
        "supports": [
            axle("front", 0, 7500, steering=True, min_load_fraction=0.2, tare_load_kg=4700),
            axle("drive", 370, 11500, driven=True, min_load_fraction=0.25, tare_load_kg=2800),
        ],
        "fifth_wheel_x_cm": 320,
        "fifth_wheel_max_load_kg": 20000,
        "operating_masses": [{"label": "fuel", "mass_min_kg": 50, "mass_max_kg": 600,
                              "x_cm": 200}],
    }  # fmt: skip
    data.update(overrides)
    return data


VEHICLES = [van_data, trailer_data, container_data, reefer_data, centre_axle_data, drawbar_data]


@pytest.mark.req("FL-01", "FL-02", "FL-03", "FL-04", "FL-05", "FL-06", "FL-07")
@pytest.mark.parametrize("make", VEHICLES)
def test_valid_vehicles_are_accepted_and_round_trip(make: Any) -> None:
    vehicle = v.Vehicle.model_validate(make())
    text = vehicle.model_dump_json()
    assert v.Vehicle.model_validate_json(text) == vehicle
    assert v.Vehicle.model_validate_json(text).model_dump_json() == text
    assert v.Vehicle.model_validate(vehicle.model_dump()) == vehicle


@pytest.mark.req("FL-01")
def test_identity_and_archiving() -> None:
    vehicle = v.Vehicle.model_validate(van_data())
    assert (vehicle.make, vehicle.registration, vehicle.archived) == ("Generic", "AB-123-CD", False)
    archived = vehicle.model_copy(update={"archived": True})
    assert archived.archived
    assert not vehicle.archived  # immutable: archiving makes a new value
    with pytest.raises(ValidationError):
        v.Vehicle.model_validate(van_data(name="   "))


@pytest.mark.req("FL-01")
@pytest.mark.parametrize(("make", "body"), [(van_data, "container"), (container_data, "box")])
def test_container_body_only_on_containers(make: Any, body: str) -> None:
    with pytest.raises(ValidationError, match="body type container"):
        v.Vehicle.model_validate(make(body_type=body))


# --- FL-03: weights -----------------------------------------------------------------------


@pytest.mark.req("FL-03")
@given(
    gvw=st.floats(min_value=1000, max_value=60000),
    tare_share=st.floats(min_value=0.05, max_value=0.95),
    excess=st.floats(min_value=0.01, max_value=10000),
)
def test_payload_above_gvw_minus_tare_is_rejected(
    gvw: float, tare_share: float, excess: float
) -> None:
    tare = gvw * tare_share
    ok = {"gross_vehicle_weight_kg": gvw, "tare_kg": tare, "payload_kg": gvw - tare}
    assert v.VehicleWeights.model_validate(ok)
    with pytest.raises(ValidationError, match="above gross vehicle weight minus tare"):
        v.VehicleWeights.model_validate({**ok, "payload_kg": gvw - tare + excess})


@pytest.mark.req("FL-03")
def test_tare_must_be_below_gvw() -> None:
    weights = {"gross_vehicle_weight_kg": 3500, "tare_kg": 3500, "payload_kg": 1}
    with pytest.raises(ValidationError, match="tare_kg must be below"):
        v.VehicleWeights.model_validate(weights)


@pytest.mark.req("FL-03")
def test_tare_source_defaults_to_registration_and_can_be_flagged_estimated() -> None:
    weights = v.VehicleWeights(gross_vehicle_weight_kg=3500, tare_kg=2300, payload_kg=1200)
    assert weights.tare_source is v.TareSource.REGISTRATION
    estimated = weights.model_copy(update={"tare_source": v.TareSource.ESTIMATED})
    assert estimated.tare_source == "estimated"


@pytest.mark.req("FL-03")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"min_load_kg": 2000}, "min_load_kg is above max_load_kg"),
        ({"tare_load_kg": 2000}, "tare_load_kg is above max_load_kg"),
        ({"min_load_fraction": 1.5}, "less than or equal to 1"),
        ({"axle_spacing_cm": 130}, "single axle has no axle spacing"),
        ({"kind": "kingpin"}, "has no axles"),
        ({"kind": "kingpin", "steering": False, "air_suspension": True}, "has no axles"),
        ({"kind": "kingpin", "steering": False, "axle_count": 2}, "has no axles"),
    ],
)
def test_inconsistent_supports_are_rejected(change: dict[str, Any], message: str) -> None:
    data = {**axle("front", -150, 1850, steering=True), **change}
    with pytest.raises(ValidationError, match=message):
        v.Support.model_validate(data)


@pytest.mark.req("FL-04")
def test_a_drawbar_coupling_is_a_support_without_axles() -> None:
    coupling = v.Support(label="c", kind=v.SupportKind.DRAWBAR_COUPLING, x_cm=-150, max_load_kg=1)
    assert (coupling.axle_count, coupling.steering, coupling.driven) == (1, False, False)


@pytest.mark.req("FL-03")
def test_a_front_axle_may_steer_and_drive() -> None:
    front = v.Vehicle.model_validate(van_data()).supports[0]
    assert (front.steering, front.driven, front.min_load_fraction) == (True, True, 0.25)


@pytest.mark.req("FL-03")
@pytest.mark.parametrize(
    ("rear_tare_kg", "accepted"),
    [(1000, True), (1115, True), (885, True), (1116, False), (884, False)],
)
def test_tare_loads_must_roughly_add_up_to_the_tare(rear_tare_kg: float, accepted: bool) -> None:
    # Tare 2300 kg, front support 1300 kg: the allowance is max(50 kg, 5 % of 2300) = 115 kg.
    data = van_data()
    data["supports"][1]["tare_load_kg"] = rear_tare_kg
    if accepted:
        assert v.Vehicle.model_validate(data)
    else:
        with pytest.raises(ValidationError, match="away from tare_kg"):
            v.Vehicle.model_validate(data)


@pytest.mark.req("FL-03")
def test_unknown_tare_split_is_accepted_and_left_unknown() -> None:
    data = van_data()
    data["supports"][1]["tare_load_kg"] = None
    assert v.Vehicle.model_validate(data).supports[1].tare_load_kg is None


@pytest.mark.req("FL-03")
def test_operating_masses_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="mass_min_kg is above"):
        v.OperatingMass(label="fuel", mass_min_kg=100, mass_max_kg=50, x_cm=0)


@pytest.mark.req("FL-03")
@pytest.mark.parametrize(
    ("front_tare_kg", "accepted"), [(2000, True), (2415, True), (2416, False), (5000, False)]
)
def test_a_partly_known_tare_split_must_not_exceed_the_tare(
    front_tare_kg: float, accepted: bool
) -> None:
    data = van_data()
    data["supports"][0]["tare_load_kg"] = front_tare_kg
    data["supports"][0]["max_load_kg"] = 5000
    data["supports"][1]["tare_load_kg"] = None
    if accepted:
        assert v.Vehicle.model_validate(data)
    else:
        with pytest.raises(ValidationError, match="exceed tare_kg"):
            v.Vehicle.model_validate(data)


# --- FL-04: supports and geometry ----------------------------------------------------------


@pytest.mark.req("FL-04")
@pytest.mark.parametrize(
    ("make", "supports", "message"),
    [
        (van_data, "reversed", "front to back"),
        (van_data, "same_x", "front to back"),
        (van_data, "same_label", "labels must be unique"),
        (van_data, "one_axle", "at least two axle groups"),
        (van_data, "no_steering", "steering front axle"),
        (van_data, "with_kingpin", "at least two axle groups and nothing else"),
        (trailer_data, "only_axles", "one kingpin"),
        (trailer_data, "only_kingpin", "one kingpin"),
        (trailer_data, "kingpin_last", "one kingpin in front"),
        (trailer_data, "two_kingpins", "one kingpin"),
        (centre_axle_data, "only_axles", "drawbar coupling"),
        (centre_axle_data, "only_coupling", "needs an axle group"),
        (container_data, "with_axle", "no supports"),
        (drawbar_data, "one_axle", "at least two axle groups"),
        (van_data, "rear_steering", "steering front axle"),
        (van_data, "not_driven", "needs a driven axle"),
        (trailer_data, "driven_trailer", "has no driven axle"),
        (drawbar_data, "driven_trailer", "has no driven axle"),
    ],
)
def test_supports_must_match_the_vehicle_kind(make: Any, supports: str, message: str) -> None:
    data = make()
    current = data.get("supports") or van_data()["supports"]
    kingpin = {"label": "kingpin0", "kind": "kingpin", "x_cm": -500, "max_load_kg": 1}
    variants: dict[str, list[dict[str, Any]]] = {
        "reversed": list(reversed(current)),
        "same_x": [current[0], {**current[1], "x_cm": current[0]["x_cm"]}],
        "same_label": [current[0], {**current[1], "label": current[0]["label"]}],
        "one_axle": current[1:],
        "no_steering": [{**s, "steering": False} for s in current],
        "with_kingpin": [kingpin, *current],
        "only_axles": [axle("a", 500), axle("b", 900)],
        "only_kingpin": current[:1],
        "only_coupling": current[:1],
        "kingpin_last": [current[1], {**current[0], "x_cm": 1300}],
        "two_kingpins": [{**current[0], "x_cm": 50, "label": "k0"}, *current],
        "with_axle": [axle("a", 0)],
        "rear_steering": [{**current[0], "steering": False}, {**current[1], "steering": True}],
        "not_driven": [{**s, "driven": False} for s in current],
        "driven_trailer": [*current[:-1], {**current[-1], "driven": True}],
    }
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate({**data, "supports": variants[supports]})


@pytest.mark.req("FL-04")
def test_axles_in_front_of_the_headboard_have_negative_x() -> None:
    vehicle = v.Vehicle.model_validate(van_data())
    assert vehicle.supports[0].x_cm < 0 < vehicle.supports[1].x_cm


@pytest.mark.req("FL-03", "FL-04")
def test_valid_tractor() -> None:
    tractor = v.Tractor.model_validate(tractor_data())
    assert tractor.fifth_wheel_x_cm == 320
    assert v.Tractor.model_validate_json(tractor.model_dump_json()) == tractor


@pytest.mark.req("FL-03", "FL-04")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"tare_kg": 18000}, "tare_kg must be below"),
        ({"gross_combination_weight_kg": 17000}, "below gross_vehicle_weight_kg"),
        ({"fifth_wheel_x_cm": -10}, "fifth wheel"),
        ({"fifth_wheel_x_cm": 500}, "fifth wheel"),
        ({"supports": [axle("front", 0, steering=True)]}, "at least 2 items"),
        ({"supports": [axle("a", 0, driven=True), axle("b", 370, driven=True)]}, "steering"),
        ({"supports": [axle("a", 0, steering=True), axle("b", 370)]}, "driven axle"),
        (
            {
                "supports": [
                    axle("a", 0, steering=True),
                    {"label": "k", "kind": "kingpin", "x_cm": 300, "max_load_kg": 1},
                ]
            },
            "axle groups only",
        ),
        ({"tare_kg": 9000}, "away from tare_kg"),
        ({"fifth_wheel_x_cm": 371}, "fifth wheel"),
        ({"supports": [axle("a", 10, steering=True), axle("b", 370, driven=True)]}, "x_cm 0"),
    ],
)
def test_inconsistent_tractors_are_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Tractor.model_validate(tractor_data(**change))


# --- RE-03: load curve -----------------------------------------------------------------------


@pytest.mark.req("FL-03")
@pytest.mark.parametrize(
    ("curve", "message"),
    [
        ([{"x_cm": 0, "max_payload_kg": 1000}], "at least two points"),
        ([{"x_cm": 600, "max_payload_kg": 1}, {"x_cm": 600, "max_payload_kg": 2}], "increase"),
        ([{"x_cm": 600, "max_payload_kg": 1}, {"x_cm": 100, "max_payload_kg": 2}], "increase"),
        ([{"x_cm": -1, "max_payload_kg": 1}, {"x_cm": 100, "max_payload_kg": 2}], "within"),
        ([{"x_cm": 0, "max_payload_kg": 1}, {"x_cm": 1361, "max_payload_kg": 2}], "within"),
        ([{"x_cm": 0, "max_payload_kg": 1}, {"x_cm": 100, "max_payload_kg": 24000.01}], "exceeds"),
    ],
)
def test_inconsistent_load_curves_are_rejected(curve: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(trailer_data(load_curve=curve))


# --- FL-02: openings -----------------------------------------------------------------------


@pytest.mark.req("FL-02")
@given(
    width=st.floats(min_value=1, max_value=400),
    offset=st.floats(min_value=0, max_value=400),
    sill=st.floats(min_value=0, max_value=300),
    height=st.floats(min_value=1, max_value=300),
    wall=st.sampled_from(list(v.Wall)),
)
def test_an_opening_is_accepted_exactly_when_it_fits_its_wall(
    width: float, offset: float, sill: float, height: float, wall: v.Wall
) -> None:
    data = container_data(interior={"length_cm": 300, "width_cm": 200, "height_cm": 220})
    opening = {"wall": wall, "offset_cm": offset, "sill_cm": sill, "width_cm": width,
               "height_cm": height}  # fmt: skip
    along = 200 if wall is v.Wall.REAR else 300
    fits = offset + width <= along and sill + height <= 220
    data["openings"] = [{"wall": "rear", "width_cm": 100, "height_cm": 100}, opening]
    if fits:
        assert v.Vehicle.model_validate(data)
    else:
        with pytest.raises(ValidationError, match=r"opening is (wider|higher)"):
            v.Vehicle.model_validate(data)


@pytest.mark.req("FL-02")
def test_an_opening_exactly_as_large_as_its_wall_fits() -> None:
    full = {"wall": "rear", "width_cm": 235, "height_cm": 269}
    assert v.Vehicle.model_validate(container_data(openings=[full]))
    with pytest.raises(ValidationError, match="wider"):
        v.Vehicle.model_validate(container_data(openings=[{**full, "width_cm": 235.01}]))


@pytest.mark.req("FL-02")
def test_openings_and_zones_are_limited_in_number() -> None:
    """Without a limit one vehicle could block every check and the 3D scene (threat T17)."""
    opening = van_data()["openings"][0]
    zone = {
        "label": "arch",
        "kind": "wheel_arch",
        "forbidden": True,
        "region": {
            "origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
            "size": {"length_cm": 1, "width_cm": 1, "height_cm": 1},
        },
    }
    for field, entry, limit in (("openings", opening, 20), ("zones", zone, 100)):
        full = v.Vehicle.model_validate(van_data(**{field: [entry] * limit}))
        assert len(getattr(full, field)) == limit
        with pytest.raises(ValidationError, match="at most"):
            v.Vehicle.model_validate(van_data(**{field: [entry] * (limit + 1)}))


@pytest.mark.req("ST-05")
@given(
    offset_x=st.floats(min_value=0, max_value=400),
    offset_y=st.floats(min_value=0, max_value=300),
    length=st.floats(min_value=1, max_value=400),
    width=st.floats(min_value=1, max_value=300),
)
def test_a_roof_opening_is_accepted_exactly_when_it_lies_within_the_roof(
    offset_x: float, offset_y: float, length: float, width: float
) -> None:
    data = container_data(interior={"length_cm": 300, "width_cm": 200, "height_cm": 220})
    data["openings"] = [{"wall": "rear", "width_cm": 100, "height_cm": 100}]
    data["roof_openings"] = [{"offset_x_cm": offset_x, "offset_y_cm": offset_y,
                              "length_cm": length, "width_cm": width}]  # fmt: skip
    if offset_x + length <= 300 and offset_y + width <= 200:
        assert len(v.Vehicle.model_validate(data).roof_openings) == 1
    else:
        with pytest.raises(ValidationError, match="roof opening 0 lies outside the roof"):
            v.Vehicle.model_validate(data)


@pytest.mark.req("ST-05")
def test_a_vehicle_without_roof_openings_keeps_its_stored_form() -> None:
    """Stored vehicles have no ``roof_openings``: they stay valid, with none (ADR-0061)."""
    vehicle = v.Vehicle.model_validate(van_data())
    assert vehicle.roof_openings == ()
    roof = {"length_cm": 100, "width_cm": 100}
    with pytest.raises(ValidationError, match="at most 4"):
        v.Vehicle.model_validate(van_data(roof_openings=[roof] * 5))


def test_a_vehicle_needs_an_opening() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        v.Vehicle.model_validate(van_data(openings=[]))


# --- FL-07: zones --------------------------------------------------------------------------

coords = st.floats(min_value=-100, max_value=500)
sizes = st.floats(min_value=1, max_value=500)


@pytest.mark.req("FL-07")
@given(x=coords, y=coords, z=coords, dx=sizes, dy=sizes, dz=sizes)
def test_a_zone_is_accepted_exactly_when_it_lies_inside_the_body(
    x: float, y: float, z: float, dx: float, dy: float, dz: float
) -> None:
    length, width, height = 420.0, 175.0, 190.0
    inside = (
        x >= 0 and x + dx <= length and y >= 0 and y + dy <= width and z >= 0 and z + dz <= height
    )
    zone = {"label": "z", "kind": "other", "forbidden": True,
            "region": {"origin": {"x_cm": x, "y_cm": y, "z_cm": z},
                       "size": {"length_cm": dx, "width_cm": dy, "height_cm": dz}}}  # fmt: skip
    if inside:
        assert v.Vehicle.model_validate(van_data(zones=[zone]))
    else:
        with pytest.raises(ValidationError, match="outside the cargo space"):
            v.Vehicle.model_validate(van_data(zones=[zone]))


@pytest.mark.req("FL-07")
@pytest.mark.parametrize(
    ("zone", "message"),
    [
        ({"forbidden": True, "max_load_kg": 100}, "forbidden zone takes no"),
        ({"forbidden": False}, "needs at least one limit"),
        ({"forbidden": False, "temperature_min_c": -20}, "both temperature limits"),
        ({"forbidden": False, "temperature_min_c": 5, "temperature_max_c": -5}, "above"),
        ({"forbidden": False, "max_load_kg": 100, "kind": "temperature_compartment"}, "range"),
        ({"forbidden": False, "temperature_min_c": 0, "temperature_max_c": 5}, "only a temp"),
    ],
)
def test_inconsistent_zones_are_rejected(zone: dict[str, Any], message: str) -> None:
    region = Box(origin=Point3.origin(), size=Dimensions(length_cm=1, width_cm=1, height_cm=1))
    with pytest.raises(ValidationError, match=message):
        v.Zone.model_validate({"label": "z", "kind": "other", "region": region, **zone})


@pytest.mark.req("FL-07")
def test_temperature_compartments_must_not_overlap() -> None:
    data = reefer_data()
    data["zones"][1]["region"]["origin"]["x_cm"] = 399
    data["zones"][1]["region"]["size"]["length_cm"] = 301
    with pytest.raises(ValidationError, match="overlap"):
        v.Vehicle.model_validate(data)


@pytest.mark.req("FL-07")
def test_reefer_data() -> None:
    reefer = v.Vehicle.model_validate(reefer_data())
    assert reefer.atp_class == "FRC"
    assert [z.temperature_max_c for z in reefer.zones] == [-18, 6]


@pytest.mark.req("FL-07")
@pytest.mark.parametrize(
    ("low", "high", "message"),
    [(-20, None, "both body"), (10, 0, "body_temperature_min_c"), (-20, 12, "outside the body")],
)
def test_body_temperature_range_is_consistent(low: float, high: float | None, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(
            reefer_data(body_temperature_min_c=low, body_temperature_max_c=high)
        )


# --- FL-05 and FL-06: floor and equipment ---------------------------------------------------


@pytest.mark.req("FL-05")
@pytest.mark.parametrize("friction", [0, -0.1, 1.01])
def test_friction_coefficient_is_bounded(friction: float) -> None:
    with pytest.raises(ValidationError):
        v.Floor(friction_coefficient=friction)


@pytest.mark.req("FL-05")
def test_unknown_floor_data_stay_unknown() -> None:
    floor = v.Vehicle.model_validate(trailer_data()).floor
    assert floor == v.Floor()
    assert floor.friction_coefficient is None


@pytest.mark.req("FL-06")
@pytest.mark.parametrize(
    ("position", "accepted"),
    [
        ({"x_cm": 0, "y_cm": 0, "z_cm": 0}, True),
        ({"x_cm": 420, "y_cm": -15, "z_cm": 190}, True),  # on the outer side rail
        ({"x_cm": 420, "y_cm": 190, "z_cm": 100}, True),  # right rail, 15 cm outside
        ({"x_cm": 0, "y_cm": 80, "z_cm": 100}, True),  # headboard
        ({"x_cm": 200, "y_cm": 80, "z_cm": 100}, False),  # floating in the cargo space
        ({"x_cm": 100, "y_cm": 190, "z_cm": 0}, True),
        ({"x_cm": 100, "y_cm": 190.01, "z_cm": 0}, False),
        ({"x_cm": 420.01, "y_cm": 0, "z_cm": 0}, False),
        ({"x_cm": 0, "y_cm": 0, "z_cm": -1}, False),
    ],
)
def test_lashing_points_must_be_on_the_body(position: dict[str, float], accepted: bool) -> None:
    data = van_data()
    data["equipment"]["lashing_points"][0]["position"] = position
    if accepted:
        assert v.Vehicle.model_validate(data)
    else:
        with pytest.raises(ValidationError, match="lashing point"):
            v.Vehicle.model_validate(data)


@pytest.mark.req("FL-06")
def test_equipment_defaults_are_conservative() -> None:
    equipment = v.Equipment()
    assert equipment.body_certification is v.BodyCertification.UNKNOWN
    assert equipment.lashing_points == ()
    assert equipment.tail_lift_capacity_kg is None
    assert equipment.headboard_strength_n is None


# --- Strict values -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [("archived", "yes"), ("archived", 1), ("kind", "lorry"), ("name", 12)],
)
def test_loose_values_are_not_coerced(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        v.Vehicle.model_validate(van_data(**{field: value}))


@pytest.mark.parametrize("count", ["3", 3.0, True])
def test_axle_count_must_be_a_whole_number(count: object) -> None:
    with pytest.raises(ValidationError):
        v.Support.model_validate(axle("a", 0, axle_count=count))


# --- Units in every field name or type -----------------------------------------------------

UNIT_SUFFIXES = ("_cm", "_kg", "_n", "_c", "_kg_per_m2")
DIMENSIONLESS = {
    "friction_coefficient",
    "axle_count",
    "locking_bar_count",
    "min_load_fraction",
    "first_share_min",
    "first_share_max",
}


def _numeric(annotation: Any) -> bool:
    args = typing.get_args(annotation)
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        return any(_numeric(a) for a in args)
    if typing.get_origin(annotation) is typing.Annotated:
        return _numeric(args[0])
    return annotation in (int, float)


def _models(model: type[BaseModel], seen: set[type[BaseModel]]) -> None:
    if model in seen:
        return
    seen.add(model)
    for field in model.model_fields.values():
        stack: list[Any] = [field.annotation]
        while stack:
            current = stack.pop()
            if isinstance(current, type) and issubclass(current, BaseModel):
                _models(current, seen)
            stack.extend(typing.get_args(current))


@pytest.mark.req("FL-03")
def test_every_numeric_field_names_its_unit() -> None:
    seen: set[type[BaseModel]] = set()
    _models(v.Vehicle, seen)
    _models(v.Tractor, seen)
    assert {v.Floor, v.Support, v.LashingPoint, v.LoadCurvePoint, v.OperatingMass} <= seen
    offenders = [
        f"{model.__name__}.{name}"
        for model in seen
        for name, field in model.model_fields.items()
        if _numeric(field.annotation)
        and not name.endswith(UNIT_SUFFIXES)
        and name not in DIMENSIONLESS
    ]
    assert offenders == []


def test_numeric_detection() -> None:
    assert not _numeric(bool)
    assert _numeric(float | None)


# --- Strictness and ordering of every domain model -------------------------------------------


def _domain_models() -> list[type[BaseModel]]:
    import tlo_domain

    seen: set[type[BaseModel]] = set()
    for name in tlo_domain.__all__:
        obj = getattr(tlo_domain, name)
        if (
            isinstance(obj, type)
            and issubclass(obj, BaseModel)
            and obj is not tlo_domain.DomainModel
        ):
            _models(obj, seen)
    return sorted(seen, key=lambda m: m.__name__)


def _loose_scalars(annotation: Any, strict: bool = False) -> list[Any]:
    """Scalar types (int, float, bool, str) in ``annotation`` that lack Strict metadata."""
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        base, *meta = typing.get_args(annotation)
        is_strict = strict or any(getattr(m, "strict", False) is True for m in meta)
        return _loose_scalars(base, is_strict)
    if origin is not None:
        return [x for a in typing.get_args(annotation) for x in _loose_scalars(a, strict)]
    if annotation in (int, float, bool, str) and not strict:
        return [annotation]
    return []


def test_every_scalar_field_of_every_domain_model_is_strict() -> None:
    models = _domain_models()
    assert {v.Vehicle, v.Tractor, Point3, Dimensions, Box} <= set(models)
    loose = [
        f"{model.__name__}.{name}"
        for model in models
        for name, field in model.model_fields.items()
        # Pydantic moves the metadata of a top-level Annotated type into field.metadata.
        if _loose_scalars(field.annotation, _strict_in_metadata(field.metadata))
    ]
    assert loose == []


def _strict_in_metadata(metadata: list[Any]) -> bool:
    return any(getattr(m, "strict", False) is True for m in metadata)


def test_strictness_detection() -> None:
    assert _loose_scalars(int) == [int]
    assert _loose_scalars(typing.Annotated[float, pytest.approx]) == [float]
    assert _loose_scalars(v.Flag | None) == []
    assert _loose_scalars(tuple[str, ...]) == [str]


@pytest.mark.req("OP-05")
@pytest.mark.parametrize("container", [frozenset, set, iter])
def test_unordered_collections_are_rejected(container: Any) -> None:
    data = van_data()
    data["openings"] = container(v.Opening.model_validate(o) for o in data["openings"])
    with pytest.raises(ValidationError, match="use a list"):
        v.Vehicle.model_validate(data)


def test_text_is_strict() -> None:
    with pytest.raises(ValidationError):
        v.Vehicle.model_validate(van_data(name=b"Van"))


# --- load sharing (P2.38, RE-04, ADR-0064) --------------------------------------------------


def tag_axle_supports() -> list[dict[str, Any]]:
    """A van with a liftable tag axle behind its rear axle (tares add up to 2300 kg)."""
    return [axle("front", -150, 1850, steering=True, driven=True, tare_load_kg=1200),
            axle("rear", 250, 2300, tare_load_kg=660),
            axle("tag", 330, 1500, liftable=True, tare_load_kg=440)]  # fmt: skip


def sharing(first: str = "rear", second: str = "tag", low: float = 0.6, high: float = 0.6,
            **extra: Any) -> dict[str, Any]:  # fmt: skip
    return {"supports": [first, second], "first_share_min": low, "first_share_max": high,
            **extra}  # fmt: skip


@pytest.mark.req("RE-04")
def test_a_load_sharing_pair_is_accepted_and_round_trips() -> None:
    data = van_data(supports=tag_axle_supports(),
                    load_sharing=[sharing(low=0.55, high=0.65, lift_control="manual")])  # fmt: skip
    vehicle = v.Vehicle.model_validate(data)
    assert vehicle.load_sharing[0].lift_control is v.LiftControl.MANUAL
    assert v.Vehicle.model_validate_json(vehicle.model_dump_json()) == vehicle
    assert v.LoadSharing.model_validate(sharing()).lift_control is v.LiftControl.UNKNOWN


@pytest.mark.req("RE-04")
@pytest.mark.parametrize(
    ("pair", "message"),
    [
        (sharing("rear", "rear"), "two different supports"),
        (sharing(low=0.7, high=0.6), "first_share_min is above"),
        (sharing(low=0.0), "greater than 0"),
        (sharing(high=1.0), "less than 1"),
        (sharing("rear", "spare"), "unknown support"),
        (sharing("tag", "rear"), "neighbouring supports, front first"),
        (sharing("front", "tag"), "neighbouring supports, front first"),
    ],
)
def test_inconsistent_load_sharings_are_rejected(pair: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(van_data(supports=tag_axle_supports(), load_sharing=[pair]))


@pytest.mark.req("RE-04")
def test_a_load_sharing_needs_axle_groups_with_tares_and_two_lever_points() -> None:
    supports = tag_axle_supports()
    # Without a sharing, three supports stay valid data: the checks report them not computable.
    assert v.Vehicle.model_validate(van_data(supports=supports))
    del supports[2]["tare_load_kg"]
    supports[1]["tare_load_kg"] = 1100
    with pytest.raises(ValidationError, match="give the tare load of both"):
        v.Vehicle.model_validate(van_data(supports=supports, load_sharing=[sharing()]))
    both = tag_axle_supports()
    both[1]["liftable"] = True
    with pytest.raises(ValidationError, match="at most one group is liftable"):
        v.Vehicle.model_validate(van_data(supports=both, load_sharing=[sharing()]))
    four = [*tag_axle_supports(), axle("extra", 400, 1000, tare_load_kg=1)]
    four[0]["tare_load_kg"] = 1199
    with pytest.raises(ValidationError, match="exactly two lever points"):
        v.Vehicle.model_validate(van_data(supports=four, load_sharing=[sharing()]))
    with pytest.raises(ValidationError, match="a support shares one lever only"):
        v.Vehicle.model_validate(van_data(supports=four, load_sharing=[
            sharing(), sharing("tag", "extra")]))  # fmt: skip


@pytest.mark.req("RE-04")
def test_a_tractor_may_share_its_rear_load_over_two_axles() -> None:
    data = tractor_data()
    data["supports"] = [
        axle("front", 0, 7500, steering=True, tare_load_kg=4700),
        axle("pusher", 280, 7500, liftable=True, tare_load_kg=900),
        axle("drive", 400, 11500, driven=True, tare_load_kg=1900),
    ]
    data["load_sharing"] = [sharing("pusher", "drive", 0.4, 0.4)]
    assert len(v.Tractor.model_validate(data).load_sharing) == 1


@pytest.mark.req("RE-04")
@pytest.mark.parametrize("role", ["driven", "steering"])
def test_the_only_driven_or_steering_axle_cannot_be_liftable(role: str) -> None:
    supports = tag_axle_supports()
    supports[0][role] = False
    supports[2][role] = True
    # A steering front axle is required anyway; a lone driven one must not lift.
    with pytest.raises(ValidationError, match=role):
        v.Vehicle.model_validate(van_data(supports=supports, load_sharing=[sharing()]))


@pytest.mark.req("RE-04")
def test_a_tractor_cannot_lift_its_only_steering_axle() -> None:
    data = tractor_data()
    data["supports"] = [
        axle("front", 0, 7500, steering=True, liftable=True, tare_load_kg=2800),
        axle("second", 140, 7500, tare_load_kg=1900),
        axle("drive", 400, 11500, driven=True, tare_load_kg=2800),
    ]
    data["load_sharing"] = [sharing("front", "second", 0.6, 0.6)]
    with pytest.raises(ValidationError, match="front is the only steering axle"):
        v.Tractor.model_validate(data)


@pytest.mark.req("RE-04")
def test_with_load_sharing_every_support_needs_its_tare() -> None:
    supports = tag_axle_supports()
    del supports[0]["tare_load_kg"]
    with pytest.raises(ValidationError, match="front has none"):
        v.Vehicle.model_validate(van_data(supports=supports, load_sharing=[sharing()]))
