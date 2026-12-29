"""The vehicle catalogue: standard models and rental categories with a source per value.

Requirements: FL-08 (library of standard models, copyable and adjustable), LO-01 (rental
categories: volume, interior dimensions, door opening, payload, licence), LO-09 (data from
the rental companies, never from unflagged estimates). ADR-0024.

Every figure is a :class:`CatalogValue` with a status:

- ``verified``: confirmed by the manufacturer or a partner agreement;
- ``unverified``: a cited secondary source (risk R1): shown flagged, never silently trusted;
- ``derived``: computed from other catalogue values or from a cited rule (the source says how);
- ``user``: entered by the user when adjusting a copy;
- ``missing``: no source found, so no value. Nothing is ever estimated to fill a gap.

An entry lists every :class:`CatalogField` exactly once. :func:`adjust` copies an entry and
replaces values (FL-08); :func:`to_vehicle` builds a :class:`~tlo_domain.vehicle.Vehicle` only
when every required value is present, and only with ``accept_unverified=True`` when one of
them is unverified, so that a person confirms flagged data before it is used. Axle data are
not catalogued (no source gives them for a model): they are passed in from the actual
vehicle, and the engine plans a road vehicle only with them (FL-03, FL-04).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from enum import StrEnum
from importlib import resources
from typing import Annotated, Final, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.base import DomainModel, Label
from tlo_domain.geometry import Dimensions
from tlo_domain.vehicle import (
    BodyType,
    MultiTemperatureLayout,
    Opening,
    Support,
    TareSource,
    Vehicle,
    VehicleKind,
    VehicleWeights,
    Wall,
)

__all__ = [
    "REQUIRED_FIELDS",
    "Catalog",
    "CatalogEntry",
    "CatalogError",
    "CatalogField",
    "CatalogLayout",
    "CatalogValue",
    "EntryKind",
    "IncompleteEntryError",
    "LicenceCategory",
    "ValueStatus",
    "adjust",
    "load_default_catalog",
    "parse_catalog",
    "to_vehicle",
]

Text = Annotated[str, Strict(), Field(min_length=1, max_length=500)]
EntryId = Annotated[str, Strict(), Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,63}$")]
Number = Annotated[float, Strict(), Field(gt=0, le=1_000_000, allow_inf_nan=False)]


class CatalogError(ValueError):
    """Raised for catalogue data that cannot be read or is inconsistent."""


class IncompleteEntryError(ValueError):
    """Raised when a vehicle cannot be built: values missing or not confirmed.

    Attributes:
        missing: Required fields without a value.
        unverified: Required fields whose value is unverified and was not accepted.
    """

    def __init__(self, entry_id: str, missing: tuple[CatalogField, ...],
                 unverified: tuple[CatalogField, ...], layout_unverified: bool = False,
                 ) -> None:  # fmt: skip
        """Name the entry and the fields that stop the vehicle from being built."""
        self.missing, self.unverified = missing, unverified
        self.layout_unverified = layout_unverified
        parts = []
        if missing:
            parts.append("missing " + ", ".join(missing))
        if unverified:
            parts.append("unverified " + ", ".join(unverified))
        if layout_unverified:
            parts.append("unverified multi-temperature layout")
        super().__init__(f"catalogue entry {entry_id}: {'; '.join(parts)}")


class ValueStatus(StrEnum):
    """How far a catalogue value can be trusted (LO-09)."""

    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    DERIVED = "derived"
    USER = "user"
    MISSING = "missing"


class CatalogField(StrEnum):
    """The figures a catalogue entry gives (FL-02, FL-03, LO-01). Lengths cm, masses kg."""

    INTERIOR_LENGTH_CM = "interior_length_cm"
    INTERIOR_WIDTH_CM = "interior_width_cm"
    INTERIOR_HEIGHT_CM = "interior_height_cm"
    REAR_DOOR_WIDTH_CM = "rear_door_width_cm"
    REAR_DOOR_HEIGHT_CM = "rear_door_height_cm"
    GROSS_VEHICLE_WEIGHT_KG = "gross_vehicle_weight_kg"
    TARE_KG = "tare_kg"
    PAYLOAD_KG = "payload_kg"
    LOAD_VOLUME_M3 = "load_volume_m3"
    PALLET_SPACES = "pallet_spaces"


#: Fields a vehicle cannot be built without.
REQUIRED_FIELDS: Final = (
    CatalogField.INTERIOR_LENGTH_CM,
    CatalogField.INTERIOR_WIDTH_CM,
    CatalogField.INTERIOR_HEIGHT_CM,
    CatalogField.REAR_DOOR_WIDTH_CM,
    CatalogField.REAR_DOOR_HEIGHT_CM,
    CatalogField.GROSS_VEHICLE_WEIGHT_KG,
    CatalogField.TARE_KG,
    CatalogField.PAYLOAD_KG,
)


class LicenceCategory(StrEnum):
    """Driving licence categories of Directive 2006/126/EC (LO-05)."""

    B = "B"
    BE = "BE"
    C1 = "C1"
    C1E = "C1E"
    C = "C"
    CE = "CE"


class EntryKind(StrEnum):
    """A standard model (FL-08) or a rental category (LO-01)."""

    STANDARD_MODEL = "standard_model"
    RENTAL_CATEGORY = "rental_category"


class CatalogValue(DomainModel):
    """One catalogue figure with its provenance.

    ``value`` is ``None`` exactly when the status is ``missing``; every other value names its
    ``source`` (a document, a page with its URL, a rule, or "entered by the user"). ``note``
    says what was chosen when sources disagree, or what the source leaves open.
    """

    field: CatalogField
    value: Number | None = None
    status: ValueStatus
    source: Text | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.value is None) != (self.status is ValueStatus.MISSING):
            raise ValueError(f"{self.field}: a value is missing exactly when its status says so")
        if self.status is not ValueStatus.MISSING and self.source is None:
            raise ValueError(f"{self.field}: every value names its source")
        return self


#: Derived fields and the fields they are computed from (ADR-0024).
DERIVED_FROM: Final = {
    CatalogField.GROSS_VEHICLE_WEIGHT_KG: (CatalogField.TARE_KG, CatalogField.PAYLOAD_KG),
}


class CatalogLicence(DomainModel):
    """The licence a vehicle needs, with its provenance (LO-01, LO-05)."""

    category: LicenceCategory | None = None
    status: ValueStatus
    source: Text | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.category is None) != (self.status is ValueStatus.MISSING):
            raise ValueError("licence: a category is missing exactly when its status says so")
        if self.status is not ValueStatus.MISSING and self.source is None:
            raise ValueError("licence: a category names its source")
        return self


class CatalogLayout(DomainModel):
    """The multi-temperature layout of a model with its provenance (TE-02, LO-09, ADR-0069).

    ``layout`` is ``None`` exactly when the status is ``missing``: the bulkhead rail, the
    evaporators or the bands are not published, and nothing is estimated in their place.
    The bands of a catalogue layout are the model's usual ones; the user sets the bands of each
    trip on the copy.
    """

    layout: MultiTemperatureLayout | None = None
    status: ValueStatus
    source: Text | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.layout is None) != (self.status is ValueStatus.MISSING):
            raise ValueError("multi-temperature layout: missing exactly when its status says so")
        if self.status is not ValueStatus.MISSING and self.source is None:
            raise ValueError("multi-temperature layout: a layout names its source")
        return self


class CatalogEntry(DomainModel):
    """A standard model or rental category with every catalogue field listed once."""

    id: EntryId
    kind: EntryKind
    name: Label
    vehicle_kind: VehicleKind
    body_type: BodyType
    example_models: Text | None = None
    values: tuple[CatalogValue, ...]
    licence: CatalogLicence
    # Movable bulkheads and compartments of a multi-temperature model (ADR-0069).
    multi_temperature: CatalogLayout | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        fields = [v.field for v in self.values]
        if fields != list(CatalogField):
            raise ValueError(f"entry {self.id}: list every catalogue field once, in field order")
        return self

    def value(self, field: CatalogField) -> CatalogValue:
        """The catalogue value of a field."""
        return self.values[list(CatalogField).index(field)]


class Catalog(DomainModel):
    """The catalogue: entries with unique identifiers."""

    version: Annotated[str, Strict(), Field(min_length=1, max_length=40)]
    entries: tuple[CatalogEntry, ...] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [e.id for e in self.entries]
        if len(set(ids)) != len(ids):
            raise ValueError("catalogue entry identifiers must be unique")
        return self

    def entry(self, entry_id: str) -> CatalogEntry:
        """The entry with this identifier.

        Raises:
            KeyError: If there is none.
        """
        for e in self.entries:
            if e.id == entry_id:
                return e
        raise KeyError(f"no catalogue entry {entry_id}")


def parse_catalog(text: str) -> Catalog:
    """Read a catalogue from JSON, validated at the boundary.

    Raises:
        CatalogError: If the text is not valid JSON or not a valid catalogue.
    """
    try:
        return Catalog.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValueError) as error:
        raise CatalogError(f"invalid vehicle catalogue: {error}") from error


def load_default_catalog() -> Catalog:
    """The catalogue shipped with this package (reads a package data file)."""
    entry = resources.files("tlo_domain") / "data" / "vehicle_catalog.json"
    return parse_catalog(entry.read_text(encoding="utf-8"))


def adjust(entry: CatalogEntry, changes: Mapping[CatalogField, float], *, new_id: str,
           name: str, licence: LicenceCategory | None = None) -> CatalogEntry:  # fmt: skip
    """A copy of an entry with some values replaced by the user's (FL-08).

    The copy keeps every other value with its provenance; replaced values get the status
    ``user``. A derived value whose inputs change and that the user does not replace becomes
    missing: its provenance would no longer hold. The copy is validated like any entry; the
    original is unchanged.

    Raises:
        ValueError: If the new identifier or name is invalid.

    Example:
        >>> van = load_default_catalog().entry("rental-luton-tail-lift")
        >>> mine = adjust(van, {CatalogField.REAR_DOOR_WIDTH_CM: 200}, new_id="my-luton",
        ...               name="My Luton")
        >>> mine.value(CatalogField.REAR_DOOR_WIDTH_CM).status
        <ValueStatus.USER: 'user'>
    """

    def updated(v: CatalogValue) -> CatalogValue:
        if v.field in changes:
            return CatalogValue(field=v.field, value=float(changes[v.field]),
                                status=ValueStatus.USER, source="entered by the user")  # fmt: skip
        inputs = DERIVED_FROM.get(v.field, ())
        if v.status is ValueStatus.DERIVED and any(f in changes for f in inputs):
            return CatalogValue(field=v.field, status=ValueStatus.MISSING,
                                note="derived from values the user changed: enter it")  # fmt: skip
        return v

    values = tuple(updated(v) for v in entry.values)
    new_licence = entry.licence
    if licence is not None:
        new_licence = CatalogLicence(category=licence, status=ValueStatus.USER,
                                     source="entered by the user")  # fmt: skip
    return CatalogEntry.model_validate({**dict(entry), "id": new_id, "name": name,
                                        "values": values, "licence": new_licence})  # fmt: skip


def to_vehicle(entry: CatalogEntry, *, accept_unverified: bool = False,
               supports: tuple[Support, ...] = ()) -> Vehicle:  # fmt: skip
    """A vehicle built from a complete entry (FL-08, LO-09).

    The rear door is centred across the width. The tare always counts as estimated: a
    catalogue or user figure is not proven to be this vehicle's registration (DM-02). Axle
    data are not catalogued: ``supports`` come from the actual vehicle (registration,
    manufacturer's plate; FL-03, FL-04). A semi-trailer needs them (its kingpin), and the
    engine plans only with them.

    Args:
        entry: A catalogue entry or an adjusted copy.
        accept_unverified: True once a person has confirmed the unverified values shown, the
            multi-temperature layout included (ADR-0069).
        supports: Axle groups and kingpin of the actual vehicle, front to back.

    Returns:
        The vehicle.

    Raises:
        IncompleteEntryError: If a required value is missing, or unverified without
            ``accept_unverified``.
    """
    missing = tuple(f for f in REQUIRED_FIELDS if entry.value(f).value is None)
    unverified = () if accept_unverified else tuple(
        f for f in REQUIRED_FIELDS if entry.value(f).status is ValueStatus.UNVERIFIED)  # fmt: skip
    catalog_layout = entry.multi_temperature
    layout = catalog_layout.layout if catalog_layout is not None else None
    layout_unverified = (
        not accept_unverified
        and catalog_layout is not None
        and catalog_layout.status is ValueStatus.UNVERIFIED
    )
    if missing or unverified or layout_unverified:
        raise IncompleteEntryError(entry.id, missing, unverified, layout_unverified)

    numbers = {v.field: v.value for v in entry.values if v.value is not None}

    def number(field: CatalogField) -> float:
        return numbers[field]

    width = number(CatalogField.INTERIOR_WIDTH_CM)
    door_width = number(CatalogField.REAR_DOOR_WIDTH_CM)
    return Vehicle(
        name=entry.name, model_designation=entry.example_models, kind=entry.vehicle_kind,
        body_type=entry.body_type,
        interior=Dimensions(length_cm=number(CatalogField.INTERIOR_LENGTH_CM), width_cm=width,
                            height_cm=number(CatalogField.INTERIOR_HEIGHT_CM)),
        openings=(Opening(wall=Wall.REAR, offset_cm=(width - door_width) / 2,
                          width_cm=door_width,
                          height_cm=number(CatalogField.REAR_DOOR_HEIGHT_CM)),),
        weights=VehicleWeights(
            gross_vehicle_weight_kg=number(CatalogField.GROSS_VEHICLE_WEIGHT_KG),
            tare_kg=number(CatalogField.TARE_KG), payload_kg=number(CatalogField.PAYLOAD_KG),
            tare_source=TareSource.ESTIMATED,
        ),
        supports=supports,
        multi_temperature=layout,
    )  # fmt: skip
