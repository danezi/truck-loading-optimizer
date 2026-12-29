"""Tests for tlo_domain.load_list (plan step P1.04).

Acceptance criteria: a load list expands to individual load units deterministically (same order
every time); stops are ordered and every unit references an existing stop.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain import load_list as ll


def box(reference: str = "MB", length: float = 60) -> dict[str, Any]:
    return {"reference": reference, "designation": reference, "gross_mass_kg": 15,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": 40,
                                              "height_cm": 40}}}  # fmt: skip


def list_data(**overrides: Any) -> dict[str, Any]:
    """A two-stop delivery with a bed that can be dismantled."""
    data: dict[str, Any] = {
        "name": "Tour 12",
        "stops": [
            {"id": "S2", "sequence": 2, "name": "Customer B"},
            {"id": "S1", "sequence": 1, "name": "Customer A"},
        ],
        "lines": [
            {"id": "boxes", "article": box(), "quantity": 3, "stop_id": "S1", "group": "kitchen",
             "priority": "mandatory", "position_wishes": ["near_doors"], "remarks": "fragile"},
            {"id": "bed", "article": box("BED", 200), "stop_id": "S2", "priority": "desired",
             "dismantled_parts": [{"article": box("FRAME", 190), "quantity": 2},
                                  {"article": box("SLATS", 100)}]},
            {"id": "bike", "article": box("BIKE", 170), "stop_id": "S2", "priority": "optional",
             "position_wishes": ["on_top", "left_side"]},
        ],
    }  # fmt: skip
    data.update(overrides)
    return data


@pytest.mark.req("LI-01", "LI-04", "SA-06", "SA-07")
def test_valid_list_round_trips() -> None:
    load_list = ll.LoadList.model_validate(list_data())
    text = load_list.model_dump_json()
    assert ll.LoadList.model_validate_json(text) == load_list
    assert ll.LoadList.model_validate_json(text).model_dump_json() == text


@pytest.mark.req("LI-01")
def test_expansion_gives_one_unit_per_item_in_list_order() -> None:
    units = ll.LoadList.model_validate(list_data()).expand()
    assert [u.id for u in units] == ["boxes/1", "boxes/2", "boxes/3", "bed/1", "bike/1"]
    assert {u.variant for u in units} == {ll.LineVariant.ASSEMBLED}
    first = units[0]
    assert (first.stop_id, first.stop_sequence, first.group, first.priority) == (
        "S1",
        1,
        "kitchen",
        ll.Priority.MANDATORY,
    )
    assert first.position_wishes == (ll.PositionWish.NEAR_DOORS,)


@pytest.mark.req("LI-05")
def test_dismantled_form_replaces_the_object_by_its_parts() -> None:
    units = ll.LoadList.model_validate(list_data()).expand(dismantle=frozenset({"bed"}))
    bed = [u for u in units if u.line_id == "bed"]
    assert [u.id for u in bed] == ["bed/1/1/1", "bed/1/1/2", "bed/1/2/1"]
    assert [u.article.reference for u in bed] == ["FRAME", "FRAME", "SLATS"]
    assert {u.variant for u in bed} == {ll.LineVariant.DISMANTLED}


@pytest.mark.req("LI-05")
@pytest.mark.parametrize(("line", "message"), [("sofa", "unknown line"), ("bike", "no dismantled")])
def test_dismantling_needs_a_dismantled_form(line: str, message: str) -> None:
    load_list = ll.LoadList.model_validate(list_data())
    with pytest.raises(ll.LoadListExpansionError, match=message):
        load_list.expand(dismantle=frozenset({line}))


@pytest.mark.req("LI-01", "LI-05", "OP-05")
@given(data=st.data())
def test_expansion_is_deterministic(data: st.DataObject) -> None:
    quantities = data.draw(st.lists(st.integers(1, 4), min_size=1, max_size=5))
    part_counts = data.draw(
        st.lists(st.lists(st.integers(1, 3), min_size=1, max_size=3), min_size=len(quantities),
                 max_size=len(quantities))
    )  # fmt: skip
    lines = [
        {"id": f"L{i}", "article": box(f"A{i}"), "quantity": q,
         "dismantled_parts": [{"article": box(f"P{j}"), "quantity": c}
                              for j, c in enumerate(part_counts[i])]}
        for i, q in enumerate(quantities)
    ]  # fmt: skip
    dismantle = frozenset(data.draw(st.sets(st.sampled_from([f"L{i}" for i in range(len(lines))]))))
    first = ll.LoadList.model_validate({"name": "x", "lines": lines}).expand(dismantle)
    again = ll.LoadList.model_validate({"name": "x", "lines": lines}).expand(dismantle)
    assert first == again
    ids = [u.id for u in first]
    assert len(ids) == len(set(ids))
    expected = sum(
        q * (sum(part_counts[i]) if f"L{i}" in dismantle else 1) for i, q in enumerate(quantities)
    )
    assert len(first) == expected
    for unit in first:
        assert unit.id.startswith(unit.line_id + "/")
        assert (unit.variant is ll.LineVariant.DISMANTLED) == (unit.line_id in dismantle)


@pytest.mark.req("LI-04")
def test_stops_are_ordered_by_sequence() -> None:
    load_list = ll.LoadList.model_validate(list_data())
    assert [s.id for s in load_list.ordered_stops()] == ["S1", "S2"]


@pytest.mark.req("LI-04")
@given(data=st.data())
def test_every_unit_references_an_existing_stop(data: st.DataObject) -> None:
    stop_count = data.draw(st.integers(min_value=1, max_value=5))
    stops = [{"id": f"S{i}", "sequence": i} for i in range(1, stop_count + 1)]
    lines = [
        {"id": f"L{i}", "article": box(), "quantity": data.draw(st.integers(1, 3)),
         "stop_id": data.draw(st.sampled_from([s["id"] for s in stops]))}
        for i in range(data.draw(st.integers(min_value=1, max_value=6)))
    ]  # fmt: skip
    load_list = ll.LoadList.model_validate({"name": "x", "stops": stops, "lines": lines})
    sequence = {s.id: s.sequence for s in load_list.stops}
    for unit in load_list.expand():
        assert unit.stop_id in sequence
        assert unit.stop_sequence == sequence[unit.stop_id]


@pytest.mark.req("LI-04")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"stops": [{"id": "S1", "sequence": 1}, {"id": "S1", "sequence": 2}]}, "identifiers"),
        ({"stops": [{"id": "S1", "sequence": 1}, {"id": "S2", "sequence": 1}]}, "sequence"),
        ({"stops": [{"id": "S1", "sequence": 0}]}, "greater than or equal to 1"),
    ],
)
def test_inconsistent_stops_are_rejected(change: dict[str, Any], message: str) -> None:
    lines = [{"id": "a", "article": box(), "stop_id": "S1"}]
    with pytest.raises(ValidationError, match=message):
        ll.LoadList.model_validate({"name": "x", "lines": lines, **change})


@pytest.mark.req("LI-04")
def test_a_line_must_name_an_existing_stop() -> None:
    data = list_data()
    data["lines"][0]["stop_id"] = "S9"
    with pytest.raises(ValidationError, match="unknown stop S9"):
        ll.LoadList.model_validate(data)
    data["lines"][0]["stop_id"] = None
    with pytest.raises(ValidationError, match="needs a stop"):
        ll.LoadList.model_validate(data)


@pytest.mark.req("LI-01", "SA-06")
def test_a_list_without_stops_has_one_destination() -> None:
    lines = [{"id": "a", "article": box()}]
    load_list = ll.LoadList.model_validate({"name": "Move", "lines": lines})
    unit = load_list.expand()[0]
    assert (unit.stop_id, unit.stop_sequence) == (None, None)
    assert unit.priority is ll.Priority.MANDATORY  # unmarked lines must be loaded or reported


@pytest.mark.req("LI-01", "SA-06", "SA-07")
@pytest.mark.parametrize(
    ("line", "message"),
    [
        ({"id": "a/b"}, "pattern"),
        ({"id": "a", "quantity": 0}, "greater than or equal to 1"),
        ({"id": "a", "quantity": 10_001}, "less than or equal to 10000"),
        ({"id": "a", "position_wishes": ["on_floor", "on_top"]}, "contradict"),
        ({"id": "a", "position_wishes": ["left_side", "right_side"]}, "contradict"),
        ({"id": "a", "position_wishes": ["near_doors", "near_doors"]}, "must not repeat"),
        ({"id": "a", "dismantled_parts": []}, "at least one part"),
        ({"id": "a", "priority": "urgent"}, "priority"),
    ],
)
def test_inconsistent_lines_are_rejected(line: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ll.LoadLine.model_validate({"article": box(), **line})


@pytest.mark.req("LI-01")
def test_line_identifiers_must_be_unique() -> None:
    lines = [{"id": "a", "article": box()}, {"id": "a", "article": box()}]
    with pytest.raises(ValidationError, match="line identifiers must be unique"):
        ll.LoadList.model_validate({"name": "x", "lines": lines})


@pytest.mark.req("LI-01")
def test_a_list_needs_a_line() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        ll.LoadList.model_validate({"name": "x", "lines": []})


@pytest.mark.req("LI-01")
def test_a_line_may_hold_up_to_the_unit_cap() -> None:
    line = ll.LoadLine.model_validate({"id": "a", "article": box(), "quantity": ll.MAX_UNITS})
    assert line.quantity == 10_000
    assert ll.LoadLine.model_validate({"id": "b", "article": box(), "quantity": 5_000})


@pytest.mark.req("LI-01")
def test_the_list_is_capped_in_units() -> None:
    lines = [{"id": "a", "article": box(), "quantity": 6_000},
             {"id": "b", "article": box(), "quantity": 4_000}]  # fmt: skip
    assert len(ll.LoadList.model_validate({"name": "x", "lines": lines}).expand()) == ll.MAX_UNITS
    lines[1]["quantity"] = 4_001
    with pytest.raises(ValidationError, match="at most 10000"):
        ll.LoadList.model_validate({"name": "x", "lines": lines})


@pytest.mark.req("LI-05")
def test_dismantling_is_capped_before_units_are_built() -> None:
    parts = [{"article": box("P"), "quantity": 1000}]
    lines = [{"id": "a", "article": box(), "quantity": 11, "dismantled_parts": parts}]
    load_list = ll.LoadList.model_validate({"name": "x", "lines": lines})
    with pytest.raises(ll.LoadListExpansionError, match="11000 units"):
        load_list.expand(frozenset({"a"}))


@pytest.mark.req("LI-01")
def test_line_and_part_counts_are_bounded() -> None:
    lines = [{"id": f"L{i}", "article": box()} for i in range(2001)]
    with pytest.raises(ValidationError, match="at most 2000 items"):
        ll.LoadList.model_validate({"name": "x", "lines": lines})
    parts = [{"article": box()}] * 101
    with pytest.raises(ValidationError, match="at most 100 items"):
        ll.LoadLine.model_validate({"id": "a", "article": box(), "dismantled_parts": parts})


def unit_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"id": "a/1", "line_id": "a", "article": box(), "stop_id": "S1",
                            "stop_sequence": 1, "group": None, "priority": "mandatory",
                            "position_wishes": [], "remarks": "fragile",
                            "variant": "assembled"}  # fmt: skip
    data.update(overrides)
    return data


@pytest.mark.req("LI-01")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"stop_sequence": None}, "go together"),
        ({"stop_id": None}, "go together"),
        ({"id": "b/1"}, "does not match"),
        ({"id": "a/1/1/1"}, "does not match"),
        ({"variant": "dismantled"}, "does not match"),
        ({"id": "a/0"}, "positive integers"),
        ({"id": "a/x"}, "positive integers"),
    ],
)
def test_inconsistent_expanded_units_are_rejected(change: dict[str, Any], message: str) -> None:
    assert ll.ExpandedUnit.model_validate(unit_data())
    with pytest.raises(ValidationError, match=message):
        ll.ExpandedUnit.model_validate(unit_data(**change))


@pytest.mark.req("LI-01")
def test_remarks_reach_the_units() -> None:
    units = ll.LoadList.model_validate(list_data()).expand()
    assert units[0].remarks == "fragile"


@pytest.mark.req("CA-04")
def test_a_unit_value_is_finite_and_never_negative() -> None:
    from tlo_domain.load_list import LoadLine

    article = {"reference": "A", "designation": "Item", "gross_mass_kg": 10,
               "shape": {"kind": "box", "size": {"length_cm": 40, "width_cm": 30,
                                                 "height_cm": 30}}}  # fmt: skip
    for bad in (-1.0, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            LoadLine.model_validate({"id": "L", "article": article, "value": bad})
    line = LoadLine.model_validate({"id": "L", "article": article, "value": 12.5, "quantity": 2})
    assert line.value == 12.5


@pytest.mark.req("CA-04")
def test_assembled_units_carry_the_line_value_and_dismantled_parts_none() -> None:
    from tlo_domain.load_list import LoadList

    article = {"reference": "A", "designation": "Item", "gross_mass_kg": 10,
               "shape": {"kind": "box", "size": {"length_cm": 40, "width_cm": 30,
                                                 "height_cm": 30}}}  # fmt: skip
    data = LoadList.model_validate({"name": "l", "lines": [{
        "id": "L", "article": article, "value": 99.0,
        "dismantled_parts": [{"article": article, "quantity": 2}]}]})  # fmt: skip
    assert [u.value for u in data.expand()] == [99.0]
    assert [u.value for u in data.expand(frozenset({"L"}))] == [None, None]


# --- customer requirements and currency (P2.39, MA-08, ADR-0065) ----------------------------


@pytest.mark.req("MA-08")
@pytest.mark.parametrize(("wanted", "ok"), [
    ({"facing": {"face": "+L", "toward": "rear"}, "travel_axis": "L"}, True),
    ({"facing": {"face": "-W", "toward": "left"}, "travel_axis": "L"}, True),
    ({"facing": {"face": "+W", "toward": "rear"}, "travel_axis": "L"}, False),
    ({"facing": {"face": "+L", "toward": "right"}, "travel_axis": "L"}, False),
    ({"facing": {"face": "+H", "toward": "rear"}}, False),
    ({"travel_axis": "H"}, False),
])  # fmt: skip
def test_a_facing_must_agree_with_the_travel_axis(wanted: dict[str, Any], ok: bool) -> None:
    if ok:
        assert ll.CustomerRequirements.model_validate(wanted).directed
    else:
        with pytest.raises(ValidationError):
            ll.CustomerRequirements.model_validate(wanted)


@pytest.mark.req("MA-08")
def test_accessibility_alone_fixes_no_direction() -> None:
    assert not ll.CustomerRequirements(accessible=True).directed
    with pytest.raises(ValidationError):
        ll.CustomerRequirements.model_validate({"accessible": 1})


@pytest.mark.req("MA-08")
@pytest.mark.parametrize(("currency", "ok"), [("EUR", True), ("CHF", True), ("eur", False),
                                              ("EURO", False), ("", False)])  # fmt: skip
def test_the_currency_is_an_iso_4217_code(currency: str, ok: bool) -> None:
    if ok:
        assert ll.LoadList.model_validate(list_data(currency=currency)).currency == currency
    else:
        with pytest.raises(ValidationError):
            ll.LoadList.model_validate(list_data(currency=currency))


def _bed(wanted: dict[str, Any]) -> ll.LoadList:
    data = list_data()
    data["lines"][1]["customer_requirements"] = wanted
    return ll.LoadList.model_validate(data)


@pytest.mark.req("MA-08", "LI-05")
def test_a_line_with_a_loading_direction_is_never_dismantled() -> None:
    load_list = _bed({"travel_axis": "L"})
    with pytest.raises(ll.LoadListExpansionError, match="loading direction"):
        load_list.expand(dismantle=frozenset({"bed"}))
    (bed,) = [u for u in load_list.expand() if u.line_id == "bed"]
    assert bed.customer_requirements == ll.CustomerRequirements(travel_axis=ll.TravelAxis.L)


@pytest.mark.req("MA-08", "LI-05")
def test_dismantled_parts_keep_only_the_accessibility() -> None:
    parts = [u for u in _bed({"accessible": True}).expand(dismantle=frozenset({"bed"}))
             if u.line_id == "bed"]  # fmt: skip
    assert len(parts) == 3
    assert {u.customer_requirements for u in parts} == {ll.CustomerRequirements(accessible=True)}
    plain = list_data()
    units = ll.LoadList.model_validate(plain).expand(dismantle=frozenset({"bed"}))
    assert {u.customer_requirements for u in units} == {None}


@pytest.mark.req("MA-08", "LI-05")
def test_a_plan_cannot_carry_a_directed_line_dismantled() -> None:
    from tlo_domain.plan import LoadPlan

    vehicle = {"name": "V", "kind": "van", "body_type": "box",
               "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
               "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
               "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300,
                           "payload_kg": 1200},
               "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150,
                             "max_load_kg": 1850, "steering": True, "driven": True,
                             "tare_load_kg": 1300},
                            {"label": "r", "kind": "axle_group", "x_cm": 250,
                             "max_load_kg": 2000, "tare_load_kg": 1000}]}  # fmt: skip
    with pytest.raises(ValidationError, match="loading direction"):
        LoadPlan.model_validate({
            "name": "p", "vehicle": vehicle, "load_list": _bed({"travel_axis": "L"}),
            "dismantled_lines": ["bed"], "provenance": {"engine_version": "0.1.0", "seed": 1},
        })  # fmt: skip


# --- openings in use (ST-05, ADR-0067) ------------------------------------------------------


@pytest.mark.req("ST-05")
def test_undeclared_openings_mean_the_rear_only() -> None:
    load_list = ll.LoadList.model_validate(list_data())
    assert load_list.loading_openings is None
    assert load_list.sides_at_loading() == (ll.OpeningSide.REAR,)
    assert load_list.sides_at_stop("S1") == (ll.OpeningSide.REAR,)
    with pytest.raises(KeyError):
        load_list.sides_at_stop("S9")


@pytest.mark.req("ST-05")
@given(st.permutations(["top", "right", "left", "rear"]), st.integers(1, 4))
def test_declared_sides_are_stored_in_a_fixed_order(order: list[str], count: int) -> None:
    chosen = order[:count]
    stops = [{"id": "S2", "sequence": 2, "openings": chosen},
             {"id": "S1", "sequence": 1, "openings": list(reversed(chosen))}]  # fmt: skip
    load_list = ll.LoadList.model_validate(list_data(loading_openings=chosen, stops=stops))
    expected = tuple(s for s in ll.OpeningSide if s.value in chosen)
    assert load_list.sides_at_loading() == expected
    assert load_list.sides_at_stop("S1") == load_list.sides_at_stop("S2") == expected


@pytest.mark.req("ST-05")
@pytest.mark.parametrize(("sides", "message"), [
    (["rear", "rear"], "named once"),
    ([], "at least 1"),
    (["front"], "rear"),
])  # fmt: skip
def test_invalid_opening_sets_are_rejected(sides: list[str], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ll.LoadList.model_validate(list_data(loading_openings=sides))
    stops = [{"id": "S1", "sequence": 1, "openings": sides},
             {"id": "S2", "sequence": 2}]  # fmt: skip
    with pytest.raises(ValidationError, match=message):
        ll.LoadList.model_validate(list_data(stops=stops))
