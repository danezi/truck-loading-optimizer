"""Tests for tlo_domain.adr: the versioned ADR tables (AD-01, AD-02)."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

import pytest
from tlo_domain.adr import (
    GROUP_KEYS,
    LABEL_KEYS,
    AdrError,
    load_default_adr_tables,
    parse_adr_tables,
)


def raw() -> dict[str, Any]:
    entry = resources.files("tlo_domain") / "data" / "adr_mixed_loading.json"
    data: dict[str, Any] = json.loads(entry.read_text(encoding="utf-8"))
    return data


@pytest.mark.req("AD-01")
def test_the_shipped_tables_load_with_their_edition_and_source() -> None:
    tables = load_default_adr_tables()
    assert tables.edition == "ADR 2025"
    assert tables.verified
    assert "7.5.2.1" in tables.source
    assert tables.labels == LABEL_KEYS


@pytest.mark.req("AD-01")
def test_both_tables_are_symmetric() -> None:
    tables = load_default_adr_tables()
    for a in LABEL_KEYS:
        for b in LABEL_KEYS:
            assert tables.cell(a, b) == tables.cell(b, a)
    for a in GROUP_KEYS:
        for b in GROUP_KEYS:
            assert tables.group_cell(a, b) == tables.group_cell(b, a)


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["mixed_loading"]["3"].pop("8"), "not symmetric"),
        (lambda d: d["mixed_loading"]["3"].update({"9": "z"}), "String should match"),
        (lambda d: (d["mixed_loading"]["3"].update({"9": "c"}),
                    d["mixed_loading"]["9"].update({"3": "c"}),
                    d["notes"]["mixed_loading"].pop("c")), "unknown note"),
        (lambda d: (d["mixed_loading"]["1"].update({"1.4": "X"}),
                    d["mixed_loading"]["1.4"].update({"1": "X"})), "belong to 7.5.2.2"),
        (lambda d: d["mixed_loading"].pop("9"), "rows must be exactly"),
        (lambda d: d["compatibility_groups"]["A"].update({"Q": "X"}), "unknown columns"),
        (lambda d: d.update({"labels": list(reversed(d["labels"]))}), "in this order"),
    ],
)  # fmt: skip
def test_inconsistent_tables_are_refused(change: Any, message: str) -> None:
    data = raw()
    change(data)
    with pytest.raises(AdrError, match=message):
        parse_adr_tables(json.dumps(data))
