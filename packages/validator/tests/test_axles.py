"""Tests for tlo_validator.axles (plan step P1.13, ADR-0015).

Acceptance criteria: the lever model matches hand-calculated reference cases; an axle overload
or underload after any stop is reported (property test over stop sequences).
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.data_quality import estimated_data_violations
from tlo_domain.geometry import Dimensions, Point3
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rotation import Rotation, place_point
from tlo_domain.rules import SourcedValue, load_default_rule_sets, strictest, with_overrides
from tlo_domain.vehicle import Support
from tlo_validator.axles import (
    Affine,
    _carrier,
    _corner,
    _legal_axle_field,
    _state_loads,
    _states,
    _tare_split,
    _tractor,
    check_axles,
    load_states,
    loading_progress,
    support_loads,
    unit_centre_of_gravity,
)

SETS = load_default_rule_sets()
RULES = strictest([SETS["EU-96-53"], SETS["TLO-DEFAULTS"]])
ONLY_DEFAULTS = SETS["TLO-DEFAULTS"]

CODES_AXLE = (ViolationCode.AXLE_OVERLOAD, ViolationCode.AXLE_UNDERLOAD)


def axle(label: str, x: float, max_kg: float, tare: float | None, **extra: Any) -> dict[str, Any]:
    data = {"label": label, "kind": "axle_group", "x_cm": x, "max_load_kg": max_kg, **extra}
    if tare is not None:
        data["tare_load_kg"] = tare
    return data


VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [axle("f", -150, 1850, 1300, steering=True, driven=True),
                 axle("r", 250, 2300, 1000)],
}  # fmt: skip

RIGID: dict[str, Any] = {
    "name": "Rigid", "kind": "rigid_truck", "body_type": "box",
    "interior": {"length_cm": 700, "width_cm": 245, "height_cm": 250},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 250}],
    "weights": {"gross_vehicle_weight_kg": 18000, "tare_kg": 8000, "payload_kg": 10000},
    "supports": [axle("front", -100, 7100, 3500, steering=True),
                 axle("rear", 400, 11500, 4500, driven=True)],
}  # fmt: skip

TRAILER: dict[str, Any] = {
    "name": "Trailer", "kind": "semi_trailer", "body_type": "curtainsider",
    "interior": {"length_cm": 1360, "width_cm": 245, "height_cm": 270},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 270}],
    "weights": {"gross_vehicle_weight_kg": 39000, "tare_kg": 7000, "payload_kg": 32000},
    "supports": [{"label": "kingpin", "kind": "kingpin", "x_cm": 100, "max_load_kg": 12000,
                  "tare_load_kg": 2000},
                 axle("tridem", 1050, 27000, 5000, axle_count=3, axle_spacing_cm=131)],
}  # fmt: skip

TRACTOR: dict[str, Any] = {
    "name": "Tractor", "tare_kg": 7400, "gross_vehicle_weight_kg": 19000,
    "gross_combination_weight_kg": 44000, "fifth_wheel_x_cm": 295,
    "fifth_wheel_max_load_kg": 12000,
    "supports": [axle("front", 0, 7500, 5000, steering=True),
                 axle("drive", 360, 11500, 2400, driven=True)],
}  # fmt: skip


def box(mass: float, size: tuple[float, float, float] = (100, 100, 100), **extra: Any
        ) -> dict[str, Any]:  # fmt: skip
    length, width, height = size
    return {"reference": "B", "designation": "Box", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def unit(article: dict[str, Any], x: float, y: float = 0.0, z: float = 0.0,
         stop: int | None = None, rotation: str = "+L+W+H") -> dict[str, Any]:  # fmt: skip
    return {"article": article, "position": (x, y, z), "stop": stop, "rotation": rotation}


def plan(units: list[dict[str, Any]], vehicle: dict[str, Any] = VAN,
         tractor: dict[str, Any] | None = None) -> LoadPlan:  # fmt: skip
    stops = sorted({u["stop"] for u in units if u["stop"] is not None})
    lines, placements = [], []
    for i, u in enumerate(units):
        line: dict[str, Any] = {"id": f"L{i}", "article": u["article"]}
        if stops:
            line["stop_id"] = f"S{u['stop'] if u['stop'] is not None else 99}"
        lines.append(line)
        x, y, z = u["position"]
        placements.append({"unit_id": f"L{i}/1", "loading_rank": i + 1,
                           "rotation": u["rotation"],
                           "position": {"x_cm": x, "y_cm": y, "z_cm": z}})  # fmt: skip
    stop_list = [{"id": f"S{s}", "sequence": s} for s in stops]
    if stops and any(u["stop"] is None for u in units):
        stop_list.append({"id": "S99", "sequence": 99})
    load_list = LoadList.model_validate({"name": "l", "lines": lines, "stops": stop_list})
    violations = estimated_data_violations(load_list.expand())
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle, "tractor": tractor, "load_list": load_list,
        "placements": placements, "violations": violations,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def check(units: list[dict[str, Any]], vehicle: dict[str, Any] = VAN, rules: Any = RULES,
          tractor: dict[str, Any] | None = None) -> Any:  # fmt: skip
    return check_axles(plan(units, vehicle, tractor), rules)


def codes(found: Any) -> list[ViolationCode]:
    return [v.code for v in found]


def axle_errors(found: Any) -> list[Any]:
    return [v for v in found if v.code in CODES_AXLE]


def loads(units: list[dict[str, Any]], vehicle: dict[str, Any] = VAN,
          tractor: dict[str, Any] | None = None) -> dict[str, float]:  # fmt: skip
    return dict(load_states(plan(units, vehicle, tractor))[0].support_loads_kg)


def vehicle_with(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(base)
    data.update(changes)
    return data


# Centred in the van's width so that no lateral warning interferes.
Y_VAN = (175 - 100) / 2
Y_TRUCK = (245 - 100) / 2


# --- RE-01: lever model, hand-calculated ----------------------------------------------------


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
def test_a_unit_above_the_rear_axle_loads_only_the_rear_axle() -> None:
    # Centre of gravity at x = 250 cm, exactly over the rear axle.
    result = loads([unit(box(1000), 200, Y_VAN)])
    assert result["vehicle f"] == pytest.approx(1300)
    assert result["vehicle r"] == pytest.approx(1000 + 1000)


@pytest.mark.req("RE-01")
def test_a_unit_midway_between_the_axles_splits_its_mass_evenly() -> None:
    # Centre of gravity at x = 50 cm: (50 + 150) / 400 = 0.5 on each axle.
    result = loads([unit(box(1000), 0, Y_VAN)])
    assert result["vehicle f"] == pytest.approx(1300 + 500)
    assert result["vehicle r"] == pytest.approx(1000 + 500)


@pytest.mark.req("RE-01")
def test_lever_reference_case_three_quarters_on_the_rear_axle() -> None:
    # Centre of gravity at x = 150 cm: rear share (150 + 150) / 400 = 0.75 (spec §5.2).
    result = loads([unit(box(1000), 100, Y_VAN)])
    assert result["vehicle f"] == pytest.approx(1300 + 250)
    assert result["vehicle r"] == pytest.approx(1000 + 750)
    assert check([unit(box(1000), 100, Y_VAN)]) == ()


@pytest.mark.req("RE-01")
def test_a_unit_behind_the_rear_axle_lifts_the_front_axle() -> None:
    # Centre of gravity at x = 400 cm: rear share 550 / 400 = 1.375, front -0.375.
    result = loads([unit(box(800, (100, 100, 50)), 350, Y_VAN)])
    assert result["vehicle f"] == pytest.approx(1300 - 300)
    assert result["vehicle r"] == pytest.approx(1000 + 1100)


@pytest.mark.req("RE-01")
def test_a_support_that_would_carry_a_negative_load_is_reported_as_lifting_off() -> None:
    light_front = vehicle_with(VAN, supports=[axle("f", -150, 1850, 100, steering=True,
                                                   driven=True),
                                              axle("r", 250, 2300, 2200)])  # fmt: skip
    found = check([unit(box(800, (100, 100, 50)), 350, Y_VAN)], light_front)
    lift = [v for v in found if "lifts off" in v.message]
    assert len(lift) == 1
    assert lift[0].code is ViolationCode.AXLE_UNDERLOAD
    assert lift[0].measured == pytest.approx(100 - 300)


@pytest.mark.req("RE-01")
def test_the_support_loads_add_up_to_the_total_mass() -> None:
    units = [unit(box(300), 0, 0), unit(box(250), 150, 75, 0), unit(box(200), 300, 0, 0)]
    result = loads(units)
    assert sum(result.values()) == pytest.approx(2300 + 750)


# --- RE-01: after each stop -----------------------------------------------------------------


@pytest.mark.req("RE-01")
def test_unloading_the_front_stop_first_underloads_the_steering_axle() -> None:
    # Full: front 3500 + 0.7 x 4000 - 0.3 x 4000 = 5100 kg, 32 % of 16 t. After S1 only the
    # rear unit is left: 3500 - 1200 = 2300 kg, below 20 % of 12 t (2400 kg).
    units = [unit(box(4000), 0, Y_TRUCK, stop=1), unit(box(4000), 500, Y_TRUCK, stop=2)]
    found = axle_errors(check(units, RIGID))
    assert len(found) == 1
    assert found[0].code is ViolationCode.AXLE_UNDERLOAD
    assert found[0].message.startswith("after stop S1: the steering axles of the vehicle")
    assert found[0].measured == pytest.approx(2300)
    assert found[0].limit == pytest.approx(2400)


@pytest.mark.req("RE-01")
def test_unloading_the_rear_stop_first_overloads_the_front_axle() -> None:
    # Full: front 3500 + 0.7 x 6000 - 0.3 x 4000 = 6500 kg. After S1 (rear): 7700 > 7100 kg.
    units = [unit(box(6000), 0, Y_TRUCK, stop=2), unit(box(4000), 500, Y_TRUCK, stop=1)]
    found = axle_errors(check(units, RIGID))
    assert [v.code for v in found] == [ViolationCode.AXLE_OVERLOAD]
    assert found[0].message.startswith("after stop S1: vehicle front carries up to 7700 kg")


def _brute_force(units: list[dict[str, Any]]) -> set[str]:
    """States failing on the rigid truck, computed independently with fixed masses."""
    failing = set()
    stops = sorted({u["stop"] for u in units})
    states = [("full load", units)] + [
        (f"after stop S{s}", [u for u in units if u["stop"] > s]) for s in stops
    ]
    for label, left in states:
        if not left:
            continue
        mass = sum(u["article"]["gross_mass_kg"] for u in left)
        rear = 4500 + sum(u["article"]["gross_mass_kg"] * (u["position"][0] + 50 + 100) / 500
                          for u in left)  # fmt: skip
        front = 8000 + mass - rear
        if front > 7100 + 1e-6 or rear > 11500 + 1e-6:
            failing.add(label)
        if front < 0.2 * (8000 + mass) - 1e-6 or rear < 0.25 * (8000 + mass) - 1e-6:
            failing.add(label)
        if front < -1e-6 or rear < -1e-6:
            failing.add(label)
    return failing


@st.composite
def stop_sequences(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Up to six units along the rigid truck, each for one of up to four stops."""
    count = draw(st.integers(min_value=1, max_value=6))
    slots = draw(st.lists(st.integers(0, 5), min_size=count, max_size=count, unique=True))
    return [unit(box(draw(st.integers(100, 1600))), slot * 100, Y_TRUCK,
                 stop=draw(st.integers(1, 4))) for slot in slots]  # fmt: skip


