"""ADR mixed-loading tables and food precautions as versioned data (AD-01, AD-02).

Requirements: AD-01, AD-02.

ADR is amended every two years; AD-01 asks for a mixed-loading matrix that is updated with
each edition. The tables of ADR 7.5.2.1 (by danger label), 7.5.2.2 (class 1 by compatibility
group), the exemptions of 7.5.2.4 and the food precautions of 7.5.4 are therefore data, with
their edition and source, read from ``data/adr_mixed_loading.json``.

A cell is ``X`` (mixed loading allowed), one or more note letters (allowed only under the
condition of that note) or absent (prohibited). Row and column keys are the label groups of
the 7.5.2.1 table: ``1``, ``1.4``, ``1.5``, ``1.6``, ``2`` (labels 2.1, 2.2, 2.3), ``3``,
``4.1``, ``4.1+1`` (label 4.1 with the subsidiary label 1), ``4.2``, ``4.3``, ``5.1``,
``5.2``, ``5.2+1``, ``6.1``, ``6.2``, ``7`` (7A, 7B, 7C), ``8`` and ``9`` (9, 9A).

This module only provides the data and checks that they are consistent (symmetric, complete
keys, known notes). Whether a plan respects them is decided by the engine and, independently,
by the validator (ADR-0004).
"""

from __future__ import annotations

from importlib import resources
from typing import Annotated, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.adr_table_a import AdrTableA
from tlo_domain.base import DomainModel, Flag, Label, PositiveCm
from tlo_domain.rules import IsoDate

__all__ = ["AdrError", "AdrTables", "load_default_adr_tables", "parse_adr_tables"]

Text = Annotated[str, Strict(), Field(min_length=1, max_length=1000)]
UnNumber = Annotated[str, Strict(), Field(pattern=r"^[0-9]{4}$")]
Cell = Annotated[str, Strict(), Field(pattern=r"^(X|[a-d]{1,4})$")]
Key = Annotated[str, Strict(), Field(min_length=1, max_length=8)]

#: Label groups of ADR 7.5.2.1, in table order.
LABEL_KEYS = ("1", "1.4", "1.5", "1.6", "2", "3", "4.1", "4.1+1", "4.2", "4.3", "5.1", "5.2",
              "5.2+1", "6.1", "6.2", "7", "8", "9")  # fmt: skip

#: Compatibility groups of class 1 in the table of ADR 7.5.2.2 (I, K, M are not used).
GROUP_KEYS = tuple("ABCDEFGHJLNS")


class AdrError(ValueError):
    """Raised when ADR table data cannot be loaded or are inconsistent."""


def _check_matrix(name: str, matrix: dict[str, dict[str, str]], keys: tuple[str, ...],
                  notes: dict[str, str]) -> None:  # fmt: skip
    if set(matrix) != set(keys):
        raise ValueError(f"{name}: rows must be exactly {', '.join(keys)}")
    for row, cells in matrix.items():
        unknown = set(cells) - set(keys)
        if unknown:
            raise ValueError(f"{name}: row {row} has unknown columns {sorted(unknown)}")
        for column, cell in cells.items():
            if matrix[column].get(row) != cell:
                raise ValueError(f"{name}: {row}/{column} is not symmetric")
            missing = [n for n in cell if cell != "X" and n not in notes]
            if missing:
                raise ValueError(f"{name}: {row}/{column} cites unknown note {missing[0]}")


