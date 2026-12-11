"""Tests for the CSV and Excel import parser (plan step P1.29; SA-02, IN-06).

Acceptance criterion: malformed or oversized files are rejected with line-level errors (tests,
fuzzing).
"""

from __future__ import annotations

import io
import zipfile

import openpyxl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_api.imports import MAX_BYTES, MAX_ROWS, ImportResult, parse_csv, parse_xlsx
from tlo_domain.article import ContentCategory, DataSource

HEADER = "designation;quantity;length_cm;width_cm;height_cm;gross_mass_kg"


def csv_bytes(*rows: str, header: str = HEADER) -> bytes:
    return "\n".join([header, *rows]).encode()


def xlsx_bytes(rows: list[list[object]]) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def errors(result: ImportResult) -> list[tuple[int, str]]:
    return [(e.row, e.column) for e in result.errors]


@pytest.mark.req("SA-02", "IN-06")
def test_a_csv_file_becomes_draft_lines() -> None:
    result = parse_csv(csv_bytes("Box;2;60;40;40;12,5", "Lamp;1;30;30;60;"))
    assert result.errors == ()
    box, lamp = result.drafts
    assert (box.id, box.quantity, box.gross_mass_kg, box.mass_source) == (
        "L2", 2, 12.5, DataSource.DECLARED)  # fmt: skip
    assert (lamp.designation, lamp.gross_mass_kg) == ("Lamp", None)  # estimated later


@pytest.mark.req("SA-02", "IN-06")
def test_comma_and_tab_separators_quotes_and_categories_are_read() -> None:
    comma = parse_csv(b'designation,quantity,categories\n"Box, large",3,glass|food\n')
    assert comma.errors == ()
    assert comma.drafts[0].designation == "Box, large"
    assert comma.drafts[0].categories == (ContentCategory.GLASS, ContentCategory.FOOD)
    tab = parse_csv(b"designation\tquantity\nBox\t4\n")
    assert tab.drafts[0].quantity == 4


@pytest.mark.req("SA-02")
def test_german_and_french_headers_and_windows_encoding_are_read() -> None:
    german = parse_csv("Bezeichnung;Menge;Länge cm;Gewicht kg\nKüchenstuhl;4;45;6,5".encode())
    assert (german.drafts[0].designation, german.drafts[0].gross_mass_kg) == ("Küchenstuhl", 6.5)
    french = parse_csv("désignation;quantité;poids_kg\nChaise;2;6".encode("cp1252"))
    assert french.drafts[0].designation == "Chaise"
    with_bom = parse_csv("﻿designation\nBox".encode())
    assert with_bom.drafts[0].designation == "Box"


@pytest.mark.req("SA-02", "IN-06")
def test_every_bad_cell_is_reported_with_its_row_and_column() -> None:
    result = parse_csv(csv_bytes("Box;2;60;40;40;1", "Sofa;one;210;x;85;", "Lamp;1;30;30;-5;2",
                                 ";;;;;", "Chair;1;45;50;90;6;extra"))  # fmt: skip
    assert result.drafts == ()
    assert errors(result) == [(3, "quantity"), (3, "width_cm"), (4, "height_cm"), (6, "row")]
    assert all(e.message for e in result.errors)


@pytest.mark.req("SA-02")
def test_a_bad_header_is_reported_before_any_row() -> None:
    result = parse_csv(b"name;qty\nBox;1")
    assert errors(result) == [(1, "name"), (1, "qty"), (1, "designation")]
    twice = parse_csv(b"designation;designation\nBox;Box")
    assert errors(twice) == [(1, "header")]
    wide = parse_csv((";".join(f"c{i}" for i in range(40)) + "\nx").encode())
    assert errors(wide) == [(1, "header")]


@pytest.mark.req("SA-02", "IN-06")
def test_oversized_and_malformed_files_are_refused() -> None:
    assert errors(parse_csv(b"x" * (MAX_BYTES + 1))) == [(0, "file")]
    assert errors(parse_csv(b"designation\nBox\x00")) == [(0, "file")]
    assert errors(parse_csv(b"")) == [(0, "file")]
    assert errors(parse_csv(b"designation\n\n\n")) == [(0, "file")]  # no lines
    too_many = csv_bytes(*["Box;1;10;10;10;1"] * (MAX_ROWS + 5))
    assert parse_csv(too_many).errors[0].message == f"at most {MAX_ROWS} lines"
    long_cell = csv_bytes("B" * 1001 + ";1;10;10;10;1")
    assert errors(parse_csv(long_cell)) == [(2, "designation")]
    assert errors(parse_csv(b'designation\n"unclosed')) == [(0, "file")]


@pytest.mark.req("IN-06")
def test_an_excel_file_is_read_from_its_first_sheet() -> None:
    header = ["Designation", "Quantity", "Length cm", "Gross mass kg"]
    data = xlsx_bytes([header, ["Box", 2, 60, 12.5], [None, None, None, None], ["Lamp", 1, 30]])
    result = parse_xlsx(data)
    assert result.errors == ()
    assert [(d.designation, d.quantity) for d in result.drafts] == [("Box", 2), ("Lamp", 1)]
    bad = parse_xlsx(xlsx_bytes([["designation", "quantity"], ["Box", "many"]]))
    assert errors(bad) == [(2, "quantity")]


