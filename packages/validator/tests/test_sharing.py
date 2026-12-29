"""Tests for axle groups sharing a lever point (plan step P2.38, RE-04, ADR-0064).

The validator's loads are compared with an independent reference: the statics written as a
linear system (force balance, moment balance and one ratio equation per sharing pair) and
solved exactly with fractions by Gaussian elimination.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rules import load_default_rule_sets, strictest
from tlo_validator.axles import check_axles, load_states, loading_progress, support_loads
from tlo_validator.distribution import LoadDistribution

SETS = load_default_rule_sets()
RULES = strictest([SETS["EU-96-53"], SETS["TLO-DEFAULTS"]])


def axle(label: str, x: float, max_kg: float, tare: float, **extra: Any) -> dict[str, Any]:
    return {"label": label, "kind": "axle_group", "x_cm": x, "max_load_kg": max_kg,
            "tare_load_kg": tare, **extra}  # fmt: skip


def sharing(first: str, second: str, low: float, high: float | None = None,
            control: str = "unknown") -> dict[str, Any]:  # fmt: skip
    top = high if high is not None else low
    return {"supports": (first, second), "first_share_min": low, "first_share_max": top,
            "lift_control": control}  # fmt: skip


# A 6x2 rigid truck: steering front axle, drive axle and a liftable tag axle behind it.
TAG: dict[str, Any] = {
    "name": "Tag", "kind": "rigid_truck", "body_type": "box",
    "interior": {"length_cm": 750, "width_cm": 245, "height_cm": 260},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260}],
    "weights": {"gross_vehicle_weight_kg": 26000, "tare_kg": 9500, "payload_kg": 16500},
    "supports": [axle("front", -100, 8000, 4500, steering=True),
                 axle("drive", 400, 11500, 3000, driven=True),
                 axle("tag", 530, 7500, 2000, liftable=True)],
    "load_sharing": [sharing("drive", "tag", 0.6)],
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

# A 6x2 tractor with a liftable pusher axle ahead of the drive axle.
TRACTOR: dict[str, Any] = {
    "name": "Tractor", "tare_kg": 8400, "gross_vehicle_weight_kg": 26000,
    "gross_combination_weight_kg": 44000, "fifth_wheel_x_cm": 330,
    "fifth_wheel_max_load_kg": 15000,
    "supports": [axle("front", 0, 8000, 5000, steering=True),
                 axle("pusher", 300, 7500, 1360, liftable=True),
                 axle("drive", 430, 11500, 2040, driven=True)],
    "load_sharing": [sharing("pusher", "drive", 0.4)],
}  # fmt: skip


def box(mass: float) -> dict[str, Any]:
    return {"reference": "B", "designation": "Box", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": 100, "width_cm": 100,
                                              "height_cm": 100}},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


def plan(masses: list[tuple[float, float]], vehicle: dict[str, Any],
         tractor: dict[str, Any] | None = None) -> LoadPlan:  # fmt: skip
    """A plan with one 1 m box of each mass, its front face at x (cm)."""
    lines = [{"id": f"L{i}", "article": box(mass)} for i, (mass, _) in enumerate(masses)]
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": x, "y_cm": (i % 2) * 120.0, "z_cm": 0}}
                  for i, (_, x) in enumerate(masses)]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle, "tractor": tractor,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines}),
        "placements": placements, "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def errors(found: Any) -> list[str]:
    return [v.message for v in found if v.severity is Severity.ERROR]


# --- reference solver -----------------------------------------------------------------------


def solve(matrix: list[list[Fraction]], rhs: list[Fraction]) -> list[Fraction]:
    """Exact Gaussian elimination with partial pivoting on fractions."""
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


def reference(xs: list[Fraction], pairs: list[tuple[int, Fraction]],
              masses: list[tuple[Fraction, Fraction]]) -> list[Fraction]:  # fmt: skip
    """Support loads from the payload alone: balance of forces, of moments, and the ratios.

    ``pairs`` holds ``(i, r)``: support i carries r of what supports i and i + 1 carry together.
    """
    n = len(xs)
    weight = sum(m for m, _ in masses)
    moment = sum(m * x for m, x in masses)
    matrix = [[Fraction(1)] * n, list(xs)]
    rhs = [weight, moment]
    for i, r in pairs:
        row = [Fraction(0)] * n
        row[i], row[i + 1] = 1 - r, -r
        matrix.append(row)
        rhs.append(Fraction(0))
    return solve(matrix, rhs)


LAYOUTS = {
    # Labels, positions (cm), sharing pairs (first index): front pair, rear pair, both.
    "rear pair": (["a", "b", "c"], [-100, 380, 510], [1]),
    "front pair": (["a", "b", "c"], [-120, 80, 520], [0]),
    "two pairs": (["a", "b", "c", "d"], [-150, 50, 400, 535], [0, 2]),
}


@st.composite
def shared_cases(draw: st.DrawFn) -> tuple[str, list[Fraction], list[tuple[float, float]]]:
    layout = draw(st.sampled_from(sorted(LAYOUTS)))
    ratios = [Fraction(draw(st.integers(15, 85)), 100) for _ in LAYOUTS[layout][2]]
    masses = draw(st.lists(st.tuples(st.integers(1, 40).map(lambda m: m * 25.0),
                                     st.integers(0, 6).map(lambda s: s * 100.0)),
                           min_size=1, max_size=6))  # fmt: skip
    return layout, ratios, masses


def shared_vehicle(layout: str, ratios: list[Fraction]) -> dict[str, Any]:
    labels, xs, firsts = LAYOUTS[layout]
    tares = [1000.0] + [400.0] * (len(xs) - 1)
    last = len(xs) - 1
    supports = [
        axle(label, x, 40000, tare, steering=i == 0, driven=i == last)
        for i, (label, x, tare) in enumerate(zip(labels, xs, tares, strict=True))
    ]
    pairs = [sharing(labels[i], labels[i + 1], float(r)) for i, r in zip(firsts, ratios,
                                                                         strict=True)]  # fmt: skip
    # A light vehicle (3.5 t class) has no legal axle limits: the statics alone are compared.
    return {"name": "V", "kind": "rigid_truck", "body_type": "box",
            "interior": {"length_cm": 700, "width_cm": 245, "height_cm": 250},
            "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 250}],
            "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": sum(tares),
                        "payload_kg": 1000},
            "supports": supports, "load_sharing": pairs}  # fmt: skip


@pytest.mark.req("RE-04", "RE-02")
@settings(max_examples=150, deadline=None)
@given(case=shared_cases())
def test_the_support_loads_match_an_exact_reference_solver(
    case: tuple[str, list[Fraction], list[tuple[float, float]]],
) -> None:
    layout, ratios, masses = case
    vehicle = shared_vehicle(layout, ratios)
    labels, xs, firsts = LAYOUTS[layout]
    state = load_states(plan(masses, vehicle))[0]
    # Each 1 m box acts at its centre, 50 cm behind its front face.
    expected = reference([Fraction(x) for x in xs], list(zip(firsts, ratios, strict=True)),
                         [(Fraction(m), Fraction(x) + 50) for m, x in masses])  # fmt: skip
    tares = {s["label"]: s["tare_load_kg"] for s in vehicle["supports"]}
    got = dict(state.support_loads_kg)
    for label, load in zip(labels, expected, strict=True):
        assert got[f"vehicle {label}"] == pytest.approx(float(load) + tares[label], abs=1e-6)
    # Equilibrium: the supports carry the tare and the payload, nothing more, nothing less.
    total = sum(m for m, _ in masses) + vehicle["weights"]["tare_kg"]
    assert sum(got.values()) == pytest.approx(total, abs=1e-6)


@pytest.mark.req("RE-04")
@settings(max_examples=60, deadline=None)
@given(ratio=st.integers(15, 85), x=st.integers(0, 6), mass=st.integers(1, 40))
def test_a_pair_carries_what_one_support_at_its_resultant_would(ratio: int, x: int, mass: int
                                                                ) -> None:  # fmt: skip
    r = ratio / 100
    vehicle = shared_vehicle("rear pair", [Fraction(ratio, 100)])
    lever_x = r * 380 + (1 - r) * 510
    plain = copy.deepcopy(vehicle)
    plain["supports"] = [plain["supports"][0], axle("p", lever_x, 40000, 800.0, driven=True)]
    plain["load_sharing"] = []
    load = [(mass * 25.0, x * 100.0)]
    shared = dict(load_states(plan(load, vehicle))[0].support_loads_kg)
    single = dict(load_states(plan(load, plain))[0].support_loads_kg)
    assert shared["vehicle b"] + shared["vehicle c"] == pytest.approx(single["vehicle p"])
    assert shared["vehicle a"] == pytest.approx(single["vehicle a"])
    assert shared["vehicle b"] - 400 == pytest.approx(r * (single["vehicle p"] - 800))


# --- configurations -------------------------------------------------------------------------


@pytest.mark.req("RE-04", "RE-01")
def test_a_liftable_tag_axle_of_unknown_control_is_checked_raised_too() -> None:
    load = [(5000.0, 250.0), (5000.0, 350.0)]
    found = errors(check_axles(plan(load, TAG), RULES))
    # Lowered both axles cope; raised, the drive axle carries the pair alone, and the truck
    # counts two axles on the road: the 18 t limit of a two-axle rigid applies.
    assert any("(tag raised)" in m and "drive carries up to" in m for m in found)
    assert any("(tag raised)" in m and "max_rigid_2_axles_kg" in m for m in found)
    assert not any("drive 60% / tag 40%" in m for m in found)


@pytest.mark.req("RE-04")
def test_a_lift_axle_with_known_control_is_checked_lowered_with_a_note() -> None:
    load = [(5000.0, 250.0), (5000.0, 350.0)]
    for control, note in (("manual", "keep it lowered"), ("automatic", "automatic control")):
        vehicle = copy.deepcopy(TAG)
        vehicle["load_sharing"] = [sharing("drive", "tag", 0.6, control=control)]
        found = check_axles(plan(load, vehicle), RULES)
        assert errors(found) == []
        assert any(note in v.message and v.severity is Severity.WARNING for v in found)


@pytest.mark.req("RE-04")
def test_a_sharing_band_is_checked_at_both_ends() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["supports"][2] = axle("tag", 530, 4700, 2000)
    load = [(5000.0, 250.0), (5000.0, 350.0)]
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.7)]
    assert errors(check_axles(plan(load, vehicle), RULES)) == []
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.5, 0.7)]
    found = errors(check_axles(plan(load, vehicle), RULES))
    assert found
    assert all("drive 50% / tag 50%" in m for m in found)


@pytest.mark.req("RE-04", "RG-01")
def test_two_single_axles_close_together_keep_the_tandem_limit() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["supports"][1] = axle("drive", 400, 13000, 2500, driven=True)
    vehicle["supports"][2] = axle("tag", 530, 13000, 2500)
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.5, control="manual")]
    vehicle["weights"] = {"gross_vehicle_weight_kg": 26000, "tare_kg": 9500, "payload_kg": 16500}
    # 130 cm apart: a motor-vehicle tandem of 18 t; each axle alone stays below its limits.
    found = errors(check_axles(plan([(7500.0, 350.0), (7500.0, 450.0)], vehicle), RULES))
    assert any("drive and tag carry up to" in m and "max_motor_tandem_spacing_130_180_kg" in m
               for m in found)  # fmt: skip
    assert not any("drive carries up to" in m or "tag carries up to" in m for m in found)


@pytest.mark.req("RE-04")
def test_a_tractor_with_a_pusher_axle_carries_the_kingpin_on_three_axles() -> None:
    load = [(2000.0, 300.0 + 100.0 * i) for i in range(8)]
    found = check_axles(plan(load, TRAILER, TRACTOR), RULES)
    assert not any("cannot be checked" in v.message for v in found)
    loads = {(s.tractor, s.label): s.load_kg for s in support_loads(plan(load, TRAILER, TRACTOR),
                                                                    RULES)}  # fmt: skip
    assert {label for tractor, label in loads if tractor} == {"front", "pusher", "drive"}
    # Raised, the drive axle carries the whole rear point: its highest load is that one.
    states = dict(load_states(plan(load, TRAILER, TRACTOR))[0].support_loads_kg)
    assert loads[(True, "drive")] > states["tractor drive"]


@pytest.mark.req("RE-04")
def test_sharing_without_every_tare_is_refused_at_the_boundary() -> None:
    vehicle = copy.deepcopy(TAG)
    del vehicle["supports"][0]["tare_load_kg"]
    with pytest.raises(ValidationError, match="front has none"):
        plan([(1000.0, 300.0)], vehicle)


@pytest.mark.req("RE-04", "SI-05")
def test_the_loading_steps_show_the_worst_configuration() -> None:
    load = [(5000.0, 250.0), (5000.0, 350.0)]
    full = plan(load, TAG)
    last = loading_progress(full, RULES)[-1]
    expected = {(s.tractor, s.label): s.load_kg for s in support_loads(full, RULES)}
    assert {(s.tractor, s.label): s.load_kg for s in last.supports} == pytest.approx(expected)
    # The tag axle, raised, carries nothing: that is no lift-off.
    assert not any("lifts off" in m for m in errors(check_axles(full, RULES)))


@pytest.mark.req("RE-04", "DO-02")
def test_the_load_distribution_plan_holds_in_every_configuration() -> None:
    curve = LoadDistribution(_validated(TAG), None, RULES)
    assert not curve.admits(300.0, 10000.0)
    vehicle = copy.deepcopy(TAG)
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.6, control="manual")]
    assert LoadDistribution(_validated(vehicle), None, RULES).admits(300.0, 10000.0)


def _validated(data: dict[str, Any]) -> Any:
    from tlo_domain.vehicle import Vehicle

    return Vehicle.model_validate(data)


@pytest.mark.req("RE-04")
def test_codes_stay_the_axle_codes() -> None:
    found = check_axles(plan([(5000.0, 250.0), (5000.0, 350.0)], TAG), RULES)
    assert {v.code for v in found if v.severity is Severity.ERROR} <= {
        ViolationCode.AXLE_OVERLOAD,
        ViolationCode.AXLE_UNDERLOAD,
        ViolationCode.PAYLOAD,
    }


@pytest.mark.req("RE-04", "RE-01")
def test_an_automatic_tag_axle_is_checked_raised_after_a_stop() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.6, control="automatic")]
    # Heavy unit at the rear end stays on board; the front units leave at stop 1. Raised, the
    # tag no longer carries it and the rear point moves forward: the steering axle unloads.
    lines = [
        {"id": "L0", "article": box(6000.0), "stop_id": "S2"},
        {"id": "L1", "article": box(1500.0), "stop_id": "S1"},
    ]
    placements = [{"unit_id": "L0/1", "loading_rank": 1, "rotation": "+L+W+H",
                   "position": {"x_cm": 650, "y_cm": 0, "z_cm": 0}},
                  {"unit_id": "L1/1", "loading_rank": 2, "rotation": "+L+W+H",
                   "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0}}]  # fmt: skip
    stops = [{"id": "S1", "sequence": 1}, {"id": "S2", "sequence": 2}]
    found = check_axles(LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines, "stops": stops}),
        "placements": placements, "provenance": {"engine_version": "0.1.0", "seed": 1},
    }), RULES)  # fmt: skip
    assert any("(tag raised)" in m and "steering" in m for m in errors(found))
    # Lowered beside a raised group, the drive axle's overload is left to the control.
    assert not any("(tag raised)" in m and "drive carries up to" in m for m in errors(found))


@pytest.mark.req("RE-04", "FL-03")
def test_a_self_steering_tag_axle_does_not_count_for_the_steering_share() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["supports"][2]["steering"] = True
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.6, control="manual")]
    plain = copy.deepcopy(vehicle)
    plain["supports"][2]["steering"] = False
    load = [(6000.0, 650.0)]
    steer = [m for m in errors(check_axles(plan(load, vehicle), RULES)) if "steering" in m]
    assert steer == [m for m in errors(check_axles(plan(load, plain), RULES)) if "steering" in m]
    assert steer


@pytest.mark.req("RE-04", "RG-03")
def test_tares_that_contradict_the_declared_ratio_are_flagged() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["supports"][1]["tare_load_kg"] = 4500
    vehicle["supports"][2]["tare_load_kg"] = 500
    found = check_axles(plan([(1000.0, 300.0)], vehicle), RULES)
    assert any(v.code is ViolationCode.ESTIMATED_DATA and "split 90% / 10%" in v.message
               for v in found)  # fmt: skip
    assert not any("split" in v.message for v in check_axles(plan([(1000.0, 300.0)], TAG), RULES))


@pytest.mark.req("RE-04")
@settings(max_examples=60, deadline=None)
@given(low=st.integers(20, 50), width=st.integers(0, 30), inner=st.integers(0, 100),
       masses=st.lists(st.tuples(st.integers(1, 40).map(lambda m: m * 100.0),
                                 st.integers(0, 6).map(lambda s: s * 100.0)),
                       min_size=1, max_size=4))  # fmt: skip
def test_a_band_finds_every_error_of_a_ratio_inside_it(
    low: int, width: int, inner: int, masses: list[tuple[float, float]]
) -> None:
    high = low + width
    ratio = (low + width * inner / 100) / 100
    band, single = copy.deepcopy(TAG), copy.deepcopy(TAG)
    band["load_sharing"] = [sharing("drive", "tag", low / 100, high / 100, control="manual")]
    single["load_sharing"] = [sharing("drive", "tag", ratio, control="manual")]
    codes_band = {v.code for v in check_axles(plan(masses, band), RULES)
                  if v.severity is Severity.ERROR}  # fmt: skip
    codes_single = {v.code for v in check_axles(plan(masses, single), RULES)
                    if v.severity is Severity.ERROR}  # fmt: skip
    assert codes_single <= codes_band


@pytest.mark.req("RE-04", "RE-02")
def test_the_figures_leave_the_overload_beside_an_automatic_lift_to_its_control() -> None:
    vehicle = copy.deepcopy(TAG)
    vehicle["load_sharing"] = [sharing("drive", "tag", 0.6, control="automatic")]
    full = plan([(5000.0, 250.0), (5000.0, 350.0)], vehicle)
    overload = any(v.code is ViolationCode.AXLE_OVERLOAD and v.severity is Severity.ERROR
                   for v in check_axles(full, RULES))  # fmt: skip
    figures = support_loads(full, RULES)
    above = any(s.limit_kg is not None and s.load_kg > s.limit_kg for s in figures)
    assert above == overload
    assert not overload
    steps = loading_progress(full, RULES)[-1].supports
    assert {s.label: s.load_kg for s in steps} == pytest.approx({s.label: s.load_kg
                                                                 for s in figures})  # fmt: skip


@pytest.mark.req("RE-04")
@settings(max_examples=60, deadline=None)
@given(masses=st.lists(st.tuples(st.integers(1, 40).map(lambda m: m * 100.0),
                                 st.integers(0, 6).map(lambda s: s * 100.0)),
                       min_size=1, max_size=4))  # fmt: skip
def test_a_raised_configuration_equals_a_two_axle_truck_carrying_the_raised_tare(
    masses: list[tuple[float, float]],
) -> None:
    # Independent reference: the tag raised is a plain two-axle truck whose tag weight is a
    # fixed mass at the tag's position (an operating mass of exactly that weight).
    raised = copy.deepcopy(TAG)
    raised["supports"][1]["max_load_kg"] = 40000
    raised["weights"]["gross_vehicle_weight_kg"] = 3500  # no legal limits: loads only
    raised["weights"]["tare_kg"] = 1900  # the support tares below, divided by five
    raised["weights"]["payload_kg"] = 1600
    for support in raised["supports"]:
        support["max_load_kg"] = 40000
        support["tare_load_kg"] = support["tare_load_kg"] / 5
    two = copy.deepcopy(raised)
    tag = two["supports"].pop()
    two["load_sharing"] = []
    weight = tag["tare_load_kg"]
    two["weights"]["tare_kg"] = 1900 - weight
    two["operating_masses"] = [{"label": "tag", "mass_min_kg": weight, "mass_max_kg": weight,
                                "x_cm": tag["x_cm"]}]  # fmt: skip
    shared = {(s.tractor, s.label): s.load_kg for s in support_loads(plan(masses, raised), RULES)}
    plain = {(s.tractor, s.label): s.load_kg for s in support_loads(plan(masses, two), RULES)}
    # The highest load over the configurations is at least the raised one, and the raised
    # drive axle carries the whole rear point; the front axle's is the larger of both states.
    assert shared[(False, "drive")] >= plain[(False, "drive")] - 1e-6
    assert shared[(False, "front")] >= plain[(False, "front")] - 1e-6
    lowered = dict(load_states(plan(masses, raised))[0].support_loads_kg)
    assert max(lowered["vehicle drive"], plain[(False, "drive")]) == pytest.approx(
        shared[(False, "drive")]
    )
    assert max(lowered["vehicle front"], plain[(False, "front")]) == pytest.approx(
        shared[(False, "front")]
    )