@pytest.mark.req("RE-01")
@pytest.mark.req("RG-01")
@given(units=stop_sequences())
def test_every_state_with_an_axle_violation_is_reported(units: list[dict[str, Any]]) -> None:
    found = axle_errors(check(units, RIGID))
    reported = {v.message.split(":")[0] for v in found}
    assert reported == _brute_force(units)


# --- worst case over estimated masses -------------------------------------------------------


@pytest.mark.req("RE-01")
@pytest.mark.req("DM-02")
def test_the_corner_is_never_beaten_by_a_point_inside_the_mass_ranges() -> None:
    rng = random.Random(7)  # noqa: S311 - reproducible test data, not cryptography
    for _ in range(50):
        names = [f"m{i}" for i in range(5)]
        expr = Affine(rng.uniform(-100, 100), {n: rng.uniform(-2, 2) for n in names})
        ranges = {n: (rng.uniform(0, 50), rng.uniform(50, 100)) for n in names}
        high = expr.at(_corner(expr, ranges, highest=True))
        low = expr.at(_corner(expr, ranges, highest=False))
        for _ in range(200):
            point = {n: rng.uniform(*ranges[n]) for n in names}
            assert low - 1e-9 <= expr.at(point) <= high + 1e-9


@pytest.mark.req("RE-01")
@pytest.mark.req("DM-02")
def test_an_estimated_unit_behind_the_rear_axle_counts_at_its_high_mass_for_underload() -> None:
    # Front tare 800 kg; the unit's centre at x = 410 cm takes 0.4 of its mass off the front.
    van = vehicle_with(VAN, supports=[axle("f", -150, 1850, 800, steering=True, driven=True),
                                      axle("r", 250, 3000, 1500)])  # fmt: skip
    estimated = box(900, (20, 100, 50), mass_source="estimated", mass_low_kg=100)
    found = axle_errors(check([unit(estimated, 400, Y_VAN)], van))
    assert len(found) == 1
    assert found[0].measured == pytest.approx(800 - 0.4 * 900)
    assert found[0].limit == pytest.approx(0.2 * (2300 + 900))
    assert axle_errors(check([unit(box(100, (20, 100, 50)), 400, Y_VAN)], van)) == []


