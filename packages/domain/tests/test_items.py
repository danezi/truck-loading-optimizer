"""Tests for the catalogue of common items (LI-02, DM-02)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from tlo_domain.article import DataSource
from tlo_domain.items import ItemCatalog, load_common_items, to_draft


@pytest.mark.req("LI-02", "DM-02")
def test_every_common_item_becomes_an_estimated_draft() -> None:
    catalog = load_common_items()
    assert len(catalog.items) >= 10
    for item in catalog.items:
        draft = to_draft(item, f"line-{item.id}", 2)
        assert (draft.dimensions_source, draft.mass_source) == (
            DataSource.ESTIMATED, DataSource.ESTIMATED)  # fmt: skip
        assert (draft.quantity, draft.length_cm, draft.gross_mass_kg) == (
            2, item.length_cm, item.gross_mass_kg)  # fmt: skip


@pytest.mark.req("LI-02")
def test_identifiers_are_unique_and_unknown_items_raise() -> None:
    catalog = load_common_items()
    assert catalog.item("washing-machine").gross_mass_kg > 50
    with pytest.raises(KeyError):
        catalog.item("spaceship")
    data = catalog.model_dump()
    data["items"] = [data["items"][0], data["items"][0]]
    with pytest.raises(ValidationError, match="unique"):
        ItemCatalog.model_validate(data)