@pytest.mark.req("IN-06")
def test_hostile_excel_files_are_refused() -> None:
    assert errors(parse_xlsx(b"not a zip")) == [(0, "file")]
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * 25_000_000)  # expands to 25 MB
    assert parse_xlsx(bomb.getvalue()).errors[0].message == "the .xlsx file expands too much"
    many = io.BytesIO()
    with zipfile.ZipFile(many, "w") as archive:
        for i in range(250):
            archive.writestr(f"part{i}.xml", b"<a/>")
    assert "too many parts" in parse_xlsx(many.getvalue()).errors[0].message
    plain_zip = io.BytesIO()
    with zipfile.ZipFile(plain_zip, "w") as archive:
        archive.writestr("readme.txt", b"hello")
    assert parse_xlsx(plain_zip.getvalue()).errors[0].message == "unreadable .xlsx file"
    assert errors(parse_xlsx(b"x" * (MAX_BYTES + 1))) == [(0, "file")]


def well_formed(result: ImportResult) -> bool:
    """Either drafts or errors, never both, never nothing; every error placed."""
    return (bool(result.drafts) != bool(result.errors)
            and all(e.row >= 0 and e.column and e.message for e in result.errors))  # fmt: skip


@pytest.mark.req("SA-02", "IN-06")
@settings(max_examples=300, deadline=None)
@given(data=st.binary(max_size=4000))
def test_fuzzed_bytes_never_crash_the_csv_parser(data: bytes) -> None:
    assert well_formed(parse_csv(data))


@pytest.mark.req("SA-02")
@settings(max_examples=300, deadline=None)
@given(rows=st.lists(st.lists(st.text(max_size=12), max_size=8), max_size=12),
       separator=st.sampled_from([",", ";", "\t"]))  # fmt: skip
def test_fuzzed_tables_never_crash_the_csv_parser(rows: list[list[str]], separator: str) -> None:
    text = "\n".join([separator.join(["designation", "quantity", "length_cm"])]
                     + [separator.join(r) for r in rows])  # fmt: skip
    assert well_formed(parse_csv(text.encode()))


@pytest.mark.req("IN-06")
@settings(max_examples=60, deadline=None)
@given(data=st.binary(max_size=2000))
def test_fuzzed_bytes_never_crash_the_excel_parser(data: bytes) -> None:
    assert well_formed(parse_xlsx(data))
    assert well_formed(parse_xlsx(b"PK\x03\x04" + data))


@pytest.mark.req("SA-02")
@pytest.mark.parametrize("cell", ["1.234", "1,234", "12.500", "1.234.567"])
def test_numbers_with_a_possible_thousands_separator_are_refused(cell: str) -> None:
    result = parse_csv(csv_bytes(f"Box;1;60;40;40;{cell}"))
    assert errors(result) == [(2, "gross_mass_kg")]
    assert "ambiguous" in result.errors[0].message


@pytest.mark.req("SA-02")
@pytest.mark.parametrize(("cell", "value"), [("0,125", 0.125), ("12,5", 12.5), ("1234", 1234),
                                             ("1.2340", 1.234), ("1.5", 1.5)])  # fmt: skip
def test_unambiguous_numbers_are_read(cell: str, value: float) -> None:
    assert parse_csv(csv_bytes(f"Box;1;60;40;40;{cell}")).drafts[0].gross_mass_kg == value


@pytest.mark.req("SA-02")
def test_nothing_is_dropped_or_replaced_silently() -> None:
    undefined_byte = parse_csv(b"designation\nBox \x81\n")
    assert undefined_byte.errors[0].message.startswith("unknown text encoding")
    blank_header = parse_csv(b"designation;;quantity\nBox;surprise;2\n")
    assert errors(blank_header) == [(2, "column 2")]
    assert parse_csv(b"designation;;quantity\nBox;;2\n").errors == ()


@pytest.mark.req("SA-02", "LI-04")
def test_stop_sequences_are_read_and_checked() -> None:
    header = "designation;stop;stop_sequence"
    good = parse_csv(csv_bytes("A;S1;2", "B;S2;1", "C;S1;2", header=header))
    assert good.stops == (("S1", 2), ("S2", 1))
    assert parse_csv(csv_bytes("A;S1", header="designation;stop")).stops is None
    bad = parse_csv(csv_bytes("A;S1;2", "B;S1;3", "C;;1", "D;S2;", "E;S3;x", header=header))
    assert errors(bad) == [(3, "stop_sequence"), (4, "stop_sequence"), (5, "stop_sequence"),
                           (6, "stop_sequence")]  # fmt: skip


@pytest.mark.req("IN-06")
def test_excel_xml_is_parsed_without_entity_expansion() -> None:
    import openpyxl.xml

    assert openpyxl.xml.DEFUSEDXML  # T18: no billion laughs through a dependency change