# --- RG-01: legal limits --------------------------------------------------------------------


def _group(count: int, spacing: float | None, **extra: Any) -> Support:
    return Support.model_validate({"label": "g", "kind": "axle_group", "x_cm": 0,
                                   "max_load_kg": 30000, "axle_count": count,
                                   "axle_spacing_cm": spacing, **extra})  # fmt: skip


@pytest.mark.req("RG-01")
@pytest.mark.parametrize(
    ("count", "spacing", "motor", "extra", "expected"),
    [
        (1, None, False, {}, "max_single_axle_kg"),
        (1, None, True, {"driven": True}, "max_drive_axle_kg"),
        (2, 99.9, False, {}, "max_trailer_tandem_spacing_under_100_kg"),
        (2, 129.9, False, {}, "max_trailer_tandem_spacing_100_130_kg"),
        (2, 130, False, {}, "max_trailer_tandem_spacing_130_180_kg"),
        (2, 179.9, False, {}, "max_trailer_tandem_spacing_130_180_kg"),
        (2, 180, False, {}, "max_trailer_tandem_spacing_180_plus_kg"),
        (3, 130, False, {}, "max_trailer_tridem_spacing_up_to_130_kg"),
        (3, 140, False, {}, "max_trailer_tridem_spacing_130_140_kg"),
        (3, 141, False, {}, None),
        (2, None, False, {}, None),
        (2, 120, True, {}, "max_motor_tandem_spacing_100_130_kg"),
        (2, 150, True, {}, "max_motor_tandem_spacing_130_180_kg"),
        (2, 150, True, {"twin_tyres": True}, "max_motor_tandem_spacing_130_180_kg"),
        (2, 150, True, {"twin_tyres": True, "air_suspension": True},
         "max_motor_tandem_spacing_130_180_air_twin_kg"),
        (2, 180, True, {}, None),
        (3, 130, True, {}, None),
    ],
)  # fmt: skip
def test_axle_groups_map_to_their_legal_band(count: int, spacing: float | None, motor: bool,
                                             extra: dict[str, Any], expected: str | None
                                             ) -> None:  # fmt: skip
    name, reason = _legal_axle_field(_group(count, spacing, **extra), motor)
    assert name == expected
    assert (reason == "") is (expected is not None)


@pytest.mark.req("RG-01")
def test_every_band_name_exists_in_the_eu_rule_set() -> None:
    weights = SETS["EU-96-53"].weights
    for count, spacing, motor in [(1, None, False), (2, 50, False), (2, 110, False),
                                  (2, 150, False), (2, 200, False), (3, 120, False),
                                  (3, 135, False), (2, 50, True), (2, 110, True),
                                  (2, 150, True)]:  # fmt: skip
        name, _ = _legal_axle_field(_group(count, spacing), motor)
        assert name is not None
        assert getattr(weights, name) is not None, name


@pytest.mark.req("RG-01")
def test_a_van_up_to_3_5_t_is_bound_by_its_technical_limits_only() -> None:
    assert check([unit(box(1000), 100, Y_VAN)], rules=ONLY_DEFAULTS) == ()


@pytest.mark.req("RG-01")
def test_a_van_above_3_5_t_needs_the_legal_limits() -> None:
    heavy = vehicle_with(VAN, weights={"gross_vehicle_weight_kg": 4100, "tare_kg": 2300,
                                       "payload_kg": 1800})  # fmt: skip
    found = check([unit(box(1000), 100, Y_VAN)], heavy, rules=ONLY_DEFAULTS)
    assert ViolationCode.AXLE_OVERLOAD in codes(found)
    assert all("cannot be checked" in v.message for v in axle_errors(found)
               if v.code is ViolationCode.AXLE_OVERLOAD)  # fmt: skip
    assert axle_errors(check([unit(box(1000), 100, Y_VAN)], heavy)) == []


@pytest.mark.req("RG-01")
def test_the_legal_axle_limit_applies_when_below_the_technical_one() -> None:
    strong = vehicle_with(
        RIGID,
        supports=[
            axle("front", -100, 9000, 3500, steering=True),
            axle("rear", 400, 13000, 4500, driven=True),
        ],
    )
    # 10 t at x = 450 cm: rear 4500 + 10000 x 550 / 500 = 15500 kg, front -1500 kg.
    found = check([unit(box(10000), 400, Y_TRUCK)], strong)
    rear = next(v for v in found if v.code is ViolationCode.AXLE_OVERLOAD)
    assert rear.limit == pytest.approx(11500)
    assert "legal, max_drive_axle_kg" in rear.message


@pytest.mark.req("RG-01")
def test_payload_and_gross_weights() -> None:
    found = check([unit(box(1300), 100, Y_VAN)])
    payload = [v for v in found if v.code is ViolationCode.PAYLOAD]
    assert [v.limit for v in payload] == [pytest.approx(1200), pytest.approx(3500)]
    rigid = check([unit(box(5000), 0, Y_TRUCK), unit(box(5000), 200, Y_TRUCK)], RIGID)
    assert ViolationCode.PAYLOAD not in codes(rigid)


@pytest.mark.req("RG-01")
def test_operating_masses_count_at_their_maximum_against_the_gross_weight() -> None:
    fuel = vehicle_with(
        VAN,
        operating_masses=[{"label": "fuel", "mass_min_kg": 10, "mass_max_kg": 160, "x_cm": 100}],
    )
    found = check([unit(box(1100), 100, Y_VAN)], fuel)
    gross = [v for v in found if "gross vehicle weight" in v.message]
    assert len(gross) == 1
    assert gross[0].measured == pytest.approx(2300 + 160 + 1100)


@pytest.mark.req("RG-01")
def test_a_rigid_truck_with_more_than_three_axles_has_no_legal_gross_limit_yet() -> None:
    four = vehicle_with(RIGID, weights={"gross_vehicle_weight_kg": 32000, "tare_kg": 12000,
                                        "payload_kg": 20000},
                        supports=[axle("front", -100, 15000, 7000, steering=True, axle_count=2,
                                       axle_spacing_cm=190),
                                  axle("rear", 400, 19000, 5000, driven=True, axle_count=2,
                                       axle_spacing_cm=135)])  # fmt: skip
    found = check([unit(box(2000), 200, Y_TRUCK)], four)
    assert any("legal gross weight of the rigid truck cannot be checked" in v.message
               for v in found)  # fmt: skip


# --- tare split -----------------------------------------------------------------------------


def _pair(front: float | None, rear: float | None) -> tuple[Support, Support]:
    def one(label: str, x: float, tare: float | None) -> Support:
        return Support.model_validate(axle(label, x, 10000, tare))

    return (one("a", 0, front), one("b", 300, rear))


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-03")
def test_the_tare_split_is_never_optimistic() -> None:
    split = _tare_split(_pair(3000, 3400), 7000, "vehicle")
    assert (split.front, split.rear, split.slack, split.total) == (3000, 3400, 600, 7000)
    over = _tare_split(_pair(3600, 3600), 7000, "vehicle")
    assert (over.slack, over.total) == (0, 7200)
    assert _tare_split(_pair(None, 3000), 7000, "vehicle").front == 4000
    assert _tare_split(_pair(2500, None), 7000, "vehicle").rear == 4500


