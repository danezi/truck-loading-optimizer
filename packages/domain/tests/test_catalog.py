"""Tests for tlo_domain.catalog (plan step P1.23; FL-08, LO-01, LO-09; ADR-0024).

Acceptance criteria: every catalogue value has a source reference or an "unverified" flag;
models are copyable and adjustable.
"""

from __future__ import annotations

import json
from importlib import resources

import pytest
from tlo_domain.catalog import (
    REQUIRED_FIELDS,
    CatalogEntry,
    CatalogError,
    CatalogField,
    CatalogLayout,
    CatalogValue,
    EntryKind,
    IncompleteEntryError,
    LicenceCategory,
    ValueStatus,
    adjust,
    load_default_catalog,
    parse_catalog,
    to_vehicle,
)
from tlo_domain.vehicle import Support, SupportKind, TareSource, VehicleKind, Wall

CATALOG = load_default_catalog()

#: Axle data of an actual trailer, as the user enters them from its papers (test values).
TRAILER_SUPPORTS = (
    Support(label="kingpin", kind=SupportKind.KINGPIN, x_cm=-50, max_load_kg=12000),
    Support(
        label="axles",
        kind=SupportKind.AXLE_GROUP,
        x_cm=900,
        max_load_kg=27000,
        axle_count=3,
        axle_spacing_cm=131,
    ),
)

STANDARD_MODELS = {"semi-trailer-standard", "semi-trailer-mega", "rigid-7t5", "van-3t5",
                   "container-20-gp", "container-40-gp", "container-40-hc"}  # fmt: skip


@pytest.mark.req("FL-08", "LO-01")
def test_the_catalogue_has_every_standard_model_and_rental_categories() -> None:
    kinds = {e.id: e.kind for e in CATALOG.entries}
    assert {i for i, k in kinds.items() if k is EntryKind.STANDARD_MODEL} >= STANDARD_MODELS
    assert sum(k is EntryKind.RENTAL_CATEGORY for k in kinds.values()) >= 3


@pytest.mark.req("LO-09", "FL-08")
def test_every_value_has_a_source_or_is_flagged_missing() -> None:
    for entry in CATALOG.entries:
        for value in entry.values:
            if value.status is ValueStatus.MISSING:
                assert value.value is None
                continue
            assert value.value is not None
            assert value.source is not None
            if value.status is ValueStatus.UNVERIFIED:
                # A secondary source is cited with where it was read (risk R1).
                assert "http" in value.source, (entry.id, value.field)
        licence = entry.licence
        assert (licence.category is None) == (licence.status is ValueStatus.MISSING)
        assert licence.status is ValueStatus.MISSING or licence.source is not None


@pytest.mark.req("LO-09")
def test_nothing_is_marked_verified_without_a_manufacturer_or_partner_confirmation() -> None:
    # The shipped data come from public pages only; "verified" needs a confirmation (ADR-0024).
    statuses = (
        {v.status for e in CATALOG.entries for v in e.values}
        | {e.licence.status for e in CATALOG.entries}
        | {e.multi_temperature.status for e in CATALOG.entries if e.multi_temperature}
    )
    assert ValueStatus.VERIFIED not in statuses
    assert ValueStatus.USER not in statuses


@pytest.mark.req("LO-01", "LO-09")
def test_a_rental_category_states_volume_and_flags_what_the_company_does_not_print() -> None:
    luton = CATALOG.entry("rental-luton-tail-lift")
    assert luton.value(CatalogField.LOAD_VOLUME_M3).value == 18
    assert luton.value(CatalogField.PAYLOAD_KG).value == 800  # lower end of 800-1,200 kg
    assert luton.value(CatalogField.REAR_DOOR_WIDTH_CM).status is ValueStatus.MISSING
    # "Approx. 2.2 m" may be above the real height: not taken (ADR-0024).
    assert luton.value(CatalogField.INTERIOR_HEIGHT_CM).status is ValueStatus.MISSING
    assert luton.licence.category is LicenceCategory.B


@pytest.mark.req("FL-08", "LO-09")
def test_a_complete_entry_becomes_a_vehicle_once_unverified_values_are_accepted() -> None:
    entry = CATALOG.entry("container-20-gp")
    with pytest.raises(IncompleteEntryError) as refused:
        to_vehicle(entry)
    assert refused.value.missing == ()
    assert CatalogField.INTERIOR_LENGTH_CM in refused.value.unverified
    vehicle = to_vehicle(entry, accept_unverified=True)
    assert vehicle.kind is VehicleKind.CONTAINER
    assert vehicle.interior.as_tuple() == (589.0, 235.0, 236.0)
    (door,) = vehicle.openings
    assert (door.wall, door.offset_cm, door.width_cm, door.height_cm) == (Wall.REAR, 5.5, 224, 226)
    assert vehicle.weights.tare_source is TareSource.ESTIMATED
    assert vehicle.supports == ()


