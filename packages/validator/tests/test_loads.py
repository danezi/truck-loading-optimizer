"""Tests for tlo_validator.loads (plan step P1.12, ADR-0014).

Acceptance criteria: the total load reaching the floor equals the total weight (property
test); a carton loaded above its admissible load is reported with its requirement ID.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rules import load_default_rule_sets
from tlo_validator.loads import STANDARD_GRAVITY_M_S2 as G
from tlo_validator.loads import check_loads, load_capacities, propagate_loads
from tlo_validator.stacking import check_stacking
from tlo_validator.strength import admissible_load, mckee_bct_n

RULES = load_default_rule_sets()["TLO-DEFAULTS"]
COMPAT = load_default_compatibility()
_DYNAMIC = RULES.accelerations.vertical_dynamic_factor
assert _DYNAMIC is not None
F_DYN = _DYNAMIC.value

CONTAINER = {"name": "C", "kind": "container", "body_type": "container",
             "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
             "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
             "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900,
                         "payload_kg": 26100}}  # fmt: skip
VAN = {"name": "Van", "kind": "van", "body_type": "box",
       "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
       "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
       "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
       "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                     "steering": True, "driven": True},
                    {"label": "r", "kind": "axle_group", "x_cm": 250,
                     "max_load_kg": 2300}]}  # fmt: skip


def box(size: tuple[float, float, float], mass: float = 10, packaging: Any = "none",
        **extra: Any) -> dict[str, Any]:  # fmt: skip
    length, width, height = size
    data: dict[str, Any] = {
        "reference": "B", "designation": "Box", "gross_mass_kg": mass,
        "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                          "height_cm": height}},
        "packaging": packaging if isinstance(packaging, dict) else {"type": packaging},
        "contents": {"fragility": "low", "categories": ["general"]},
    }  # fmt: skip
    data.update(extra)
    return data


def carton(size: tuple[float, float, float] = (40, 40, 40), mass: float = 5, **packaging: Any
           ) -> dict[str, Any]:  # fmt: skip
    return box(size, mass, packaging={"type": "single_wall_carton", **packaging})


def crate(size: tuple[float, float, float], mass: float) -> dict[str, Any]:
    return box(size, mass, "wooden_crate")


def pallet(size: tuple[float, float, float], mass: float = 300) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "P", "designation": "Pallet", "gross_mass_kg": mass,
            "shape": {"kind": "pallet", "pallet_type": "eur",
                      "size": {"length_cm": length, "width_cm": width, "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]},
            "stacking": {"max_levels": 3}}  # fmt: skip


def plan(units: list[dict[str, Any]], vehicle: dict[str, Any] | None = None) -> LoadPlan:
    lines, placements = [], []
    for i, unit in enumerate(units):
        lines.append({"id": f"L{i}", "article": unit["article"]})
        x, y, z = unit["position"]
        placements.append({"unit_id": f"L{i}/1", "loading_rank": unit.get("rank", i + 1),
                           "rotation": unit.get("rotation", "+L+W+H"),
                           "position": {"x_cm": x, "y_cm": y, "z_cm": z}})  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle or CONTAINER,
        "load_list": {"name": "l", "lines": lines}, "placements": placements,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def check(units: list[dict[str, Any]], rules: Any = RULES, vehicle: Any = None) -> Any:
    return check_loads(plan(units, vehicle), rules, COMPAT)


def codes(found: Any) -> list[ViolationCode]:
    return [v.code for v in found]


def crush_message(found: Any, unit: str = "L0/1") -> str:
    """The message of the crush error of one unit, whatever the order of the results."""
    return str(next(v.message for v in found
                    if v.code is ViolationCode.CRUSH and v.unit_ids == (unit,)))  # fmt: skip


def shaped(kind: str, size: tuple[float, float, float], mass: float) -> dict[str, Any]:
    length, width, height = size
    return {"reference": kind, "designation": kind, "gross_mass_kg": mass,
            "shape": {"kind": kind, "size": {"length_cm": length, "width_cm": width,
                                             "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


# --- EM-03: propagation ---------------------------------------------------------------------


@st.composite
def stacks(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Layers of 100 cm boxes, each upper layer shifted but always resting on the one below."""
    count = draw(st.integers(min_value=1, max_value=5))
    units = [{"position": (i * 100, 0, 0),
              "article": box((100, 100, 50), draw(st.integers(1, 500)))}
             for i in range(count)]  # fmt: skip
    start = 0
    for layer in range(1, draw(st.integers(min_value=1, max_value=4))):
        width = count - layer
        if width < 1:
            break
        start += draw(st.integers(min_value=0, max_value=100))  # within the layer below
        units += [{"position": (start + j * 100, 0, layer * 50),
                   "article": box((100, 100, 50), draw(st.integers(1, 500)))}
                  for j in range(width)]  # fmt: skip
    return units