@pytest.mark.req("RE-01")
def test_a_tare_shortfall_is_added_to_each_axle_for_overload() -> None:
    short = vehicle_with(VAN, supports=[axle("f", -150, 1850, 1300, steering=True, driven=True),
                                        axle("r", 250, 1950, 950)])  # fmt: skip
    # Rear 950 + 1000 = 1950 kg at the limit; the 50 kg unassigned tare tips it over.
    found = axle_errors(check([unit(box(1000), 200, Y_VAN)], short))
    assert [v.measured for v in found] == [pytest.approx(2000)]


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-03")
def test_a_vehicle_without_a_tare_split_cannot_be_checked() -> None:
    unknown = vehicle_with(VAN, supports=[axle("f", -150, 1850, None, steering=True,
                                               driven=True),
                                          axle("r", 250, 2300, None)])  # fmt: skip
    found = check([unit(box(500), 100, Y_VAN)], unknown)
    assert [v.message for v in axle_errors(found)] == [
        "the axle loads cannot be checked: the tare loads of the vehicle's supports are unknown"
    ]
    assert load_states(plan([unit(box(500), 100, Y_VAN)], unknown))[0].support_loads_kg == ()


@pytest.mark.req("DM-02")
def test_an_estimated_tare_is_flagged() -> None:
    estimated = vehicle_with(
        VAN,
        weights={
            "gross_vehicle_weight_kg": 3500,
            "tare_kg": 2300,
            "payload_kg": 1200,
            "tare_source": "estimated",
        },
    )
    found = check([unit(box(500), 100, Y_VAN)], estimated)
    assert [(v.code, v.severity) for v in found] == [(ViolationCode.ESTIMATED_DATA,
                                                      Severity.WARNING)]  # fmt: skip


# --- supports and combinations --------------------------------------------------------------


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
def test_three_load_carrying_supports_cannot_be_computed() -> None:
    three = vehicle_with(RIGID, supports=[axle("front", -100, 7100, 3000, steering=True),
                                          axle("mid", 300, 9000, 2500, driven=True),
                                          axle("rear", 450, 9000, 2500)])  # fmt: skip
    found = check([unit(box(1000), 200, Y_TRUCK)], three)
    assert any("statically indeterminate (RE-04" in v.message for v in found)


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
def test_a_liftable_axle_is_checked_lowered_and_flagged() -> None:
    lift = vehicle_with(
        TRAILER,
        supports=[
            TRAILER["supports"][0],
            axle("tridem", 1050, 27000, 5000, axle_count=3, axle_spacing_cm=131, liftable=True),
        ],
    )
    found = check([unit(box(1000), 600, Y_TRUCK)], lift, tractor=TRACTOR)
    warning = [v for v in found if "liftable" in v.message]
    assert len(warning) == 1
    assert warning[0].severity is Severity.WARNING


def _trailer_units(mass: float) -> list[dict[str, Any]]:
    # Two equal units with their common centre of gravity at x = 716 cm.
    return [unit(box(mass, (200, 100, 100)), 516, Y_TRUCK),
            unit(box(mass, (200, 100, 100)), 716, Y_TRUCK)]  # fmt: skip


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
def test_tractor_steering_share_refers_to_the_tractor_and_drive_share_to_the_combination(
) -> None:  # fmt: skip
    units = _trailer_units(12500)
    result = loads(units, TRAILER, TRACTOR)
    kingpin = 2000 + 25000 * (1050 - 716) / 950
    assert result["vehicle kingpin"] == pytest.approx(kingpin)
    assert result["tractor front"] == pytest.approx(5000 + kingpin * (360 - 295) / 360)
    assert result["tractor drive"] == pytest.approx(2400 + kingpin * 295 / 360)
    # About 7 t on the steering axle: 38 % of the tractor's 18.2 t, but only 18 % of the 39.4 t
    # combination. Measured against the tractor, it passes.
    assert check(units, TRAILER, tractor=TRACTOR) == ()


@pytest.mark.req("RE-01")
def test_a_fifth_wheel_too_far_forward_underloads_the_drive_axle() -> None:
    forward = vehicle_with(TRACTOR, fifth_wheel_x_cm=240)
    found = check(_trailer_units(12500), TRAILER, tractor=forward)
    drive = [v for v in found if v.message.startswith("full load: the drive axles")]
    assert len(drive) == 1
    assert drive[0].limit == pytest.approx(0.25 * (7000 + 7400 + 25000))


@pytest.mark.req("RG-01")
def test_the_articulated_gross_weight_is_checked() -> None:
    found = check(_trailer_units(16000), TRAILER, tractor=TRACTOR)
    legal = [v for v in found if "legal maximum" in v.message]
    assert len(legal) == 1
    assert legal[0].limit == pytest.approx(40000)


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
def test_a_semi_trailer_without_its_tractor_is_an_error_but_its_kingpin_is_still_checked() -> None:
    found = check([unit(box(13000, (100, 100, 100)), 50, Y_TRUCK)], TRAILER)
    note = [v for v in found if v.code is ViolationCode.COMBINATION_NOT_CHECKED]
    assert note[0].severity is Severity.ERROR
    assert any(v.code is ViolationCode.AXLE_OVERLOAD and "kingpin" in v.message for v in found)


CENTRE_AXLE: dict[str, Any] = {
    "name": "Centre-axle", "kind": "centre_axle_trailer", "body_type": "box",
    "interior": {"length_cm": 600, "width_cm": 245, "height_cm": 250},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 250}],
    "weights": {"gross_vehicle_weight_kg": 10000, "tare_kg": 2500, "payload_kg": 7500},
    "supports": [{"label": "coupling", "kind": "drawbar_coupling", "x_cm": -150,
                  "max_load_kg": 1000, "tare_load_kg": 100},
                 axle("axle", 300, 10000, 2400, axle_count=2, axle_spacing_cm=135)],
}  # fmt: skip


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-03")
def test_a_centre_axle_trailer_needs_a_minimum_coupling_load() -> None:
    # A unit at x = 350 cm takes (350 - 300) / 450 of its mass off the coupling.
    found = check([unit(box(900), 300, Y_TRUCK)], CENTRE_AXLE)
    coupling = [v for v in found if "minimum coupling load" in v.message]
    assert len(coupling) == 1
    assert coupling[0].measured == pytest.approx(100 - 100)
    assert coupling[0].limit == pytest.approx(25)
    warning = next(v for v in found if v.code is ViolationCode.COMBINATION_NOT_CHECKED)
    assert warning.severity is Severity.WARNING


