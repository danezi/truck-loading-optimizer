"""Golden scenarios: replay the reference cases and compare their metrics (P1.20; QL-01, OP-04).

Each file ``tests/scenarios/<name>.json`` is a reference case: a vehicle (and tractor), a load
list, the rule sets, the seed and the engine parameters. ``tests/scenarios/expected.json`` holds
the metrics of the last accepted run of every case. A replay fails when:

- the independent validator finds an error in the plan (a hard constraint broken, CLAUDE.md
  section 2);
- a violation code appears that the accepted run did not have (a new violation): a warning of
  the validator, or a violation the plan carries itself, such as a mandatory unit left out;
- the fill rate drops, or fewer units, or fewer mandatory units, are loaded.

An improvement is reported but does not fail: accept it with ``make golden`` (``--update``),
which rewrites ``expected.json`` so that the review shows the new metrics.

Fleet cases (plan step P2.26; CA-03, ADR-0057) live in ``tests/scenarios/fleet/`` with their own
``expected.json``: a ``fleet`` array replaces the vehicle, and the load is split with
:func:`tlo_engine.fleet.split_load`. Every vehicle plan is re-checked by the validator, and this
module checks on its own that every unit of the list is in exactly one vehicle or reported
unassigned. More vehicles, a higher cost, fewer loaded units, more mandatory units unassigned,
more blocks cut or a new violation fail the build.

Usage::

    uv run python tools/scenarios/golden.py           # replay and compare
    uv run python tools/scenarios/golden.py --update  # accept the current metrics
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tlo_domain.adr import load_default_adr_tables
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.load_list import LoadList, Priority
from tlo_domain.plan import LoadPlan, Severity
from tlo_domain.rules import RuleSet, load_default_rule_sets, strictest
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters, build_plan
from tlo_engine.fleet import FleetObjective, FleetSplit, FleetVehicle, KeepTogether, split_load
from tlo_validator import (
    check_airflow,
    check_axles,
    check_cargo,
    check_ergonomics,
    check_floor,
    check_geometry,
    check_loads,
    check_objects,
    check_securing,
    check_stacking,
)

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "tests" / "scenarios"
FLEET_DIR = SCENARIO_DIR / "fleet"
EXPECTED_FILE = "expected.json"

#: Fill rates are compared to this many decimals (0.01 %), so that float noise never fails.
FILL_DECIMALS = 4

COMPATIBILITY = load_default_compatibility()
ADR_TABLES = load_default_adr_tables()


class ScenarioError(ValueError):
    """Raised for a scenario file that cannot be read."""


@dataclass(frozen=True)
class Scenario:
    """A reference case, validated at the boundary like any other input (CLAUDE.md section 2)."""

    name: str
    description: str
    seed: int
    parameters: EngineParameters
    rules: RuleSet
    vehicle: Vehicle
    tractor: Tractor | None
    load_list: LoadList


def load_scenario(path: Path) -> Scenario:
    """Read and validate one scenario file.

    Args:
        path: A ``tests/scenarios/<name>.json`` file.

    Returns:
        The scenario with validated domain models.

    Raises:
        ScenarioError: If the name does not match the file, or a rule set is unknown.
        pydantic.ValidationError: If the vehicle, tractor or load list is invalid.
    """
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("name") != path.stem:
        raise ScenarioError(f"{path.name}: name must be {path.stem!r}")
    sets = load_default_rule_sets()
    unknown = [k for k in data["rule_sets"] if k not in sets]
    if unknown:
        raise ScenarioError(f"{path.name}: unknown rule sets {unknown}")
    tractor = data.get("tractor")
    return Scenario(
        name=data["name"],
        description=data["description"],
        seed=data["seed"],
        parameters=EngineParameters(**data.get("parameters", {})),
        rules=strictest([sets[k] for k in data["rule_sets"]]),
        vehicle=Vehicle.model_validate(data["vehicle"]),
        tractor=Tractor.model_validate(tractor) if tractor is not None else None,
        load_list=LoadList.model_validate(data["load_list"]),
    )


def scenario_paths(directory: Path = SCENARIO_DIR) -> list[Path]:
    """Every scenario file of a directory, sorted by name (``expected.json`` excluded)."""
    return sorted(p for p in directory.glob("*.json") if p.name != EXPECTED_FILE)


def run(scenario: Scenario) -> LoadPlan:
    """Build the plan of a scenario as the API does (objects taken apart when needed, LI-05).

    No clock: a time budget is not allowed in a golden case.
    """
    return build_plan(scenario.load_list, scenario.vehicle, scenario.rules, COMPATIBILITY,
                      ADR_TABLES, seed=scenario.seed, tractor=scenario.tractor,
                      parameters=scenario.parameters, name=scenario.name,
                      dismantle=True)  # fmt: skip


def validator_findings(plan: LoadPlan, rules: RuleSet) -> list[tuple[Severity, str]]:
    """Every finding of the independent validator (ADR-0004), as (severity, code)."""
    found = [
        *check_geometry(plan),
        *check_stacking(plan, rules, COMPATIBILITY),
        *check_loads(plan, rules, COMPATIBILITY),
        *check_floor(plan, rules),
        *check_ergonomics(plan, rules),
        *check_airflow(plan, rules),
        *check_axles(plan, rules),
        *check_cargo(plan, COMPATIBILITY, ADR_TABLES, rules),
        *check_securing(plan, rules).violations,
        *check_objects(plan, COMPATIBILITY),
    ]
    return [(v.severity, str(v.code)) for v in found]


def metrics(plan: LoadPlan, rules: RuleSet) -> dict[str, Any]:
    """The metrics a golden case pins down.

    Returns:
        ``placed``, ``mandatory_unplaced``, ``fill_rate`` (loaded volume of the bounding boxes
        over the cargo space volume), ``error_codes`` (errors of the validator: must stay
        empty) and ``violation_codes`` (the validator's warnings and the violations the plan
        carries itself, sorted and unique), which :func:`compare` checks; ``unplaced`` and
        ``loaded_kg`` (upper mass band) are recorded for the review only, and so is
        ``straps`` (the straps listed), for a load list in the lashing mode (ADR-0079).
    """
    units = [plan.unit(p.unit_id) for p in plan.placements]
    interior = plan.vehicle.interior
    space = interior.length_cm * interior.width_cm * interior.height_cm
    loaded = math.fsum(u.article.bounding_box().volume_cm3 for u in units)
    checked = validator_findings(plan, rules)
    carried = {str(v.code) for v in plan.violations}
    return {
        "placed": len(plan.placements),
        "unplaced": len(plan.unplaced),
        "mandatory_unplaced": sum(1 for u in plan.unplaced
                                  if plan.unit(u.unit_id).priority is Priority.MANDATORY),
        "fill_rate": round(loaded / space, FILL_DECIMALS),
        "loaded_kg": round(math.fsum(u.article.mass_band_kg[1] for u in units), 1),
        "error_codes": sorted({c for s, c in checked if s is Severity.ERROR}),
        "violation_codes": sorted(carried | {c for s, c in checked if s is not Severity.ERROR}),
        # Only in the lashing mode, so the other cases keep their metrics (ADR-0079).
        **({"straps": len(plan.straps)} if plan.load_list.lashing_mode() else {}),
    }  # fmt: skip


def compare(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Regressions and improvements of a replay against the accepted metrics.

    Returns:
        ``(regressions, improvements)``: human-readable lines; any regression fails the build.
    """
    regressions: list[str] = []
    improvements: list[str] = []
    if actual["error_codes"]:
        regressions.append(f"errors: {', '.join(actual['error_codes'])}")
    new = sorted(set(actual["violation_codes"]) - set(expected["violation_codes"]))
    if new:
        regressions.append(f"new violations: {', '.join(new)}")
    gone = sorted(set(expected["violation_codes"]) - set(actual["violation_codes"]))
    if gone:
        improvements.append(f"violations gone: {', '.join(gone)}")
    for key, better in (("fill_rate", 1), ("placed", 1), ("mandatory_unplaced", -1)):
        before, after = expected[key], actual[key]
        if after * better < before * better:
            regressions.append(f"{key}: {before} -> {after}")
        elif after != before:
            improvements.append(f"{key}: {before} -> {after}")
    return regressions, improvements


