"""Tests for tlo_validator.ergonomics (plan step P2.34, ST-04, ADR-0060).

Acceptance criteria: property tests and a validator counterpart. Limits are the shipped
defaults of TLO-DEFAULTS: 25 kg; 175, 150, 130 and 110 cm.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.plan import HARD_CONSTRAINT_CODES, LoadPlan, Severity, ViolationCode
from tlo_domain.rules import RuleSet, RuleSetError, load_default_rule_sets, with_overrides
from tlo_domain.rules import SourcedValue as V
from tlo_validator.ergonomics import check_ergonomics

DEFAULTS = load_default_rule_sets()["TLO-DEFAULTS"]
EMPTY = load_default_rule_sets()["EU-96-53"]  # no ergonomics section

Units = list[tuple[dict[str, Any], tuple[float, float, float], str]]

CONTAINER: dict[str, Any] = {
    "name": "C", "kind": "container", "body_type": "container",
    "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
    "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
    "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900, "payload_kg": 26100},
}  # fmt: skip


def item(shape: dict[str, Any], mass: float, **extra: Any) -> dict[str, Any]:
    return {"reference": "A", "designation": "Item", "gross_mass_kg": mass, "shape": shape,
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def box(size: tuple[float, float, float], mass: float, **extra: Any) -> dict[str, Any]:
    length, width, height = size
    dims = {"length_cm": length, "width_cm": width, "height_cm": height}
    return item({"kind": "box", "size": dims}, mass, **extra)


def plan(units: Units) -> LoadPlan:
    lines = [{"id": f"L{i}", "article": a} for i, (a, _, _) in enumerate(units)]
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": rotation,
                   "position": {"x_cm": x, "y_cm": y, "z_cm": z}}
                  for i, (_, (x, y, z), rotation) in enumerate(units)]  # fmt: skip
    estimated = [{"code": "estimated_data", "severity": "warning", "message": "estimated",
                  "unit_ids": [f"L{i}/1"]}
                 for i, (a, _, _) in enumerate(units)
                 if a.get("mass_source") == "estimated"]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": CONTAINER, "load_list": {"name": "l", "lines": lines},
        "placements": placements, "violations": estimated,
        "provenance": {"engine_version": "0.1.0", "seed": 1}})  # fmt: skip


def at(article: dict[str, Any], z: float, x: float = 0, rotation: str = "+L+W+H"
       ) -> tuple[dict[str, Any], tuple[float, float, float], str]:  # fmt: skip
    return (article, (x, 0.0, z), rotation)


def warned(units: Units, rules: RuleSet = DEFAULTS) -> set[str]:
    found = check_ergonomics(plan(units), rules)
    return {u for v in found if v.code is ViolationCode.ERGONOMIC_HEIGHT for u in v.unit_ids}


@pytest.mark.req("ST-04")
@pytest.mark.parametrize(("z", "rejected"), [(120, False), (135, False), (136, True)])
def test_the_hand_height_is_half_the_unit_above_its_bottom(z: float, rejected: bool) -> None:
    # 8 kg, 30 cm high: hands at z + 15; the 5 to 10 kg band allows 150 cm.
    found = check_ergonomics(plan([at(box((40, 30, 30), 8), z)]), DEFAULTS)
    assert bool(found) is rejected
    if rejected:
        (warning,) = found
        assert warning.code is ViolationCode.ERGONOMIC_HEIGHT
        assert warning.severity is Severity.WARNING
        assert (warning.measured, warning.limit, warning.unit_of_measure) == (z + 15, 150, "cm")


@pytest.mark.req("ST-04")
@pytest.mark.parametrize(
    ("mass", "height", "z", "rejected"),
    [
        (10.0, 30, 135, False),  # 150 cm, the 5 to 10 kg limit
        (10.01, 30, 135, True),  # the 10 to 15 kg band: 130 cm
        (20, 40, 90, False),  # 110 cm, the limit above 15 kg
        (20, 40, 90.1, True),
        (4, 40, 155, False),  # 175 cm
        (4, 40, 160, True),
    ],
)
def test_the_mass_bands_are_inclusive_at_the_top(
    mass: float, height: float, z: float, rejected: bool
) -> None:
    assert bool(warned([at(box((40, 30, height), mass), z)])) is rejected


@pytest.mark.req("ST-04")
@pytest.mark.req("DM-02")
def test_the_high_end_of_an_estimated_mass_picks_the_band() -> None:
    # 9 to 12 kg: the 10 to 15 kg band (130 cm) applies; hands at 135 cm.
    estimated = box((40, 30, 30), 12, mass_source="estimated", mass_low_kg=9)
    assert warned([at(estimated, 120)]) == {"L0/1"}


@pytest.mark.req("ST-04")
def test_the_placed_height_follows_the_rotation() -> None:
    # 60 x 40 x 20 cm, 12 kg at 110 cm: lying, hands at 120 cm; on its end, 140 cm > 130 cm.
    article = box((60, 40, 20), 12)
    assert warned([at(article, 110)]) == set()
    assert warned([at(article, 110, rotation="+H+W-L")]) == {"L0/1"}


@pytest.mark.req("ST-04")
def test_units_moved_with_equipment_are_not_checked() -> None:
    size = {"length_cm": 120, "width_cm": 80, "height_cm": 100}
    equipment = [
        item({"kind": "pallet", "pallet_type": "eur", "size": size}, 400),
        item({"kind": "ibc", "size": size}, 1000),
        item({"kind": "roll_cage", "size": size}, 200),
        item({"kind": "machine", "size": size}, 300),
        item({"kind": "bag", "size": size, "big_bag": True}, 500),
    ]
    units = [at(a, 150, x=i * 130.0) for i, a in enumerate(equipment)]
    assert check_ergonomics(plan(units), DEFAULTS) == ()
    # A 6 kg carton on top of a pallet is placed by hand: hands at 154 cm > 150 cm.
    pallet = item({"kind": "pallet", "pallet_type": "eur",
                   "size": {"length_cm": 120, "width_cm": 80, "height_cm": 144}}, 300)  # fmt: skip
    assert warned([at(pallet, 0), at(box((40, 30, 20), 6), 144)]) == {"L1/1"}


@pytest.mark.req("ST-04")
def test_a_unit_above_the_manual_reference_asks_for_aids() -> None:
    found = check_ergonomics(plan([at(box((60, 40, 40), 30), 0)]), DEFAULTS)
    (warning,) = found
    assert warning.code is ViolationCode.ERGONOMIC_HEIGHT
    assert "team lift" in warning.message
    assert (warning.limit, warning.unit_of_measure) == (25, "kg")


@pytest.mark.req("ST-04")
def test_warnings_are_grouped_per_band() -> None:
    layer = [at(box((40, 30, 30), 8), 200, x=i * 50.0) for i in range(5)]
    found = check_ergonomics(plan(layer), DEFAULTS)
    (warning,) = found
    assert warning.unit_ids == tuple(f"L{i}/1" for i in range(5))
    assert warning.measured == 215


@pytest.mark.req("ST-04")
@pytest.mark.parametrize(
    ("mass", "heavy"), [(25.0, False), (25.0001, True), (50.0, True), (50.01, False), (260, False)]
)
def test_the_manual_reference_is_inclusive(mass: float, heavy: bool) -> None:
    found = check_ergonomics(plan([at(box((40, 30, 20), mass), 0)]), DEFAULTS)
    assert bool(found) is heavy


@pytest.mark.req("ST-04")
def test_a_site_reference_moves_the_heavy_warning() -> None:
    site = with_overrides(DEFAULTS, {"ergonomics.manual_handling_max_kg": V(value=12, source="s")})
    found = check_ergonomics(plan([at(box((40, 30, 20), 13), 0), at(box((40, 30, 20), 11), 125,
                                                                    x=50)]), site)  # fmt: skip
    assert [(v.unit_ids, v.unit_of_measure) for v in found] == [
        (("L1/1",), "cm"),
        (("L0/1",), "kg"),
    ]


@pytest.mark.req("ST-04")
@pytest.mark.req("DM-02")
def test_an_estimate_across_a_band_edge_takes_the_heavier_band() -> None:
    # 4 to 6 kg: the 150 cm band; hands at 160 cm.
    estimated = box((40, 30, 20), 6, mass_source="estimated", mass_low_kg=4)
    assert warned([at(estimated, 150)]) == {"L0/1"}


@pytest.mark.req("ST-04")
@pytest.mark.req("DM-03")
def test_without_a_reference_mass_the_light_bands_are_still_checked() -> None:
    bands = DEFAULTS.ergonomics.model_dump(exclude={"manual_handling_max_kg"})
    rules = DEFAULTS.model_copy(update={"ergonomics": type(DEFAULTS.ergonomics).model_validate(
        bands)})  # fmt: skip
    found = check_ergonomics(plan([at(box((40, 30, 20), 8), 200), at(box((40, 30, 20), 20), 0,
                                                                     x=50)]), rules)  # fmt: skip
    assert [(v.code, v.unit_ids) for v in found] == [
        (ViolationCode.ERGONOMIC_HEIGHT, ("L0/1",)),
        (ViolationCode.ERGONOMICS_NOT_CHECKED, ("L1/1",)),
    ]


@pytest.mark.req("ST-04")
@pytest.mark.req("DM-03")
def test_missing_limits_are_flagged_once_never_guessed() -> None:
    found = check_ergonomics(plan([at(box((40, 30, 30), 8), 0), at(box((40, 30, 30), 3), 200)]),
                             EMPTY)  # fmt: skip
    assert [(v.code, v.severity, v.unit_ids) for v in found] == [
        (ViolationCode.ERGONOMICS_NOT_CHECKED, Severity.WARNING, ("L0/1", "L1/1"))
    ]
    pallet = item({"kind": "pallet", "pallet_type": "eur",
                   "size": {"length_cm": 120, "width_cm": 80, "height_cm": 100}}, 300)  # fmt: skip
    assert check_ergonomics(plan([at(pallet, 0)]), EMPTY) == ()


@pytest.mark.req("ST-04")
def test_ergonomics_is_never_a_hard_constraint() -> None:
    assert ViolationCode.ERGONOMIC_HEIGHT not in HARD_CONSTRAINT_CODES
    assert ViolationCode.ERGONOMICS_NOT_CHECKED not in HARD_CONSTRAINT_CODES


# --- properties -----------------------------------------------------------------------------


def _limit(mass_kg: float) -> float:
    """The default limit, computed in the test (oracle)."""
    if mass_kg <= 5:
        return 175
    if mass_kg <= 10:
        return 150
    if mass_kg <= 15:
        return 130
    return 110


@st.composite
def loads(draw: st.DrawFn) -> Units:
    count = draw(st.integers(1, 8))
    units = []
    for i in range(count):
        mass = draw(st.floats(0.5, 25))
        height = draw(st.floats(10, 60))
        z = draw(st.floats(0, 190))
        units.append(at(box((40, 30, height), mass), z, x=i * 50.0))
    return units


@pytest.mark.req("ST-04")
@given(units=loads())
def test_the_warned_units_are_those_above_their_limit(units: Units) -> None:
    expected = {
        f"L{i}/1"
        for i, (a, (_, _, z), _) in enumerate(units)
        if z + a["shape"]["size"]["height_cm"] / 2 > _limit(a["gross_mass_kg"]) * (1 + 1e-9)
    }
    assert warned(units) == expected


@pytest.mark.req("ST-04")
@given(units=loads(), lift=st.floats(0, 50), dx=st.floats(0, 100))
def test_raising_never_removes_and_moving_sideways_never_changes_a_warning(
        units: Units, lift: float, dx: float) -> None:  # fmt: skip
    before = warned(units)
    raised = [(a, (x, y, z + lift), r) for a, (x, y, z), r in units]
    assert before <= warned(raised)
    moved = [(a, (x + dx, y, z), r) for a, (x, y, z), r in units]
    assert warned(moved) == before


@pytest.mark.req("ST-04")
@given(units=loads(), cut=st.floats(1, 100))
def test_a_stricter_site_limit_never_removes_a_warning(units: Units, cut: float) -> None:
    lower = {name: V(value=max(1.0, getattr(DEFAULTS.ergonomics, name).value - cut),
                     source="site") for name in type(DEFAULTS.ergonomics).model_fields
             if name.startswith("max_hand_height")}  # fmt: skip
    site = with_overrides(DEFAULTS, {f"ergonomics.{k}": v for k, v in lower.items()})
    assert warned(units) <= warned(units, site)


@pytest.mark.req("ST-04")
def test_a_client_override_never_relaxes_an_ergonomic_limit() -> None:
    with pytest.raises(RuleSetError, match="stricter"):
        with_overrides(DEFAULTS, {"ergonomics.manual_handling_max_kg": V(value=40, source="s")})
    higher = V(value=120, source="s")
    with pytest.raises(RuleSetError, match="stricter"):
        with_overrides(DEFAULTS, {"ergonomics.max_hand_height_15_25kg_cm": higher})
