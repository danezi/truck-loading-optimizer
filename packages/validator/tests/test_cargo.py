"""Tests for tlo_validator.cargo (plan step P1.14, ADR-0016).

Acceptance criteria: a blocked earlier-stop unit is always detected (property test); forbidden
ADR combinations from the table are rejected (table-driven tests); food and class 6.1 closer
than 0.8 m without separation are rejected; a unit outside the vehicle temperature range is
rejected.
"""

from __future__ import annotations

import copy
import time
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.adr import LABEL_KEYS, AdrTables, load_default_adr_tables
from tlo_domain.adr_table_a import AdrTableA, TableARow, row_key
from tlo_domain.compatibility import CompatibilityData, load_default_compatibility
from tlo_domain.load_list import LoadList
from tlo_domain.plan import HARD_CONSTRAINT_CODES, LoadPlan, Severity, ViolationCode
from tlo_validator.cargo import check_cargo

ADR = load_default_adr_tables()
COMPAT = load_default_compatibility()
T = 1e-4

BOX_VAN: dict[str, Any] = {
    "name": "Box", "kind": "rigid_truck", "body_type": "box",
    "interior": {"length_cm": 600, "width_cm": 240, "height_cm": 240},
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 240}],
    "weights": {"gross_vehicle_weight_kg": 12000, "tare_kg": 6000, "payload_kg": 6000},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -100, "max_load_kg": 7100,
                  "steering": True, "tare_load_kg": 3500},
                 {"label": "r", "kind": "axle_group", "x_cm": 400, "max_load_kg": 11500,
                  "driven": True, "tare_load_kg": 2500}],
}  # fmt: skip

CURTAIN: dict[str, Any] = {
    **BOX_VAN, "name": "Curtain", "body_type": "curtainsider",
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 240},
                 {"wall": "left", "width_cm": 600, "height_cm": 240},
                 {"wall": "right", "width_cm": 600, "height_cm": 240}],
}  # fmt: skip