@pytest.mark.req("EM-03")
@given(units=stacks(), seed=st.randoms(use_true_random=False))
def test_the_load_reaching_the_floor_equals_the_total_weight(units: Any, seed: Any) -> None:
    distribution = propagate_loads(plan(units))
    total = sum(u["article"]["gross_mass_kg"] for u in units) * G
    assert distribution.total_n == pytest.approx(total, rel=1e-12)
    assert distribution.unsupported_n == 0
    assert distribution.floor_n == pytest.approx(total, rel=1e-9)
    for upper in {s[0] for s in distribution.shares}:
        sent = sum(s[2] for s in distribution.shares if s[0] == upper)
        index = int(upper[1:].split("/")[0])
        own = units[index]["article"]["gross_mass_kg"] * G
        assert sent == pytest.approx(distribution.on_top_n[upper] + own, rel=1e-9)
    assert all(s[2] > 0 for s in distribution.shares)
    # Order independence: the same placements listed in another order give identical results.
    placements = list(plan(units).placements)
    seed.shuffle(placements)
    other = plan(units).model_copy(update={"placements": tuple(placements)})
    assert propagate_loads(other) == distribution


@st.composite
def mixed(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Boxes, standing and lying drums dropped on a 10 cm grid onto what lies below; some float."""
    units: list[dict[str, Any]] = []
    tops: list[tuple[float, float, float, float, float]] = []  # x0, x1, y0, y1, top z
    for _ in range(draw(st.integers(min_value=1, max_value=12))):
        kind = draw(st.sampled_from(["box", "standing", "lying"]))
        x, y = draw(st.integers(0, 30)) * 10, draw(st.integers(0, 15)) * 10
        mass = draw(st.integers(1, 300))
        if kind == "box":
            size = (draw(st.integers(2, 12)) * 10, draw(st.integers(2, 8)) * 10, 40)
            article = box(size, mass)
        else:
            diameter = draw(st.integers(3, 6)) * 10
            size = (diameter, diameter, 60) if kind == "standing" else (60, diameter, diameter)
            article = {"reference": "D", "designation": "Drum", "gross_mass_kg": mass,
                       "shape": {"kind": "cylinder", "diameter_cm": diameter, "length_cm": 60,
                                 "axis": "vertical" if kind == "standing" else "longitudinal"},
                       "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
        x1, y1 = x + size[0], y + size[1]
        z = max((t[4] for t in tops if t[0] < x1 and x < t[1] and t[2] < y1 and y < t[3]),
                default=0.0)  # fmt: skip
        if draw(st.booleans()) and draw(st.booleans()):
            z += 30  # floating
        units.append({"position": (x, y, z), "article": article})
        tops.append((x, x1, y, y1, z + size[2]))
    return units


@pytest.mark.req("EM-03")
@given(units=mixed())
def test_no_load_is_lost_with_mixed_shapes_and_floating_units(units: Any) -> None:
    distribution = propagate_loads(plan(units))
    total = sum(u["article"]["gross_mass_kg"] for u in units) * G
    assert distribution.floor_n + distribution.unsupported_n == pytest.approx(total, rel=1e-9)
    assert all(load >= 0 for load in distribution.on_top_n.values())
    for upper in {s[0] for s in distribution.shares}:
        sent = sum(s[2] for s in distribution.shares if s[0] == upper)
        own = units[int(upper[1:].split("/")[0])]["article"]["gross_mass_kg"] * G
        assert sent == pytest.approx(distribution.on_top_n[upper] + own, rel=1e-9)


@pytest.mark.req("EM-03")
def test_a_column_passes_the_weight_of_everything_above() -> None:
    units = [{"position": (0, 0, 40 * k), "article": carton(mass=7)} for k in range(5)]
    on_top = propagate_loads(plan(units)).on_top_n
    for k in range(5):
        assert on_top[f"L{k}/1"] == pytest.approx((4 - k) * 7 * G)


@pytest.mark.req("EM-03")
@pytest.mark.parametrize(("split", "expected"), [(50, 0.5), (70, 0.7)])
def test_a_straddling_unit_splits_by_contact_area(split: int, expected: float) -> None:
    units = [{"position": (0, 0, 0), "article": box((split, 100, 50))},
             {"position": (split, 0, 0), "article": box((100 - split, 100, 50))},
             {"position": (0, 0, 50), "article": box((100, 100, 50), 20)}]  # fmt: skip
    on_top = propagate_loads(plan(units)).on_top_n
    assert on_top["L0/1"] == pytest.approx(20 * G * expected)
    assert on_top["L1/1"] == pytest.approx(20 * G * (1 - expected))


@pytest.mark.req("EM-03")
def test_a_pallet_passes_its_load_through_its_base() -> None:
    # Goods 140 cm long over x 0-140 on a 120 cm base centred at x 10-130. Boxes below at
    # x 0-40 and 40-140: the base gives 30/90 cm of contact (25/75 %); the footprint would
    # give 40/100 (about 29/71 %).
    units = [{"position": (0, 0, 0), "article": box((40, 80, 50))},
             {"position": (40, 0, 0), "article": box((100, 80, 50))},
             {"position": (0, 0, 50), "article": pallet((140, 80, 100), 200)}]  # fmt: skip
    on_top = propagate_loads(plan(units)).on_top_n
    assert on_top["L0/1"] == pytest.approx(200 * G * 0.25)
    assert on_top["L1/1"] == pytest.approx(200 * G * 0.75)


@pytest.mark.req("EM-03")
def test_a_lying_cylinder_loads_the_unit_under_its_line() -> None:
    drum = {"reference": "D", "designation": "Coil", "gross_mass_kg": 80,
            "shape": {"kind": "cylinder", "diameter_cm": 50, "length_cm": 100,
                      "axis": "longitudinal"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    units = [
        {"position": (0, 0, 0), "article": box((100, 40, 50))},
        {"position": (0, 40, 0), "article": box((100, 40, 50))},
        {"position": (0, 0, 50), "article": drum},
    ]  # line at y = 25, on the first box
    on_top = propagate_loads(plan(units)).on_top_n
    assert on_top["L0/1"] == pytest.approx(80 * G)
    assert on_top["L1/1"] == 0


@pytest.mark.req("EM-03")
def test_a_floating_unit_is_unsupported_load() -> None:
    units = [
        {"position": (0, 0, 0), "article": box((50, 50, 50))},
        {"position": (200, 0, 100), "article": box((50, 50, 50), 30)},
    ]
    distribution = propagate_loads(plan(units))
    assert distribution.unsupported_n == pytest.approx(30 * G)
    assert distribution.floor_n + distribution.unsupported_n == pytest.approx(distribution.total_n)


@pytest.mark.req("EM-03")
def test_a_single_unit_on_the_floor_carries_nothing() -> None:
    units = [{"position": (0, 0, 0), "article": carton(mass=12)}]
    distribution = propagate_loads(plan(units))
    assert distribution.floor_n == pytest.approx(12 * G)
    assert distribution.on_top_n == {"L0/1": 0.0}
    assert check(units) == ()


@pytest.mark.req("EM-03")
@given(extra=st.integers(min_value=1, max_value=500))
def test_more_mass_above_never_lowers_a_load(extra: int) -> None:
    units = [
        {"position": (0, 0, 0), "article": box((100, 100, 50))},
        {"position": (30, 0, 50), "article": box((100, 100, 50), 20)},
    ]
    before = propagate_loads(plan(units)).on_top_n
    heavier = [units[0], {**units[1], "article": box((100, 100, 50), 20 + extra)}]
    more = [*units, {"position": (30, 0, 100), "article": box((100, 100, 50), extra)}]
    for variant in (heavier, more):
        after = propagate_loads(plan(variant)).on_top_n
        assert all(after[k] >= before[k] for k in before)


# --- Crush check ------------------------------------------------------------------------------


def _dry_admissible(article: dict[str, Any]) -> float:
    unit = plan([{"position": (0, 0, 0), "article": article}]).unit("L0/1").article
    strength = admissible_load(unit, RULES, placed_base_cm=(40, 40), upright=True, humid=False,
                               overhang=False, misaligned=False)  # fmt: skip
    assert strength is not None
    return strength.admissible_n


@pytest.mark.req("EM-01", "EM-03", "EM-05")
def test_an_overloaded_carton_is_reported_with_its_requirements() -> None:
    found = check([{"position": (0, 0, 0), "article": carton()},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 300)}],
                  vehicle=VAN)  # fmt: skip
    crush = [v for v in found if v.code is ViolationCode.CRUSH]
    assert len(crush) == 1
    assert crush[0].unit_ids == ("L0/1",)
    assert crush[0].severity is Severity.ERROR
    assert {"EM-01", "EM-03"} <= set(crush[0].requirement_ids)
    assert crush[0].measured == pytest.approx(300 * G * F_DYN)
    assert "ect:default" in crush[0].message


@pytest.mark.req("EM-03", "EM-05")
@pytest.mark.parametrize(("scale", "reported"), [(1 - 1e-6, False), (1 + 1e-6, True)])
def test_the_dynamic_factor_is_applied_once_at_the_limit(scale: float, reported: bool) -> None:
    admissible = _dry_admissible(carton(bct_n=2000))
    mass = admissible / (F_DYN * G) * scale
    found = check([{"position": (0, 0, 0), "article": carton(bct_n=2000)},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), mass)}],
                  vehicle=VAN)  # fmt: skip
    assert (ViolationCode.CRUSH in codes(found)) is reported


@pytest.mark.req("EM-02")
@pytest.mark.parametrize("body", ["container", "curtainsider", "flatbed", "reefer", "dry_cold"])
def test_humid_bodies_use_the_reefer_factor(body: str) -> None:
    vehicle = dict(VAN)
    if body == "container":
        vehicle = CONTAINER
    elif body == "dry_cold":
        vehicle = {**VAN, "body_temperature_min_c": 2, "body_temperature_max_c": 8}
    else:
        vehicle = {**VAN, "body_type": body}
    found = check([{"position": (0, 0, 0), "article": carton(bct_n=2000)},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}],
                  vehicle=vehicle)  # fmt: skip
    assert "k_humidity 0.45," in crush_message(found)


@pytest.mark.req("EM-02")
def test_a_dry_box_body_uses_the_dry_factor() -> None:
    found = check([{"position": (0, 0, 0), "article": carton(bct_n=2000)},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}],
                  vehicle=VAN)  # fmt: skip
    assert "k_humidity 0.8," in crush_message(found)


@pytest.mark.req("EM-04")
@pytest.mark.parametrize(
    ("upper", "penalised"),
    [
        ([{"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}], False),
        ([{"position": (0, 0, 40), "article": crate((20, 40, 40), 250)},
          {"position": (20, 0, 40), "article": crate((20, 40, 40), 250)}], True),
        ([{"position": (0, 0, 40), "article": crate((30, 40, 40), 500)}], True),
        ([{"position": (0, 0, 40), "article": pallet((120, 80, 100), 500)}], True),
    ],
)  # fmt: skip
def test_a_misaligned_load_applies_the_stacking_factor(
    upper: list[dict[str, Any]], penalised: bool
) -> None:
    size = (120, 80, 40) if upper[0]["article"]["shape"]["kind"] == "pallet" else (40, 40, 40)
    found = check(
        [{"position": (0, 0, 0), "article": carton(size, bct_n=2000)}, *upper], vehicle=VAN
    )
    assert ("k_stacking" in crush_message(found)) is penalised


@pytest.mark.req("EM-04")
def test_a_carton_on_flush_rigid_tops_is_not_misaligned_but_one_on_pallets_is() -> None:
    def straddle(support: Any) -> str:
        found = check([{"position": (0, 0, 0), "article": support((120, 80, 100))},
                       {"position": (120, 0, 0), "article": support((120, 80, 100))},
                       {"position": (0, 0, 100), "article": carton((240, 80, 40), bct_n=2000)},
                       {"position": (0, 0, 140), "article": crate((240, 80, 40), 500)}],
                      vehicle=VAN)  # fmt: skip
        return next(v.message for v in found if v.code is ViolationCode.CRUSH and
                    v.unit_ids == ("L2/1",))  # fmt: skip

    assert "k_stacking" not in straddle(lambda size: box(size, 5, "plastic_container"))
    assert "k_stacking" in straddle(lambda size: pallet(size, 5))


@pytest.mark.req("EM-04")
def test_an_overhanging_carton_applies_the_overhang_factor() -> None:
    found = check([{"position": (0, 0, 0), "article": crate((40, 40, 40), 5)},
                   {"position": (0.1, 0, 40), "article": carton(bct_n=2000)},
                   {"position": (0.1, 0, 80), "article": crate((40, 40, 40), 500)}],
                  vehicle=VAN)  # fmt: skip
    assert "k_overhang" in crush_message(found, "L1/1")


@pytest.mark.req("EM-01")
def test_an_upside_down_carton_is_as_strong_as_upright() -> None:
    def message(rotation: str) -> str:
        found = check([{"position": (0, 0, 0), "article": carton(bct_n=2000),
                        "rotation": rotation},
                       {"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}],
                      vehicle=VAN)  # fmt: skip
        return crush_message(found)

    assert message("+L+W+H") == message("-L+W-H")


# --- Stacking limits on mass (MA-05, DM-03) -------------------------------------------------


@pytest.mark.req("MA-05", "DM-03", "EM-05")
def test_a_level_only_declaration_still_bounds_the_mass_on_top() -> None:
    # A pallet declared for 3 levels may carry 2 x its own low mass; a 1000 kg crate is above.
    found = check([{"position": (0, 0, 0), "article": pallet((120, 80, 100), 300)},
                   {"position": (0, 0, 100), "article": crate((120, 80, 100), 1000)}])  # fmt: skip
    assert codes(found) == [ViolationCode.LOAD_ON_TOP]
    assert found[0].limit == pytest.approx(600 * G)
    assert set(found[0].requirement_ids) >= {"MA-05", "DM-03", "EM-03", "EM-05"}


@pytest.mark.req("MA-05", "EM-05")
@pytest.mark.parametrize(("scale", "reported"), [(1 - 1e-6, False), (1 + 1e-6, True)])
def test_a_declared_mass_limit_includes_the_dynamic_factor(scale: float, reported: bool) -> None:
    limited = box((40, 40, 40), 10, "wooden_crate", stacking={"max_load_on_top_kg": 100})
    mass = 100 / F_DYN * scale
    found = check([{"position": (0, 0, 0), "article": limited},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), mass)}])  # fmt: skip
    assert (ViolationCode.LOAD_ON_TOP in codes(found)) is reported


@pytest.mark.req("MA-05")
def test_nothing_on_top_is_left_to_the_stacking_check() -> None:
    fragile = box((40, 40, 40), 10, stacking={"nothing_on_top": True})
    found = check([{"position": (0, 0, 0), "article": fragile},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}])  # fmt: skip
    assert found == ()


# --- Gaps and warnings ----------------------------------------------------------------------


@pytest.mark.req("EM-02", "DM-03")
def test_a_rule_set_gap_is_reported_not_raised() -> None:
    rules = RULES.model_copy(
        update={"packaging": RULES.packaging.model_copy(update={"k_duration": None})}
    )
    found = check([{"position": (0, 0, 0), "article": carton()},
                   {"position": (0, 0, 40), "article": carton()}], rules)  # fmt: skip
    assert codes(found) == [ViolationCode.CRUSH]
    assert "cannot be checked" in found[0].message
    no_dynamic = RULES.model_copy(update={"accelerations": RULES.accelerations.model_copy(
        update={"vertical_dynamic_factor": None})})  # fmt: skip
    found = check([{"position": (0, 0, 0), "article": carton()},
                   {"position": (0, 0, 40), "article": carton()}], no_dynamic)  # fmt: skip
    assert "vertical_dynamic_factor" in found[0].message


@pytest.mark.req("EM-01", "DM-02")
def test_a_loaded_mckee_estimate_outside_its_range_is_a_warning() -> None:
    tall = carton((30, 20, 70), 2)
    loaded = check([{"position": (0, 0, 0), "article": tall},
                    {"position": (0, 0, 70), "article": carton((30, 20, 20), 1)}])  # fmt: skip
    assert [(v.code, v.severity) for v in loaded] == [
        (ViolationCode.ESTIMATED_DATA, Severity.WARNING)
    ]
    assert check([{"position": (0, 0, 0), "article": tall}]) == ()


@pytest.mark.req("EM-01")
def test_the_message_names_the_estimate() -> None:
    found = check([{"position": (0, 0, 0), "article": carton(ect_n_per_cm=40,
                                                              board_thickness_cm=0.3)},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 500)}],
                  vehicle=VAN)  # fmt: skip
    expected = mckee_bct_n(40, 160, 0.3)
    assert f"BCT {expected:.0f} N estimated" in crush_message(found)


@pytest.mark.req("EM-04")
@pytest.mark.parametrize("kind", ["bag", "ibc"])
def test_a_carton_on_a_coincident_bag_or_ibc_is_misaligned(kind: str) -> None:
    found = check([{"position": (0, 0, 0), "article": shaped(kind, (100, 100, 100), 50)},
                   {"position": (0, 0, 100), "article": carton((100, 100, 40), bct_n=2000)},
                   {"position": (0, 0, 140), "article": crate((100, 100, 40), 800)}],
                  vehicle=VAN)  # fmt: skip
    assert "k_stacking" in crush_message(found, "L1/1")


@pytest.mark.req("EM-04")
@pytest.mark.parametrize(("kind", "penalised"), [("ibc", True), ("machine", True), ("bag", False)])
def test_feet_and_castors_on_a_carton_are_a_concentrated_load(kind: str, penalised: bool) -> None:
    found = check([{"position": (0, 0, 0), "article": carton((100, 100, 40), bct_n=2000)},
                   {"position": (0, 0, 40), "article": shaped(kind, (100, 100, 100), 800)}],
                  vehicle=VAN)  # fmt: skip
    assert ("k_stacking" in crush_message(found)) is penalised


@pytest.mark.req("DM-03")
def test_a_defaulted_or_derived_mass_limit_says_so() -> None:
    heavy = crate((120, 80, 100), 1000)
    derived = check([{"position": (0, 0, 0), "article": pallet((120, 80, 100), 300)},
                     {"position": (0, 0, 100), "article": heavy}])  # fmt: skip
    assert "from max_levels 3" in derived[0].message
    defaulted = check([{"position": (0, 0, 0), "article": crate((40, 40, 40), 10)},
                       {"position": (0, 0, 40), "article": crate((40, 40, 40), 50)}])  # fmt: skip
    assert codes(defaulted) == [ViolationCode.LOAD_ON_TOP]
    assert "default for undeclared limits" in defaulted[0].message


@pytest.mark.req("DM-03")
def test_a_missing_dynamic_factor_uses_the_code_of_the_check() -> None:
    no_dynamic = RULES.model_copy(update={"accelerations": RULES.accelerations.model_copy(
        update={"vertical_dynamic_factor": None})})  # fmt: skip
    found = check([{"position": (0, 0, 0), "article": pallet((120, 80, 100), 300)},
                   {"position": (0, 0, 100), "article": crate((120, 80, 100), 10)}],
                  no_dynamic)  # fmt: skip
    assert codes(found) == [ViolationCode.LOAD_ON_TOP]
    assert "cannot be checked" in found[0].message


@pytest.mark.req("EM-03")
def test_five_hundred_units_are_checked_quickly() -> None:
    units = [{"position": (x * 40, y * 40, z * 40), "article": carton(mass=1)}
             for x in range(10) for y in range(5) for z in range(10)]  # fmt: skip
    started = time.perf_counter()
    found = check(units, vehicle={**CONTAINER, "interior": {"length_cm": 1200, "width_cm": 240,
                                                            "height_cm": 400}})  # fmt: skip
    assert time.perf_counter() - started < 30  # coarse bound: one O(N²) contact pass
    assert propagate_loads(plan(units)).floor_n == pytest.approx(500 * G)
    assert all(v.code is not ViolationCode.CRUSH or "carries" in v.message for v in found)


# --- SI-04: load versus capacity ------------------------------------------------------------


@st.composite
def loaded_columns(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Columns of cartons, crates, plain boxes and nothing-on-top boxes, some overloaded."""
    kinds = [lambda m: carton(mass=m), lambda m: carton(mass=m, bct_n=2500),
             lambda m: {**carton(mass=m), "stacking": {"max_load_on_top_kg": 60}},
             lambda m: crate((40, 40, 40), m), lambda m: box((40, 40, 40), m),
             lambda m: box((40, 40, 40), m, stacking={"nothing_on_top": True})]  # fmt: skip
    units = []
    for column in range(draw(st.integers(min_value=1, max_value=3))):
        for level in range(draw(st.integers(min_value=1, max_value=4))):
            kind = draw(st.sampled_from(kinds))
            units.append({"position": (column * 50, 0, level * 40),
                          "article": kind(draw(st.integers(1, 400)))})  # fmt: skip
    return units


_GAP = RULES.model_copy(
    update={"packaging": RULES.packaging.model_copy(update={"k_duration": None})}
)


@pytest.mark.req("SI-04", "EM-03", "EM-05")
@given(units=loaded_columns(), gap=st.booleans())
def test_each_capacity_matches_what_the_checks_report(units: Any, gap: bool) -> None:
    rules = _GAP if gap else RULES
    loaded = plan(units, VAN)
    capacities = load_capacities(loaded, rules, COMPAT)
    crushed = {u for v in check_loads(loaded, rules, COMPAT)
               if v.code in (ViolationCode.CRUSH, ViolationCode.LOAD_ON_TOP)
               for u in v.unit_ids}  # fmt: skip
    stacked = {u for v in check_stacking(loaded, rules, COMPAT)
               if v.code is ViolationCode.NOTHING_ON_TOP for u in v.unit_ids}  # fmt: skip
    for found in capacities:
        loaded_on = found.design_n > 0
        if found.nothing_on_top:
            assert found.limit_n == 0
            # The stacking check names the unit on top too: only the loaded one is asserted.
            assert not loaded_on or found.unit_id in stacked
        elif found.limit_n is None:
            # Unknown only for a gap, which check_loads reports as "cannot be checked".
            assert not loaded_on or found.unit_id in crushed
        elif found.design_n > found.limit_n:
            assert found.unit_id in crushed
        else:
            # Below its known limit: reported only as "cannot be checked" (a strength gap).
            assert found.unit_id not in crushed or gap


@pytest.mark.req("SI-04", "EM-05", "DM-03")
def test_a_known_exceeded_limit_is_never_hidden_by_a_gap() -> None:
    limited = {**carton(), "stacking": {"max_load_on_top_kg": 60}}
    loaded = plan([{"position": (0, 0, 0), "article": limited},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 100)}], VAN)  # fmt: skip
    capacity = load_capacities(loaded, _GAP, COMPAT)[0]
    assert capacity.limit_n == pytest.approx(60 * G)
    assert capacity.design_n > capacity.limit_n


