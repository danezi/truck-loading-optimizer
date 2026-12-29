"""Sample plans shown in the visual directions (plan step P1.36).

The design mock-ups show real results, not invented figures: this script plans two loads with the
engine, has the independent validator check them (ADR-0004), and writes what the screens need to
``apps/web/design/data/``. The customers, places and goods are made up.

Run ``uv run python tools/design/sample_plans.py``; same input gives the same files.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "scenarios"))

import golden  # noqa: E402  (tools are scripts, not a package)
from tlo_domain.article import Article, BoxShape, PalletShape  # noqa: E402
from tlo_domain.load_list import LoadList  # noqa: E402
from tlo_domain.plan import LoadPlan, Severity  # noqa: E402
from tlo_domain.rules import RuleSet, load_default_rule_sets, strictest  # noqa: E402
from tlo_domain.vehicle import Vehicle  # noqa: E402
from tlo_engine import EngineParameters  # noqa: E402
from tlo_engine.free_space import analyse_free_space  # noqa: E402
from tlo_validator.axles import load_states  # noqa: E402

OUTPUT = ROOT / "apps" / "web" / "design" / "data"
RULE_SETS = ["EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642", "ISO-1496"]


def _line(line_id: str, name: str, size: tuple[float, float, float], mass_kg: float, quantity: int,
          *, stop: str | None = None, kind: str = "box", packaging: str = "none",
          category: str = "general", upright: bool = False, fragility: str = "low"
          ) -> dict[str, Any]:  # fmt: skip
    shape: dict[str, Any] = {
        "kind": kind,
        "size": dict(zip(("length_cm", "width_cm", "height_cm"), size, strict=True)),
    }
    if kind == "pallet":
        shape["pallet_type"] = "eur"
    article: dict[str, Any] = {
        "reference": line_id,
        "designation": name,
        "gross_mass_kg": mass_kg,
        "shape": shape,
        "contents": {"fragility": fragility, "categories": [category]},
        "packaging": {"type": packaging},
    }
    if packaging == "double_wall_carton":
        article["packaging"]["bct_n"] = 7000
    if upright:
        article["orientation"] = {"this_side_up": True}
    line: dict[str, Any] = {"id": line_id, "article": article, "quantity": quantity}
    if stop is not None:
        line["stop_id"] = stop
    return line


#: A distribution round: three stops on an 18 t curtainsider.
ROUND = {
    "vehicle": golden.load_scenario(golden.SCENARIO_DIR / "multi-stop.json").vehicle,
    "load_list": {
        "name": "round",
        # The curtain on the left (pavement side) opens at the depot and at every stop,
        # like the multi-stop golden scenario (ADR-0067).
        "loading_openings": ["rear", "left"],
        "stops": [
            {"id": "S1", "sequence": 1, "name": "Kehl", "openings": ["rear", "left"]},
            {"id": "S2", "sequence": 2, "name": "Offenburg", "openings": ["rear", "left"]},
            {"id": "S3", "sequence": 3, "name": "Freiburg", "openings": ["rear", "left"]},
        ],
        "lines": [
            # Bottles: fragile, which the "fragile only" filter of the control view shows.
            _line("KE-110", "Drinks, Euro pallet", (120, 80, 125), 480, 3, stop="S1",
                  kind="pallet", category="food", upright=True, fragility="medium"),
            _line("KE-130", "Paper goods, carton", (60, 40, 40), 11, 16, stop="S1",
                  packaging="double_wall_carton"),
            _line("OF-210", "Tiles, Euro pallet", (120, 80, 90), 620, 2, stop="S2",
                  kind="pallet", upright=True),
            _line("OF-220", "Pump parts, crate", (100, 80, 80), 180, 3, stop="S2",
                  packaging="wooden_crate"),
            _line("OF-230", "Filters, carton", (60, 40, 40), 9, 10, stop="S2",
                  packaging="double_wall_carton"),
            _line("FR-310", "Machine base, crate", (120, 100, 90), 260, 4, stop="S3",
                  packaging="wooden_crate"),
            _line("FR-330", "Cable drums, carton", (80, 60, 50), 22, 12, stop="S3",
                  packaging="double_wall_carton"),
        ],
    },
}  # fmt: skip

#: A move in a rented 3.5 t van.
MOVE = {
    "vehicle": golden.load_scenario(golden.SCENARIO_DIR / "removal.json").vehicle,
    "load_list": {
        "name": "move",
        "stops": [],
        "lines": [
            _line("SOFA", "Sofa, two seats", (160, 85, 80), 45, 1, category="furniture"),
            _line("CHEST", "Chest of drawers", (100, 50, 75), 38, 1, category="furniture"),
            _line("CHAIR", "Armchair", (80, 80, 75), 22, 2, category="furniture"),
            _line("DESK", "Desk, taken apart", (140, 70, 20), 28, 1, category="furniture"),
            _line("MATT", "Mattress", (200, 90, 20), 18, 1, category="furniture"),
            _line("BOX", "Moving box", (60, 35, 35), 14, 13, packaging="double_wall_carton"),
        ],
    },
}  # fmt: skip


_VAN = golden.load_scenario(golden.SCENARIO_DIR / "removal.json").vehicle

#: A smaller van for the comparison of the rental flow (made-up example, not a catalogue entry).
SMALL_VAN = _VAN.model_copy(update={
    "name": "Small van",
    "interior": _VAN.interior.model_copy(
        update={"length_cm": 250.0, "width_cm": 150.0, "height_cm": 130.0}),
    "openings": tuple(o.model_copy(update={"width_cm": 150.0, "height_cm": 130.0})
                      for o in _VAN.openings),
})  # fmt: skip


def _smaller_vehicle(sample: dict[str, Any], vehicle: Vehicle) -> dict[str, Any]:
    """What fits into a vehicle that is too small, and the names of what stays behind."""
    plan, rules = _plan("smaller", {**sample, "vehicle": vehicle})
    if errors := _errors(golden.validator_findings(plan, rules)):
        raise SystemExit(f"smaller vehicle: not a valid sample: {errors}")
    return {
        "name": vehicle.name,
        "interior": vehicle.interior.model_dump(mode="json"),
        "units": _units(plan),
        "left_out": [
            {"name": plan.unit(u.unit_id).article.designation, "reason": str(u.reason)}
            for u in plan.unplaced
        ],
    }


def _plan(name: str, sample: dict[str, Any]) -> tuple[LoadPlan, RuleSet]:
    """The engine's plan for a sample, with the rules it was made and is checked with."""
    sets = load_default_rule_sets()
    rules = strictest([sets[key] for key in RULE_SETS])
    plan = golden.run(golden.Scenario(name=name, description="design sample", seed=1,
                                      parameters=EngineParameters(), rules=rules,
                                      vehicle=sample["vehicle"], tractor=None,
                                      load_list=LoadList.model_validate(
                                          sample["load_list"])))  # fmt: skip
    return plan, rules