@dataclass(frozen=True)
class FleetScenario:
    """A reference case of a split over a fleet (P2.26)."""

    name: str
    description: str
    seed: int
    parameters: EngineParameters
    rules: RuleSet
    fleet: tuple[FleetVehicle, ...]
    objective: FleetObjective | None
    keep_together: KeepTogether
    load_list: LoadList


def load_fleet_scenario(path: Path) -> FleetScenario:
    """Read and validate one fleet scenario file.

    Raises:
        ScenarioError: If the name does not match the file, or a rule set is unknown.
        pydantic.ValidationError: If a vehicle, tractor or the load list is invalid.
        ValueError: For an invalid fleet entry.
    """
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("name") != path.stem:
        raise ScenarioError(f"{path.name}: name must be {path.stem!r}")
    sets = load_default_rule_sets()
    unknown = [k for k in data["rule_sets"] if k not in sets]
    if unknown:
        raise ScenarioError(f"{path.name}: unknown rule sets {unknown}")
    fleet = tuple(
        FleetVehicle(
            id=entry["id"], vehicle=Vehicle.model_validate(entry["vehicle"]),
            tractor=Tractor.model_validate(entry["tractor"]) if entry.get("tractor") else None,
            cost=entry.get("cost"), count=entry.get("count", 1),
        )
        for entry in data["fleet"]
    )  # fmt: skip
    objective = data.get("objective")
    return FleetScenario(
        name=data["name"],
        description=data["description"],
        seed=data["seed"],
        parameters=EngineParameters(**data.get("parameters", {})),
        rules=strictest([sets[k] for k in data["rule_sets"]]),
        fleet=fleet,
        objective=FleetObjective(objective) if objective is not None else None,
        keep_together=KeepTogether(data.get("keep_together", KeepTogether.STOP_AND_GROUP)),
        load_list=LoadList.model_validate(data["load_list"]),
    )