def box(size: tuple[float, float, float] = (50, 50, 50), mass: float = 20,
        categories: tuple[str, ...] = ("general",), **extra: Any) -> dict[str, Any]:  # fmt: skip
    length, width, height = size
    return {"reference": "B", "designation": "Box", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low", "categories": list(categories)}, **extra}  # fmt: skip


def dg(un: str, adr_class: str, labels: tuple[str, ...], code: str | None = None,
       size: tuple[float, float, float] = (50, 50, 50), **extra: Any
       ) -> dict[str, Any]:  # fmt: skip
    goods: dict[str, Any] = {"un_number": un, "adr_class": adr_class, "labels": list(labels),
                             **extra}  # fmt: skip
    if code is not None:
        goods["classification_code"] = code
    return box(size, categories=(), dangerous_goods=goods)


def unit(article: dict[str, Any], x: float, y: float = 0.0, z: float = 0.0,
         stop: int | None = None) -> dict[str, Any]:  # fmt: skip
    return {"article": article, "position": (x, y, z), "stop": stop}


def plan(units: list[dict[str, Any]], vehicle: dict[str, Any] = CURTAIN) -> LoadPlan:
    stops = sorted({u["stop"] for u in units if u["stop"] is not None})
    lines, placements = [], []
    for i, u in enumerate(units):
        line: dict[str, Any] = {"id": f"L{i}", "article": u["article"]}
        if stops:
            line["stop_id"] = f"S{u['stop']}"
        lines.append(line)
        x, y, z = u["position"]
        placements.append({"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": "+L+W+H",
                           "position": {"x_cm": x, "y_cm": y, "z_cm": z}})  # fmt: skip
    load_list = LoadList.model_validate({
        "name": "l", "lines": lines, "stops": [{"id": f"S{s}", "sequence": s} for s in stops],
    })  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle, "load_list": load_list, "placements": placements,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def check(units: list[dict[str, Any]], vehicle: dict[str, Any] = CURTAIN,
          compatibility: CompatibilityData = COMPAT) -> Any:  # fmt: skip
    return check_cargo(plan(units, vehicle), compatibility, ADR)


def of(found: Any, code: ViolationCode, contains: str = "") -> list[Any]:
    return [v for v in found if v.code is code and contains in v.message]


# --- LI-04: delivery order ------------------------------------------------------------------


@pytest.mark.req("LI-04")
def test_a_later_stop_between_a_unit_and_the_doors_blocks_it() -> None:
    blocked = of(check([unit(box(), 0, stop=1), unit(box(), 200, stop=2)], BOX_VAN),
                 ViolationCode.DELIVERY_ORDER)  # fmt: skip
    assert [v.unit_ids for v in blocked] == [("L0/1", "L1/1")]
    swapped = check([unit(box(), 0, stop=2), unit(box(), 200, stop=1)], BOX_VAN)
    assert of(swapped, ViolationCode.DELIVERY_ORDER) == []


@pytest.mark.req("LI-04")
def test_blocking_uses_the_shared_tolerance() -> None:
    near = check([unit(box(), 0, stop=1), unit(box(), 50 - T / 2, stop=2)], BOX_VAN)
    assert len(of(near, ViolationCode.DELIVERY_ORDER)) == 1
    side_by_side = check([unit(box(), 0, 0, stop=1), unit(box(), 100, 50, stop=2)], BOX_VAN)
    assert of(side_by_side, ViolationCode.DELIVERY_ORDER) == []


@pytest.mark.req("LI-04")
def test_a_later_stop_above_always_blocks() -> None:
    found = check([unit(box(), 0, stop=1), unit(box(), 0, 0, 100, stop=2)], CURTAIN)
    assert of(found, ViolationCode.DELIVERY_ORDER, "is under")
    below = check([unit(box(), 0, stop=2), unit(box(), 0, 0, 50, stop=1)], CURTAIN)
    assert of(below, ViolationCode.DELIVERY_ORDER) == []


@pytest.mark.req("LI-04")
def test_a_free_side_opening_is_a_way_out() -> None:
    units = [unit(box(), 0, 0, stop=1), unit(box(), 200, 0, stop=2)]
    assert of(check(units, CURTAIN), ViolationCode.DELIVERY_ORDER) == []
    walled = [unit(box(), 0, 100, stop=1), unit(box(), 200, 100, stop=2),
              unit(box(), 0, 0, stop=2), unit(box(), 0, 180, stop=2)]  # fmt: skip
    found = of(check(walled, CURTAIN), ViolationCode.DELIVERY_ORDER)
    assert [v.unit_ids[0] for v in found] == ["L0/1"]


@pytest.mark.req("LI-04")
def test_a_side_opening_counts_only_within_its_span_and_height() -> None:
    narrow = copy.deepcopy(CURTAIN)
    narrow["openings"] = [{"wall": "rear", "width_cm": 240, "height_cm": 240},
                          {"wall": "left", "offset_cm": 100, "width_cm": 400,
                           "sill_cm": 0, "height_cm": 240}]  # fmt: skip
    found = check([unit(box(), 0, 0, stop=1), unit(box(), 200, 0, stop=2)], narrow)
    assert len(of(found, ViolationCode.DELIVERY_ORDER)) == 1
    high_sill = copy.deepcopy(narrow)
    high_sill["openings"][1] = {"wall": "left", "width_cm": 600, "sill_cm": 60,
                                "height_cm": 180}  # fmt: skip
    found = check([unit(box(), 0, 0, stop=1), unit(box(), 200, 0, stop=2)], high_sill)
    assert len(of(found, ViolationCode.DELIVERY_ORDER)) == 1


@pytest.mark.req("LI-04")
def test_without_stops_there_is_no_delivery_order() -> None:
    assert (
        of(check([unit(box(), 0), unit(box(), 200)], BOX_VAN), ViolationCode.DELIVERY_ORDER) == []
    )


@st.composite
def grid_plans(draw: st.DrawFn) -> list[dict[str, Any]]:
    """50 cm cubes on a 12 x 4 x 4 grid of the box van, each for one of three stops."""
    cells = draw(st.lists(st.tuples(st.integers(0, 11), st.integers(0, 3), st.integers(0, 3)),
                          min_size=1, max_size=12, unique=True))  # fmt: skip
    return [unit(box(), i * 50, j * 50, k * 50, stop=draw(st.integers(1, 3)))
            for i, j, k in cells]  # fmt: skip


def _voxel_oracle(units: list[dict[str, Any]]) -> set[str]:
    """Blocked units by voxel reasoning: a later stop in the same column above, or in the same
    row (y, z) nearer the rear doors."""
    cells = {(round(u["position"][0] / 50), round(u["position"][1] / 50),
              round(u["position"][2] / 50)): (f"L{n}/1", u["stop"])
             for n, u in enumerate(units)}  # fmt: skip
    blocked = set()
    for (i, j, k), (label, stop) in cells.items():
        for (i2, j2, k2), (_, other) in cells.items():
            later = other > stop
            above = i2 == i and j2 == j and k2 > k
            behind = j2 == j and k2 == k and i2 > i
            if later and (above or behind):
                blocked.add(label)
    return blocked


@pytest.mark.req("LI-04")
@given(units=grid_plans())
def test_every_blocked_earlier_stop_unit_is_detected(units: list[dict[str, Any]]) -> None:
    found = of(check(units, BOX_VAN), ViolationCode.DELIVERY_ORDER)
    assert {v.unit_ids[0] for v in found} == _voxel_oracle(units)


@pytest.mark.req("LI-04")
@given(units=grid_plans(), data=st.data())
def test_a_later_stop_put_into_the_way_out_is_always_detected(
    units: list[dict[str, Any]], data: st.DataObject
) -> None:
    target = data.draw(st.sampled_from(units))
    i, j, k = (round(v / 50) for v in target["position"])
    free = [
        n
        for n in range(i + 1, 12)
        if all(tuple(round(v / 50) for v in u["position"]) != (n, j, k) for u in units)
    ]
    if not free or target["stop"] == 3:
        return
    blocker = unit(box(), free[0] * 50, j * 50, k * 50, stop=3)
    found = of(check([*units, blocker], BOX_VAN), ViolationCode.DELIVERY_ORDER)
    index = units.index(target)
    assert f"L{index}/1" in {v.unit_ids[0] for v in found}


# --- AD-01: mixed loading -------------------------------------------------------------------

# An independent, hand-written transcription of ADR 2025 table 7.5.2.1 (N-version principle):
# one row per label group in LABEL_KEYS order, cells separated by spaces; "." prohibited,
# "*" the 7.5.2.2 block between class 1 labels.
_TABLE_7_5_2_1 = """
1      * * * * . . . . . . d . . . . . . b
1.4    * * * * a a a . a a a a . a a a a abc
1.5    * * * * . . . . . . . . . . . . . b
1.6    * * * * . . . . . . . . . . . . . b
2      . a . . X X X . X X X X . X X X X X
3      . a . . X X X . X X X X . X X X X X
4.1    . a . . X X X . X X X X . X X X X X
4.1+1  . . . . . . . X . . . . . . . . . .
4.2    . a . . X X X . X X X X . X X X X X
4.3    . a . . X X X . X X X X . X X X X X
5.1    d a . . X X X . X X X X . X X X X X
5.2    . a . . X X X . X X X X X X X X X X
5.2+1  . . . . . . . . . . . X X . . . . .
6.1    . a . . X X X . X X X X . X X X X X
6.2    . a . . X X X . X X X X . X X X X X
7      . a . . X X X . X X X X . X X X X X
8      . a . . X X X . X X X X . X X X X X
9      b abc b b X X X . X X X X . X X X X X
"""


@pytest.mark.req("AD-01")
def test_the_mixed_loading_data_match_an_independent_transcription() -> None:
    rows = [line.split() for line in _TABLE_7_5_2_1.strip().splitlines()]
    assert [r[0] for r in rows] == list(LABEL_KEYS)
    for row in rows:
        for column, cell in zip(LABEL_KEYS, row[1:], strict=True):
            expected = None if cell in (".", "*") else cell
            assert ADR.cell(row[0], column) == expected, (row[0], column)
            assert ADR.cell(column, row[0]) == expected, (column, row[0])


def _pair(first: dict[str, Any], second: dict[str, Any]) -> list[Any]:
    """Mixed-loading errors for two units side by side along the left wall."""
    found = check([unit(first, 0), unit(second, 300)])
    return [v for v in of(found, ViolationCode.DANGEROUS_GOODS) if "(AD-04)" not in v.message]


EXPLOSIVE = dg("0081", "1", ("1",), "1.1D")
FLAMMABLE = dg("1203", "3", ("3",))


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("first", "second", "allowed"),
    [
        (dg("3241", "4.1", ("4.1", "1")), FLAMMABLE, False),
        (dg("1325", "4.1", ("4.1",)), FLAMMABLE, True),
        (dg("3111", "5.2", ("5.2", "1")), dg("3105", "5.2", ("5.2",)), True),
        (dg("3111", "5.2", ("5.2", "1")), FLAMMABLE, False),
        (dg("0012", "1", ("1.4",), "1.4S"), FLAMMABLE, True),
        (dg("0503", "1", ("1.4",), "1.4G"), FLAMMABLE, False),
        (EXPLOSIVE, dg("3268", "9", ("9",)), True),
        (EXPLOSIVE, dg("3480", "9", ("9A",)), False),
        (dg("0503", "1", ("1.4",), "1.4G"), dg("3268", "9", ("9",)), True),
        (EXPLOSIVE, dg("1942", "5.1", ("5.1",)), False),
        (EXPLOSIVE, FLAMMABLE, False),
        (dg("1950", "2", ("2.2", "5.1")), dg("3111", "5.2", ("5.2", "1")), False),
        (dg("1830", "8", ("8",)), dg("2810", "6.1", ("6.1",)), True),
    ],
)  # fmt: skip
def test_the_mixed_loading_table_and_its_notes(first: dict[str, Any], second: dict[str, Any],
                                               allowed: bool) -> None:  # fmt: skip
    assert (_pair(first, second) == []) is allowed
    assert (_pair(second, first) == []) is allowed


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("first", "second", "allowed"),
    [
        (("0029", "1.1B"), ("0081", "1.1D"), False),
        (("0005", "1.1F"), ("0005", "1.1F"), True),
        (("0160", "1.1C"), ("0009", "1.2G"), True),
        (("0486", "1.6N"), ("0486", "1.6N"), True),
        (("0486", "1.6N"), ("0496", "1.6N"), False),
        (("0486", "1.6N"), ("0081", "1.1D"), True),
        (("0248", "1.2L"), ("0248", "1.2L"), True),
        (("0248", "1.2L"), ("0249", "1.3L"), False),
        (("0012", "1.4S"), ("0004", "1.1A"), False),
        (("0012", "1.4S"), ("0081", "1.1D"), True),
    ],
)  # fmt: skip
def test_class_1_follows_the_compatibility_groups(first: tuple[str, str],
                                                  second: tuple[str, str], allowed: bool
                                                  ) -> None:  # fmt: skip
    def explosive(un: str, code: str) -> dict[str, Any]:
        division = code[2]
        label = "1" if division in "123" else f"1.{division}"
        return dg(un, "1", (label,), code)

    assert (_pair(explosive(*first), explosive(*second)) == []) is allowed