class AdrTables(DomainModel):
    """The ADR mixed-loading tables and food precautions of one ADR edition (AD-01, AD-02).

    Attributes:
        mixed_loading: ADR 7.5.2.1 by label group; between the class 1 groups ``1``, ``1.4``,
            ``1.5`` and ``1.6`` the table refers to 7.5.2.2 and has no cells.
        compatibility_groups: ADR 7.5.2.2 by compatibility group of class 1.
        life_saving_appliances_un: UN numbers of note b of 7.5.2.1.
        note_c_un: UN numbers of note c of 7.5.2.1.
        limited_quantity_explosives_allowed_un: Explosives that limited quantities may travel
            with besides division 1.4 (7.5.2.4).
        food_toxic_labels: Labels that 7.5.4 keeps apart from food.
        food_class_9_un: Class 9 UN numbers that 7.5.4 keeps apart from food.
        food_min_distance_cm: The free space of 7.5.4 (c).
        table_a: ADR table A of the same edition (ADR-0059), or ``None`` when not loaded; the
            engine and the validator then keep their conservative fallback and flag it.
    """

    id: Annotated[str, Strict(), Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]
    edition: Label
    version: Annotated[str, Strict(), Field(pattern=r"^\d{4}\.\d+$")]
    valid_from: IsoDate
    source: Text
    verified: Flag
    labels: tuple[Key, ...]
    class_1_labels: tuple[Key, ...]
    mixed_loading: dict[Key, dict[Key, Cell]]
    compatibility_groups: dict[Key, dict[Key, Cell]]
    notes: dict[
        Annotated[str, Strict(), Field(max_length=40)],
        dict[Annotated[str, Strict(), Field(pattern=r"^[a-d]$")], Text],
    ]
    life_saving_appliances_un: tuple[UnNumber, ...]
    note_c_un: tuple[UnNumber, ...]
    limited_quantity_explosives_allowed_un: tuple[UnNumber, ...]
    food_toxic_labels: tuple[Key, ...]
    food_class_9_un: tuple[UnNumber, ...]
    food_min_distance_cm: PositiveCm
    table_a: AdrTableA | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.labels != LABEL_KEYS:
            raise ValueError(f"labels must be {', '.join(LABEL_KEYS)} in this order")
        if set(self.class_1_labels) != {"1", "1.4", "1.5", "1.6"}:
            raise ValueError("class_1_labels must be 1, 1.4, 1.5 and 1.6")
        if set(self.notes) != {"mixed_loading", "compatibility_groups"}:
            raise ValueError("notes must have mixed_loading and compatibility_groups")
        _check_matrix("mixed_loading", self.mixed_loading, LABEL_KEYS,
                      self.notes["mixed_loading"])  # fmt: skip
        _check_matrix("compatibility_groups", self.compatibility_groups, GROUP_KEYS,
                      self.notes["compatibility_groups"])  # fmt: skip
        if not set(self.food_toxic_labels) <= set(LABEL_KEYS):
            raise ValueError("food_toxic_labels must be label groups of the table")
        if self.table_a is not None and self.table_a.edition != self.edition:
            raise ValueError(
                f"table A is of {self.table_a.edition}, the other tables of {self.edition}"
            )
        class_1 = set(self.class_1_labels)
        for row in class_1:
            if class_1 & set(self.mixed_loading[row]):
                raise ValueError("cells between class 1 labels belong to 7.5.2.2")
        return self

    def cell(self, first: str, second: str) -> str | None:
        """The 7.5.2.1 cell of two label groups: ``X``, note letters, or ``None`` (prohibited)."""
        return self.mixed_loading[first].get(second)

    def group_cell(self, first: str, second: str) -> str | None:
        """The 7.5.2.2 cell of two compatibility groups, or ``None`` (prohibited)."""
        return self.compatibility_groups[first].get(second)


def parse_adr_tables(text: str) -> AdrTables:
    """Validate ADR table data given as JSON text (a new ADR edition, AD-01).

    Raises:
        AdrError: If the text is not consistent ADR table data.
    """
    try:
        return AdrTables.model_validate_json(text)
    except ValueError as exc:
        raise AdrError(f"invalid ADR table data: {exc}") from exc


def load_default_adr_tables() -> AdrTables:
    """The ADR tables shipped with this package (reads a package data file).

    Example:
        >>> tables = load_default_adr_tables()
        >>> tables.edition, tables.cell("3", "8"), tables.cell("1", "3")
        ('ADR 2025', 'X', None)
    """
    entry = resources.files("tlo_domain") / "data" / "adr_mixed_loading.json"
    return parse_adr_tables(entry.read_text(encoding="utf-8"))
