"""The API refuses a plan no opening in use could load or unload (P2.73, ST-05, ADR-0067)."""

from __future__ import annotations

from typing import Any

import pytest
from tlo_api.errors import ApiError
from tlo_api.planning import require_openings
from tlo_domain.load_list import LoadList
from tlo_domain.vehicle import Vehicle

#: A curtainsider with its rear portal closed: only the two sides open.
SIDES_ONLY: dict[str, Any] = {
    "name": "Curtainsider", "kind": "semi_trailer", "body_type": "curtainsider",
    "interior": {"length_cm": 1360, "width_cm": 248, "height_cm": 270},
    "openings": [{"wall": "left", "width_cm": 1360, "height_cm": 270},
                 {"wall": "right", "width_cm": 1360, "height_cm": 270}],
    "weights": {"gross_vehicle_weight_kg": 40000, "tare_kg": 14000, "payload_kg": 26000},
}  # fmt: skip


def listing(loading: list[str] | None = None, stop: list[str] | None = None,
            with_stop: bool = False) -> LoadList:  # fmt: skip
    line: dict[str, Any] = {
        "id": "a",
        "article": {
            "reference": "A",
            "designation": "Box",
            "gross_mass_kg": 10,
            "shape": {"kind": "box", "size": {"length_cm": 50, "width_cm": 40, "height_cm": 30}},
        },
    }
    data: dict[str, Any] = {"name": "l", "lines": [line], "loading_openings": loading}
    if with_stop:
        line["stop_id"] = "S1"
        data["stops"] = [{"id": "S1", "sequence": 1, "openings": stop}]
    return LoadList.model_validate(data)


def vehicle() -> Vehicle:
    return Vehicle.model_validate({**SIDES_ONLY, "supports": [
        {"label": "k", "kind": "kingpin", "x_cm": 100, "max_load_kg": 12000, "tare_load_kg": 6000},
        {"label": "t", "kind": "axle_group", "x_cm": 1000, "max_load_kg": 24000,
         "tare_load_kg": 8000}]})  # fmt: skip


@pytest.mark.req("ST-05")
def test_a_vehicle_without_a_rear_door_needs_its_openings_declared() -> None:
    with pytest.raises(ApiError) as refused:
        require_openings(listing(), vehicle())
    assert refused.value.status == 422
    assert "declare loading_openings" in refused.value.message
    assert "left, right" in refused.value.message


@pytest.mark.req("ST-05")
@pytest.mark.req("LI-04")
def test_a_stop_with_lines_needs_an_opening_of_the_vehicle() -> None:
    with pytest.raises(ApiError) as refused:
        require_openings(listing(["left"], with_stop=True), vehicle())
    assert "stop S1" in refused.value.message
    require_openings(listing(["left"], ["right"], with_stop=True), vehicle())


@pytest.mark.req("ST-05")
def test_declared_sides_of_the_vehicle_are_accepted() -> None:
    require_openings(listing(["left", "right"]), vehicle())
    # A side the vehicle lacks is ignored (a notice in the plan), not refused, while another
    # declared side exists.
    require_openings(listing(["rear", "left"]), vehicle())