def run_fleet(scenario: FleetScenario) -> FleetSplit:
    """Split the load of a fleet scenario (no clock: no time budget in a golden case)."""
    return split_load(scenario.load_list, scenario.fleet, scenario.rules, COMPATIBILITY,
                      ADR_TABLES, seed=scenario.seed, parameters=scenario.parameters,
                      objective=scenario.objective,
                      keep_together=scenario.keep_together)  # fmt: skip


def partition_errors(load_list: LoadList, split: FleetSplit) -> list[str]:
    """Bookkeeping errors of a split, checked here and not by the engine (ADR-0057).

    ``unit_partition``: a unit is not in exactly one vehicle or the unassigned list;
    ``unit_identity``: a vehicle unit maps to an original unit of another line, article, stop
    or priority (the loader would be shown the wrong item); ``vehicle_plan_incomplete``: a
    vehicle plan leaves a unit out, or its map has not one entry per unit;
    ``vehicle_used_twice``: two loads name the same vehicle; ``budget_reached``: the split
    stopped before trying everything.
    """
    found: list[str] = []
    original = {u.id: u for u in load_list.expand()}
    seen = Counter(u for load in split.loads for u in load.source_unit_ids)
    seen.update(u.unit_id for u in split.unassigned)
    if seen != Counter(list(original)):
        found.append("unit_partition")
    for load in split.loads:
        own = load.plan.load_list.expand()
        if load.plan.unplaced or len(load.source_unit_ids) != len(own):
            found.append("vehicle_plan_incomplete")
        for unit, source in zip(own, load.source_unit_ids, strict=False):
            first = original.get(source)
            if first is None or (unit.line_id, unit.article, unit.stop_id, unit.priority) != (
                first.line_id,
                first.article,
                first.stop_id,
                first.priority,
            ):
                found.append("unit_identity")
    if len({load.vehicle_id for load in split.loads}) != len(split.loads):
        found.append("vehicle_used_twice")
    if split.budget_reached:
        found.append("budget_reached")
    return sorted(set(found))


def fleet_metrics(split: FleetSplit, load_list: LoadList, rules: RuleSet) -> dict[str, Any]:
    """The metrics a golden fleet case pins down.

    Returns:
        ``vehicles``, ``total_cost``, ``placed``, ``mandatory_unassigned``, ``splits`` (blocks
        cut), ``error_codes`` (validator errors of every plan and partition errors: must stay
        empty) and ``violation_codes`` (warnings of every plan), which :func:`compare_fleet`
        checks; ``unassigned`` and ``vehicle_ids`` are recorded for the review only.
    """
    by_id = {u.id: u for u in load_list.expand()}
    checked = [f for load in split.loads for f in validator_findings(load.plan, rules)]
    carried = {str(v.code) for load in split.loads for v in load.plan.violations}
    errors = {c for s, c in checked if s is Severity.ERROR} | set(
        partition_errors(load_list, split)
    )
    return {
        "vehicles": split.vehicle_count,
        "vehicle_ids": [load.vehicle_id for load in split.loads],
        "total_cost": split.total_cost,
        "placed": sum(len(load.plan.placements) for load in split.loads),
        "unassigned": len(split.unassigned),
        "mandatory_unassigned": sum(1 for u in split.unassigned
                                    if by_id[u.unit_id].priority is Priority.MANDATORY),
        "splits": len(split.splits),
        "error_codes": sorted(errors),
        "violation_codes": sorted(carried | {c for s, c in checked if s is not Severity.ERROR}),
    }  # fmt: skip


