"""Tests for tlo_validator.floor (plan step P2.33, ADR-0059).

Acceptance criteria: property tests and a validator counterpart of the engine's floor rule.
The figures are those of the domain expert's review (floor rated 1000 kg/m² unless stated).
"""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.plan import HARD_CONSTRAINT_CODES, LoadPlan, Severity, ViolationCode
from tlo_validator.floor import check_floor

Units = list[tuple[dict[str, Any], tuple[float, float, float]]]

CONTAINER: dict[str, Any] = {
    "name": "C", "kind": "container", "body_type": "container",
    "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
    "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
    "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900, "payload_kg": 26100},
}  # fmt: skip


def vehicle(per_m2: float | None = 1000, forklift: float | None = None) -> dict[str, Any]:
    data = copy.deepcopy(CONTAINER)
    floor: dict[str, Any] = {}
    if per_m2 is not None:
        floor["max_load_kg_per_m2"] = per_m2
    if forklift is not None:
        floor["max_forklift_axle_load_kg"] = forklift
    data["floor"] = floor
    return data


def item(shape: dict[str, Any], mass: float, **extra: Any) -> dict[str, Any]:
    return {"reference": "A", "designation": "Item", "gross_mass_kg": mass, "shape": shape,
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def box(size: tuple[float, float, float], mass: float, **extra: Any) -> dict[str, Any]:
    length, width, height = size
    dims = {"length_cm": length, "width_cm": width, "height_cm": height}
    return item({"kind": "box", "size": dims}, mass, **extra)


def pallet(size: tuple[float, float, float], mass: float) -> dict[str, Any]:
    length, width, height = size
    dims = {"length_cm": length, "width_cm": width, "height_cm": height}
    return item({"kind": "pallet", "pallet_type": "eur", "size": dims}, mass)


def drum(mass: float, axis: str = "vertical") -> dict[str, Any]:
    return item({"kind": "cylinder", "diameter_cm": 58.5, "length_cm": 88, "axis": axis}, mass)


def plan(units: Units,
         data: dict[str, Any] | None = None) -> LoadPlan:  # fmt: skip
    lines = [{"id": f"L{i}", "article": a} for i, (a, _) in enumerate(units)]
    placements = [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                   "position": {"x_cm": x, "y_cm": y, "z_cm": z}}
                  for i, (_, (x, y, z)) in enumerate(units)]  # fmt: skip
    # The plan model requires a warning for every unit with estimated data (DM-02).
    estimated = [{"code": "estimated_data", "severity": "warning", "message": "estimated",
                  "unit_ids": [f"L{i}/1"]}
                 for i, (a, _) in enumerate(units)
                 if a.get("mass_source") == "estimated"]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": data if data is not None else vehicle(),
        "load_list": {"name": "l", "lines": lines}, "placements": placements,
        "violations": estimated, "provenance": {"engine_version": "0.1.0", "seed": 1}})  # fmt: skip


def of(found: Any, code: ViolationCode) -> list[Any]:
    return [v for v in found if v.code is code]


def floor_errors(units: Units,
                 per_m2: float = 1000) -> list[str]:  # fmt: skip
    found = of(check_floor(plan(units, vehicle(per_m2))), ViolationCode.FLOOR_LOAD)
    return [u for v in found for u in v.unit_ids]


@pytest.mark.req("ST-02")
@pytest.mark.req("FL-05")
@pytest.mark.parametrize(("mass", "rejected"), [(960, False), (960.01, True), (1000, True)])
def test_a_eur_pallet_presses_on_its_base(mass: float, rejected: bool) -> None:
    found = of(check_floor(plan([(pallet((120, 80, 150), mass), (0, 0, 0))])),
               ViolationCode.FLOOR_LOAD)  # fmt: skip
    assert bool(found) is rejected
    if rejected:
        assert found[0].severity is Severity.ERROR
        assert found[0].unit_of_measure == "kg/m²"
        assert found[0].limit == 1000
        assert found[0].measured == pytest.approx(mass / 0.96)