@pytest.mark.req("AD-01")
def test_class_1_without_a_fitting_classification_code_cannot_be_checked() -> None:
    assert _pair(dg("0012", "1", ("1.4",)), FLAMMABLE)
    mismatch = _pair(dg("0012", "1", ("1",), "1.4S"), FLAMMABLE)
    assert "needs the primary label 1.4" in mismatch[0].message


@pytest.mark.req("AD-01")
def test_limited_and_excepted_quantities() -> None:
    limited = dg("1263", "3", (), limited_quantity=True)
    assert _pair(limited, EXPLOSIVE)
    assert _pair(limited, dg("0503", "1", ("1.4",), "1.4G")) == []
    assert _pair(limited, dg("0161", "1", ("1",), "1.3C")) == []
    assert _pair(dg("1263", "3", (), excepted_quantity=True), EXPLOSIVE) == []


@pytest.mark.req("AD-01")
def test_labelled_goods_without_labels_cannot_be_checked() -> None:
    found = _pair(dg("1203", "3", ()), FLAMMABLE)
    assert "danger labels are unknown" in found[0].message


# --- AD-02: food separation (ADR 7.5.4) -----------------------------------------------------

TOXIC = dg("2810", "6.1", ("6.1",))
FOOD = box(categories=("food",))


def _food(found: Any) -> list[Any]:
    return of(found, ViolationCode.FOOD_SEPARATION, "ADR 7.5.4 needs")


