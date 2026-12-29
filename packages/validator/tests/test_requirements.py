"""Tests for the customer requirements in tlo_validator.cargo (plan step P2.39, ADR-0065).

A required loading direction (a face toward a side, an axis along the direction of travel) is
judged from the recorded rotation; a unit the customer requires accessible keeps nothing on
top and a free way out to a rear or side opening, as dangerous goods do (AD-04).
"""

from __future__ import annotations

from typing import Any

import pytest
from tlo_domain.adr import load_default_adr_tables
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_domain.rules import load_default_rule_sets
from tlo_validator.cargo import check_cargo

ADR = load_default_adr_tables()
COMPAT = load_default_compatibility()
DEFAULTS = load_default_rule_sets()["TLO-DEFAULTS"]

BOX_VAN: dict[str, Any] = {
    "name": "Box", "kind": "rigid_truck", "body_type": "box",
    "interior": {"length_cm": 600, "width_cm": 240, "height_cm": 240},
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 240}],
    "weights": {"gross_vehicle_weight_kg": 12000, "tare_kg": 6000, "payload_kg": 6000},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -100, "max_load_kg": 7100,
                  "steering": True, "tare_load_kg": 3500},
                 {"label": "r", "kind": "axle_group", "x_cm": 400, "max_load_kg": 11500,
                  "driven": True, "tare_load_kg": 2500}],
}  # fmt: skip

CURTAIN: dict[str, Any] = {
    **BOX_VAN, "name": "Curtain", "body_type": "curtainsider",
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 240},
                 {"wall": "left", "width_cm": 600, "height_cm": 240},
                 {"wall": "right", "width_cm": 600, "height_cm": 240}],
}  # fmt: skip


def article(size: tuple[float, float, float] = (120, 80, 100), **extra: Any) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "A", "designation": "Article", "gross_mass_kg": 20,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def plan(units: list[dict[str, Any]], vehicle: dict[str, Any] = CURTAIN) -> LoadPlan:
    """A plan of single-unit lines; each unit: article, position, rotation, requirements."""
    lines, placements = [], []
    for i, u in enumerate(units):
        line: dict[str, Any] = {"id": f"L{i}", "article": u.get("article", article())}
        if "wanted" in u:
            line["customer_requirements"] = u["wanted"]
        lines.append(line)
        x, y, z = u["position"]
        placements.append({"unit_id": f"L{i}/1", "loading_rank": i + 1,
                           "rotation": u.get("rotation", "+L+W+H"),
                           "position": {"x_cm": x, "y_cm": y, "z_cm": z}})  # fmt: skip
    # Every side open, as before the openings in use (ADR-0067).
    load_list = LoadList.model_validate(
        {"name": "l", "lines": lines, "loading_openings": ("rear", "left", "right", "top")}
    )
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle, "load_list": load_list, "placements": placements,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def found(units: list[dict[str, Any]], code: ViolationCode,
          vehicle: dict[str, Any] = CURTAIN) -> list[Any]:  # fmt: skip
    return [v for v in check_cargo(plan(units, vehicle), COMPAT, ADR, DEFAULTS) if v.code is code]


def direction_ok(rotation: str, wanted: dict[str, Any]) -> bool:
    units = [{"position": (0, 0, 0), "rotation": rotation, "wanted": wanted}]
    return not found(units, ViolationCode.LOADING_DIRECTION)


REAR = {"facing": {"face": "+L", "toward": "rear"}}
ALONG_L = {"travel_axis": "L"}


# --- loading direction ----------------------------------------------------------------------


@pytest.mark.req("MA-08")
@pytest.mark.parametrize(("rotation", "ok"), [("+L+W+H", True), ("-L-W+H", False),
                                              ("-W+L+H", False), ("+W-L+H", False)])  # fmt: skip
def test_a_face_toward_the_rear_follows_the_signed_rotation(rotation: str, ok: bool) -> None:
    assert direction_ok(rotation, REAR) is ok


@pytest.mark.req("MA-08")
@pytest.mark.parametrize(("rotation", "toward"), [
    ("+L+W+H", "rear"), ("-L-W+H", "front"), ("-W+L+H", "right"), ("+W-L+H", "left"),
])  # fmt: skip
def test_the_face_points_where_the_rotation_turns_it(rotation: str, toward: str) -> None:
    for side in ("rear", "front", "left", "right"):
        wanted = {"facing": {"face": "+L", "toward": side}}
        assert direction_ok(rotation, wanted) is (side == toward), (rotation, side)


@pytest.mark.req("MA-08")
@pytest.mark.parametrize(("rotation", "ok"), [("+L+W+H", True), ("-L-W+H", True),
                                              ("-W+L+H", False), ("+L+H-W", True)])  # fmt: skip
def test_a_travel_axis_may_point_either_way(rotation: str, ok: bool) -> None:
    assert direction_ok(rotation, ALONG_L) is ok