@pytest.mark.req("ST-02")
def test_an_overhanging_load_counts_on_the_pallet_base_only() -> None:
    # 1100 kg on the 0.96 m² base is 1146 kg/m²; on the 130 x 90 footprint it would be 940.
    assert floor_errors([(pallet((130, 90, 150), 1100), (0, 0, 0))]) == ["L0/1"]


@pytest.mark.req("ST-02")
@pytest.mark.parametrize(("mass", "rejected"), [(268, False), (280, True)])
def test_a_standing_drum_presses_on_its_disc(mass: float, rejected: bool) -> None:
    assert bool(floor_errors([(drum(mass), (0, 0, 0))])) is rejected


@pytest.mark.req("ST-02")
@pytest.mark.req("EM-03")
def test_the_load_on_top_counts_down_to_the_floor() -> None:
    column = [(box((100, 100, 50), 500), (0, 0, 0)), (box((100, 100, 50), 500), (0, 0, 50))]
    assert floor_errors(column) == []
    assert floor_errors([*column, (box((20, 20, 20), 1), (0, 0, 100))]) == ["L0/1"]


@pytest.mark.req("ST-02")
@pytest.mark.req("EM-03")
@pytest.mark.parametrize(("per_m2", "rejected"), [(239, ["L0/1", "L1/1"]), (240, [])])
def test_a_bridging_unit_splits_its_load_by_contact(per_m2: float, rejected: list[str]) -> None:
    units = [(box((50, 50, 40), 10), (0, 0, 0)), (box((50, 50, 40), 10), (50, 0, 0)),
             (box((100, 50, 20), 100), (0, 0, 40))]  # fmt: skip
    assert floor_errors(units, per_m2) == rejected


@pytest.mark.req("ST-02")
@pytest.mark.req("DM-02")
def test_a_small_dense_item_and_the_high_end_of_an_estimated_mass() -> None:
    assert floor_errors([(box((20, 20, 20), 50), (0, 0, 0))]) == ["L0/1"]
    estimated = box((20, 20, 20), 55, mass_source="estimated", mass_low_kg=40)
    assert floor_errors([(estimated, (0, 0, 0))]) == ["L0/1"]


@pytest.mark.req("ST-02")
@pytest.mark.req("DM-02")
def test_feet_castors_and_lines_are_flagged_as_not_verified() -> None:
    size = {"length_cm": 100, "width_cm": 80, "height_cm": 100}
    units = [(drum(100, "longitudinal"), (0, 0, 0)),
             (item({"kind": "machine", "size": size}, 100), (200, 0, 0)),
             (item({"kind": "roll_cage", "size": size}, 100), (400, 0, 0)),
             (box((100, 80, 100), 100), (600, 0, 0))]  # fmt: skip
    found = of(check_floor(plan(units)), ViolationCode.ESTIMATED_DATA)
    assert [v.unit_ids for v in found] == [("L0/1",), ("L1/1",), ("L2/1",)]
    assert all(v.severity is Severity.WARNING for v in found)


@pytest.mark.req("ST-02")
@pytest.mark.req("DM-03")
def test_an_unknown_floor_rating_is_flagged_once_and_never_an_error() -> None:
    heavy = [(box((20, 20, 20), 500), (0, 0, 0)), (box((20, 20, 20), 500), (100, 0, 0))]
    found = check_floor(plan(heavy, vehicle(per_m2=None)))
    assert [(v.code, v.severity) for v in found] == [
        (ViolationCode.FLOOR_NOT_CHECKED, Severity.WARNING)
    ]
    # It carries the highest unit pressure, as a rated floor would measure it (DM-03).
    rated = of(check_floor(plan(heavy, vehicle(per_m2=1))), ViolationCode.FLOOR_LOAD)
    assert found[0].measured == pytest.approx(max(v.measured for v in rated))
    assert found[0].unit_ids == ("L0/1",)


