"""Catalogue of common objects with typical, editable sizes and weights (LI-02, DM-02).

For private users and small firms who do not know every measurement: picking "washing
machine" starts a line with a typical size and weight. These are project defaults, not
measurements, so a line made from an item marks both its dimensions and its weight as
``estimated``: the data-quality checks report them and every plan flags them (DM-02). The user
edits the line with the real values whenever possible.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Annotated, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.article import ContentCategory, DataSource, Fragility
from tlo_domain.base import DomainModel, Label, PositiveCm, PositiveKg
from tlo_domain.data_quality import DraftLine
from tlo_domain.load_list import Identifier

__all__ = ["CommonItem", "ItemCatalog", "load_common_items", "to_draft"]

Text = Annotated[str, Strict(), Field(min_length=1, max_length=500)]


class CommonItem(DomainModel):
    """A common object with its typical size (cm) and weight (kg)."""

    id: Identifier
    name: Label
    length_cm: PositiveCm
    width_cm: PositiveCm
    height_cm: PositiveCm
    gross_mass_kg: PositiveKg
    categories: tuple[ContentCategory, ...] = (ContentCategory.GENERAL,)
    fragility: Fragility = Fragility.MEDIUM


class ItemCatalog(DomainModel):
    """The catalogue of common objects; identifiers are unique."""

    version: Annotated[str, Strict(), Field(min_length=1, max_length=40)]
    note: Text
    items: tuple[CommonItem, ...] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [i.id for i in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("common item identifiers must be unique")
        return self

    def item(self, item_id: str) -> CommonItem:
        """The item with this identifier.

        Raises:
            KeyError: If there is none.
        """
        for item in self.items:
            if item.id == item_id:
                return item
        raise KeyError(f"no common item {item_id}")


def load_common_items() -> ItemCatalog:
    """The catalogue shipped with this package (reads a package data file)."""
    entry = resources.files("tlo_domain") / "data" / "common_items.json"
    return ItemCatalog.model_validate(json.loads(entry.read_text(encoding="utf-8")))


def to_draft(item: CommonItem, line_id: str, quantity: int = 1) -> DraftLine:
    """A draft line from a common item, its typical values marked ``estimated`` (DM-02).

    Example:
        >>> box = load_common_items().item("moving-box")
        >>> to_draft(box, "boxes", 20).mass_source
        <DataSource.ESTIMATED: 'estimated'>
    """
    return DraftLine(
        id=line_id,
        designation=item.name,
        quantity=quantity,
        length_cm=item.length_cm,
        width_cm=item.width_cm,
        height_cm=item.height_cm,
        dimensions_source=DataSource.ESTIMATED,
        gross_mass_kg=item.gross_mass_kg,
        mass_source=DataSource.ESTIMATED,
        categories=item.categories,
        fragility=item.fragility,
        remarks="typical size and weight: measure it",
    )