@pytest.mark.req("AD-02")
@pytest.mark.parametrize(("gap", "rejected"), [(79.99, True), (80 - T / 2, False), (80, False)])
def test_toxic_goods_stay_0_8_m_from_food(gap: float, rejected: bool) -> None:
    found = check([unit(TOXIC, 0), unit(FOOD, 50 + gap)])
    assert bool(_food(found)) is rejected


@pytest.mark.req("AD-02")
def test_the_distance_is_euclidean() -> None:
    assert _food(check([unit(TOXIC, 0, 0), unit(FOOD, 110, 110)])) == []
    assert _food(check([unit(TOXIC, 0, 0), unit(FOOD, 100, 100)]))


@pytest.mark.req("AD-02")
def test_toxic_goods_and_food_are_never_stacked() -> None:
    assert _food(check([unit(FOOD, 0), unit(TOXIC, 0, 0, 50)]))
    assert _food(check([unit(TOXIC, 0), unit(FOOD, 0, 0, 50)]))


def _wall(height: float = 50, width: float = 50, y: float = 0) -> dict[str, Any]:
    return unit(box((30, width, height)), 60, y)


@pytest.mark.req("AD-02")
def test_unlabelled_packages_in_between_separate_them() -> None:
    assert _food(check([unit(TOXIC, 0), _wall(), unit(FOOD, 100)])) == []
    assert _food(check([unit(TOXIC, 0), _wall(height=49), unit(FOOD, 100)]))
    assert _food(check([unit(TOXIC, 0), _wall(width=40), unit(FOOD, 100)]))
    toxic_wall = unit(dg("3245", "9", ("9",), size=(30, 50, 50)), 60)
    assert _food(check([unit(TOXIC, 0), toxic_wall, unit(FOOD, 100)]))


@pytest.mark.req("AD-02")
def test_a_bulkhead_separates_them_but_only_a_forbidden_one() -> None:
    def vehicle(forbidden: bool) -> dict[str, Any]:
        data = copy.deepcopy(CURTAIN)
        zone: dict[str, Any] = {"label": "wall", "kind": "bulkhead", "forbidden": forbidden,
                                "region": {"origin": {"x_cm": 60, "y_cm": 0, "z_cm": 0},
                                           "size": {"length_cm": 5, "width_cm": 240,
                                                    "height_cm": 240}}}  # fmt: skip
        if not forbidden:
            zone["max_load_kg"] = 100
        data["zones"] = [zone]
        return data

    units = [unit(TOXIC, 0), unit(FOOD, 100)]
    assert _food(check(units, vehicle(True))) == []
    assert _food(check(units, vehicle(False)))


