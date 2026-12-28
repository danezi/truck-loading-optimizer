"""Tests for the table A lookups of the engine and the validator (AD-01, AD-02, ADR-0059).

The two implementations are independent (ADR-0004); these tests check them on the same made-up
rows, which are not copied from ADR table A.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_domain.adr_table_a import (
    AdrTableA,
    LimitedQuantity,
    ResolvedGoods,
    ResolveStatus,
    TableAFindingCode,
    TableARow,
    row_key,
)
from tlo_domain.article import AdrClass, DangerousGoods, PackingGroup, TunnelCode
from tlo_engine.dangerous import resolve
from tlo_validator.table_a import lookup

_F = TableAFindingCode


def row(**changes: Any) -> TableARow:
    values: dict[str, Any] = {"un_number": "1203", "adr_class": "3", "classification_code": "F1",
                              "packing_group": "II", "labels": ("3",), "page": 7,
                              "limited_quantity": {"value": 1.0, "unit": "l"},
                              "excepted_quantity": "E2", "transport_category": 2,
                              "tunnel_code": "D/E"}  # fmt: skip
    values.update(changes)
    return TableARow.model_validate(values)


def table(*rows: TableARow, verified: bool = False) -> AdrTableA:
    return AdrTableA.model_validate({
        "id": "TEST-TABLE-A", "edition": "ADR 2025", "version": "2025.1",
        "valid_from": "2025-01-01", "source": "made-up rows for tests", "source_sha256": "b" * 64,
        "verified": verified, "rows": sorted(rows, key=row_key)})  # fmt: skip


def goods(**changes: Any) -> DangerousGoods:
    values: dict[str, Any] = {"un_number": "1203", "adr_class": "3", "packing_group": "II",
                              "labels": ("3",), "tunnel_code": "D/E"}  # fmt: skip
    values.update(changes)
    return DangerousGoods.model_validate(values)


def both(declared: DangerousGoods, data: AdrTableA | None,
         fallback: bool = False) -> ResolvedGoods:  # fmt: skip
    engine = resolve(declared, data, fallback_food_toxic=fallback)
    validator = lookup(declared, data, fallback_food_toxic=fallback)
    assert engine == validator
    return engine


def codes(result: ResolvedGoods) -> list[TableAFindingCode]:
    return [f.code for f in result.findings]


TOXIC = row(un_number="1710", adr_class="6.1", classification_code="T1", packing_group="III",
            labels=("6.1",), stowage_codes=("CV28",), page=9)  # fmt: skip


@pytest.mark.req("AD-01")
def test_a_matching_declaration_is_used_as_is_and_cites_the_table() -> None:
    result = both(goods(), table(row()))
    assert result.status is ResolveStatus.MATCHED
    assert result.findings == ()
    assert result.citation is not None
    assert result.citation.text() == "table A TEST-TABLE-A 2025.1, ADR 2025, not verified, page 7"


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("declared", "code"),
    [
        ({"adr_class": "8", "labels": ("8",)}, _F.CLASS_MISMATCH),
        ({"classification_code": "F2"}, _F.CLASSIFICATION_CODE_MISMATCH),
        ({"packing_group": "I"}, _F.PACKING_GROUP_MISMATCH),
    ],
)
def test_a_contradicting_field_is_an_error(declared: dict[str, Any],
                                           code: TableAFindingCode) -> None:  # fmt: skip
    result = both(goods(**declared), table(row()))
    assert result.status is ResolveStatus.CONTRADICTED
    assert codes(result) == [code]
    assert result.errors


@pytest.mark.req("AD-01")
def test_a_missing_subsidiary_label_is_an_error_and_an_extra_one_a_warning() -> None:
    data = table(row(labels=("3", "8")))
    missing = both(goods(labels=("3",)), data)
    assert codes(missing) == [_F.LABEL_MISSING]
    assert missing.labels == ("3", "8")
    extra = both(goods(labels=("3", "8", "6.1")), data)
    assert codes(extra) == [_F.LABEL_EXTRA]
    assert not extra.errors


@pytest.mark.req("AD-01")
def test_labels_come_from_the_table_only_when_it_is_verified() -> None:
    unverified = both(goods(labels=()), table(row()))
    assert codes(unverified) == [_F.LABEL_DERIVED]
    assert unverified.errors
    verified = both(goods(labels=()), table(row(), verified=True))
    assert verified.labels == ("3",)
    assert verified.labels_derived
    assert not verified.errors


@pytest.mark.req("AD-01")
def test_any_of_7a_7b_7c_meets_the_radioactive_label_of_the_table() -> None:
    data = table(row(un_number="2910", adr_class="7", classification_code=None,
                     packing_group=None, labels=("7A", "7B", "7C"), tunnel_code="E"))  # fmt: skip
    result = both(goods(un_number="2910", adr_class="7", packing_group=None, labels=("7B",),
                        tunnel_code="E"), data)  # fmt: skip
    assert result.findings == ()


@pytest.mark.req("AD-01")
def test_limited_and_excepted_quantities_need_the_table_to_allow_them() -> None:
    data = table(row(limited_quantity=LimitedQuantity(value=0), excepted_quantity="E0"))
    assert codes(both(goods(limited_quantity=True), data)) == [_F.LIMITED_QUANTITY_NOT_ALLOWED]
    assert codes(both(goods(excepted_quantity=True), data)) == [
        _F.EXCEPTED_QUANTITY_NOT_ALLOWED]  # fmt: skip


@pytest.mark.req("AD-01")
def test_prohibited_and_not_subject_rows_are_flagged() -> None:
    assert codes(both(goods(), table(row(carriage_prohibited=True)))) == [
        _F.CARRIAGE_PROHIBITED]  # fmt: skip
    assert codes(both(goods(), table(row(not_subject_to_adr=True)))) == [
        _F.NOT_SUBJECT_TO_ADR]  # fmt: skip


@pytest.mark.req("AD-03")
def test_the_stricter_tunnel_code_wins_and_a_missing_one_is_taken_from_the_table() -> None:
    data = table(row(tunnel_code="C/E"))
    stricter = both(goods(), data)
    assert stricter.tunnel_code is TunnelCode.C_E
    assert codes(stricter) == [_F.TUNNEL_CODE_STRICTER]
    assert both(goods(tunnel_code="B"), data).tunnel_code is TunnelCode.B
    derived = both(goods(tunnel_code=None), data)
    assert derived.tunnel_code is TunnelCode.C_E
    assert codes(derived) == [_F.FIELD_DERIVED]


@pytest.mark.req("AD-01")
def test_several_rows_merge_to_the_most_severe_values() -> None:
    data = table(row(packing_group="I", labels=("3",), tunnel_code="C/E", transport_category=1),
                 row(packing_group="II", labels=("3", "6.1"), stowage_codes=("CV28",)),
                 row(packing_group="III", tunnel_code="E", transport_category=3))  # fmt: skip
    result = both(goods(packing_group=None, labels=("3", "6.1"), tunnel_code=None), data)
    assert result.status is ResolveStatus.MERGED
    assert result.packing_group is PackingGroup.I
    assert result.tunnel_code is TunnelCode.C_E
    assert result.transport_category == 1
    assert result.food_toxic
    assert _F.SEVERAL_ROWS_MERGED in codes(result)


@pytest.mark.req("AD-02")
def test_cv28_decides_food_separation_only_once_the_table_is_verified() -> None:
    no_cv28 = TOXIC.model_copy(update={"stowage_codes": ()})
    declared = goods(un_number="1710", adr_class="6.1", packing_group="III", labels=("6.1",),
                     tunnel_code=None)  # fmt: skip
    assert both(declared, table(no_cv28), fallback=True).food_toxic
    assert not both(declared, table(no_cv28, verified=True), fallback=True).food_toxic
    assert both(declared, table(TOXIC, verified=True), fallback=False).food_toxic


@pytest.mark.req("AD-01", "DM-03")
def test_an_unknown_un_number_keeps_the_conservative_declaration_and_is_flagged() -> None:
    declared = goods(un_number="3599", packing_group=None)
    for data, code in ((table(row()), _F.UNKNOWN_UN), (None, _F.NO_TABLE)):
        result = both(declared, data, fallback=True)
        assert codes(result) == [code]
        assert not result.errors
        assert result.labels == declared.labels
        assert result.food_toxic


# --- properties: both implementations agree and never relax a rule -------------------------

_CLASS_ROWS = {
    AdrClass.CLASS_3: ("3", "F1"),
    AdrClass.CLASS_6_1: ("6.1", "T1"),
    AdrClass.CLASS_8: ("8", "C1"),
}


@st.composite
def _rows(draw: st.DrawFn) -> list[TableARow]:
    result = []
    for un in draw(st.lists(st.sampled_from(["1001", "1203", "1710", "2900"]), min_size=1,
                            max_size=3, unique=True)):  # fmt: skip
        adr_class = draw(st.sampled_from(sorted(_CLASS_ROWS)))
        label, code = _CLASS_ROWS[adr_class]
        groups = draw(st.lists(st.sampled_from([None, *PackingGroup]), min_size=1, max_size=3,
                               unique=True))  # fmt: skip
        for pg in groups:
            extra = draw(st.sampled_from([(), ("8",), ("6.1",)]))
            labels = (label, *(e for e in extra if e != label))
            result.append(TableARow.model_validate({
                "un_number": un, "adr_class": adr_class, "classification_code": code,
                "packing_group": pg, "labels": labels, "page": draw(st.integers(1, 9)),
                "limited_quantity": draw(st.sampled_from([{"value": 0.0},
                                                          {"value": 5.0, "unit": "kg"}])),
                "excepted_quantity": draw(st.sampled_from(["E0", "E1"])),
                "transport_category": draw(st.sampled_from([None, 0, 1, 2, 3])),
                "tunnel_code": draw(st.sampled_from([None, *TunnelCode])),
                "stowage_codes": draw(st.sampled_from([(), ("CV28",), ("CV13", "CV28")])),
                "carriage_prohibited": draw(st.booleans()) and draw(st.booleans()),
            }))  # fmt: skip
    return result


@st.composite
def _declaration(draw: st.DrawFn, rows: list[TableARow]) -> DangerousGoods:
    base = draw(st.sampled_from(rows))
    adr_class = draw(st.sampled_from([base.adr_class, base.adr_class, AdrClass.CLASS_8]))
    labels = draw(st.sampled_from([(), base.labels, base.labels[:1], (*base.labels, "6.1")]))
    if labels and labels[0] != adr_class.value:
        labels = (adr_class.value, *(x for x in labels if x != adr_class.value))
    return DangerousGoods.model_validate({
        "un_number": draw(st.sampled_from([base.un_number, "3599"])),
        "adr_class": adr_class,
        "classification_code": draw(st.sampled_from([None, base.classification_code, "F2"])),
        "packing_group": draw(st.sampled_from([None, *PackingGroup])),
        "labels": tuple(dict.fromkeys(labels)),
        "tunnel_code": draw(st.sampled_from([None, *TunnelCode])),
        "limited_quantity": draw(st.booleans()),
    })  # fmt: skip


@pytest.mark.req("AD-01", "AD-02")
@settings(max_examples=300, deadline=None)
@given(st.data())
def test_engine_and_validator_resolve_every_declaration_alike(data: st.DataObject) -> None:
    rows = data.draw(_rows())
    verified = data.draw(st.booleans())
    declared = data.draw(_declaration(rows))
    fallback = data.draw(st.booleans())
    result = both(declared, table(*rows, verified=verified), fallback)
    # Every result cites the table it used.
    assert result.citation is not None
    assert result.citation.table_id == "TEST-TABLE-A"
    if not verified:
        # Unverified data never relax the conservative 7.5.4 rule (ADR-0059, rule 5).
        assert result.food_toxic or not fallback
    if result.status in (ResolveStatus.MATCHED, ResolveStatus.MERGED):
        # The effective labels keep every declared label.
        assert set(declared.labels) <= set(result.labels)


@pytest.mark.req("AD-01")
@settings(max_examples=200, deadline=None)
@given(st.data())
def test_a_merged_result_is_at_least_as_strict_as_each_candidate(data: st.DataObject) -> None:
    rows = data.draw(_rows())
    un = data.draw(st.sampled_from(sorted({r.un_number for r in rows})))
    candidates = [r for r in rows if r.un_number == un]
    first = candidates[0]
    declared = DangerousGoods.model_validate({"un_number": un, "adr_class": first.adr_class,
                                              "labels": ()})  # fmt: skip
    result = both(declared, table(*rows, verified=True))
    order = list(TunnelCode)
    for candidate in candidates:
        assert set(candidate.labels) <= set(result.labels)
        assert set(candidate.stowage_codes) <= set(result.stowage_codes)
        if candidate.packing_group is not None:
            assert result.packing_group is not None
            assert list(PackingGroup).index(result.packing_group) <= list(PackingGroup).index(
                candidate.packing_group)  # fmt: skip
        if candidate.tunnel_code not in (None, TunnelCode.NONE):
            assert result.tunnel_code is not None
            assert order.index(result.tunnel_code) <= order.index(candidate.tunnel_code)
        if candidate.transport_category is not None:
            assert result.transport_category is not None
            assert result.transport_category <= candidate.transport_category