@pytest.mark.req("FL-08")
def test_an_incomplete_entry_names_what_is_missing() -> None:
    with pytest.raises(IncompleteEntryError, match="missing interior_height_cm") as refused:
        to_vehicle(CATALOG.entry("semi-trailer-standard"), accept_unverified=True)
    assert refused.value.missing == (
        CatalogField.INTERIOR_HEIGHT_CM, CatalogField.REAR_DOOR_WIDTH_CM,
        CatalogField.REAR_DOOR_HEIGHT_CM, CatalogField.GROSS_VEHICLE_WEIGHT_KG,
        CatalogField.TARE_KG, CatalogField.PAYLOAD_KG)  # fmt: skip


@pytest.mark.req("FL-08")
def test_a_model_is_copied_and_adjusted_without_changing_the_original() -> None:
    model = CATALOG.entry("semi-trailer-standard")
    filled = {CatalogField.INTERIOR_HEIGHT_CM: 270, CatalogField.REAR_DOOR_WIDTH_CM: 248,
              CatalogField.REAR_DOOR_HEIGHT_CM: 265, CatalogField.GROSS_VEHICLE_WEIGHT_KG: 36000,
              CatalogField.TARE_KG: 7000, CatalogField.PAYLOAD_KG: 29000}  # fmt: skip
    mine = adjust(model, filled, new_id="my-trailer", name="My trailer",
                  licence=LicenceCategory.CE)  # fmt: skip
    assert (mine.id, mine.name) == ("my-trailer", "My trailer")
    assert mine.value(CatalogField.TARE_KG).status is ValueStatus.USER
    assert mine.value(CatalogField.INTERIOR_LENGTH_CM) == model.value(
        CatalogField.INTERIOR_LENGTH_CM)  # fmt: skip
    assert mine.licence.status is ValueStatus.USER
    assert model.value(CatalogField.TARE_KG).status is ValueStatus.MISSING
    with pytest.raises(ValueError, match="kingpin"):
        to_vehicle(mine, accept_unverified=True)
    vehicle = to_vehicle(mine, accept_unverified=True, supports=TRAILER_SUPPORTS)
    assert vehicle.interior.as_tuple() == (1362.0, 248.0, 270.0)
    assert vehicle.supports == TRAILER_SUPPORTS
    assert vehicle.weights.tare_source is TareSource.ESTIMATED
    # The interior length and width stay unverified: without acceptance, no vehicle.
    with pytest.raises(IncompleteEntryError, match="unverified interior_length_cm"):
        to_vehicle(mine)


def test_catalogue_values_are_checked_at_the_boundary() -> None:
    with pytest.raises(ValueError, match="missing exactly when"):
        CatalogValue(field=CatalogField.TARE_KG, value=10.0, status=ValueStatus.MISSING)
    with pytest.raises(ValueError, match="missing exactly when"):
        CatalogValue(field=CatalogField.TARE_KG, status=ValueStatus.UNVERIFIED, source="x")
    with pytest.raises(ValueError, match="names its source"):
        CatalogValue(field=CatalogField.TARE_KG, value=10.0, status=ValueStatus.DERIVED)
    with pytest.raises(KeyError):
        CATALOG.entry("no-such-entry")


def test_a_broken_catalogue_file_is_refused() -> None:
    raw = (resources.files("tlo_domain") / "data" / "vehicle_catalog.json").read_text(
        encoding="utf-8")  # fmt: skip
    with pytest.raises(CatalogError):
        parse_catalog("{")
    data = json.loads(raw)
    data["entries"][0]["values"] = data["entries"][0]["values"][1:]
    with pytest.raises(CatalogError, match="every catalogue field once"):
        parse_catalog(json.dumps(data))
    data = json.loads(raw)
    data["entries"].append(data["entries"][0])
    with pytest.raises(CatalogError, match="unique"):
        parse_catalog(json.dumps(data))
    licence = json.loads(raw)
    licence["entries"][0]["licence"] = {"category": "B", "status": "missing"}
    with pytest.raises(CatalogError, match="licence"):
        parse_catalog(json.dumps(licence))
    unsourced = json.loads(raw)
    unsourced["entries"][0]["licence"] = {"category": "B", "status": "derived"}
    with pytest.raises(CatalogError, match="names its source"):
        parse_catalog(json.dumps(unsourced))


def test_required_fields_are_the_ones_a_vehicle_needs() -> None:
    assert set(REQUIRED_FIELDS) == set(CatalogField) - {
        CatalogField.LOAD_VOLUME_M3, CatalogField.PALLET_SPACES}  # fmt: skip