@pytest.mark.req("AD-02")
@pytest.mark.parametrize(
    ("toxic", "food", "rejected"),
    [
        (TOXIC, box(categories=()), True),
        (TOXIC, box(categories=("pharmaceutical",)), True),
        (TOXIC, box(categories=("general",)), False),
        (dg("1992", "3", ("3", "6.1")), FOOD, True),
        (dg("2212", "9", ("9",)), box(categories=("animal_feed",)), True),
        (dg("2810", "6.1", (), limited_quantity=True), FOOD, True),
        (dg("3480", "9", ("9A",)), FOOD, False),
    ],
)  # fmt: skip
def test_what_counts_as_toxic_and_as_food(toxic: dict[str, Any], food: dict[str, Any],
                                          rejected: bool) -> None:  # fmt: skip
    assert bool(_food(check([unit(toxic, 0), unit(food, 60)]))) is rejected


# --- CO-01, CO-02: content compatibility ----------------------------------------------------


def _compat(found: Any) -> list[Any]:
    return [
        v for v in of(found, ViolationCode.FOOD_SEPARATION) if "ADR 7.5.4 needs" not in v.message
    ]


@pytest.mark.req("CO-01")
def test_a_separated_pair_needs_its_distance_or_a_partition() -> None:
    odorous = box(categories=("general",), contents={"fragility": "low",
                                                     "categories": ["general"],
                                                     "emits_odour": True})  # fmt: skip
    assert _compat(check([unit(odorous, 0), unit(FOOD, 70)]))
    assert _compat(check([unit(odorous, 0), unit(FOOD, 100)])) == []
    # A row of boxes does not stop an odour; it does count between chemicals and food.
    assert _compat(check([unit(odorous, 0), _wall(), unit(FOOD, 90)]))
    chemical = box(categories=("chemical",))
    assert _compat(check([unit(chemical, 0), _wall(), unit(FOOD, 90)])) == []
    assert _compat(check([unit(chemical, 0), unit(FOOD, 90)]))


@pytest.mark.req("CO-02")
def test_never_above_holds_at_any_height() -> None:
    liquid = box(categories=("liquid",))
    found = _compat(check([unit(FOOD, 0), unit(box(), 0, 0, 50), unit(liquid, 0, 0, 100)]))
    assert any("is above" in v.message for v in found)
    assert _compat(check([unit(liquid, 0), unit(FOOD, 0, 0, 50)])) == []


@pytest.mark.req("CO-01")
def test_a_forbidden_pair_is_rejected_anywhere_in_the_vehicle() -> None:
    data = COMPAT.model_dump()
    forbidden = {"a": "textile", "b": "glass", "relation": "forbidden", "source": "test"}
    data["pairs"] = [*data["pairs"], forbidden]
    strict = CompatibilityData.model_validate(data)
    found = check([unit(box(categories=("textile",)), 0), unit(box(categories=("glass",)), 500)],
                  compatibility=strict)  # fmt: skip
    assert any("may not travel together" in v.message for v in _compat(found))


# --- AD-04: accessible, never under a load --------------------------------------------------


def _access(found: Any) -> list[Any]:
    return of(found, ViolationCode.DANGEROUS_GOODS, "(AD-04)")


@pytest.mark.req("AD-04")
def test_dangerous_goods_stay_accessible_and_never_under_a_load() -> None:
    assert _access(check([unit(FLAMMABLE, 0), unit(box(), 0, 0, 50)]))
    assert _access(check([unit(FLAMMABLE, 550, 100)], BOX_VAN)) == []
    buried = [unit(FLAMMABLE, 0, 100), unit(box(), 100, 100), unit(box(), 0, 0),
              unit(box(), 0, 190)]  # fmt: skip
    assert _access(check(buried, CURTAIN))
    assert _access(check(buried[:2], CURTAIN)) == []


@pytest.mark.req("AD-04")
def test_chemicals_are_kept_accessible_too() -> None:
    chemical = box(categories=("chemical",))
    assert _access(check([unit(chemical, 0, 100), unit(box(), 100, 100)], BOX_VAN))


# --- TE-01: temperature ---------------------------------------------------------------------