@pytest.mark.req("MA-08")
def test_the_message_names_the_rotation_and_the_requirement() -> None:
    units = [{"position": (0, 0, 0), "rotation": "-W+L+H", "wanted": {**REAR, **ALONG_L}}]
    (violation,) = found(units, ViolationCode.LOADING_DIRECTION)
    assert violation.message.startswith("L0/1 is loaded as -W+L+H:")
    assert "travel" in violation.message
    assert "+L does not point rear" in violation.message
    assert violation.unit_ids == ("L0/1",)


@pytest.mark.req("MA-08")
def test_a_unit_without_a_direction_may_take_any_rotation() -> None:
    for rotation in ("+L+W+H", "-W+L+H", "+H+W-L"):
        assert direction_ok(rotation, {"accessible": False}), rotation


def _turned(rotation: Rotation) -> Rotation:
    """The rotation turned half a turn about the vertical: placed x and y change sign."""
    text = rotation.value
    flip = {"+": "-", "-": "+"}
    return Rotation(flip[text[0]] + text[1] + flip[text[2]] + text[3:])


@pytest.mark.req("MA-08")
def test_a_half_turn_swaps_rear_and_front_and_keeps_the_travel_axis() -> None:
    # Exhaustive over every rotation and face: the validator's verdicts are symmetric.
    opposite = {"rear": "front", "front": "rear", "left": "right", "right": "left"}
    for rotation in Rotation:
        turned = _turned(rotation).value
        for axis in ("L", "W", "H"):
            wanted = {"travel_axis": axis} if axis != "H" else None
            if wanted is not None:
                assert direction_ok(rotation.value, wanted) == direction_ok(turned, wanted)
        for face in ("+L", "-L", "+W", "-W"):
            for side, other in opposite.items():
                here = {"facing": {"face": face, "toward": side}}
                there = {"facing": {"face": face, "toward": other}}
                assert direction_ok(rotation.value, here) == direction_ok(turned, there)


# --- accessibility --------------------------------------------------------------------------

ACCESSIBLE = {"accessible": True}


@pytest.mark.req("MA-08")
def test_an_accessible_unit_at_the_doors_passes() -> None:
    units = [{"position": (0, 0, 0)}, {"position": (480, 0, 0), "wanted": ACCESSIBLE}]
    assert found(units, ViolationCode.CUSTOMER_ACCESS, BOX_VAN) == []


@pytest.mark.req("MA-08")
def test_an_accessible_unit_behind_another_unit_is_blocked_in_a_box_body() -> None:
    units = [
        {"position": (0, 0, 0), "wanted": ACCESSIBLE},
        {"position": (480, 0, 0)},
        {"position": (240, 0, 0)},
        {"position": (240, 80, 0)},
        {"position": (240, 160, 0)},
    ]
    (violation,) = found(units, ViolationCode.CUSTOMER_ACCESS, BOX_VAN)
    assert "blocked by other units (MA-08)" in violation.message
    # The same load on a curtainsider: the side is a free way out.
    assert found(units, ViolationCode.CUSTOMER_ACCESS, CURTAIN) == []


@pytest.mark.req("MA-08")
def test_an_accessible_unit_never_carries_a_load() -> None:
    units = [{"position": (0, 0, 0), "wanted": ACCESSIBLE}, {"position": (0, 0, 100)}]
    (violation,) = found(units, ViolationCode.CUSTOMER_ACCESS)
    assert "L1/1 is above it (MA-08)" in violation.message
    assert violation.unit_ids == ("L0/1", "L1/1")


@pytest.mark.req("MA-08")
@pytest.mark.req("AD-04")
def test_a_dangerous_unit_the_customer_also_wants_accessible_is_reported_once() -> None:
    goods = {"un_number": "1203", "adr_class": "3", "labels": ["3"]}
    dangerous = article(dangerous_goods=goods)
    dangerous["contents"] = {"fragility": "low", "categories": []}
    units = [
        {"position": (0, 0, 0), "article": dangerous, "wanted": ACCESSIBLE},
        {"position": (0, 0, 100)},
    ]
    result = check_cargo(plan(units), COMPAT, ADR, DEFAULTS)
    assert [v for v in result if v.code is ViolationCode.CUSTOMER_ACCESS] == []
    (violation,) = [v for v in result if v.code is ViolationCode.DANGEROUS_GOODS
                    and "accessible" in v.message]  # fmt: skip
    assert "(AD-04, MA-08)" in violation.message


@pytest.mark.req("MA-08")
def test_a_face_toward_a_side_on_a_curtainsider() -> None:
    left = {"facing": {"face": "-W", "toward": "left"}}
    assert direction_ok("+L+W+H", left)
    # Turned over about its length: -W points right, and the unit is upside down.
    assert not direction_ok("+L-W-H", left)