@pytest.mark.req("FL-08", "LO-09")
def test_a_derived_value_whose_inputs_change_becomes_missing() -> None:
    container = CATALOG.entry("container-20-gp")
    heavier = adjust(container, {CatalogField.PAYLOAD_KG: 28000}, new_id="my-box", name="Mine")
    gross = heavier.value(CatalogField.GROSS_VEHICLE_WEIGHT_KG)
    assert gross.status is ValueStatus.MISSING
    with pytest.raises(IncompleteEntryError, match="missing gross_vehicle_weight_kg"):
        to_vehicle(heavier, accept_unverified=True)
    plated = adjust(container, {CatalogField.PAYLOAD_KG: 28000,
                                CatalogField.GROSS_VEHICLE_WEIGHT_KG: 30480},
                    new_id="my-box", name="Mine")  # fmt: skip
    assert to_vehicle(plated, accept_unverified=True).weights.payload_kg == 28000
    untouched = adjust(container, {CatalogField.INTERIOR_HEIGHT_CM: 230}, new_id="b", name="B")
    assert untouched.value(CatalogField.GROSS_VEHICLE_WEIGHT_KG).status is ValueStatus.DERIVED


def test_an_adjusted_copy_is_validated() -> None:
    container = CATALOG.entry("container-20-gp")
    with pytest.raises(ValueError, match="id"):
        adjust(container, {}, new_id="Not An Id", name="Mine")
    with pytest.raises(ValueError, match="name"):
        adjust(container, {}, new_id="mine", name="")


def test_a_door_wider_than_the_body_is_refused() -> None:
    container = CATALOG.entry("container-20-gp")
    wide = adjust(container, {CatalogField.REAR_DOOR_WIDTH_CM: 300}, new_id="wide", name="Wide")
    with pytest.raises(ValueError, match="offset_cm"):
        to_vehicle(wide, accept_unverified=True)


# --- multi-temperature models (P2.75, ADR-0069) ---------------------------------------------


@pytest.mark.req("FL-08", "LO-09", "TE-02")
def test_the_multi_temperature_reefer_gives_what_its_sheet_prints_and_no_layout() -> None:
    reefer = CATALOG.entry("semi-trailer-reefer-multitemp")
    assert (reefer.value(CatalogField.INTERIOR_LENGTH_CM).value,
            reefer.value(CatalogField.INTERIOR_WIDTH_CM).value,
            reefer.value(CatalogField.INTERIOR_HEIGHT_CM).value) == (1331, 246, 263)  # fmt: skip
    # The tare printed is without the cooling unit: not taken (it would overstate the payload).
    assert reefer.value(CatalogField.TARE_KG).status is ValueStatus.MISSING
    layout = reefer.multi_temperature
    assert layout is not None
    assert layout.layout is None
    assert layout.status is ValueStatus.MISSING
    assert layout.note is not None
    assert "bulkhead" in layout.note


LAYOUT = {
    "bulkheads": [{"label": "B1", "min_x_cm": 200, "max_x_cm": 400, "step_cm": 50,
                   "thickness_cm": 6}],
    "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
              {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
}  # fmt: skip


def reefer_box(status: str = "unverified") -> CatalogEntry:
    """The 20 ft container entry as a reefer with a catalogue layout (test data)."""
    data = CATALOG.entry("container-20-gp").model_dump(mode="json")
    data.update({"id": "reefer-test", "body_type": "container"})
    data["multi_temperature"] = {"layout": LAYOUT, "status": status,
                                 "source": "test data, https://example.org"}  # fmt: skip
    return CatalogEntry.model_validate(data)


@pytest.mark.req("FL-08", "LO-09", "TE-02")
def test_an_unverified_layout_is_copied_only_once_accepted() -> None:
    with pytest.raises(IncompleteEntryError, match="unverified multi-temperature layout"):
        to_vehicle(reefer_box())
    vehicle = to_vehicle(reefer_box(), accept_unverified=True)
    assert vehicle.multi_temperature is not None
    assert vehicle.multi_temperature.bulkheads[0].label == "B1"
    assert to_vehicle(CATALOG.entry("container-20-gp"),
                      accept_unverified=True).multi_temperature is None  # fmt: skip


@pytest.mark.req("LO-09", "TE-02")
def test_a_catalogue_layout_is_missing_exactly_when_it_says_so_and_names_its_source() -> None:
    with pytest.raises(ValueError, match="missing exactly when"):
        CatalogLayout.model_validate({"status": "unverified", "source": "x"})
    with pytest.raises(ValueError, match="missing exactly when"):
        CatalogLayout.model_validate({"layout": LAYOUT, "status": "missing"})
    with pytest.raises(ValueError, match="names its source"):
        CatalogLayout.model_validate({"layout": LAYOUT, "status": "unverified"})