def reefer(low: float | None, high: float | None, atp: str | None = None,
           zones: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
    data = copy.deepcopy(BOX_VAN)
    data["body_type"] = "reefer"
    if low is not None:
        data["body_temperature_min_c"], data["body_temperature_max_c"] = low, high
    if atp is not None:
        data["atp_class"] = atp
    if zones:
        data["zones"] = zones
    return data


def chilled(low: float | None, high: float | None) -> dict[str, Any]:
    return box(contents={"fragility": "low", "categories": ["food"],
                         "temperature_min_c": low, "temperature_max_c": high})  # fmt: skip


def _temp(found: Any) -> list[Any]:
    return of(found, ViolationCode.TEMPERATURE)


@pytest.mark.req("TE-01")
@pytest.mark.parametrize(
    ("item", "body", "rejected"),
    [((2, 8), (3, 6), False), ((2, 8), (0, 6), True), ((2, 8), (2, 8), False),
     ((None, 25), (15, 25), False), ((None, 25), (15, 26), True), ((-25, None), (-30, -20), True)],
)  # fmt: skip
def test_the_band_kept_must_lie_within_the_units_range(
    item: tuple[float | None, float | None], body: tuple[float, float], rejected: bool
) -> None:
    found = check([unit(chilled(*item), 0)], reefer(*body))
    assert bool(_temp(found)) is rejected


@pytest.mark.req("TE-01")
def test_a_unit_with_a_range_needs_a_temperature_controlled_body() -> None:
    assert "keeps no temperature band" in _temp(check([unit(chilled(2, 8), 0)], BOX_VAN))[0].message
    assert _temp(check([unit(box(), 0)], BOX_VAN)) == []


@pytest.mark.req("TE-01")
def test_compartments_hold_their_own_band() -> None:
    def zone(label: str, x: float, low: float, high: float) -> dict[str, Any]:
        return {
            "label": label,
            "kind": "temperature_compartment",
            "forbidden": False,
            "temperature_min_c": low,
            "temperature_max_c": high,
            "region": {
                "origin": {"x_cm": x, "y_cm": 0, "z_cm": 0},
                "size": {"length_cm": 300, "width_cm": 240, "height_cm": 240},
            },
        }

    vehicle = reefer(-25, 8, zones=[zone("frozen", 0, -25, -18), zone("chilled", 300, 2, 8)])
    assert _temp(check([unit(chilled(2, 8), 400)], vehicle)) == []
    assert _temp(check([unit(chilled(2, 8), 100)], vehicle))
    straddling = _temp(check([unit(chilled(2, 8), 280)], vehicle))
    assert "exactly one temperature compartment" in straddling[0].message


@pytest.mark.req("TE-01")
@pytest.mark.parametrize(
    ("atp", "body", "item", "rejected"),
    [("FRC", (-25, -20), (-30, -18), True), ("FRC", (-20, -18), (-30, -18), False),
     ("FRA", (2, 8), (2, 8), False), ("FRA", (-5, 0), (-10, 5), True),
     ("IN", (2, 8), (2, 8), True), ("XYZ", (2, 8), (2, 8), True),
     ("CNA", (15, 20), (10, 25), False), ("CNA", (2, 8), (2, 8), True),
     ("RRB", (-10, -5), (-20, 0), False), ("RRA", (2, 6), (0, 8), True)],
)  # fmt: skip
def test_the_atp_class_must_hold_the_band(atp: str, body: tuple[float, float],
                                          item: tuple[float, float], rejected: bool
                                          ) -> None:  # fmt: skip
    found = check([unit(chilled(*item), 0)], reefer(*body, atp=atp))
    assert bool(_temp(found)) is rejected


# --- AD-05 reminder and global properties ---------------------------------------------------


@pytest.mark.req("AD-05")
def test_dangerous_goods_always_bring_the_safety_adviser_reminder() -> None:
    found = check([unit(FLAMMABLE, 0)])
    reminders = of(found, ViolationCode.ADR_REVIEW_REQUIRED)
    assert [v.severity for v in reminders] == [Severity.WARNING]
    assert of(check([unit(box(), 0)]), ViolationCode.ADR_REVIEW_REQUIRED) == []


def test_an_empty_plan_has_no_violations() -> None:
    empty = LoadPlan.model_validate({
        "name": "p", "vehicle": CURTAIN,
        "load_list": {"name": "l", "lines": [{"id": "L0", "article": box(),
                                              "priority": "optional"}]},
        "unplaced": [{"unit_id": "L0/1", "reason": "no_space"}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip
    assert check_cargo(empty, COMPAT, ADR) == ()


@st.composite
def mixed_plans(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Grid plans with dangerous goods, food, chemicals and general goods on three stops."""
    kinds = [box(), FOOD, box(categories=("chemical",)), TOXIC, FLAMMABLE]
    cells = draw(st.lists(st.tuples(st.integers(0, 11), st.integers(0, 3), st.integers(0, 1)),
                          min_size=1, max_size=10, unique=True))  # fmt: skip
    return [unit(draw(st.sampled_from(kinds)), i * 50, j * 50, k * 50,
                 stop=draw(st.integers(1, 3))) for i, j, k in cells]  # fmt: skip


@pytest.mark.req("AD-01")
@pytest.mark.req("CO-01")
@given(units=mixed_plans(), seed=st.randoms(use_true_random=False))
def test_the_result_is_deterministic_and_independent_of_the_unit_order(
    units: list[dict[str, Any]], seed: Any
) -> None:
    first = check(units, BOX_VAN)
    assert [v.model_dump_json() for v in first] == [v.model_dump_json()
                                                     for v in check(units, BOX_VAN)]  # fmt: skip
    shuffled = list(units)
    seed.shuffle(shuffled)

    def described(found: Any, order: list[dict[str, Any]]) -> set[tuple[str, frozenset[int]]]:
        index = {f"L{n}/1": id(u) for n, u in enumerate(order)}
        return {(v.code.value, frozenset(index[u] for u in v.unit_ids)) for v in found
                if v.code is not ViolationCode.ADR_REVIEW_REQUIRED}  # fmt: skip

    assert described(first, units) == described(check(shuffled, BOX_VAN), shuffled)


# --- review findings ------------------------------------------------------------------------


@pytest.mark.req("LI-04")
def test_a_unit_without_any_way_out_cannot_be_verified() -> None:
    side_only = copy.deepcopy(CURTAIN)
    side_only["openings"] = [{"wall": "left", "offset_cm": 300, "width_cm": 300,
                              "height_cm": 240}]  # fmt: skip
    found = of(check([unit(box(), 0, 0, stop=1), unit(box(), 400, 0, stop=2)], side_only),
               ViolationCode.DELIVERY_ORDER)  # fmt: skip
    assert ["cannot be verified" in v.message for v in found] == [True]


@pytest.mark.req("AD-02")
def test_staggered_walls_and_the_length_tolerance_are_accepted() -> None:
    # Toxic at y 0-50, food at y 50-100: the wall must cover y 0-100 between x 50 and 100.
    staggered = [unit(TOXIC, 0, 0), unit(box((20, 50, 50)), 55, 0),
                 unit(box((20, 50, 50)), 75, 50), unit(FOOD, 100, 50)]  # fmt: skip
    assert _food(check(staggered)) == []
    short = [unit(TOXIC, 0), unit(box((30, 50, 50 - T / 2)), 60), unit(FOOD, 100)]
    assert _food(check(short)) == []


@pytest.mark.req("AD-02")
@pytest.mark.req("CO-01")
def test_a_toxic_unit_next_to_food_is_reported_once() -> None:
    found = of(check([unit(TOXIC, 0), unit(FOOD, 60)]), ViolationCode.FOOD_SEPARATION)
    assert len(found) == 1


@pytest.mark.req("TE-01")
def test_a_band_without_atp_class_is_flagged() -> None:
    found = check([unit(chilled(2, 8), 0)], reefer(3, 6))
    assert [v.code for v in found] == [ViolationCode.ESTIMATED_DATA]
    assert check([unit(chilled(2, 8), 0)], reefer(3, 6, atp="FRA")) == ()


def _food_oracle(toxic: tuple[int, int], food: tuple[int, int],
                 walls: set[tuple[int, int]]) -> bool:  # fmt: skip
    """Violation of ADR 7.5.4 on a one-layer grid of 50 cm cubes, by cell reasoning."""
    (i1, j1), (i2, j2) = toxic, food
    dx = max(0, abs(i1 - i2) - 1) * 50
    dy = max(0, abs(j1 - j2) - 1) * 50
    if (dx * dx + dy * dy) ** 0.5 >= 80:
        return False

    def wall(a1: int, a2: int, b1: int, b2: int, cell: Any) -> bool:
        if abs(a1 - a2) < 2:
            return False
        between = range(min(a1, a2) + 1, max(a1, a2))
        return all(any(cell(a, b) in walls for a in between)
                   for b in range(min(b1, b2), max(b1, b2) + 1))  # fmt: skip

    along_x = wall(i1, i2, j1, j2, lambda a, b: (a, b))
    along_y = wall(j1, j2, i1, i2, lambda a, b: (b, a))
    return not (along_x or along_y)


@pytest.mark.req("AD-02")
@pytest.mark.req("CO-01")
@given(cells=st.lists(st.tuples(st.integers(0, 7), st.integers(0, 4)), min_size=2, max_size=12,
                      unique=True))  # fmt: skip
def test_food_separation_matches_a_cell_oracle(cells: list[tuple[int, int]]) -> None:
    toxic, food, *walls = cells
    units = [unit(TOXIC, toxic[0] * 50, toxic[1] * 50), unit(FOOD, food[0] * 50, food[1] * 50)]
    units += [unit(box(), i * 50, j * 50) for i, j in walls]
    assert bool(_food(check(units))) is _food_oracle(toxic, food, set(walls))


@pytest.mark.req("AD-01")
def test_five_hundred_units_are_checked_in_time() -> None:
    big = copy.deepcopy(BOX_VAN)
    big["interior"] = {"length_cm": 1360, "width_cm": 245, "height_cm": 270}
    big["openings"] = [{"wall": "rear", "width_cm": 245, "height_cm": 270}]
    kinds = [box(), FOOD, box(categories=("chemical",)), box(categories=("textile",))]
    units = [unit(kinds[n % 4], n % 27 * 50, (n // 27) % 4 * 50 + 20, n // 108 * 50,
                  stop=1 + n % 5) for n in range(500)]  # fmt: skip
    p = plan(units, big)
    start = time.perf_counter()
    check_cargo(p, COMPAT, ADR)
    assert time.perf_counter() - start < 15.0  # under 1 s normally; coverage slows it down


# --- AD-01, AD-02: ADR table A (ADR-0059) ---------------------------------------------------
# Made-up rows, not copied from ADR table A.


def _row(un: str, adr_class: str, code: str, group: str, labels: tuple[str, ...],
         **extra: Any) -> TableARow:  # fmt: skip
    return TableARow.model_validate({
        "un_number": un, "adr_class": adr_class, "classification_code": code,
        "packing_group": group, "labels": labels, "page": 3, "transport_category": 2,
        **extra})  # fmt: skip


_ROWS = (
    _row("1203", "3", "F1", "II", ("3",), tunnel_code="D/E"),
    _row("2810", "6.1", "T1", "III", ("6.1",)),
    _row("3077", "9", "M7", "III", ("9",), stowage_codes=("CV28",)),
    _row("3241", "4.1", "SR1", "III", ("4.1", "1")),
)


def _with_table(verified: bool = False) -> AdrTables:
    data = AdrTableA.model_validate({
        "id": "TEST-TABLE-A", "edition": ADR.edition, "version": "2025.1",
        "valid_from": "2025-01-01", "source": "made-up rows for tests", "source_sha256": "c" * 64,
        "verified": verified, "rows": sorted(_ROWS, key=row_key)})  # fmt: skip
    return ADR.model_copy(update={"table_a": data})


def _check_a(units: list[dict[str, Any]], verified: bool = False) -> Any:
    return check_cargo(plan(units), COMPAT, _with_table(verified))


@pytest.mark.req("AD-01")
def test_a_declaration_contradicting_table_a_is_a_hard_error_citing_the_table() -> None:
    wrong = dg("1203", "3", ("3",), "F1", packing_group="I")
    errors = of(_check_a([unit(wrong, 0)]), ViolationCode.ADR_DECLARATION)
    assert len(errors) == 1
    assert errors[0].severity is Severity.ERROR
    assert ViolationCode.ADR_DECLARATION in HARD_CONSTRAINT_CODES
    assert "TEST-TABLE-A 2025.1, ADR 2025, not verified, page 3" in errors[0].message
    assert "packing group (packing_group: declared I; table II)" in errors[0].message
    right = dg("1203", "3", ("3",), "F1", packing_group="II", tunnel_code="D/E")
    assert of(_check_a([unit(right, 0)]), ViolationCode.ADR_DECLARATION) == []


@pytest.mark.req("AD-01")
@pytest.mark.req("DM-03")
def test_an_unknown_un_number_or_a_missing_table_is_flagged_as_a_warning() -> None:
    unknown = dg("1830", "8", ("8",), packing_group="II")
    found = of(_check_a([unit(unknown, 0)]), ViolationCode.ADR_UNKNOWN_UN)
    assert [v.severity for v in found] == [Severity.WARNING]
    assert "UN number not in the table; conservative defaults kept" in found[0].message
    without = of(check([unit(unknown, 0)]), ViolationCode.ADR_UNKNOWN_UN)
    assert "no table A loaded" in without[0].message


@pytest.mark.req("AD-01")
def test_labels_derived_from_a_verified_table_drive_the_mixed_loading_check() -> None:
    bare = dg("3241", "4.1", (), "SR1", packing_group="III")
    flammable = dg("1203", "3", ("3",), "F1", packing_group="II", tunnel_code="D/E")
    found = check_cargo(plan([unit(bare, 0), unit(flammable, 300)]), COMPAT, _with_table(True))
    assert of(found, ViolationCode.ADR_TABLE_A_ADJUSTED, "danger labels taken from the table")
    assert of(found, ViolationCode.ADR_DECLARATION) == []
    assert [v for v in of(found, ViolationCode.DANGEROUS_GOODS) if "(AD-04)" not in v.message]
    unverified = of(_check_a([unit(bare, 0)]), ViolationCode.ADR_DECLARATION)
    assert unverified  # unverified data never fill in labels (ADR-0059 rule 5)


@pytest.mark.req("AD-02")
@pytest.mark.parametrize(
    ("goods", "verified", "rejected"),
    [
        (dg("3077", "9", ("9",), "M7", packing_group="III"), True, True),
        (dg("3077", "9", ("9",), "M7", packing_group="III"), False, True),
        (dg("2810", "6.1", ("6.1",), "T1", packing_group="III"), False, True),
        (dg("2810", "6.1", ("6.1",), "T1", packing_group="III"), True, False),
    ],
)  # fmt: skip
def test_cv28_of_table_a_decides_the_food_separation(goods: dict[str, Any], verified: bool,
                                                     rejected: bool) -> None:  # fmt: skip
    found = _check_a([unit(goods, 0), unit(FOOD, 60)], verified)
    assert bool(_food(found)) is rejected
