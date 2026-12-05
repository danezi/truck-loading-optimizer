"""Tests for the engine's own constraint checks (plan step P1.16, ADR-0018).

Each case builds a plan, checks the engine's decision, and runs the validator on the result:
the engine may be stricter than the validator, never looser.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, VAN, axle, box, build, errors, reasons
from tlo_domain.article import Article
from tlo_domain.plan import UnplacedReason
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.geometry import Placed, allowed_rotations
from tlo_engine.strength import admissible_n

# --- axle model -----------------------------------------------------------------------------

TRAILER: dict[str, Any] = {
    "name": "Trailer", "kind": "semi_trailer", "body_type": "box",
    "interior": {"length_cm": 1360, "width_cm": 245, "height_cm": 270},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 270}],
    "weights": {"gross_vehicle_weight_kg": 39000, "tare_kg": 7000, "payload_kg": 32000},
    "supports": [{"label": "kingpin", "kind": "kingpin", "x_cm": 100, "max_load_kg": 12000,
                  "tare_load_kg": 2000},
                 axle("tridem", 1050, 27000, 5000, axle_count=3, axle_spacing_cm=131)],
    "equipment": {"body_certification": "EN12642_XL"},
}  # fmt: skip

TRACTOR: dict[str, Any] = {
    "name": "Tractor", "tare_kg": 7400, "gross_vehicle_weight_kg": 19000,
    "gross_combination_weight_kg": 44000, "fifth_wheel_x_cm": 295,
    "fifth_wheel_max_load_kg": 12000,
    "operating_masses": [{"label": "fuel", "mass_min_kg": 50, "mass_max_kg": 400, "x_cm": 200}],
    "supports": [axle("front", 0, 7500, 5000, steering=True),
                 axle("drive", 360, 11500, 2400, driven=True)],
}  # fmt: skip


def _placed(article: dict[str, Any], x: float, stop: int | None = None) -> Placed:
    art = Article.model_validate(article)
    rotation = allowed_rotations(art, COMPAT)[0]
    size = art.bounding_box().as_tuple()
    return Placed("u", art, rotation, (x, 72.5, 0.0), size, stop, 1)


def model(vehicle: dict[str, Any], tractor: dict[str, Any] | None = None,
          rules: RuleSet = RULES) -> AxleModel:  # fmt: skip
    return AxleModel(Vehicle.model_validate(vehicle),
                     Tractor.model_validate(tractor) if tractor else None, rules)  # fmt: skip


@pytest.mark.req("RE-01")
def test_the_engine_checks_a_semi_trailer_with_its_tractor() -> None:
    m = model(TRAILER, TRACTOR)
    assert m.check([_placed(box((200, 100, 100), 12000), 600)]) is None
    assert m.check([_placed(box((200, 100, 100), 30000), 100)]) is not None
    with pytest.raises(NotComputableError):
        model(TRAILER)


@pytest.mark.req("RE-01")
def test_the_engine_refuses_vehicles_it_cannot_compute() -> None:
    three = copy.deepcopy(TRUCK)
    three["supports"] = [
        axle("a", -100, 7100, 3000, steering=True),
        axle("b", 300, 9000, 2500, driven=True),
        axle("c", 450, 9000, 2500),
    ]
    with pytest.raises(NotComputableError):
        model(three)
    tandem = copy.deepcopy(TRUCK)
    tandem["supports"][1] = axle("rear", 450, 19000, 3500, driven=True, axle_count=2)
    with pytest.raises(NotComputableError):
        model(tandem)
    with pytest.raises(NotComputableError):
        model(TRUCK, rules=RuleSet.model_validate({**RULES.model_dump(), "weights": {}}))


@pytest.mark.req("RE-01")
def test_a_container_has_payload_and_gross_checks_only() -> None:
    container = {"name": "C", "kind": "container", "body_type": "container",
                 "interior": {"length_cm": 1200, "width_cm": 240, "height_cm": 260},
                 "openings": [{"wall": "rear", "width_cm": 230, "height_cm": 250}],
                 "weights": {"gross_vehicle_weight_kg": 30000, "tare_kg": 3900,
                             "payload_kg": 26100}}  # fmt: skip
    m = model(container)
    assert m.check([_placed(box((100, 100, 100), 20000), 100)]) is None
    assert m.check([_placed(box((100, 100, 100), 27000), 100)]) == "payload"


@pytest.mark.req("RE-01")
def test_a_centre_axle_trailer_needs_its_coupling_load() -> None:
    trailer = {"name": "CA", "kind": "centre_axle_trailer", "body_type": "box",
               "interior": {"length_cm": 600, "width_cm": 245, "height_cm": 250},
               "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 250}],
               "weights": {"gross_vehicle_weight_kg": 10000, "tare_kg": 2500,
                           "payload_kg": 7500},
               "supports": [{"label": "coupling", "kind": "drawbar_coupling", "x_cm": -150,
                             "max_load_kg": 1000, "tare_load_kg": 100},
                            axle("axle", 300, 10000, 2400, axle_count=2,
                                 axle_spacing_cm=135)]}  # fmt: skip
    m = model(trailer)
    assert m.check([_placed(box((100, 100, 100), 900), 300)]) == "axle underload"
    assert m.check([_placed(box((100, 100, 100), 500), 0)]) is None


@pytest.mark.req("RE-03")
def test_the_engine_respects_the_load_curve() -> None:
    van = copy.deepcopy(VAN)
    van["load_curve"] = [{"x_cm": 0, "max_payload_kg": 300}, {"x_cm": 420, "max_payload_kg": 300}]
    m = model(van)
    assert m.check([_placed(box((100, 100, 100), 400), 100)]) == "load curve"
    assert m.check([_placed(box((100, 100, 100), 200), 100)]) is None


@pytest.mark.req("RE-01")
def test_axle_states_after_each_stop() -> None:
    rigid = copy.deepcopy(TRUCK)
    rigid["supports"] = [
        axle("front", -100, 7100, 3500, steering=True),
        axle("rear", 400, 11500, 4500, driven=True),
    ]
    m = model(rigid)
    front = _placed(box((100, 100, 100), 4000), 0, stop=1)
    rear = _placed(box((100, 100, 100), 4000), 500, stop=2)
    # Full: fine. After stop 1 only the rear unit is left: the steering axle is too light.
    assert m.check([front]) is None
    assert m.check([front, rear]) == "steering axle share"


# --- hold rules -----------------------------------------------------------------------------


@pytest.mark.req("FL-07")
def test_zones_are_respected() -> None:
    zoned = copy.deepcopy(TRUCK)
    zoned["zones"] = [{"label": "arch", "kind": "wheel_arch", "forbidden": True,
                       "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                                  "size": {"length_cm": 720, "width_cm": 245,
                                           "height_cm": 260}}}]  # fmt: skip
    plan = build([{"article": box((60, 40, 40))}], vehicle=zoned)
    assert reasons(plan) == {"L0/1": UnplacedReason.ZONE}
    limited = copy.deepcopy(TRUCK)
    limited["zones"] = [{"label": "floor", "kind": "other", "forbidden": False,
                         "max_load_kg": 10,
                         "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                                    "size": {"length_cm": 720, "width_cm": 245,
                                             "height_cm": 1}}}]  # fmt: skip
    plan = build([{"article": box((60, 40, 40), 20)}], vehicle=limited)
    assert reasons(plan) == {"L0/1": UnplacedReason.ZONE}


def _reefer(low: float, high: float, atp: str | None = None,
            zones: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
    data = copy.deepcopy(TRUCK)
    data.update(body_type="reefer", body_temperature_min_c=low, body_temperature_max_c=high)
    data["openings"] = [{"wall": "rear", "width_cm": 245, "height_cm": 260}]
    if atp:
        data["atp_class"] = atp
    if zones:
        data["zones"] = zones
    return data


CHILLED = box((60, 40, 40), 20, ("food",),
              contents={"fragility": "low", "categories": ["food"], "temperature_min_c": 2,
                        "temperature_max_c": 8})  # fmt: skip


@pytest.mark.req("TE-01")
@pytest.mark.parametrize(
    ("vehicle", "loaded"),
    [(TRUCK, False), (_reefer(3, 6), True), (_reefer(0, 6), False), (_reefer(3, 6, "FRA"), True),
     (_reefer(3, 6, "IN"), False), (_reefer(3, 6, "CNA"), False)],
)  # fmt: skip
def test_temperature_bands_and_atp_classes(vehicle: dict[str, Any], loaded: bool) -> None:
    plan = build([{"article": CHILLED}], vehicle=vehicle)
    assert bool(plan.placements) is loaded
    assert errors(plan) == []


@pytest.mark.req("TE-01")
def test_a_unit_goes_into_one_matching_compartment() -> None:
    def zone(label: str, x: float, low: float, high: float) -> dict[str, Any]:
        return {
            "label": label,
            "kind": "temperature_compartment",
            "forbidden": False,
            "temperature_min_c": low,
            "temperature_max_c": high,
            "region": {
                "origin": {"x_cm": x, "y_cm": 0, "z_cm": 0},
                "size": {"length_cm": 360, "width_cm": 245, "height_cm": 260},
            },
        }

    vehicle = _reefer(-25, 8, zones=[zone("frozen", 0, -25, -18), zone("chilled", 360, 3, 6)])
    plan = build([{"article": CHILLED}], vehicle=vehicle)
    assert plan.placements[0].position.x_cm >= 360
    assert errors(plan) == []


def goods(un: str, adr_class: str, labels: list[str], code: str | None = None,
          **extra: Any) -> dict[str, Any]:  # fmt: skip
    data: dict[str, Any] = {"un_number": un, "adr_class": adr_class, "labels": labels, **extra}
    if code:
        data["classification_code"] = code
    return box((60, 40, 40), 20, categories=(), dangerous_goods=data)


@pytest.mark.req("AD-01")
@pytest.mark.parametrize(
    ("first", "second", "both"),
    [
        (goods("1203", "3", ["3"]), goods("1830", "8", ["8"]), True),
        (goods("1203", "3", [], limited_quantity=True), goods("0081", "1", ["1"], "1.1D"), False),
        (goods("1203", "3", [], excepted_quantity=True), goods("0081", "1", ["1"], "1.1D"), True),
        (goods("0081", "1", ["1"], "1.1D"), goods("0081", "1", ["1"], "1.1D"), True),
        (goods("0081", "1", ["1"], "1.1D"), goods("0160", "1", ["1"], "1.1C"), False),
        (goods("1203", "3", ["3"]), goods("1203", "3", []), False),
        (goods("1203", "3", ["3"]), goods("0081", "1", ["1"]), False),
    ],
)  # fmt: skip
def test_dangerous_goods_mix_only_where_the_engine_is_sure(first: dict[str, Any],
                                                           second: dict[str, Any], both: bool
                                                           ) -> None:  # fmt: skip
    plan = build([{"article": first}, {"article": second}])
    assert (len(plan.placements) == 2) is both
    assert errors(plan) == []


@pytest.mark.req("AD-02")
def test_toxic_goods_keep_their_distance_from_food() -> None:
    toxic = goods("2810", "6.1", ["6.1"])
    plan = build([{"article": toxic}, {"article": box((60, 40, 40), 20, ("food",))}])
    # Every candidate next to the toxic unit is closer than 0.8 m: the food is left out.
    assert list(reasons(plan).values()) == [UnplacedReason.INCOMPATIBLE_GOODS]
    assert errors(plan) == []


@pytest.mark.req("CO-01")
def test_a_forbidden_pair_is_never_loaded_together() -> None:
    from tlo_domain.compatibility import CompatibilityData
    from tlo_domain.load_list import LoadList
    from tlo_engine import build_plan

    data = COMPAT.model_dump()
    data["pairs"] = [*data["pairs"], {"a": "textile", "b": "glass", "relation": "forbidden",
                                      "source": "test"}]  # fmt: skip
    strict = CompatibilityData.model_validate(data)
    lines = LoadList.model_validate({"name": "l", "lines": [
        {"id": "A", "article": box((60, 40, 40), 20, ("textile",))},
        {"id": "B", "article": box((60, 40, 40), 20, ("glass",))}]})  # fmt: skip
    plan = build_plan(lines, Vehicle.model_validate(TRUCK), RULES, strict, ADR, seed=1)
    assert len(plan.placements) == 1
    assert errors(plan) == []


@pytest.mark.req("AD-04")
def test_dangerous_goods_keep_a_free_way_out() -> None:
    lines = [{"article": goods("1203", "3", ["3"])},
             {"article": box((100, 245, 100), 50), "quantity": 7}]  # fmt: skip
    plan = build(lines)
    assert errors(plan) == []


# --- strength -------------------------------------------------------------------------------


@pytest.mark.req("EM-01")
def test_the_engine_strength_is_never_above_the_validator() -> None:
    from tlo_validator.strength import admissible_load

    for packaging in ({"type": "single_wall_carton", "flute": "C", "ect_n_per_cm": 60},
                      {"type": "double_wall_carton", "board_thickness_cm": 0.7},
                      {"type": "triple_wall_carton"}, {"type": "single_wall_carton",
                                                       "bct_n": 5000}):  # fmt: skip
        article = Article.model_validate(box((60, 40, 40), 10, packaging=packaging))
        mine = admissible_n(article, RULES.packaging)
        # Against the validator's lowest value: humid, overhanging and misaligned.
        theirs = admissible_load(
            article,
            RULES,
            placed_base_cm=(60, 40),
            upright=True,
            humid=True,
            overhang=True,
            misaligned=True,
        ).admissible_n
        assert mine is not None
        assert mine <= theirs


@pytest.mark.req("EM-01")
def test_missing_packaging_factors_forbid_stacking_on_cartons() -> None:
    data = RULES.model_dump()
    data["packaging"]["k_duration"] = None
    article = Article.model_validate(box((60, 40, 40), 10, packaging={"type": "unknown"}))
    assert admissible_n(article, RuleSet.model_validate(data).packaging) is None