@pytest.mark.req("RE-02")
def test_a_container_reports_what_is_not_checked_and_its_halves() -> None:
    container = {"name": "C", "kind": "container", "body_type": "container",
                 "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
                 "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
                 "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900,
                             "payload_kg": 26100}}  # fmt: skip
    found = check([unit(box(3000), 100, 70), unit(box(1000), 900, 70)], container)
    assert [v.code for v in found] == [ViolationCode.COMBINATION_NOT_CHECKED,
                                       ViolationCode.CENTRE_OF_GRAVITY]  # fmt: skip
    assert found[1].measured == pytest.approx(75)
    assert check([unit(box(3000), 100, 70), unit(box(3000), 900, 70)], container)[1:] == ()


# --- RE-03: load curve ----------------------------------------------------------------------


CURVE = vehicle_with(VAN, load_curve=[{"x_cm": 0, "max_payload_kg": 400},
                                      {"x_cm": 100, "max_payload_kg": 1200},
                                      {"x_cm": 300, "max_payload_kg": 1200},
                                      {"x_cm": 420, "max_payload_kg": 600}])  # fmt: skip


@pytest.mark.req("RE-03")
def test_the_load_curve_is_interpolated_between_its_points() -> None:
    # A 20 cm unit centred at x = 50 cm: the curve allows 400 + 0.5 x 800 = 800 kg.
    assert codes(check([unit(box(800, (20, 100, 50)), 40, Y_VAN)], CURVE)) == []
    found = check([unit(box(801, (20, 100, 50)), 40, Y_VAN)], CURVE)
    assert [v.code for v in found] == [ViolationCode.LOAD_CURVE]
    assert found[0].limit == pytest.approx(800)


@pytest.mark.req("RE-03")
def test_a_centre_of_gravity_outside_the_curve_is_an_error() -> None:
    short = vehicle_with(
        CURVE,
        load_curve=[{"x_cm": 20, "max_payload_kg": 1200}, {"x_cm": 420, "max_payload_kg": 1200}],
    )
    found = check([unit(box(100, (20, 100, 50)), 0, Y_VAN)], short)
    assert [v.code for v in found] == [ViolationCode.LOAD_CURVE]
    assert "outside the load curve" in found[0].message


@pytest.mark.req("RE-03")
def test_an_uncertain_centre_of_gravity_takes_the_lowest_point_of_the_curve() -> None:
    # Fixed 400 kg centred at x = 10 cm, an estimated 100 to 400 kg at x = 190 cm. Nominal centre
    # 100 cm (curve 1200 kg), but with the estimate low it is 46 cm, where the curve allows only
    # 400 + 0.46 x 800 = 768 kg, against 800 kg.
    estimated = box(400, (20, 100, 50), mass_source="estimated", mass_low_kg=100)
    units = [unit(box(400, (20, 100, 50)), 0, Y_VAN), unit(estimated, 180, Y_VAN)]
    found = [v for v in check(units, CURVE) if v.code is ViolationCode.LOAD_CURVE]
    assert len(found) == 1
    assert found[0].measured == pytest.approx(800)
    assert found[0].limit == pytest.approx(768)
    declared = [unit(box(400, (20, 100, 50)), 0, Y_VAN), unit(box(400, (20, 100, 50)), 180,
                                                              Y_VAN)]  # fmt: skip
    assert [v for v in check(declared, CURVE) if v.code is ViolationCode.LOAD_CURVE] == []


@pytest.mark.req("RE-03")
@pytest.mark.req("RE-01")
def test_the_load_curve_is_checked_after_each_stop() -> None:
    units = [unit(box(500, (20, 100, 50)), 0, Y_VAN, stop=2),
             unit(box(500, (20, 100, 50)), 280, Y_VAN, stop=1)]  # fmt: skip
    found = [v for v in check(units, CURVE) if v.code is ViolationCode.LOAD_CURVE]
    assert [v.message.split(":")[0] for v in found] == ["after stop S1"]


# --- RE-02: centre of gravity ---------------------------------------------------------------


@pytest.mark.req("RE-02")
def test_a_lateral_offset_above_the_threshold_is_a_warning() -> None:
    limit = 0.03 * 175
    ok = check([unit(box(500), 100, Y_VAN + limit - 0.01)])
    assert ok == ()
    found = check([unit(box(500), 100, Y_VAN + limit + 0.01)])
    assert [(v.code, v.severity) for v in found] == [(ViolationCode.CENTRE_OF_GRAVITY,
                                                      Severity.WARNING)]  # fmt: skip


@pytest.mark.req("RE-02")
def test_a_high_centre_of_gravity_is_a_warning() -> None:
    tall = box(300, (100, 100, 190))
    assert check([unit(tall, 100, Y_VAN)]) == ()
    # 100 kg centred at 45 cm under 500 kg centred at 140 cm: (4500 + 70000) / 600 cm.
    found = check([unit(box(100, (100, 100, 90)), 100, Y_VAN), unit(box(500), 100, Y_VAN, 90)])
    assert [v.code for v in found] == [ViolationCode.CENTRE_OF_GRAVITY]
    assert found[0].measured == pytest.approx(74500 / 600)


@pytest.mark.req("RE-02")
def test_missing_thresholds_are_reported_as_not_checked() -> None:
    found = check([unit(box(500), 100, Y_VAN)], rules=SETS["EU-96-53"])
    messages = [v.message for v in found if v.code is ViolationCode.CENTRE_OF_GRAVITY]
    assert len(messages) == 2
    assert all("cannot be checked" in m for m in messages)


@pytest.mark.req("RE-02")
def test_load_states_report_the_centre_of_gravity_of_each_state() -> None:
    units = [unit(box(300), 0, 0, stop=2), unit(box(100), 300, 75, stop=1)]
    states = load_states(plan(units))
    assert [s.label for s in states] == ["full load", "after stop S1"]
    assert states[0].mass_kg == 400
    assert states[0].centre_of_gravity_cm == pytest.approx((125, 68.75, 50))
    assert states[1].centre_of_gravity_cm == pytest.approx((50, 50, 50))


# --- MA-06: centre of gravity of a unit -----------------------------------------------------


@pytest.mark.req("MA-06")
@given(rotation=st.sampled_from(list(Rotation)),
       point=st.tuples(st.floats(0, 200), st.floats(0, 100), st.floats(0, 50)))  # fmt: skip
def test_the_unit_centre_of_gravity_matches_the_domain_transform(
    rotation: Rotation, point: tuple[float, float, float]
) -> None:
    article = box(10, (200, 100, 50), center_of_gravity={"x_cm": point[0], "y_cm": point[1],
                                                         "z_cm": point[2]})  # fmt: skip
    p = plan([unit(article, 10, 20, 30, rotation=rotation.value)], vehicle_with(
        VAN, interior={"length_cm": 420, "width_cm": 400, "height_cm": 400},
        openings=[{"wall": "rear", "width_cm": 400, "height_cm": 400}]))  # fmt: skip
    expected = place_point(
        Point3(x_cm=point[0], y_cm=point[1], z_cm=point[2]),
        Dimensions(length_cm=200, width_cm=100, height_cm=50),
        rotation,
    )
    found = unit_centre_of_gravity(p, p.placements[0])
    assert found == pytest.approx((10 + expected[0], 20 + expected[1], 30 + expected[2]))


