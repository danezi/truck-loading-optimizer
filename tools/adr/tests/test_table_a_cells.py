"""Tests for tools/adr/table_a_cells.py: reading the cells of ADR table A (P2.31, ADR-0059)."""

from __future__ import annotations

import doctest
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import table_a_cells as cells


@pytest.mark.req("AD-01")
def test_the_examples_in_the_docstrings_hold() -> None:
    assert doctest.testmod(cells).failed == 0


@pytest.mark.req("AD-01")
@pytest.mark.parametrize("text", ["336", "03361", "UN0336", ""])
def test_a_malformed_un_number_stops_the_import(text: str) -> None:
    with pytest.raises(cells.CellError):
        cells.un_number(text)


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.4", ("1.4",)),
        ("2.1", ("2.1",)),
        ("4.1 + 1", ("4.1", "1")),
        ("9A", ("9A",)),
        ("7X+8", ("7A", "7B", "7C", "8")),
        ("\u2014", ()),
    ],
)
def test_labels_are_split_and_7x_expanded(text: str, expected: tuple[str, ...]) -> None:
    assert cells.labels(text) == expected


@pytest.mark.req("AD-01")
@pytest.mark.parametrize("text", ["6", "3+3", "10", "2.4"])
def test_an_unknown_or_repeated_label_stops_the_import(text: str) -> None:
    with pytest.raises(cells.CellError):
        cells.labels(text)


@pytest.mark.req("AD-01")
def test_codes_need_their_prefix() -> None:
    assert cells.codes("V12", "V") == ("V12",)
    with pytest.raises(cells.CellError):
        cells.codes("CV28", "V")
    with pytest.raises(cells.CellError):
        cells.codes("CV 28", "CV")
    with pytest.raises(cells.CellError):
        cells.special_provisions("274 see 3.3")


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("500 ml", {"value": 500.0, "unit": "ml"}),
        ("1 L", {"value": 1.0, "unit": "l"}),
        ("2,5 kg", {"value": 2.5, "unit": "kg"}),
        ("30 g", {"value": 30.0, "unit": "g"}),
    ],
)
def test_limited_quantities_keep_value_and_unit(text: str, expected: dict[str, object]) -> None:
    assert cells.limited_quantity(text) == (expected, None)


@pytest.mark.req("AD-01")
def test_a_limited_quantity_by_reference_is_stored_as_not_allowed_with_a_note() -> None:
    assert cells.limited_quantity("See SP 251") == ({"value": 0.0}, "7a: See SP 251")
    with pytest.raises(cells.CellError):
        cells.limited_quantity("5 litres")


@pytest.mark.req("AD-01", "AD-03")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0 (B)", (0, "B")),
        ("3\n(E)", (3, "E")),
        ("2 (C5000D)", (2, "C5000D")),
        ("1 ( B / D )", (1, "B/D")),
        ("-", (None, None)),
    ],
)
def test_transport_category_and_tunnel_code(text: str, expected: tuple[object, ...]) -> None:
    assert cells.transport(text) == expected


@pytest.mark.req("AD-03")
@pytest.mark.parametrize("text", ["5 (B)", "2 (F)", "2 D/E", "(D/E)"])
def test_a_malformed_transport_cell_stops_the_import(text: str) -> None:
    with pytest.raises(cells.CellError):
        cells.transport(text)


@pytest.mark.req("AD-01")
def test_excepted_quantity_and_hazard_id() -> None:
    assert cells.excepted_quantity(" E0 ") == "E0"
    with pytest.raises(cells.CellError):
        cells.excepted_quantity("E6")
    assert cells.hazard_id("33") == "33"
    with pytest.raises(cells.CellError):
        cells.hazard_id("X")
