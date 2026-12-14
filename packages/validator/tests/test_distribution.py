"""Tests for tlo_validator.distribution (plan step P1.33, DO-02).

Acceptance criterion: the curve is computed from the vehicle data and matches hand-calculated
reference cases (lever model of spec §5.2). A property test checks that the curve applies
exactly the limits of the plan check: a payload is admissible if and only if
:func:`check_axles` finds no error for a plan with that payload as one unit.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_axles import (
    CENTRE_AXLE,
    ONLY_DEFAULTS,
    RIGID,
    RULES,
    TRACTOR,
    TRAILER,
    VAN,
    axle,
    box,
    check,
    unit,
    vehicle_with,
)
from tlo_domain.plan import Severity, ViolationCode
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_validator.distribution import (
    RESOLUTION_KG,
    DistributionPoint,
    LoadDistribution,
    NotComputableError,
    conservative_steps,
)

CONTAINER: dict[str, Any] = {
    "name": "Box", "kind": "container", "body_type": "container",
    "interior": {"length_cm": 1200, "width_cm": 235, "height_cm": 239},
    "openings": [{"wall": "rear", "width_cm": 234, "height_cm": 228}],
    "weights": {"gross_vehicle_weight_kg": 30480, "tare_kg": 3750, "payload_kg": 26730},
}  # fmt: skip


def model(vehicle: dict[str, Any], tractor: dict[str, Any] | None = None,
          rules: Any = RULES) -> LoadDistribution:  # fmt: skip
    towing = Tractor.model_validate(tractor) if tractor else None
    return LoadDistribution(Vehicle.model_validate(vehicle), towing, rules)


def near(found: float | None, expected: float) -> bool:
    """Bisection lands on the admissible side, at most one resolution step away."""
    return found is not None and expected - RESOLUTION_KG - 1e-6 <= found <= expected + 1e-6


# --- reference cases (hand-calculated) ------------------------------------------------------
#
# RIGID: front axle at -100 cm (tare 3500 kg, max 7100 kg), rear axle at 400 cm (tare 4500 kg,
# max 11500 kg), wheelbase 500 cm, payload 10000 kg, steering axle at least 20 % of the
# vehicle's mass (TLO defaults). Lever (spec §5.2): rear = P (x + 100) / 500.


def front_limit(x: float) -> float:
    """3500 + P (400 - x) / 500 <= 7100."""
    return 3600 * 500 / (400 - x)


def rear_limit(x: float) -> float:
    """4500 + P (x + 100) / 500 <= 11500."""
    return 7000 * 500 / (x + 100)


def steering_limit(x: float) -> float:
    """3500 + P (400 - x) / 500 >= 0.2 (8000 + P); a limit only for x > 300 cm."""
    return 1900 / (0.2 + (x - 400) / 500)


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
@pytest.mark.parametrize(
    ("x", "expected", "code"),
    [
        (0.0, front_limit(0.0), ViolationCode.AXLE_OVERLOAD),
        (100.0, front_limit(100.0), ViolationCode.AXLE_OVERLOAD),
        (235.0, 10000.0, ViolationCode.PAYLOAD),  # both axle limits above it here
        (350.0, rear_limit(350.0), ViolationCode.AXLE_OVERLOAD),
        (650.0, steering_limit(650.0), ViolationCode.AXLE_UNDERLOAD),
        (700.0, steering_limit(700.0), ViolationCode.AXLE_UNDERLOAD),
    ],
)
def test_rigid_truck_matches_the_lever_reference_cases(x: float, expected: float,
                                                       code: ViolationCode) -> None:  # fmt: skip
    point = model(RIGID).point(x)
    assert near(point.max_kg, expected), (point.max_kg, expected)
    assert point.min_kg == 0.0
    assert point.limited_by is code


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
def test_semi_trailer_is_limited_by_the_tractor_in_front() -> None:
    # Kingpin load K = 2000 + P (1050 - x) / 950; tractor drive axle 2400 + K 295 / 360 <=
    # 11500 gives K <= 11105.08 kg (below the 12000 kg fifth wheel and kingpin ratings).
    kingpin = (11500 - 2400) * 360 / 295
    expected = (kingpin - 2000) * 950 / 1050
    point = model(TRAILER, TRACTOR).point(0.0)
    assert near(point.max_kg, expected)
    assert point.limited_by is ViolationCode.AXLE_OVERLOAD
    assert "tractor drive" in point.detail


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-03")
def test_the_manufacturers_load_curve_caps_the_plan() -> None:
    van = vehicle_with(VAN, load_curve=[{"x_cm": 100, "max_payload_kg": 600},
                                        {"x_cm": 300, "max_payload_kg": 1000}])  # fmt: skip
    distribution = model(van)
    assert near(distribution.point(200.0).max_kg, 800.0)
    assert distribution.point(200.0).limited_by is ViolationCode.LOAD_CURVE
    # Outside the curve no payload is allowed: the curve is never extrapolated.
    outside = distribution.point(50.0)
    assert outside.max_kg == 0.0
    assert outside.limited_by is ViolationCode.LOAD_CURVE
    assert {100.0, 300.0} <= {p.x_cm for p in distribution.curve()}


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
def test_a_minimum_axle_load_gives_a_lower_limit() -> None:
    # Rear axle needs 5000 kg, its tare is 4500 kg: at x = 0 the payload must put 500 kg on it,
    # P * 100 / 500 >= 500, so P >= 2500 kg.
    rigid = vehicle_with(RIGID, supports=[RIGID["supports"][0],
                                          axle("rear", 400, 11500, 4500, driven=True,
                                               min_load_kg=5000)])  # fmt: skip
    distribution = model(rigid)
    point = distribution.point(0.0)
    assert point.min_kg is not None
    assert 2500.0 - 1e-6 <= point.min_kg <= 2500.0 + RESOLUTION_KG + 1e-6
    assert not distribution.admits(0.0, 2490.0)
    assert distribution.admits(0.0, 2510.0)
    assert near(point.max_kg, front_limit(0.0))


@pytest.mark.req("DO-02")
def test_a_position_with_no_admissible_payload_is_reported_with_its_reason() -> None:
    rigid = vehicle_with(RIGID, supports=[RIGID["supports"][0],
                                          axle("rear", 400, 11500, 4500, driven=True,
                                               min_load_kg=11000)])  # fmt: skip
    point = model(rigid).point(0.0)
    assert point.max_kg is None
    assert point.min_kg is None
    assert point.limited_by is ViolationCode.AXLE_UNDERLOAD


@pytest.mark.req("DO-02")
def test_the_curve_runs_over_the_cargo_space_with_the_supports_inside_it() -> None:
    distribution = model(TRAILER, TRACTOR)
    xs = [p.x_cm for p in distribution.curve(samples=20)]
    assert xs == sorted(xs)
    assert xs[0] == 0.0
    assert xs[-1] == 1360.0
    assert {100.0, 1050.0} <= set(xs)
    assert distribution.supports == (("kingpin", 100.0), ("tridem", 1050.0))


@pytest.mark.req("DO-02")
def test_the_curve_is_deterministic() -> None:
    assert model(RIGID).curve() == model(RIGID).curve()


@pytest.mark.req("DO-02")
@pytest.mark.req("DM-03")
@pytest.mark.parametrize(
    ("vehicle", "tractor", "rules", "reason"),
    [
        (TRAILER, None, RULES, "names no tractor"),
        (CONTAINER, None, RULES, "no supports and no load curve"),
        (
            vehicle_with(RIGID, supports=[*RIGID["supports"], axle("tag", 500, 7500, 0)]),
            None,
            RULES,
            "statically indeterminate",
        ),
        (RIGID, None, ONLY_DEFAULTS, "cannot be checked"),
    ],
)
def test_missing_data_make_the_plan_not_computable(vehicle: dict[str, Any],
                                                   tractor: dict[str, Any] | None, rules: Any,
                                                   reason: str) -> None:  # fmt: skip
    with pytest.raises(NotComputableError, match=reason):
        model(vehicle, tractor, rules)


@pytest.mark.req("DO-02")
def test_a_container_with_a_load_curve_is_computable_without_supports() -> None:
    curve = [{"x_cm": 0, "max_payload_kg": 10000}, {"x_cm": 600, "max_payload_kg": 26730},
             {"x_cm": 1200, "max_payload_kg": 10000}]  # fmt: skip
    distribution = model(vehicle_with(CONTAINER, load_curve=curve))
    assert distribution.supports == ()
    assert near(distribution.point(600.0).max_kg, 26730.0)
    assert near(distribution.point(300.0).max_kg, 18365.0)


# --- the curve applies exactly the limits of the plan check ---------------------------------


def _errors(units: list[dict[str, Any]], vehicle: dict[str, Any],
            tractor: dict[str, Any] | None) -> list[Any]:  # fmt: skip
    found = check(units, vehicle, RULES, tractor)
    return [v for v in found if v.severity is Severity.ERROR]


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
@settings(max_examples=60, deadline=None)
@given(x=st.integers(50, 650), mass=st.integers(1, 10600))
def test_admits_agrees_with_the_plan_check_on_a_rigid_truck(x: int, mass: int) -> None:
    units = [unit(box(mass), x - 50, (245 - 100) / 2)]
    assert model(RIGID).admits(x, mass) == (not _errors(units, RIGID, None))


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
@settings(max_examples=40, deadline=None)
@given(x=st.integers(50, 1310), mass=st.integers(1, 32500))
def test_admits_agrees_with_the_plan_check_on_a_semi_trailer(x: int, mass: int) -> None:
    units = [unit(box(mass), x - 50, (245 - 100) / 2)]
    assert model(TRAILER, TRACTOR).admits(x, mass) == (not _errors(units, TRAILER, TRACTOR))


# --- every mass the curve shows is admitted (never optimistic) ------------------------------

#: The domain review's counter-example: the minimum coupling load min(4 % x mass, 25 kg) admits
#: [0, 200] and [500, 550] kg with the centre of gravity where the coupling takes 3 %.
LIGHT_CENTRE_AXLE: dict[str, Any] = {
    "name": "Light centre-axle", "kind": "centre_axle_trailer", "body_type": "box",
    "interior": {"length_cm": 300, "width_cm": 150, "height_cm": 150},
    "openings": [{"wall": "rear", "width_cm": 150, "height_cm": 150}],
    "weights": {"gross_vehicle_weight_kg": 750, "tare_kg": 200, "payload_kg": 550},
    "supports": [{"label": "coupling", "kind": "drawbar_coupling", "x_cm": -150,
                  "max_load_kg": 100, "tare_load_kg": 10},
                 axle("axle", 300, 750, 190)],
}  # fmt: skip

LOAD_CURVE_VAN = vehicle_with(VAN, load_curve=[{"x_cm": 100, "max_payload_kg": 600},
                                               {"x_cm": 300, "max_payload_kg": 1000}])  # fmt: skip

FIXTURES: dict[str, tuple[dict[str, Any], dict[str, Any] | None]] = {
    "van": (VAN, None),
    "van with load curve": (LOAD_CURVE_VAN, None),
    "rigid": (RIGID, None),
    "semi-trailer": (TRAILER, TRACTOR),
    "centre-axle": (CENTRE_AXLE, None),
    "light centre-axle": (LIGHT_CENTRE_AXLE, None),
}


@pytest.mark.req("DO-02")
@pytest.mark.req("FL-03")
def test_a_coupling_gap_is_never_shown_as_admissible() -> None:
    distribution = model(LIGHT_CENTRE_AXLE)
    x = 300 - 0.03 * 450  # the coupling takes 3 % of the payload
    assert distribution.admits(x, 150.0)  # exact rule: 10 + 4.5 >= min(14, 25)
    assert not distribution.admits(x, 300.0)  # the gap
    point = distribution.point(x)
    # The curve requires the cap alone (stricter, linear): one interval, inside [500, 550].
    assert point.min_kg is not None
    assert 500.0 - 1e-6 <= point.min_kg <= 500.0 + RESOLUTION_KG + 1e-6
    assert point.max_kg == 550.0


def _sound(distribution: LoadDistribution, point: DistributionPoint) -> None:
    if point.min_kg is None or point.max_kg is None:
        return  # nothing shown as admissible: conservative by construction
    low, high = point.min_kg, point.max_kg
    for i in range(21):
        mass = low + (high - low) * i / 20
        assert distribution.admits(point.x_cm, mass), (point, mass)


@pytest.mark.req("DO-02")
@pytest.mark.req("RE-01")
@pytest.mark.parametrize("name", list(FIXTURES))
@settings(max_examples=15, deadline=None)
@given(share=st.floats(0.0, 1.0))
def test_every_mass_between_the_limits_of_a_point_is_admitted(name: str, share: float) -> None:
    vehicle, tractor = FIXTURES[name]
    distribution = model(vehicle, tractor)
    _sound(distribution, distribution.point(share * distribution.length_cm))


@pytest.mark.req("DO-02")
@pytest.mark.parametrize("name", ["van", "van with load curve", "rigid", "semi-trailer"])
@settings(max_examples=15, deadline=None)
@given(share=st.floats(0.0, 1.0))
def test_the_upper_limit_is_tight_without_a_coupling(name: str, share: float) -> None:
    vehicle, tractor = FIXTURES[name]
    distribution = model(vehicle, tractor)
    point = distribution.point(share * distribution.length_cm)
    payload = float(vehicle["weights"]["payload_kg"])
    if point.max_kg is not None and point.max_kg < payload:
        assert not distribution.admits(point.x_cm, point.max_kg + RESOLUTION_KG + 1e-3)


@pytest.mark.req("DO-02")
@pytest.mark.parametrize("name", list(FIXTURES))
def test_the_drawn_steps_never_exceed_the_limit_between_samples(name: str) -> None:
    vehicle, tractor = FIXTURES[name]
    distribution = model(vehicle, tractor)
    points = distribution.curve(samples=12)
    for start, end, low, high in conservative_steps(points):
        for i in range(1, 8):
            x = start + (end - start) * i / 8
            assert distribution.admits(x, high), (name, x, high)
            assert distribution.admits(x, low), (name, x, low)


@pytest.mark.req("DO-02")
def test_load_curve_points_outside_the_cargo_space_are_not_sampled() -> None:
    van = vehicle_with(VAN, load_curve=[{"x_cm": 0, "max_payload_kg": 600},
                                        {"x_cm": 420, "max_payload_kg": 1000}])  # fmt: skip
    xs = [p.x_cm for p in model(van).curve(samples=4)]
    assert xs == [0.0, 105.0, 210.0, 250.0, 315.0, 420.0]
