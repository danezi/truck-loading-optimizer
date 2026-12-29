"""Tests for the engine's axle groups sharing a lever point (plan step P2.38, RE-04, ADR-0064).

The engine's loads are compared with an exact reference (force and moment balance and one
ratio equation per pair, solved with fractions), and its plans with the validator's verdict.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Any

import pytest
from engine_scenarios import COMPAT, RULES, axle, box, build, errors
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_domain.article import Article
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.geometry import Placed, allowed_rotations


def pair(first: str, second: str, low: float, high: float | None = None,
         control: str = "unknown") -> dict[str, Any]:  # fmt: skip
    top = high if high is not None else low
    return {"supports": (first, second), "first_share_min": low, "first_share_max": top,
            "lift_control": control}  # fmt: skip


TAG: dict[str, Any] = {
    "name": "Tag", "kind": "rigid_truck", "body_type": "curtainsider",
    "interior": {"length_cm": 750, "width_cm": 245, "height_cm": 260},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260},
                 {"wall": "left", "width_cm": 750, "height_cm": 260}],
    "weights": {"gross_vehicle_weight_kg": 26000, "tare_kg": 9500, "payload_kg": 16500},
    "supports": [axle("front", -100, 8000, 4500, steering=True),
                 axle("drive", 400, 11500, 3000, driven=True),
                 axle("tag", 530, 7500, 2000, liftable=True)],
    "load_sharing": [pair("drive", "tag", 0.6)],
    "equipment": {"body_certification": "EN12642_XL"},
}  # fmt: skip


def placed(mass: float, x: float) -> Placed:
    art = Article.model_validate(box((100, 100, 100), mass))
    rotation = allowed_rotations(art, COMPAT)[0]
    return Placed("u", art, rotation, (x, 72.5, 0.0), art.bounding_box().as_tuple(), None, 1)


def model(vehicle: dict[str, Any], tractor: dict[str, Any] | None = None) -> AxleModel:
    return AxleModel(Vehicle.model_validate(vehicle),
                     Tractor.model_validate(tractor) if tractor else None, RULES)  # fmt: skip


def solve(matrix: list[list[Fraction]], rhs: list[Fraction]) -> list[Fraction]:
    """Exact Gaussian elimination on fractions."""
    n = len(rhs)
    rows = [[*row, value] for row, value in zip(matrix, rhs, strict=True)]
    for col in range(n):
        pivot = next(r for r in range(col, n) if rows[r][col] != 0)
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(n):
            if r != col and rows[r][col] != 0:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col], strict=True)]
    return [rows[i][n] / rows[i][i] for i in range(n)]


@pytest.mark.req("RE-04")
@settings(max_examples=100, deadline=None)
@given(ratio=st.integers(15, 85),
       masses=st.lists(st.tuples(st.integers(1, 30), st.integers(0, 6)), min_size=1,
                       max_size=5))  # fmt: skip
def test_the_engine_loads_match_an_exact_reference_solver(
    ratio: int, masses: list[tuple[int, int]]
) -> None:
    vehicle = copy.deepcopy(TAG)
    r = Fraction(ratio, 100)
    vehicle["load_sharing"] = [pair("drive", "tag", float(r), control="manual")]
    m = model(vehicle)
    units = [placed(mass * 100.0, slot * 100.0) for mass, slot in masses]
    carrier = m._configs[0][0]
    loads = m._lever(carrier, [u.centre_of_gravity()[0] for u in units], len(units))
    got = [load.const + sum(c * u.mass_high_kg for c, u in zip(load.coef, units, strict=True))
           for load in loads]  # fmt: skip
    xs = [Fraction(-100), Fraction(400), Fraction(530)]
    weight = sum(Fraction(mass * 100) for mass, _ in masses)
    moment = sum(Fraction(mass * 100) * (Fraction(slot * 100) + 50) for mass, slot in masses)
    expected = solve([[Fraction(1)] * 3, xs, [Fraction(0), 1 - r, -r]],
                     [weight, moment, Fraction(0)])  # fmt: skip
    for value, payload, tare in zip(got, expected, (4500, 3000, 2000), strict=True):
        assert value == pytest.approx(float(payload) + tare, abs=1e-6)


@pytest.mark.req("RE-04", "RE-01")
def test_the_engine_checks_a_tag_axle_raised_when_its_control_is_unknown() -> None:
    units = [placed(5000.0, 250.0), placed(5000.0, 350.0)]
    assert model(TAG).check(units) is not None
    manual = copy.deepcopy(TAG)
    manual["load_sharing"] = [pair("drive", "tag", 0.6, control="manual")]
    assert model(manual).check(units) is None


@pytest.mark.req("RE-04", "RG-01")
def test_the_engine_keeps_the_tandem_limit_of_a_close_pair() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["supports"][1] = axle("drive", 400, 13000, 2500, driven=True)
    vehicle["supports"][2] = axle("tag", 530, 13000, 2500)
    vehicle["load_sharing"] = [pair("drive", "tag", 0.5, control="manual")]
    assert model(vehicle).check([placed(7500.0, 350.0), placed(7500.0, 450.0)]) == "axle overload"
    assert model(vehicle).check([placed(5000.0, 350.0), placed(5000.0, 450.0)]) is None


@pytest.mark.req("RE-04")
def test_the_engine_refuses_a_lever_model_it_cannot_build() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["load_sharing"] = []
    with pytest.raises(NotComputableError):
        model(vehicle)


@pytest.mark.req("RE-04", "RE-01")
def test_an_engine_plan_on_a_tag_axle_truck_passes_the_validator() -> None:
    lines = [{"article": box((120, 80, 150), 900.0), "quantity": 1}
             for i in range(16)]  # fmt: skip
    plan = build(lines, TAG)
    assert plan.placements
    assert errors(plan) == []


def _plan(vehicle: dict[str, Any], masses: list[tuple[float, float]]) -> Any:
    from tlo_domain.load_list import LoadList
    from tlo_domain.plan import LoadPlan

    lines = [{"id": f"L{i}", "article": box((100, 100, 100), m)} for i, (m, _) in enumerate(masses)]
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": x, "y_cm": 72.5, "z_cm": 0}}
                  for i, (_, x) in enumerate(masses)]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines}),
        "placements": placements, "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


@pytest.mark.req("RE-04", "RE-01")
@settings(max_examples=80, deadline=None)
@given(control=st.sampled_from(["unknown", "automatic", "manual"]),
       low=st.integers(40, 70), width=st.integers(0, 20),
       masses=st.lists(st.tuples(st.integers(1, 60).map(lambda m: m * 100.0),
                                 st.integers(0, 6).map(lambda s: s * 100.0)),
                       min_size=1, max_size=5))  # fmt: skip
def test_the_engine_is_never_laxer_than_the_validator(
    control: str, low: int, width: int, masses: list[tuple[float, float]]
) -> None:
    from tlo_domain.plan import Severity
    from tlo_validator.axles import check_axles

    vehicle = copy.deepcopy(TAG)
    vehicle["load_sharing"] = [pair("drive", "tag", low / 100, (low + width) / 100, control)]
    accepted = model(vehicle).check([placed(m, x) for m, x in masses]) is None
    found = [v for v in check_axles(_plan(vehicle, masses), RULES)
             if v.severity is Severity.ERROR]  # fmt: skip
    if accepted:
        assert found == []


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
    "name": "Tractor", "tare_kg": 8400, "gross_vehicle_weight_kg": 26000,
    "gross_combination_weight_kg": 44000, "fifth_wheel_x_cm": 330,
    "fifth_wheel_max_load_kg": 15000,
    "supports": [axle("front", 0, 8000, 5000, steering=True),
                 axle("pusher", 300, 7500, 1360, liftable=True),
                 axle("drive", 430, 11500, 2040, driven=True)],
}  # fmt: skip


@pytest.mark.req("RE-04", "RE-01")
@settings(max_examples=80, deadline=None)
@given(control=st.sampled_from(["unknown", "automatic", "manual"]),
       low=st.integers(30, 50), width=st.integers(0, 15),
       masses=st.lists(st.tuples(st.integers(5, 60).map(lambda m: m * 100.0),
                                 st.integers(0, 12).map(lambda s: s * 100.0),
                                 st.sampled_from([None, 1, 2])),
                       min_size=1, max_size=6))  # fmt: skip
def test_the_engine_is_never_laxer_on_a_tractor_with_a_lift_axle(
    control: str, low: int, width: int, masses: list[tuple[float, float, int | None]]
) -> None:
    from tlo_domain.load_list import LoadList
    from tlo_domain.plan import LoadPlan, Severity
    from tlo_validator.axles import check_axles

    tractor = copy.deepcopy(TRACTOR)
    tractor["load_sharing"] = [pair("pusher", "drive", low / 100, (low + width) / 100, control)]
    units = []
    for mass, x, stop in masses:
        unit = placed(mass, x)
        units.append(Placed(unit.unit_id, unit.article, unit.rotation, unit.low, unit.size, stop,
                            unit.rank))  # fmt: skip
    accepted = model(TRAILER, tractor).check(units) is None
    lines = [{"id": f"L{i}", "article": box((100, 100, 100), m),
              "stop_id": f"S{stop if stop is not None else 9}"}
             for i, (m, _, stop) in enumerate(masses)]  # fmt: skip
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": x, "y_cm": 72.5, "z_cm": 0}}
                  for i, (_, x, _) in enumerate(masses)]  # fmt: skip
    stops = [{"id": f"S{s}", "sequence": s} for s in (1, 2, 9)]
    plan = LoadPlan.model_validate({
        "name": "p", "vehicle": TRAILER, "tractor": tractor,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines, "stops": stops}),
        "placements": placements, "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip
    found = [v for v in check_axles(plan, RULES) if v.severity is Severity.ERROR]
    if accepted:
        assert found == []