def test_a_declared_centre_at_the_box_centre_changes_nothing() -> None:
    plain = loads([unit(box(700), 100, Y_VAN)])
    centred = loads([unit(box(700, center_of_gravity={"x_cm": 50, "y_cm": 50, "z_cm": 50}),
                          100, Y_VAN)])  # fmt: skip
    assert plain == pytest.approx(centred)


# --- determinism and monotone safety --------------------------------------------------------


def test_an_empty_plan_has_no_violations_and_no_loads() -> None:
    empty = LoadPlan.model_validate({
        "name": "p", "vehicle": VAN,
        "load_list": {"name": "l", "lines": [{"id": "L0", "article": box(10),
                                                  "priority": "optional"}]},
        "unplaced": [{"unit_id": "L0/1", "reason": "no_space"}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip
    assert check_axles(empty, RULES) == ()
    assert load_states(empty) == ()
    assert support_loads(empty, RULES) == ()


@pytest.mark.req("RE-01")
@given(units=stop_sequences())
def test_the_result_is_deterministic(units: list[dict[str, Any]]) -> None:
    first = check(units, RIGID)
    assert [v.model_dump_json() for v in first] == [v.model_dump_json()
                                                     for v in check(units, RIGID)]  # fmt: skip


@pytest.mark.req("RG-01")
@given(units=stop_sequences())
def test_a_stricter_rule_set_never_removes_a_violation(units: list[dict[str, Any]]) -> None:
    stricter = with_overrides(RULES, {
        "weights.max_drive_axle_kg": SourcedValue(value=9000, source="test"),
        "weights.min_steering_axle_share": SourcedValue(value=0.3, source="test"),
    })  # fmt: skip
    loose = {v.message for v in axle_errors(check(units, RIGID))}
    strict = axle_errors(check(units, RIGID, stricter))
    states = {m.split(":")[0] for m in loose}
    assert states <= {v.message.split(":")[0] for v in strict}


# --- review findings: tractor, tare, operating masses, labels -------------------------------


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-03")
def test_the_tractor_gross_weight_is_checked_after_each_stop() -> None:
    # The rear unit (stop S1) stands behind the tridem and lifts the kingpin; once it is
    # unloaded the kingpin load grows from about 8 970 to 10 550 kg.
    light = vehicle_with(TRACTOR, gross_vehicle_weight_kg=17000)
    units = [unit(box(12500, (200, 100, 100)), 300, Y_TRUCK, stop=2),
             unit(box(10000, (200, 100, 100)), 1100, Y_TRUCK, stop=1)]  # fmt: skip
    found = [v for v in check(units, TRAILER, tractor=light) if "tractor weighs" in v.message]
    assert [v.message.split(":")[0] for v in found] == ["after stop S1"]
    assert found[0].limit == pytest.approx(17000)


@pytest.mark.req("RE-01")
def test_the_trailers_unassigned_tare_reaches_the_tractor_axles() -> None:
    # Support tares 7000 kg against a 7350 kg tare: 350 kg may sit on the kingpin, and 82 % of
    # it on the drive axle (11 299 + 287 kg against 11 500 kg).
    loose = vehicle_with(TRAILER, weights={"gross_vehicle_weight_kg": 39000, "tare_kg": 7350,
                                           "payload_kg": 31650})  # fmt: skip
    found = axle_errors(check(_trailer_units(12600), loose, tractor=TRACTOR))
    assert len(found) == 1
    assert found[0].message.startswith("full load: tractor drive carries up to")
    assert axle_errors(check(_trailer_units(12600), TRAILER, tractor=TRACTOR)) == []


@pytest.mark.req("RE-01")
def test_a_tare_excess_is_taken_off_each_axle_for_underload() -> None:
    def van(rear_tare: float) -> dict[str, Any]:
        return vehicle_with(VAN, supports=[axle("f", -150, 1850, 1300, steering=True,
                                                driven=True, min_load_kg=1300),
                                           axle("r", 250, 2300, rear_tare)])  # fmt: skip

    on_rear_axle = [unit(box(500), 200, Y_VAN)]
    assert axle_errors(check(on_rear_axle, van(1000))) == []
    found = axle_errors(check(on_rear_axle, van(1040)))
    assert [v.measured for v in found] == [pytest.approx(1260)]


@pytest.mark.req("RG-01")
def test_operating_masses_with_the_same_label_all_count() -> None:
    drivers = vehicle_with(VAN, operating_masses=[
        {"label": "driver", "mass_min_kg": 80, "mass_max_kg": 80, "x_cm": -100},
        {"label": "driver", "mass_min_kg": 80, "mass_max_kg": 80, "x_cm": -100},
    ])  # fmt: skip
    result = loads([unit(box(500), 100, Y_VAN)], drivers)
    assert sum(result.values()) == pytest.approx(2300 + 160 + 500)


@pytest.mark.req("RE-01")
def test_braces_in_a_support_label_never_break_a_message() -> None:
    odd = vehicle_with(VAN, supports=[axle("f{0}", -150, 1850, 1300, steering=True,
                                           driven=True),
                                      axle("r{value}", 250, 1500, 1000)])  # fmt: skip
    found = axle_errors(check([unit(box(1000), 200, Y_VAN)], odd))
    assert found[0].message.startswith("full load: vehicle r{value} carries up to 2000 kg")


@pytest.mark.req("RG-01")
def test_a_van_above_3_5_t_needs_a_legal_gross_weight() -> None:
    heavy = vehicle_with(VAN, weights={"gross_vehicle_weight_kg": 4100, "tare_kg": 2300,
                                       "payload_kg": 1800})  # fmt: skip
    found = check([unit(box(1000), 100, Y_VAN)], heavy, rules=ONLY_DEFAULTS)
    assert any(v.message.startswith("the legal gross weight of the van cannot be checked")
               for v in found)  # fmt: skip


@pytest.mark.req("RE-02")
def test_a_unit_straddling_the_middle_of_a_container_is_split_by_length() -> None:
    container = {"name": "C", "kind": "container", "body_type": "container",
                 "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
                 "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
                 "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900,
                             "payload_kg": 26100}}  # fmt: skip
    found = check([unit(box(2000, (400, 100, 100)), 400, 70)], container)
    assert [v.code for v in found] == [ViolationCode.COMBINATION_NOT_CHECKED]


# --- review findings: properties with estimated masses and combinations ---------------------


@st.composite
def estimated_stop_sequences(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Like :func:`stop_sequences`, some units with an estimated mass band."""
    units = draw(stop_sequences())
    for u in units:
        if draw(st.booleans()):
            high = u["article"]["gross_mass_kg"]
            low = draw(st.integers(1, high))
            u["article"] = box(high, mass_source="estimated", mass_low_kg=low)
    return units


def _brute_force_bands(units: list[dict[str, Any]]) -> set[str]:
    """Failing states over every corner of the mass bands (2^n fixed-mass cases)."""
    failing: set[str] = set()
    banded = [(u, u["article"].get("mass_low_kg", u["article"]["gross_mass_kg"]),
               u["article"]["gross_mass_kg"]) for u in units]  # fmt: skip
    for corner in range(2 ** len(units)):
        fixed = []
        for i, (u, low, high) in enumerate(banded):
            mass = high if corner >> i & 1 else low
            fixed.append({**u, "article": {"gross_mass_kg": mass}})
        failing |= _brute_force(fixed)
    return failing


@pytest.mark.req("RE-01")
@pytest.mark.req("DM-02")
@given(units=estimated_stop_sequences())
def test_every_state_failing_at_some_mass_in_the_bands_is_reported(
    units: list[dict[str, Any]],
) -> None:
    found = axle_errors(check(units, RIGID))
    assert {v.message.split(":")[0] for v in found} == _brute_force_bands(units)


def _brute_force_combination(units: list[dict[str, Any]]) -> set[str]:
    """Failing states of TRAILER + TRACTOR (gross weight 17 t), with fixed masses."""
    failing = set()
    stops = sorted({u["stop"] for u in units})
    states = [("full load", units)] + [
        (f"after stop S{s}", [u for u in units if u["stop"] > s]) for s in stops
    ]
    share = 295 / 360
    for label, left in states:
        if not left:
            continue
        masses = [(u["article"]["gross_mass_kg"], u["position"][0] + 50) for u in left]
        kingpin = 2000 + sum(m * (1050 - x) / 950 for m, x in masses)
        tridem = 5000 + sum(m * (x - 100) / 950 for m, x in masses)
        front = 5000 + kingpin * (1 - share)
        drive = 2400 + kingpin * share
        tractor = 7400 + kingpin
        combination = 7400 + 7000 + sum(m for m, _ in masses)
        fails = (
            kingpin > 12000 or tridem > 24000 or front > 7500 or drive > 11500
            or min(kingpin, tridem, front, drive) < 0 or tractor > 17000
            or front < 0.2 * tractor or drive < 0.25 * combination
        )  # fmt: skip
        if fails:
            failing.add(label)
    return failing


@st.composite
def trailer_sequences(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Up to six heavy units along the semi-trailer, each for one of up to four stops."""
    count = draw(st.integers(min_value=1, max_value=6))
    slots = draw(st.lists(st.integers(0, 12), min_size=count, max_size=count, unique=True))
    return [unit(box(draw(st.integers(500, 9000))), slot * 100, Y_TRUCK,
                 stop=draw(st.integers(1, 4))) for slot in slots]  # fmt: skip


@pytest.mark.req("RE-01")
@pytest.mark.req("FL-04")
@given(units=trailer_sequences())
def test_every_failing_state_of_a_semi_trailer_combination_is_reported(
    units: list[dict[str, Any]],
) -> None:
    light = vehicle_with(TRACTOR, gross_vehicle_weight_kg=17000)
    found = [v for v in check(units, TRAILER, tractor=light)
             if v.code in CODES_AXLE or "tractor weighs" in v.message]  # fmt: skip
    assert {v.message.split(":")[0] for v in found} == _brute_force_combination(units)


@pytest.mark.req("RE-02")
@pytest.mark.req("RE-03")
@given(st.lists(st.tuples(st.integers(1, 50), st.integers(0, 50), st.integers(0, 400)),
                min_size=1, max_size=6))  # fmt: skip
def test_the_centre_of_gravity_range_is_exact(masses: list[tuple[int, int, int]]) -> None:
    from tlo_validator.axles import _centroid_range, _Mass

    items = tuple(_Mass(f"m{i}", low, low + extra, (x, 0.0, 0.0))
                  for i, (low, extra, x) in enumerate(masses))  # fmt: skip
    means = []
    for corner in range(2 ** len(items)):
        chosen = [m.high if corner >> i & 1 else m.low for i, m in enumerate(items)]
        means.append(sum(c * m.position[0] for c, m in zip(chosen, items, strict=True))
                     / sum(chosen))  # fmt: skip
    low, high = _centroid_range(items, 0)
    assert low == pytest.approx(min(means))
    assert high == pytest.approx(max(means))


# --- support loads with their limits ---------------------------------------------------------


@pytest.mark.req("RE-02")
def test_support_loads_carry_the_limit_they_are_checked_against() -> None:
    strong = vehicle_with(RIGID, supports=[
        axle("front", -100, 9000, 3500, steering=True),
        axle("rear", 400, 13000, 4500, driven=True)])  # fmt: skip
    front, rear = support_loads(plan([unit(box(1000), 100, Y_TRUCK)], strong), RULES)
    # 1 t at x = 150 cm, halfway between the axles; single axles may carry 10 t and 11.5 t.
    assert (front.label, front.tractor, front.load_kg, front.limit_kg) == (
        "front", False, pytest.approx(4000), 9000)  # fmt: skip
    assert (rear.load_kg, rear.limit_kg) == (pytest.approx(5000), 11500)


@pytest.mark.req("RE-02")
def test_the_tractors_axles_follow_the_trailers_supports() -> None:
    found = support_loads(plan(_trailer_units(12500), TRAILER, TRACTOR), RULES)
    assert [(s.tractor, s.label) for s in found] == [
        (False, "kingpin"), (False, "tridem"), (True, "front"), (True, "drive")]  # fmt: skip


@pytest.mark.req("RE-02", "RG-01")
def test_an_unknown_legal_limit_is_reported_as_unknown_never_as_the_technical_one() -> None:
    heavy = vehicle_with(VAN, weights={"gross_vehicle_weight_kg": 4100, "tare_kg": 2300,
                                       "payload_kg": 1800})  # fmt: skip
    found = support_loads(plan([unit(box(1000), 100, Y_VAN)], heavy), ONLY_DEFAULTS)
    assert [s.limit_kg for s in found] == [None, None]


@pytest.mark.req("RE-02")
def test_no_support_loads_without_a_computable_vehicle() -> None:
    unsplit = vehicle_with(VAN, supports=[
        axle("f", -150, 1850, None, steering=True, driven=True),
        axle("r", 250, 2300, None)])  # fmt: skip
    assert support_loads(plan([unit(box(100), 100, Y_VAN)], unsplit), RULES) == ()


def _assert_figures_are_those_of_the_check(loaded: LoadPlan) -> set[str]:
    """Every figure above its limit is an overload error with the same load and limit."""
    figures = {s.label: (s.load_kg, s.limit_kg) for s in support_loads(loaded, RULES)
               if s.limit_kg is not None and s.load_kg > s.limit_kg + 1e-6}  # fmt: skip
    errors = {v.message.split(" carries")[0].split()[-1]: (v.measured, v.limit)
              for v in check_axles(loaded, RULES)
              if v.code is ViolationCode.AXLE_OVERLOAD
              and v.message.startswith("full load") and " carries" in v.message}  # fmt: skip
    assert errors.keys() == figures.keys()
    for label, judged in errors.items():
        assert figures[label] == pytest.approx(judged)
    return set(figures)


@pytest.mark.req("RE-02", "RE-01")
def test_the_figures_include_the_unassigned_tare() -> None:
    # 50 kg of the tare are on no axle: they may all sit on the rear one (950 + 1000 + 50 kg).
    short = vehicle_with(VAN, supports=[axle("f", -150, 1850, 1300, steering=True, driven=True),
                                        axle("r", 250, 1950, 950)])  # fmt: skip
    loaded = plan([unit(box(1000), 200, Y_VAN)], short)
    assert [s.load_kg for s in support_loads(loaded, RULES)] == [pytest.approx(1350),
                                                                 pytest.approx(2000)]  # fmt: skip
    assert _assert_figures_are_those_of_the_check(loaded) == {"r"}


@pytest.mark.req("RE-02", "DM-02")
def test_the_figures_take_the_worst_mass_of_an_estimated_unit() -> None:
    # A unit behind the rear axle relieves the front one, the less the lighter it is:
    # 3500 + 0.7 x 6000 - 0.4 x 1000 kg = 7300 kg (6900 kg with the high mass of 2000 kg).
    units = [unit(box(6000), 0, Y_TRUCK),
             unit(box(2000, mass_source="estimated", mass_low_kg=1000), 550, Y_TRUCK)]  # fmt: skip
    loaded = plan(units, RIGID)
    assert support_loads(loaded, RULES)[0].load_kg == pytest.approx(7300)
    assert "front" in _assert_figures_are_those_of_the_check(loaded)


@pytest.mark.req("RE-02")
@given(units=trailer_sequences(), spare_kg=st.sampled_from([0, 350]))
def test_a_support_above_its_limit_is_always_an_overload_error(
    units: list[dict[str, Any]], spare_kg: int
) -> None:
    trailer = vehicle_with(TRAILER, weights={
        "gross_vehicle_weight_kg": 39000, "tare_kg": 7000 + spare_kg,
        "payload_kg": 32000 - spare_kg})  # fmt: skip
    _assert_figures_are_those_of_the_check(plan(units, trailer, TRACTOR))


# --- SI-05: loads during loading ------------------------------------------------------------


@st.composite
def loading_cases(draw: st.DrawFn) -> tuple[list[dict[str, Any]], dict[str, Any], Any]:
    """Units with mass ranges on a van, a rigid truck or a semi-trailer with its tractor."""
    vehicle, tractor, width, length = draw(
        st.sampled_from(
            [(VAN, None, Y_VAN, 4), (RIGID, None, Y_TRUCK, 7), (TRAILER, TRACTOR, Y_TRUCK, 13)]
        )
    )
    fuel = [{"label": "fuel", "mass_min_kg": 10, "mass_max_kg": 160, "x_cm": 100}]
    if draw(st.booleans()):
        vehicle = vehicle_with(vehicle, operating_masses=fuel)
    if tractor is not None and draw(st.booleans()):
        tractor = vehicle_with(tractor, operating_masses=fuel)
    # A declared tare above or below the support tares: unassigned shortfall or excess (ADR-0015).
    spare = draw(st.integers(-50, 50))
    old = vehicle["weights"]
    weights = dict(old, tare_kg=old["tare_kg"] + spare, payload_kg=old["payload_kg"] - 50)
    vehicle = vehicle_with(vehicle, weights=weights)
    count = draw(st.integers(min_value=1, max_value=length))
    slots = draw(st.lists(st.integers(0, length - 1), min_size=count, max_size=count,
                          unique=True))  # fmt: skip
    units = []
    for slot in slots:
        mass = draw(st.integers(20, 900))
        extra: dict[str, Any] = {}
        if draw(st.booleans()):
            extra = {"mass_source": "estimated", "mass_low_kg": mass * 0.8}
        units.append(unit(box(mass, **extra), slot * 100, width))
    return units, vehicle, tractor


def _lowest(prefix: LoadPlan) -> list[float]:
    """The lowest load of every support, as the lift-off check evaluates it (independently)."""
    state = _states(prefix)[0]
    carrier = _carrier(prefix.vehicle)
    tractor = _tractor(prefix.tractor) if prefix.tractor is not None else None
    loads = _state_loads(state, carrier, prefix.tractor, tractor)
    result = []
    for item in loads.supports:
        low = item.load + Affine(-item.under)
        result.append(low.at(_corner(low, loads.ranges, highest=False)))
    return result


@pytest.mark.req("SI-05", "RE-01", "RE-02")
@given(case=loading_cases())
def test_each_loading_step_equals_the_plan_cut_after_its_unit(case: Any) -> None:
    units, vehicle, tractor = case
    full = plan(units, vehicle, tractor)
    steps = loading_progress(full, RULES)
    sequence = sorted(full.placements, key=lambda p: p.loading_rank)
    assert [s.unit_id for s in steps] == [p.unit_id for p in sequence]
    for count, step in enumerate(steps, start=1):
        prefix = full.model_copy(update={"placements": tuple(sequence[:count])})
        state = load_states(prefix)[0]
        assert step.mass_kg == pytest.approx(state.mass_kg)
        assert step.centre_of_gravity_cm == pytest.approx(state.centre_of_gravity_cm)
        expected = support_loads(prefix, RULES)
        assert [(s.tractor, s.label, s.limit_kg) for s in step.supports] == [
            (s.tractor, s.label, s.limit_kg) for s in expected
        ]
        assert [s.load_kg for s in step.supports] == pytest.approx(
            [s.load_kg for s in expected], abs=1e-6
        )


@pytest.mark.req("SI-05")
def test_no_progress_without_units_and_no_supports_without_axle_data() -> None:
    empty = plan([unit(box(100), 0, Y_VAN)]).model_copy(update={"placements": ()})
    assert loading_progress(empty, RULES) == ()
    bare = {k: v for k, v in VAN.items() if k != "supports"} | {
        "kind": "container",
        "body_type": "container",
    }
    steps = loading_progress(plan([unit(box(100), 0, Y_VAN)], bare), RULES)
    assert [s.supports for s in steps] == [()]
    three = vehicle_with(VAN, supports=[*VAN["supports"], axle("x", 400, 1000, 0)])
    steps = loading_progress(plan([unit(box(100), 0, Y_VAN)], three), RULES)
    assert steps[0].supports == ()
    assert loading_progress(plan([unit(box(100), 0, Y_VAN)]), None)[0].supports == ()
