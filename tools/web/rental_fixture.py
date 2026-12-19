"""A real rental answer for the tests of the mobile rental flow (plan step P1.45).

Like ``plan_fixture.py``: the screens are tested with what the API answers. A removal made of the
common items is completed by the API's own rules, three rental vehicles are asked by the engine
which of them takes it (LO-02), every plan is checked again by the independent validator, and
the answer of ``POST /v1/rental`` is written to ``apps/web/src/test/fixtures/rental.json``,
together with the vehicles, the list and the stored plan of the recommended vehicle that the
step-by-step screen reads. The vehicle figures are made up, as if read from a rental company's
papers; nothing else is invented.

Run ``uv run python tools/web/rental_fixture.py``, then ``make format``; a test fails when the
file is out of date.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Final

from tlo_api.control import final_indicators
from tlo_api.figures import plan_figures
from tlo_api.fleet import VehicleOut, _catalogue
from tlo_api.instructions import loading_instructions
from tlo_api.load_lists import StoredList, _complete
from tlo_api.planning import DEFAULT_RULE_SETS, Planner, check, rules_for, with_rule_sets
from tlo_api.plans import (
    DoorCheckOut,
    PlanOut,
    RentalOut,
    _option,  # the API's own acceptance of an option (validator, ADR-0030)
)
from tlo_domain.catalog import CatalogField, LicenceCategory, adjust, to_vehicle
from tlo_domain.data_quality import check_load_list
from tlo_domain.items import load_common_items, to_draft
from tlo_domain.load_list import LoadList
from tlo_domain.vehicle import Support, SupportKind, Vehicle
from tlo_engine import EngineParameters, Objective
from tlo_engine.rental import Candidate

ROOT: Final = Path(__file__).resolve().parents[2]
OUTPUT: Final = ROOT / "apps" / "web" / "src" / "test" / "fixtures" / "rental.json"

#: The removal: common items and how many of each. Small enough that only the truck takes it at
#: once and the large van in two trips; the moving boxes carry nothing, because their strength is
#: unknown (EM-01, the weakest carton is assumed).
REMOVAL: Final = (
    ("moving-box", 8), ("book-box", 4), ("washing-machine", 1), ("fridge-freezer", 1),
    ("sofa-3-seat", 1), ("armchair", 1), ("dining-table", 1), ("tv-boxed", 1), ("bicycle", 1),
)  # fmt: skip

#: Rental vehicles: catalogue model, name and the figures of the (made-up) rental papers.
VEHICLES: Final = (
    ("rental-small-van", "Small van", {
        CatalogField.INTERIOR_LENGTH_CM: 250.0, CatalogField.INTERIOR_WIDTH_CM: 165.0,
        CatalogField.INTERIOR_HEIGHT_CM: 135.0, CatalogField.REAR_DOOR_WIDTH_CM: 150.0,
        CatalogField.REAR_DOOR_HEIGHT_CM: 125.0, CatalogField.GROSS_VEHICLE_WEIGHT_KG: 2500.0,
        CatalogField.TARE_KG: 1650.0, CatalogField.PAYLOAD_KG: 850.0,
    }),
    ("rental-large-van", "Large van", {
        CatalogField.INTERIOR_LENGTH_CM: 420.0, CatalogField.INTERIOR_WIDTH_CM: 175.0,
        CatalogField.INTERIOR_HEIGHT_CM: 190.0, CatalogField.REAR_DOOR_WIDTH_CM: 155.0,
        CatalogField.REAR_DOOR_HEIGHT_CM: 180.0, CatalogField.GROSS_VEHICLE_WEIGHT_KG: 3500.0,
        CatalogField.TARE_KG: 2350.0, CatalogField.PAYLOAD_KG: 1150.0,
    }),
    ("rigid-7t5", "Box truck 7.5 t", {
        CatalogField.INTERIOR_LENGTH_CM: 620.0, CatalogField.INTERIOR_WIDTH_CM: 245.0,
        CatalogField.INTERIOR_HEIGHT_CM: 240.0, CatalogField.REAR_DOOR_WIDTH_CM: 240.0,
        CatalogField.REAR_DOOR_HEIGHT_CM: 230.0, CatalogField.GROSS_VEHICLE_WEIGHT_KG: 7490.0,
        CatalogField.TARE_KG: 4600.0, CatalogField.PAYLOAD_KG: 2890.0,
    }),
)  # fmt: skip

#: Axles of the rental papers: position from the front of the cargo space (cm), limit and load
#: when empty (kg); the loads when empty add up to the tare.
AXLES: Final = {
    "rental-small-van": ((-90.0, 1300.0, 1000.0), (180.0, 1400.0, 650.0)),
    "rental-large-van": ((-100.0, 1650.0, 1350.0), (270.0, 2100.0, 1000.0)),
    "rigid-7t5": ((-110.0, 3200.0, 2700.0), (310.0, 5200.0, 1900.0)),
}

#: Fixed identifiers: the fixture must not change from run to run.
LIST_ID: Final = uuid.UUID("00000000-0000-4000-8000-000000000501")
PLAN_ID: Final = uuid.UUID("00000000-0000-4000-8000-000000000502")
SITE_ID: Final = uuid.UUID("00000000-0000-4000-8000-000000000001")


def _vehicle_id(number: int) -> uuid.UUID:
    return uuid.UUID(f"00000000-0000-4000-8000-{510 + number:012d}")


def _removal() -> LoadList:
    """The removal list as the list editor stores it (common items, estimated values)."""
    catalog = load_common_items()
    drafts = tuple(to_draft(catalog.item(item), f"{item}", quantity)
                   for item, quantity in REMOVAL)  # fmt: skip
    completion = _complete("Our move", drafts)
    if completion.load_list is None:
        raise ValueError(f"the removal is not a load list: {completion.findings}")
    return completion.load_list


def _vehicles() -> list[VehicleOut]:
    out = []
    for number, (model, name, figures) in enumerate(VEHICLES):
        entry = adjust(_catalogue().entry(model), figures, new_id="copy", name=name)
        (front_x, front_kg, front_tare), (rear_x, rear_kg, rear_tare) = AXLES[model]
        supports = (
            Support(kind=SupportKind.AXLE_GROUP, label="Front axle", x_cm=front_x,
                    max_load_kg=front_kg, tare_load_kg=front_tare, axle_count=1, steering=True),
            Support(kind=SupportKind.AXLE_GROUP, label="Rear axle", x_cm=rear_x,
                    max_load_kg=rear_kg, tare_load_kg=rear_tare, axle_count=1, driven=True),
        )  # fmt: skip
        vehicle: Vehicle = to_vehicle(entry, accept_unverified=True, supports=supports)
        out.append(VehicleOut(id=_vehicle_id(number), archived=False, site_id=SITE_ID,
                              catalogue_entry=model, vehicle=vehicle))  # fmt: skip
    return out


def build() -> dict[str, Any]:
    """The vehicles, the list, the rental answer and the plan of the recommended vehicle.

    Returns:
        The content of the fixture.

    Raises:
        ValueError: If the answer lacks the cases the tests need (a recommendation with a
            licence warning and two trips in a smaller vehicle).
    """
    names = tuple(DEFAULT_RULE_SETS)
    rules = rules_for(names)
    removal = _removal()
    vehicles = _vehicles()
    offered = {str(v.id): v.vehicle for v in vehicles}
    candidates = [Candidate(id=key, vehicle=vehicle) for key, vehicle in offered.items()]
    planner = Planner()
    answer = planner.rental(removal, candidates, rules, licences=frozenset({LicenceCategory.B}),
                            seed=0)  # fmt: skip
    options = [_option(o, names, offered, removal)
               for o in (answer.recommended, answer.drivable, answer.two_trips)]  # fmt: skip
    if any(refusal is not None for _, refusal in options):
        raise ValueError("the validator refused a rental option")
    recommended, drivable, two_trips = (out for out, _ in options)
    if recommended is None or not recommended.licence_warning or two_trips is None:
        raise ValueError("the sample needs a licence warning and two trips; change the vehicles")
    doors = [DoorCheckOut(vehicle_id=uuid.UUID(cid), unit_id=d.unit_id, status=d.status.value)
             for cid, checks in answer.door_checks for d in checks]  # fmt: skip
    rental = RentalOut(recommended=recommended, drivable=drivable, two_trips=two_trips,
                       door_checks=doors, refused=[])  # fmt: skip
    # What POST /v1/plans stores for the recommended vehicle: the same engine, list and seed.
    vehicle = offered[str(recommended.vehicle_id)]
    parameters = EngineParameters(objective=Objective.VOLUME, iterations=0, time_budget_s=None)
    plan = planner.build(removal, vehicle, rules, seed=0, tractor=None, parameters=parameters,
                         name="Our move")  # fmt: skip
    checked = check(with_rule_sets(plan, names), rules)
    if checked.plan.placements != recommended.plans[0].plan.placements:
        raise ValueError("the stored plan is not the recommended one; the flow would show another")
    stored = PlanOut(id=PLAN_ID, status=checked.status, plan=checked.plan,
                     figures=plan_figures(checked), validation=list(checked.findings),
                     instructions=loading_instructions(checked),
                     indicators=final_indicators(checked))  # fmt: skip
    return {
        "vehicles": [v.model_dump(mode="json") for v in vehicles],
        "list": StoredList(id=LIST_ID, load_list=removal,
                           findings=list(check_load_list(removal))).model_dump(mode="json"),
        "rental": rental.model_dump(mode="json"),
        "plan": stored.model_dump(mode="json"),
    }  # fmt: skip


def main() -> int:
    """Write the fixture."""
    text = json.dumps(build(), indent=2, ensure_ascii=False) + "\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(text)} characters")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