@pytest.mark.req("ST-02")
def test_floor_load_is_a_hard_constraint() -> None:
    assert ViolationCode.FLOOR_LOAD in HARD_CONSTRAINT_CODES
    assert ViolationCode.FLOOR_NOT_CHECKED not in HARD_CONSTRAINT_CODES
    assert ViolationCode.FORKLIFT_FLOOR_LOAD not in HARD_CONSTRAINT_CODES


@pytest.mark.req("ST-02")
@pytest.mark.req("FL-05")
@pytest.mark.parametrize(("mass", "rating", "warned"),
                         [(1990, 5000, False), (2000, 5000, False),
                          (2010, 5000, True)])  # fmt: skip
def test_a_heavy_pallet_keeps_the_forklift_outside(mass: float, rating: float,
                                                   warned: bool) -> None:  # fmt: skip
    # 2000 + 1.5 x 2000 = 5000 kg: at the rating, no warning; 2010 kg gives 5015 kg.
    found = check_floor(plan([(pallet((120, 80, 150), mass), (0, 0, 0))],
                             vehicle(per_m2=None, forklift=rating)))  # fmt: skip
    forklift = of(found, ViolationCode.FORKLIFT_FLOOR_LOAD)
    assert bool(forklift) is warned
    if warned:
        assert forklift[0].severity is Severity.WARNING
        assert "pallet truck" in forklift[0].message


@pytest.mark.req("ST-02")
def test_a_pallet_beyond_the_estimates_basis_always_warns() -> None:
    # 2600 kg is above the 2.5 t truck the estimate describes: warn whatever the rating.
    found = check_floor(plan([(pallet((120, 80, 150), 2600), (0, 0, 0))],
                             vehicle(per_m2=None, forklift=50_000)))  # fmt: skip
    (forklift,) = of(found, ViolationCode.FORKLIFT_FLOOR_LOAD)
    assert "type sheet" in forklift.message


@pytest.mark.req("ST-02")
def test_a_stacked_pallet_is_also_brought_in_by_the_forklift() -> None:
    units = [(pallet((120, 80, 100), 300), (0, 0, 0)), (pallet((120, 80, 100), 2100), (0, 0, 100))]
    found = check_floor(plan(units, vehicle(forklift=5000)))
    assert [v.unit_ids for v in of(found, ViolationCode.FORKLIFT_FLOOR_LOAD)] == [("L1/1",)]


@pytest.mark.req("ST-02")
@pytest.mark.req("DM-03")
def test_an_unknown_forklift_rating_is_flagged_only_for_pallets_and_ibcs() -> None:
    no_rating = vehicle(per_m2=None, forklift=None)
    boxes = check_floor(plan([(box((50, 50, 50), 3000), (0, 0, 0))], no_rating))
    assert of(boxes, ViolationCode.FORKLIFT_FLOOR_LOAD) == []
    ibc = item({"kind": "ibc", "size": {"length_cm": 120, "width_cm": 100, "height_cm": 116}},
               1000)  # fmt: skip
    found = check_floor(plan([(pallet((120, 80, 150), 500), (0, 0, 0)), (ibc, (200, 0, 0))],
                             no_rating))  # fmt: skip
    forklift = of(found, ViolationCode.FORKLIFT_FLOOR_LOAD)
    assert [v.unit_ids for v in forklift] == [("L0/1", "L1/1")]
    rated = check_floor(plan([(box((50, 50, 50), 3000), (0, 0, 0))], vehicle(forklift=7260)))
    assert of(rated, ViolationCode.FORKLIFT_FLOOR_LOAD) == []


# --- properties -----------------------------------------------------------------------------

_CELL = 50.0


