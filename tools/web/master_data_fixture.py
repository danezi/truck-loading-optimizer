"""Catalogue, vehicle, articles and load lists for the tests of the web app (plan step P1.38).

Like ``plan_fixture.py``: the screens are tested with what the API answers. The sample files are
read by the API's own import, the lists completed and checked by its own rules, and the result is
written to ``apps/web/src/test/fixtures/master-data.json``. Names and goods are made up.

Run ``uv run python tools/web/master_data_fixture.py``, then ``make format``; a test fails when
the file is out of date.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Final

from tlo_api.fleet import ArticleOut, SiteOut, VehicleOut, _catalogue
from tlo_api.imports import ImportResult, parse_csv
from tlo_api.load_lists import Completion, Item, StoredList, _complete
from tlo_domain.article import Article, Fragility
from tlo_domain.catalog import CatalogField, adjust, to_vehicle
from tlo_domain.data_quality import DraftLine, check_load_list
from tlo_domain.items import load_common_items
from tlo_domain.load_list import LoadLine, LoadList, Stop
from tlo_domain.vehicle import Support, SupportKind

ROOT: Final = Path(__file__).resolve().parents[2]
OUTPUT: Final = ROOT / "apps" / "web" / "src" / "test" / "fixtures" / "master-data.json"
#: Every status of a value: unverified, derived and missing ones, and a model without any figure.
MODELS: Final = ("container-20-gp", "semi-trailer-standard", "rigid-7t5")

HEADER: Final = (
    "designation;quantity;length_cm;width_cm;height_cm;gross_mass_kg;fragility;stop;stop_sequence"
)
#: A tour without anything to correct.
TOUR: Final = f"""{HEADER}
Drinks, Euro pallet;3;120;80;125;480;none;Market;1
Cable drum;2;80;80;60;145,5;low;Market;1
Window frames;1;210;80;150;260;medium;Riverside;2
Fittings, crate;4;60;40;30;35;none;Riverside;2
"""
#: A removal: no size, no weight, a size in the wrong unit.
REMOVAL: Final = """designation;quantity;length_cm;width_cm;height_cm;gross_mass_kg;fragility
Washing machine;1;;;;70;medium
Books;12;60;40;35;;low
Toolbox;1;4;3;3;12;
"""
#: Errors in two cells: nothing is imported.
WRONG: Final = """designation;quantity;length_cm;width_cm;height_cm;gross_mass_kg
Washing machine;one;60;60;85;70
Piano;1;150;60;1.234;220
"""
#: What the user enters for the washing machine of the removal.
MACHINE_CM: Final = (60.0, 60.0, 85.0)


def _id(number: int) -> uuid.UUID:
    """A fixed identifier: the fixture must not change from run to run."""
    return uuid.UUID(f"00000000-0000-4000-8000-{number:012d}")


def _read(text: str) -> tuple[ImportResult, Completion]:
    """What ``POST /v1/load-lists/import`` answers for a file without errors."""
    result = parse_csv(text.encode())
    stops = None if result.stops is None else [Stop(id=s, sequence=n) for s, n in result.stops]
    return result, _complete("Imported list", result.drafts, stops)


def _ids(lines: tuple[DraftLine, ...] | tuple[LoadLine, ...]) -> list[str]:
    return [line.id for line in lines]


def _exchanges(drafts: tuple[DraftLine, ...]) -> list[dict[str, Any]]:
    """What the editor asks about these lines: the gaps completed, then the whole list checked.

    A weight the import has estimated is no gap: the editor keeps it.
    """
    gaps = tuple(d.model_copy(update={"stop_id": None}) for d in drafts if d.length_cm is None)
    asked: list[dict[str, Any]] = []
    if gaps:
        answer = _complete("-", gaps)
        asked.append({"path": "/v1/load-lists/complete", "lines": _ids(gaps),
                      "answer": answer.model_dump(mode="json")})  # fmt: skip
    whole = _complete("-", drafts).load_list
    if whole is not None:
        findings = [f.model_dump(mode="json") for f in check_load_list(whole)]
        asked.append({"path": "/v1/load-lists/check", "lines": _ids(whole.lines),
                      "answer": {"findings": findings}})  # fmt: skip
    return asked


def _vehicle() -> VehicleOut:
    """A 7.5 t truck copied from the catalogue with every figure from its papers."""
    figures = {
        CatalogField.INTERIOR_LENGTH_CM: 620.0, CatalogField.INTERIOR_WIDTH_CM: 245.0,
        CatalogField.INTERIOR_HEIGHT_CM: 240.0, CatalogField.REAR_DOOR_WIDTH_CM: 240.0,
        CatalogField.REAR_DOOR_HEIGHT_CM: 230.0, CatalogField.GROSS_VEHICLE_WEIGHT_KG: 7490.0,
        CatalogField.TARE_KG: 4600.0, CatalogField.PAYLOAD_KG: 2890.0,
    }  # fmt: skip
    entry = adjust(
        _catalogue().entry("rigid-7t5"), figures, new_id="copy", name="Truck 7.5 t, no. 4"
    )
    front = Support(kind=SupportKind.AXLE_GROUP, label="Front axle", x_cm=-110.0,
                    max_load_kg=3200.0, axle_count=1, steering=True)  # fmt: skip
    rear = Support(kind=SupportKind.AXLE_GROUP, label="Rear axle", x_cm=310.0,
                   max_load_kg=5200.0, axle_count=1, driven=True)  # fmt: skip
    vehicle = to_vehicle(entry, accept_unverified=True, supports=(front, rear))
    return VehicleOut(id=_id(201), archived=False, site_id=_id(1), catalogue_entry="rigid-7t5",
                      vehicle=vehicle.model_copy(update={"registration": "B-TL 1204"}))  # fmt: skip


def _articles(tour: LoadList, removal: LoadList) -> list[ArticleOut]:
    def out(number: int, article: Article, reference: str) -> ArticleOut:
        named = article.model_copy(update={"reference": reference})
        return ArticleOut(id=_id(number), archived=False, article=named)

    return [out(301, tour.lines[0].article, "KE-110"), out(302, removal.lines[0].article, "BK-12")]


def build() -> dict[str, Any]:
    """Everything the API would answer about the sample data.

    Returns:
        The content of the fixture.
    """
    tour_file, tour = _read(TOUR)
    removal_file, removal = _read(REMOVAL)
    if tour.load_list is None or removal.load_list is None:
        raise ValueError(f"a sample file is wrong: {tour_file.errors} {removal_file.errors}")
    length, width, height = MACHINE_CM
    machine = removal_file.drafts[0].model_copy(
        update={"length_cm": length, "width_cm": width, "height_cm": height,
                "fragility": Fragility.MEDIUM})  # fmt: skip
    repaired = (machine, *removal_file.drafts[1:])
    stored = tour.load_list.model_copy(update={"name": "Tour 118"})
    wrong = parse_csv(WRONG.encode()).errors
    return {
        "sites": [SiteOut(id=_id(1), name="Depot North").model_dump(mode="json")],
        "catalogue": [_catalogue().entry(m).model_dump(mode="json") for m in MODELS],
        "items": [Item.model_validate(item.model_dump()).model_dump(mode="json")
                  for item in load_common_items().items[:4]],
        "vehicles": [_vehicle().model_dump(mode="json")],
        "articles": [article.model_dump(mode="json")
                     for article in _articles(tour.load_list, removal.load_list)],
        "lists": [StoredList(id=_id(401), load_list=stored,
                             findings=list(check_load_list(stored))).model_dump(mode="json")],
        "files": {
            "tour": {"content": TOUR, "answer": tour.model_dump(mode="json")},
            "removal": {"content": REMOVAL, "answer": removal.model_dump(mode="json")},
            "wrong": {"content": WRONG, "details": [
                {"path": f"rows.{e.row}.{e.column}", "message": e.message, "type": "import"}
                for e in wrong]},
        },
        "exchanges": [*_exchanges(tour_file.drafts), *_exchanges(removal_file.drafts),
                      *_exchanges(repaired)],
    }  # fmt: skip


def main() -> int:
    """Write the fixture."""
    text = json.dumps(build(), indent=2, ensure_ascii=False) + "\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(text)} characters")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
