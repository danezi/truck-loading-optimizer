"""ADR table A per UN number as versioned data, and the shared result types (AD-01, AD-03).

Requirements: AD-01, AD-02, AD-03, AD-04, MA-07.

Table A of ADR chapter 3.2 lists every UN number with its class, classification code, packing
group, danger labels, special provisions, limited and excepted quantities, transport category,
tunnel code and the vehicle (V), stowage (CV) and operation (S) codes. One UN number can have
several rows (by classification code, packing group or a name variant). ADR is amended every two
years, so the table is data with its edition, version, source and the SHA-256 of the source PDF,
read from ``data/adr_table_a.json`` and produced by ``tools/adr/import_table_a.py``
(ADR-0059).

Only the factual codes are stored. The proper shipping names (column 2) and every other text of
the publication are left out (owner decision 2026-12-28, ADR-0059): a row is named by its UN
number, classification code, packing group, variant and page.

This module holds data and result types only. Matching a declaration against the rows is rule
logic, written twice: in the engine and, independently, in the validator (ADR-0004).
"""

from __future__ import annotations

import bisect
import itertools
from enum import StrEnum
from importlib import resources
from typing import Annotated, Literal, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.article import (
    CLASSES_WITHOUT_PACKING_GROUP,
    DANGER_LABEL_PATTERN,
    AdrClass,
    PackingGroup,
    TunnelCode,
    primary_label_fits,
)
from tlo_domain.base import DomainModel, Flag, Label
from tlo_domain.plan import Severity
from tlo_domain.rules import IsoDate

__all__ = [
    "AdrTableA",
    "LimitedQuantity",
    "ResolveStatus",
    "ResolvedGoods",
    "TableACitation",
    "TableAError",
    "TableAFinding",
    "TableAFindingCode",
    "TableARow",
    "load_default_table_a",
    "parse_table_a",
    "row_key",
]

UnNumber = Annotated[str, Strict(), Field(pattern=r"^[0-9]{4}$")]
DangerLabel = Annotated[str, Strict(), Field(pattern=DANGER_LABEL_PATTERN)]
ClassificationCode = Annotated[str, Strict(), Field(pattern=r"^[0-9A-Z.]{1,8}$")]
SpecialProvision = Annotated[str, Strict(), Field(pattern=r"^[0-9]{1,3}[A-Z]?$")]
VehicleCode = Annotated[str, Strict(), Field(pattern=r"^V[0-9]{1,2}$")]
StowageCode = Annotated[str, Strict(), Field(pattern=r"^CV[0-9]{1,2}$")]
OperationCode = Annotated[str, Strict(), Field(pattern=r"^S[0-9]{1,2}$")]
HazardId = Annotated[str, Strict(), Field(pattern=r"^X?[0-9]{2,4}$")]
Note = Annotated[str, Strict(), Field(min_length=1, max_length=40)]
Page = Annotated[int, Strict(), Field(ge=1, le=10_000)]
Variant = Annotated[int, Strict(), Field(ge=1, le=99)]
Text = Annotated[str, Strict(), Field(min_length=1, max_length=1000)]
ExceptedQuantity = Literal["E0", "E1", "E2", "E3", "E4", "E5"]
TransportCategory = Annotated[int, Strict(), Field(ge=0, le=4)]

#: Sort order of the packing group in a row key: no group first, then I, II, III.
_PG_ORDER = {None: 0, PackingGroup.I: 1, PackingGroup.II: 2, PackingGroup.III: 3}


class TableAError(ValueError):
    """Raised when table A data cannot be loaded or are inconsistent."""


class LimitedQuantity(DomainModel):
    """Column 7a: the limited quantity per inner packaging or article; 0 means not allowed.

    Attributes:
        value: The quantity; ``0`` when limited quantities are not allowed.
        unit: ``ml``, ``l``, ``g`` or ``kg``; ``None`` exactly when ``value`` is 0.
    """

    value: Annotated[float, Strict(), Field(ge=0, le=100_000, allow_inf_nan=False)]
    unit: Literal["ml", "l", "g", "kg"] | None = None

    @model_validator(mode="after")
    def _unit_with_value(self) -> Self:
        if (self.value == 0) != (self.unit is None):
            raise ValueError("a limited quantity has a unit exactly when it is not 0")
        return self

    @property
    def allowed(self) -> bool:
        """True if the entry may be carried as a limited quantity (ADR 3.4)."""
        return self.value > 0


