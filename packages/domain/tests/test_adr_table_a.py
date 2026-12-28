"""Tests for tlo_domain.adr_table_a: the table A data model and result types (AD-01, ADR-0059).

The rows here are made up for the tests; they are not copied from ADR table A.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain.adr_table_a import (
    AdrTableA,
    LimitedQuantity,
    ResolvedGoods,
    ResolveStatus,
    TableACitation,
    TableAError,
    TableAFinding,
    TableAFindingCode,
    TableARow,
    parse_table_a,
    row_key,
)
from tlo_domain.article import PackingGroup
from tlo_domain.plan import Severity


def row(**changes: Any) -> TableARow:
    values: dict[str, Any] = {"un_number": "1203", "adr_class": "3", "classification_code": "F1",
                              "packing_group": "II", "labels": ("3",), "page": 5}  # fmt: skip
    values.update(changes)
    return TableARow.model_validate(values)


def table(*rows: TableARow, **changes: Any) -> AdrTableA:
    values: dict[str, Any] = {
        "id": "TEST-TABLE-A",
        "edition": "ADR 2025",
        "version": "2025.1",
        "valid_from": "2025-01-01",
        "source": "made-up rows for tests",
        "source_sha256": "a" * 64,
        "verified": False,
        "rows": rows,
    }
    values.update(changes)
    return AdrTableA.model_validate(values)


@pytest.mark.req("AD-01")
def test_a_row_keeps_leading_zeros_and_its_codes() -> None:
    explosive = row(un_number="0336", adr_class="1", classification_code="1.4G",
                    packing_group=None, labels=("1.4",), stowage_codes=("CV1",))  # fmt: skip
    assert explosive.un_number == "0336"
    assert row_key(explosive) == ("0336", "1.4G", 0, 1)
    assert row(special_provisions=("274", "640C")).special_provisions == ("274", "640C")


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    "changes",
    [
        {"un_number": "336"},
        {"adr_class": "1", "classification_code": "1.4G", "labels": ("1.4",)},  # PG on class 1
        {"labels": ("8",)},  # primary label of another class
        {"labels": ("3", "3")},
        {"stowage_codes": ("C28",)},
        {"special_provisions": ("SP640",)},
        {"excepted_quantity": "E6"},
        {"transport_category": 5},
        {"hazard_id": "3"},
    ],
)
def test_a_malformed_row_is_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        row(**changes)


@pytest.mark.req("AD-01")
def test_a_limited_quantity_has_a_unit_exactly_when_it_is_allowed() -> None:
    assert not LimitedQuantity(value=0).allowed
    assert LimitedQuantity(value=1, unit="l").allowed
    with pytest.raises(ValidationError):
        LimitedQuantity(value=0, unit="l")
    with pytest.raises(ValidationError):
        LimitedQuantity(value=5)


@pytest.mark.req("AD-01")
def test_rows_must_be_sorted_unique_and_count_variants_from_one() -> None:
    first, second = row(un_number="1202"), row()
    assert table(first, second).rows_for("1203") == (second,)
    with pytest.raises(ValidationError, match="sorted"):
        table(second, first)
    with pytest.raises(ValidationError, match="sorted"):
        table(second, second)
    with pytest.raises(ValidationError, match="variants"):
        table(row(variant=2))
    assert table(row(), row(variant=2)).rows_for("1203")[1].variant == 2


@pytest.mark.req("AD-01")
def test_a_table_needs_rows_a_hash_and_ordered_dates() -> None:
    with pytest.raises(ValidationError, match="no rows"):
        table()
    with pytest.raises(ValidationError):
        table(row(), source_sha256="xyz")
    with pytest.raises(ValidationError, match="valid_until"):
        table(row(), valid_until="2024-12-31")


@pytest.mark.req("AD-01")
def test_parse_reports_invalid_data_as_its_own_error() -> None:
    good = table(row())
    assert parse_table_a(good.model_dump_json()) == good
    with pytest.raises(TableAError):
        parse_table_a("{}")


_UN = st.integers(min_value=1, max_value=3600).map(lambda n: f"{n:04d}")
_PG = st.sampled_from([None, PackingGroup.I, PackingGroup.II, PackingGroup.III])


@pytest.mark.req("AD-01")
@given(st.lists(st.tuples(_UN, _PG), min_size=1, max_size=40, unique=True))
def test_rows_for_returns_exactly_the_rows_of_a_un_number(keys: list[tuple[str, Any]]) -> None:
    rows = sorted((row(un_number=un, packing_group=pg) for un, pg in keys), key=row_key)
    data = table(*rows)
    for un in {un for un, _ in keys} | {"0000", "9999"}:
        assert data.rows_for(un) == tuple(r for r in rows if r.un_number == un)


@pytest.mark.req("AD-01")
def test_a_citation_names_table_version_edition_state_and_pages() -> None:
    citation = TableACitation(table_id="TEST-TABLE-A", edition="ADR 2025", version="2025.1",
                              verified=True, pages=(5, 6))  # fmt: skip
    assert citation.text() == "table A TEST-TABLE-A 2025.1, ADR 2025, verified, page 5, 6"
    unknown = citation.model_copy(update={"pages": (), "verified": False})
    assert unknown.text() == "table A TEST-TABLE-A 2025.1, ADR 2025, not verified"


@pytest.mark.req("AD-01")
def test_resolved_goods_lists_its_errors() -> None:
    error = TableAFinding(code=TableAFindingCode.LABEL_MISSING, severity=Severity.ERROR,
                          field="labels", declared="3", table="3, 6.1")  # fmt: skip
    warning = TableAFinding(code=TableAFindingCode.FIELD_DERIVED, severity=Severity.WARNING)
    resolved = ResolvedGoods(status=ResolveStatus.CONTRADICTED, findings=(error, warning))
    assert resolved.errors == (error,)
