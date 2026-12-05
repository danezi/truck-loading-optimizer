"""Shared vehicles, articles and helpers for the engine tests (plan step P1.16)."""

from __future__ import annotations

from typing import Any

from tlo_domain.adr import load_default_adr_tables
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, Severity, UnplacedReason
from tlo_domain.rules import load_default_rule_sets, strictest
from tlo_domain.vehicle import Vehicle
from tlo_engine import build_plan
from tlo_validator import (
    check_axles,
    check_cargo,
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

VEHICLES = (VAN, TRUCK)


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


def load_list(lines: list[dict[str, Any]], stops: int = 0) -> LoadList:
    data: dict[str, Any] = {"name": "l", "lines": []}
    for i, line in enumerate(lines):
        entry = {"id": f"L{i}", **line}
        if stops:
            entry.setdefault("stop_id", "S1")
        data["lines"].append(entry)
    if stops:
        data["stops"] = [{"id": f"S{s}", "sequence": s} for s in range(1, stops + 1)]
    return LoadList.model_validate(data)


def build(lines: list[dict[str, Any]], vehicle: dict[str, Any] = TRUCK, stops: int = 0,
          seed: int = 7) -> LoadPlan:  # fmt: skip
    return build_plan(load_list(lines, stops), Vehicle.model_validate(vehicle), RULES, COMPAT,
                      ADR, seed=seed)  # fmt: skip


def errors(plan: LoadPlan) -> list[str]:
    """Every error the validator finds in a plan."""
    found = (
        list(check_geometry(plan))
        + list(check_stacking(plan, RULES, COMPAT))
        + list(check_loads(plan, RULES, COMPAT))
        + list(check_axles(plan, RULES))
        + list(check_cargo(plan, COMPAT, ADR))
        + list(check_securing(plan, RULES).violations)
    )
    return [f"{v.code}: {v.message}" for v in found if v.severity is Severity.ERROR]


def reasons(plan: LoadPlan) -> dict[str, UnplacedReason]:
    return {u.unit_id: u.reason for u in plan.unplaced}