def compare_fleet(expected: dict[str, Any], actual: dict[str, Any]
                  ) -> tuple[list[str], list[str]]:  # fmt: skip
    """Regressions and improvements of a fleet replay against the accepted metrics."""
    regressions: list[str] = []
    improvements: list[str] = []
    if actual["error_codes"]:
        regressions.append(f"errors: {', '.join(actual['error_codes'])}")
    new = sorted(set(actual["violation_codes"]) - set(expected["violation_codes"]))
    if new:
        regressions.append(f"new violations: {', '.join(new)}")
    gone = sorted(set(expected["violation_codes"]) - set(actual["violation_codes"]))
    if gone:
        improvements.append(f"violations gone: {', '.join(gone)}")
    keys = (("vehicles", -1), ("total_cost", -1), ("placed", 1), ("mandatory_unassigned", -1),
            ("splits", -1))  # fmt: skip
    for key, better in keys:
        before, after = expected[key], actual[key]
        if before is None or after is None:
            if before != after:
                regressions.append(f"{key}: {before} -> {after}")
            continue
        if after * better < before * better:
            regressions.append(f"{key}: {before} -> {after}")
        elif after != before:
            improvements.append(f"{key}: {before} -> {after}")
    return regressions, improvements


def replay_fleet(directory: Path = FLEET_DIR) -> dict[str, dict[str, Any]]:
    """Split every fleet scenario of a directory and return its metrics by name."""
    result = {}
    for path in scenario_paths(directory):
        scenario = load_fleet_scenario(path)
        result[scenario.name] = fleet_metrics(run_fleet(scenario), scenario.load_list,
                                              scenario.rules)  # fmt: skip
    return result


def replay(directory: Path = SCENARIO_DIR) -> dict[str, dict[str, Any]]:
    """Run every scenario of a directory and return its metrics by name."""
    result = {}
    for path in scenario_paths(directory):
        scenario = load_scenario(path)
        result[scenario.name] = metrics(run(scenario), scenario.rules)
    return result


def write_expected(actual: dict[str, dict[str, Any]], directory: Path = SCENARIO_DIR) -> Path:
    """Write the accepted metrics, sorted, with LF endings (stable diffs)."""
    path = directory / EXPECTED_FILE
    text = json.dumps(actual, indent=2, sort_keys=True) + "\n"
    path.write_bytes(text.encode("utf-8"))
    return path


def _report(
    actual: dict[str, dict[str, Any]], expected: dict[str, dict[str, Any]], fleet: bool
) -> bool:
    """Print the replay of one directory; True if anything failed."""
    failed = False
    for name in sorted(set(actual) | set(expected)):
        if name not in expected or name not in actual:
            print(f"{name}: no accepted metrics" if name in actual else f"{name}: file missing")
            failed = True
            continue
        m = actual[name]
        if fleet:
            regressions, improvements = compare_fleet(expected[name], m)
            print(f"{name}: {m['vehicles']} vehicle(s), placed {m['placed']}, "
                  f"unassigned {m['unassigned']}")  # fmt: skip
        else:
            regressions, improvements = compare(expected[name], m)
            print(f"{name}: fill {m['fill_rate']:.2%}, placed {m['placed']}, "
                  f"unplaced {m['unplaced']}")  # fmt: skip
        for line in regressions:
            print(f"  REGRESSION {line}")
        for line in improvements:
            print(f"  improved {line} (accept with `make golden`)")
        failed = failed or bool(regressions)
    return failed


def _accepted(directory: Path) -> dict[str, dict[str, Any]]:
    path = directory / EXPECTED_FILE
    loaded: dict[str, dict[str, Any]] = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    )
    return loaded


def main(argv: Sequence[str] | None = None, directory: Path = SCENARIO_DIR) -> int:
    """Replay the golden scenarios (single vehicle and fleet); return 1 on any regression.

    Fleet cases are read from ``<directory>/fleet`` when that folder exists.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--update", action="store_true", help="accept the current metrics")
    args = parser.parse_args(argv)
    runs = [(directory, replay(directory), False)]
    fleet_directory = directory / FLEET_DIR.name
    if fleet_directory.is_dir():
        runs.append((fleet_directory, replay_fleet(fleet_directory), True))
    if args.update:
        for folder, actual, _ in runs:
            print(f"Wrote {write_expected(actual, folder)} ({len(actual)} scenarios).")
        return 0
    failed = False
    for folder, actual, fleet in runs:
        failed = _report(actual, _accepted(folder), fleet) or failed
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