class TableARow(DomainModel):
    """One row of ADR table A (codes only, no proper shipping name).

    Attributes:
        un_number: Column 1, four digits with leading zeros (class 1: ``0xxx``).
        variant: 1, 2, ... in table order among the rows with the same UN number,
            classification code and packing group (rows that differ by name only).
        adr_class: Column 3a.
        classification_code: Column 3b, e.g. ``F1``, ``1.4S``, ``2A``.
        packing_group: Column 4; ``None`` where the entry has none.
        labels: Column 5, primary label first (``7X`` expanded to ``7A``, ``7B``, ``7C``).
        special_provisions: Column 6.
        limited_quantity: Column 7a.
        excepted_quantity: Column 7b.
        transport_category: Column 15 (upper part); ``None`` for ``-``.
        tunnel_code: Column 15 (lower part); ``None`` when the entry has none (``(-)``).
        vehicle_codes: Column 16 (V codes).
        stowage_codes: Column 18 (CV codes), e.g. ``CV28`` for the food separation of 7.5.4.
        operation_codes: Column 19 (S codes).
        hazard_id: Column 20 (tanks and bulk only), e.g. ``33`` or ``X423``.
        not_subject_to_adr: The row says "not subject to ADR".
        carriage_prohibited: The row says "carriage prohibited".
        notes: Footnote markers of the source kept as printed, for review.
        page: Page of the source PDF.
    """

    un_number: UnNumber
    variant: Variant = 1
    adr_class: AdrClass
    classification_code: ClassificationCode | None = None
    packing_group: PackingGroup | None = None
    labels: tuple[DangerLabel, ...] = ()
    special_provisions: tuple[SpecialProvision, ...] = ()
    limited_quantity: LimitedQuantity = LimitedQuantity(value=0)
    excepted_quantity: ExceptedQuantity = "E0"
    transport_category: TransportCategory | None = None
    tunnel_code: TunnelCode | None = None
    vehicle_codes: tuple[VehicleCode, ...] = ()
    stowage_codes: tuple[StowageCode, ...] = ()
    operation_codes: tuple[OperationCode, ...] = ()
    hazard_id: HazardId | None = None
    not_subject_to_adr: Flag = False
    carriage_prohibited: Flag = False
    notes: tuple[Note, ...] = ()
    page: Page

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.adr_class in CLASSES_WITHOUT_PACKING_GROUP and self.packing_group is not None:
            raise ValueError(f"UN {self.un_number}: class {self.adr_class} has no packing group")
        if self.labels and not primary_label_fits(self.labels[0], self.adr_class):
            raise ValueError(
                f"UN {self.un_number}: primary label {self.labels[0]} does not fit class "
                f"{self.adr_class}"
            )
        for name in ("labels", "special_provisions", "vehicle_codes", "stowage_codes",
                     "operation_codes"):  # fmt: skip
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"UN {self.un_number}: {name} must not repeat")
        return self


def row_key(row: TableARow) -> tuple[str, str, int, int]:
    """The sort and identity key of a row: UN number, classification code, packing group, variant.

    Example:
        >>> row_key(TableARow(un_number="1203", adr_class="3", classification_code="F1",
        ...                   packing_group="II", page=1))
        ('1203', 'F1', 2, 1)
    """
    return (row.un_number, row.classification_code or "", _PG_ORDER[row.packing_group],
            row.variant)  # fmt: skip