@pytest.mark.req("SI-04", "EM-03")
def test_capacities_follow_the_loading_order_with_the_dynamic_load() -> None:
    loaded = plan([{"position": (0, 0, 0), "article": carton(bct_n=2000), "rank": 2},
                   {"position": (0, 0, 40), "article": crate((40, 40, 40), 20), "rank": 3},
                   {"position": (100, 0, 0), "article": box((40, 40, 40)), "rank": 1}],
                  VAN)  # fmt: skip
    capacities = load_capacities(loaded, RULES, COMPAT)
    assert [c.unit_id for c in capacities] == ["L2/1", "L0/1", "L1/1"]
    assert capacities[1].design_n == pytest.approx(20 * G * F_DYN)
    assert capacities[1].limit_n is not None
    assert capacities[1].limit_n <= _dry_admissible(carton(bct_n=2000)) + 1e-9
    assert capacities[0].design_n == 0


@pytest.mark.req("SI-04", "EM-05")
def test_nothing_on_top_has_no_capacity_and_a_missing_factor_no_limit() -> None:
    fragile = box((40, 40, 40), stacking={"nothing_on_top": True})
    loaded = plan([{"position": (0, 0, 0), "article": fragile},
                   {"position": (100, 0, 0), "article": carton()}], VAN)  # fmt: skip
    first, second = load_capacities(loaded, RULES, COMPAT)
    assert first.nothing_on_top
    assert first.limit_n == 0
    assert not second.nothing_on_top
    assert second.limit_n is not None
    accelerations = RULES.accelerations.model_copy(update={"vertical_dynamic_factor": None})
    blind = RULES.model_copy(update={"accelerations": accelerations})
    unknown = load_capacities(loaded, blind, COMPAT)[1]
    assert unknown.limit_n is None
    gap = RULES.model_copy(
        update={"packaging": RULES.packaging.model_copy(update={"k_duration": None})}
    )
    assert load_capacities(loaded, gap, COMPAT)[1].limit_n is None