def _errors(findings: Iterable[tuple[Severity, str]]) -> list[str]:
    return sorted({code for severity, code in findings if severity is Severity.ERROR})


def _article_size(article: Article) -> list[float]:
    """Length, width and height as the article was entered, before the engine turned it."""
    shape = article.shape
    if not isinstance(shape, (BoxShape, PalletShape)):
        raise SystemExit(f"{article.reference}: the mock-ups only show boxes and pallets")
    return [shape.size.length_cm, shape.size.width_cm, shape.size.height_cm]


def _units(plan: LoadPlan) -> list[dict[str, Any]]:
    """The placed units in loading order, with place and size in cm and mass in kg."""
    units = []
    for place in sorted(plan.placements, key=lambda p: p.loading_rank):
        unit = plan.unit(place.unit_id)
        box = plan.placed_box(place)
        units.append({
            "id": place.unit_id,
            "line": unit.line_id,
            "name": unit.article.designation,
            "rank": place.loading_rank,
            "stop": unit.stop_id,
            "kind": str(unit.article.shape.kind),
            "packaging": str(unit.article.packaging.type),
            "mass_kg": unit.article.gross_mass_kg,
            "position_cm": [box.origin.x_cm, box.origin.y_cm, box.origin.z_cm],
            "article_cm": _article_size(unit.article),
            "size_cm": [box.size.length_cm, box.size.width_cm, box.size.height_cm],
        })  # fmt: skip
    return units


def plan_sample(name: str, sample: dict[str, Any]) -> dict[str, Any]:
    """Plan one sample load and collect what the screens show.

    Args:
        name: File and plan name.
        sample: ``vehicle`` and ``load_list``.

    Returns:
        Vehicle, units with their place (cm, kg), axle loads per step (kg), free spaces and the
        validator's findings.

    Raises:
        SystemExit: If a unit is left out or the validator finds an error: the mock-ups must not
            show a load that the product would refuse.
    """
    vehicle: Vehicle = sample["vehicle"]
    plan, rules = _plan(name, sample)
    findings = golden.validator_findings(plan, rules)
    if plan.unplaced or _errors(findings):
        left = [f"{u.unit_id}: {u.reason}" for u in plan.unplaced]
        raise SystemExit(f"{name}: not a valid sample: {_errors(findings)} {left}")
    report = analyse_free_space(plan, rules, golden.COMPATIBILITY, golden.ADR_TABLES)
    return {
        "name": name,
        "vehicle": vehicle.model_dump(mode="json", exclude_none=True),
        "stops": [
            {"id": s.id, "sequence": s.sequence, "name": s.name} for s in plan.load_list.stops
        ],
        "units": _units(plan),
        "steps": [_step(plan, n) for n in range(1, len(plan.placements) + 1)],
        "free_spaces": [space.model_dump(mode="json") for space in report.spaces[:6]],
        "volumes_cm3": {
            "body": report.body_volume_cm3,
            "loaded": report.loaded_volume_cm3,
            "remaining": report.remaining_volume_cm3,
            "unusable": report.unusable_volume_cm3,
        },
        "warnings": sorted({code for severity, code in findings if severity is not Severity.ERROR}),
    }


def _step(plan: LoadPlan, count: int) -> dict[str, Any]:
    """Mass, centre of gravity and axle loads with the first ``count`` units on board (SI-05)."""
    on_board = tuple(p for p in plan.placements if p.loading_rank <= count)
    state = load_states(plan.model_copy(update={"placements": on_board}))[0]
    return {
        "mass_kg": round(state.mass_kg, 1),
        "centre_of_gravity_cm": [round(value, 1) for value in state.centre_of_gravity_cm],
        "axles_kg": {label: round(load) for label, load in state.support_loads_kg},
    }


def main() -> int:
    """Write both samples and print their key figures."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, sample in (("round", ROUND), ("move", MOVE)):
        data = plan_sample(name, sample)
        if name == "move":
            data["smaller_vehicle"] = _smaller_vehicle(sample, SMALL_VAN)
        path = OUTPUT / f"{name}.json"
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                        newline="\n")  # fmt: skip
        volumes = data["volumes_cm3"]
        print(f"{path.relative_to(ROOT)}: {len(data['units'])} units, {data['steps'][-1]}, "
              f"{volumes['loaded'] / volumes['body']:.1%} full, {data['warnings']}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