class AdrTableA(DomainModel):
    """ADR table A of one edition (AD-01).

    Attributes:
        id: Identifier of the dataset.
        edition: The ADR edition, e.g. ``ADR 2025``; must equal the edition of the other ADR
            tables it is used with.
        version: ``YYYY.N``; a correction of the data raises ``N``.
        valid_from: First day the edition applies.
        valid_until: Last day of its transitional period, once known.
        source: The publication and pages the rows were read from.
        source_sha256: SHA-256 of the source PDF, to repeat the import.
        verified: ``True`` once the import checks pass and a hand-checked sample matches. While
            ``False`` the rules may only become stricter from these data (ADR-0059).
        rows: The rows, sorted by :func:`row_key` without duplicates.
    """

    id: Annotated[str, Strict(), Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]
    edition: Label
    version: Annotated[str, Strict(), Field(pattern=r"^\d{4}\.\d+$")]
    valid_from: IsoDate
    valid_until: IsoDate | None = None
    source: Text
    source_sha256: Annotated[str, Strict(), Field(pattern=r"^[0-9a-f]{64}$")]
    verified: Flag
    rows: tuple[TableARow, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.rows:
            raise ValueError("table A has no rows")
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise ValueError("valid_until is before valid_from")
        keys = [row_key(row) for row in self.rows]
        for before, after in itertools.pairwise(keys):
            if before >= after:
                raise ValueError(f"rows must be sorted without duplicates (at {after})")
        known = set(keys)
        for key in keys:
            if key[3] > 1 and (*key[:3], key[3] - 1) not in known:
                raise ValueError(f"variants must count up from 1 (at {key})")
        return self

    def rows_for(self, un_number: str) -> tuple[TableARow, ...]:
        """The rows of one UN number in key order; empty if the table does not list it.

        Example:
            >>> rows = (TableARow(un_number="1202", adr_class="3", packing_group="III", page=2),
            ...         TableARow(un_number="1203", adr_class="3", packing_group="II", page=2))
            >>> table = AdrTableA(id="T", edition="ADR 2025", version="2025.1",
            ...                   valid_from="2025-01-01", source="sample", source_sha256="0" * 64,
            ...                   verified=False, rows=rows)
            >>> [r.un_number for r in table.rows_for("1203")], table.rows_for("9999")
            (['1203'], ())
        """
        start = bisect.bisect_left(self.rows, un_number, key=lambda row: row.un_number)
        end = bisect.bisect_right(self.rows, un_number, key=lambda row: row.un_number)
        return self.rows[start:end]


class TableAFindingCode(StrEnum):
    """What a table A lookup found about a declaration (ADR-0059)."""

    CLASS_MISMATCH = "class_mismatch"
    CLASSIFICATION_CODE_MISMATCH = "classification_code_mismatch"
    PACKING_GROUP_MISMATCH = "packing_group_mismatch"
    LABEL_MISSING = "label_missing"
    LIMITED_QUANTITY_NOT_ALLOWED = "limited_quantity_not_allowed"
    EXCEPTED_QUANTITY_NOT_ALLOWED = "excepted_quantity_not_allowed"
    CARRIAGE_PROHIBITED = "carriage_prohibited"
    SEVERAL_ROWS_MERGED = "several_rows_merged"
    LABEL_EXTRA = "label_extra"
    LABEL_DERIVED = "label_derived"
    TUNNEL_CODE_STRICTER = "tunnel_code_stricter"
    FIELD_DERIVED = "field_derived"
    NOT_SUBJECT_TO_ADR = "not_subject_to_adr"
    UNKNOWN_UN = "unknown_un"
    NO_TABLE = "no_table"


class TableAFinding(DomainModel):
    """One finding of a lookup: the code, its severity and the values compared.

    Attributes:
        code: What was found.
        severity: ``error`` (the unit must not travel as declared) or ``warning``.
        field: The declared field concerned, e.g. ``labels``; ``None`` for the whole entry.
        declared: The declared value as text, if any.
        table: The table value as text, if any.
    """

    code: TableAFindingCode
    severity: Severity
    field: Label | None = None
    declared: Text | None = None
    table: Text | None = None


class TableACitation(DomainModel):
    """The table a lookup used; every result cites it (ADR-0059).

    Attributes:
        table_id: The dataset id.
        edition: The ADR edition.
        version: The dataset version.
        verified: Whether the dataset is verified.
        pages: Source pages of the rows used (empty when the UN number is unknown).
    """

    table_id: Label
    edition: Label
    version: Label
    verified: Flag
    pages: tuple[Page, ...] = ()

    def text(self) -> str:
        """The citation as shown in messages.

        Example:
            >>> TableACitation(table_id="ADR-TABLE-A", edition="ADR 2025", version="2025.1",
            ...                verified=False, pages=(12,)).text()
            'table A ADR-TABLE-A 2025.1, ADR 2025, not verified, page 12'
        """
        checked = "verified" if self.verified else "not verified"
        pages = ", ".join(str(p) for p in self.pages)
        where = f", page {pages}" if self.pages else ""
        return f"table A {self.table_id} {self.version}, {self.edition}, {checked}{where}"


class ResolveStatus(StrEnum):
    """How a declaration related to table A."""

    MATCHED = "matched"
    MERGED = "merged"
    UNKNOWN_UN = "unknown_un"
    NO_TABLE = "no_table"
    CONTRADICTED = "contradicted"


class ResolvedGoods(DomainModel):
    """The effective dangerous-goods data of one unit after the table A lookup.

    The engine and the validator each fill this type with their own code (ADR-0004); tests
    compare the two.

    Attributes:
        status: How the declaration related to the table.
        labels: Effective danger labels, primary first.
        labels_derived: The labels came from the table, not from the declaration.
        packing_group: Effective packing group (``None``: none, or treated as I when unknown).
        tunnel_code: Effective tunnel code.
        transport_category: Effective transport category (for 1.1.3.6, P2.32).
        stowage_codes: Effective CV codes.
        vehicle_codes: Effective V codes.
        food_toxic: Kept apart from food under ADR 7.5.4 (CV28, or the conservative fallback).
        findings: What the lookup found, errors first.
        citation: The table used; ``None`` when no table was loaded.
    """

    status: ResolveStatus
    labels: tuple[DangerLabel, ...] = ()
    labels_derived: Flag = False
    packing_group: PackingGroup | None = None
    tunnel_code: TunnelCode | None = None
    transport_category: TransportCategory | None = None
    stowage_codes: tuple[StowageCode, ...] = ()
    vehicle_codes: tuple[VehicleCode, ...] = ()
    food_toxic: Flag = False
    findings: tuple[TableAFinding, ...] = ()
    citation: TableACitation | None = None

    @property
    def errors(self) -> tuple[TableAFinding, ...]:
        """The findings of severity ``error``."""
        return tuple(f for f in self.findings if f.severity is Severity.ERROR)


def parse_table_a(text: str) -> AdrTableA:
    """Validate table A data given as JSON text (a new ADR edition, AD-01).

    Raises:
        TableAError: If the text is not consistent table A data.
    """
    try:
        return AdrTableA.model_validate_json(text)
    except ValueError as exc:
        raise TableAError(f"invalid table A data: {exc}") from exc


def load_default_table_a() -> AdrTableA:
    """Table A shipped with this package (reads a package data file)."""
    entry = resources.files("tlo_domain") / "data" / "adr_table_a.json"
    return parse_table_a(entry.read_text(encoding="utf-8"))