@st.composite
def stacks(draw: st.DrawFn) -> Units:
    """Columns of boxes on a 50 cm grid; each column one to three boxes of random mass."""
    cells = draw(st.lists(st.tuples(st.integers(0, 9), st.integers(0, 2)), min_size=1,
                          max_size=10, unique=True))  # fmt: skip
    units = []
    for i, j in cells:
        for level in range(draw(st.integers(1, 3))):
            mass = draw(st.floats(1, 400))
            units.append((box((_CELL, _CELL, 30), mass), (i * _CELL, j * _CELL, level * 30.0)))
    return units


def _pressures(units: Units
               ) -> dict[tuple[float, float], float]:  # fmt: skip
    """kg/m² per grid cell, computed directly: every column stands on its own cell."""
    columns: dict[tuple[float, float], float] = {}
    for article, (x, y, _) in units:
        columns[(x, y)] = columns.get((x, y), 0.0) + article["gross_mass_kg"]
    return {cell: mass / (_CELL * _CELL / 1e4) for cell, mass in columns.items()}


@pytest.mark.req("ST-02")
@given(units=stacks(), per_m2=st.floats(100, 50_000))
def test_a_column_is_flagged_exactly_when_its_pressure_exceeds_the_rating(
        units: Units, per_m2: float) -> None:  # fmt: skip
    pressures = _pressures(units)
    flagged = set(floor_errors(units, per_m2))
    bottoms = {(x, y): f"L{i}/1" for i, (_, (x, y, z)) in enumerate(units) if z == 0}
    expected = {bottoms[c] for c, p in pressures.items() if p > per_m2 * (1 + 1e-6)}
    unsure = {bottoms[c] for c, p in pressures.items() if math.isclose(p, per_m2, rel_tol=1e-6)}
    assert expected <= flagged <= expected | unsure


@pytest.mark.req("ST-02")
@given(
    units=stacks(),
    per_m2=st.floats(100, 50_000),
    window=st.tuples(st.integers(0, 8), st.integers(0, 1)),
)
def test_no_window_of_the_floor_is_above_the_largest_unit_pressure(
        units: Units, per_m2: float,
        window: tuple[int, int]) -> None:  # fmt: skip
    # A 100 x 100 cm window covers four cells: its average never exceeds the worst cell, so the
    # per-unit check never lets a window above the rating pass (ADR-0059, option B rejected).
    pressures = _pressures(units)
    i, j = window
    cells = [((i + a) * _CELL, (j + b) * _CELL) for a in (0, 1) for b in (0, 1)]
    average = sum(pressures.get(c, 0.0) for c in cells) / 4
    # The validator's own figures: at a rating of 1 kg/m² every floor unit is reported.
    measured = [v.measured for v in of(check_floor(plan(units, vehicle(1))),
                                       ViolationCode.FLOOR_LOAD)]  # fmt: skip
    assert average <= max(measured) * (1 + 1e-9)
    if average > per_m2 * (1 + 1e-6):
        assert floor_errors(units, per_m2)


@pytest.mark.req("ST-02")
@given(units=stacks(), low=st.floats(100, 20_000), extra=st.floats(0, 20_000))
def test_a_higher_rating_never_adds_a_floor_error(
        units: Units, low: float,
        extra: float) -> None:  # fmt: skip
    assert set(floor_errors(units, low + extra)) <= set(floor_errors(units, low))


@pytest.mark.req("ST-02")
@given(units=stacks(), dx=st.integers(0, 5), dy=st.integers(0, 1))
def test_moving_the_whole_load_keeps_the_pressures(
        units: Units, dx: int, dy: int) -> None:  # fmt: skip
    def measured(load: Units) -> list[float]:
        found = of(check_floor(plan(load, vehicle(1))), ViolationCode.FLOOR_LOAD)
        return sorted(round(v.measured, 6) for v in found)

    moved = [(a, (x + dx * _CELL, y + dy * _CELL, z)) for a, (x, y, z) in units]
    assert measured(moved) == measured(units)
