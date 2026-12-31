"""Shared vehicles, articles and helpers for the engine tests (plan step P1.16)."""

from __future__ import annotations

from typing import Any

from tlo_domain.adr import load_default_adr_tables
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, Severity, UnplacedReason
from tlo_domain.rules import load_default_rule_sets, strictest
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import build_plan
from tlo_validator import (
    check_airflow,
    check_axles,
    check_cargo,
    check_floor,
    check_geometry,
    check_loads,
    check_securing,
    check_stacking,
)

SETS = load_default_rule_sets()
RULES = strictest([SETS[k] for k in ("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700",
                                     "EN-12642", "ISO-1496")])  # fmt: skip
COMPAT = load_default_compatibility()
ADR = load_default_adr_tables()


def axle(label: str, x: float, max_kg: float, tare: float, **extra: Any) -> dict[str, Any]:
    return {"label": label, "kind": "axle_group", "x_cm": x, "max_load_kg": max_kg,
            "tare_load_kg": tare, **extra}  # fmt: skip


VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [axle("f", -150, 1850, 1300, steering=True, driven=True),
                 axle("r", 250, 2300, 1000)],
    "equipment": {"body_certification": "ISO_27956"},
}  # fmt: skip

TRUCK: dict[str, Any] = {
    "name": "Truck", "kind": "rigid_truck", "body_type": "curtainsider",
    "interior": {"length_cm": 720, "width_cm": 245, "height_cm": 260},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260},
                 {"wall": "left", "width_cm": 720, "height_cm": 260}],
    "weights": {"gross_vehicle_weight_kg": 18000, "tare_kg": 8000, "payload_kg": 10000},
    "supports": [axle("front", -100, 7100, 4500, steering=True),
                 axle("rear", 450, 11500, 3500, driven=True)],
    "equipment": {"body_certification": "EN12642_XL"},
}  # fmt: skip


def box(size: tuple[float, float, float], mass: float = 20, categories: tuple[str, ...] = (
        "general",), **extra: Any) -> dict[str, Any]:  # fmt: skip
    length, width, height = size
    data: dict[str, Any] = {
        "reference": "B", "designation": "Box", "gross_mass_kg": mass,
        "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                          "height_cm": height}},
        "contents": {"fragility": "low", "categories": list(categories)},
    }  # fmt: skip
    data.update(extra)
    return data


#: Every side open at loading and at every stop: the meaning of the tests written before the
#: openings in use (ADR-0067). ``None`` leaves them undeclared (the rear only).
EVERY_SIDE: tuple[str, ...] = ("rear", "left", "right", "top")


def load_list(lines: list[dict[str, Any]], stops: int = 0,
              openings: tuple[str, ...] | None = EVERY_SIDE,
              fork_reach: float | None = None,
              securing: dict[str, Any] | None = None) -> LoadList:  # fmt: skip
    data: dict[str, Any] = {"name": "l", "lines": [], "loading_openings": openings,
                            "fork_side_reach_cm": fork_reach, "securing": securing}  # fmt: skip
    for i, line in enumerate(lines):
        entry = {"id": f"L{i}", **line}
        if stops:
            entry.setdefault("stop_id", "S1")
        data["lines"].append(entry)
    if stops:
        data["stops"] = [{"id": f"S{s}", "sequence": s, "openings": openings}
                         for s in range(1, stops + 1)]  # fmt: skip
    return LoadList.model_validate(data)


def build(lines: list[dict[str, Any]], vehicle: dict[str, Any] = TRUCK, stops: int = 0,
          seed: int = 7, tractor: dict[str, Any] | None = None,
          openings: tuple[str, ...] | None = EVERY_SIDE,
          fork_reach: float | None = None,
          securing: dict[str, Any] | None = None) -> LoadPlan:  # fmt: skip
    return build_plan(load_list(lines, stops, openings, fork_reach, securing),
                      Vehicle.model_validate(vehicle), RULES,
                      COMPAT,
                      ADR, seed=seed,
                      tractor=Tractor.model_validate(tractor) if tractor else None)  # fmt: skip


def errors(plan: LoadPlan) -> list[str]:
    """Every error the validator finds in a plan."""
    found = (
        list(check_geometry(plan))
        + list(check_stacking(plan, RULES, COMPAT))
        + list(check_loads(plan, RULES, COMPAT))
        + list(check_floor(plan, RULES))
        + list(check_airflow(plan, RULES))
        + list(check_axles(plan, RULES))
        + list(check_cargo(plan, COMPAT, ADR, RULES))
        + list(check_securing(plan, RULES).violations)
    )
    return [f"{v.code}: {v.message}" for v in found if v.severity is Severity.ERROR]


def reasons(plan: LoadPlan) -> dict[str, UnplacedReason]:
    return {u.unit_id: u.reason for u in plan.unplaced}


SIDE_DOOR_VAN: dict[str, Any] = {
    **VAN, "name": "Side door van",
    "openings": [{"wall": "right", "offset_cm": 100, "width_cm": 150, "height_cm": 180}],
}  # fmt: skip

ZONED: dict[str, Any] = {
    **TRUCK, "name": "Zoned truck",
    "zones": [{"label": "arch", "kind": "wheel_arch", "forbidden": True,
               "region": {"origin": {"x_cm": 400, "y_cm": 0, "z_cm": 0},
                          "size": {"length_cm": 100, "width_cm": 30, "height_cm": 30}}},
              {"label": "soft", "kind": "other", "forbidden": False, "max_load_kg": 300,
               "region": {"origin": {"x_cm": 600, "y_cm": 0, "z_cm": 0},
                          "size": {"length_cm": 120, "width_cm": 245, "height_cm": 260}}}],
}  # fmt: skip

REEFER: dict[str, Any] = {
    **TRUCK, "name": "Reefer", "body_type": "reefer", "atp_class": "FRC",
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260}],
    "body_temperature_min_c": -25, "body_temperature_max_c": 8,
    "zones": [{"label": "frozen", "kind": "temperature_compartment", "forbidden": False,
               "temperature_min_c": -22, "temperature_max_c": -18,
               "region": {"origin": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                          "size": {"length_cm": 360, "width_cm": 245, "height_cm": 260}}},
              {"label": "chilled", "kind": "temperature_compartment", "forbidden": False,
               "temperature_min_c": 3, "temperature_max_c": 6,
               "region": {"origin": {"x_cm": 360, "y_cm": 0, "z_cm": 0},
                          "size": {"length_cm": 360, "width_cm": 245, "height_cm": 260}}}],
}  # fmt: skip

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
    "supports": [axle("front", 0, 7500, 5000, steering=True),
                 axle("drive", 360, 11500, 2400, driven=True)],
}  # fmt: skip
