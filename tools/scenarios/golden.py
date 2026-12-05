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

Usage::

    uv run python tools/scenarios/golden.py           # replay and compare
    uv run python tools/scenarios/golden.py --update  # accept the current metrics
"""

from __future__ import annotations

import argparse
import json
import math
import sys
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
from tlo_validator import (
    check_axles,
    check_cargo,
    check_geometry,
    check_loads,
    check_securing,
    check_stacking,
)

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "tests" / "scenarios"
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
    """Build the plan of a scenario (no clock: a time budget is not allowed in a golden case)."""
    return build_plan(scenario.load_list, scenario.vehicle, scenario.rules, COMPATIBILITY,
                      ADR_TABLES, seed=scenario.seed, tractor=scenario.tractor,
                      parameters=scenario.parameters, name=scenario.name)  # fmt: skip


def validator_findings(plan: LoadPlan, rules: RuleSet) -> list[tuple[Severity, str]]:
    """Every finding of the independent validator (ADR-0004), as (severity, code)."""
    found = [
        *check_geometry(plan),
        *check_stacking(plan, rules, COMPATIBILITY),
        *check_loads(plan, rules, COMPATIBILITY),
        *check_axles(plan, rules),
        *check_cargo(plan, COMPATIBILITY, ADR_TABLES),
        *check_securing(plan, rules).violations,
    ]
    return [(v.severity, str(v.code)) for v in found]


def metrics(plan: LoadPlan, rules: RuleSet) -> dict[str, Any]:
    """The metrics a golden case pins down.

    Returns:
        ``placed``, ``mandatory_unplaced``, ``fill_rate`` (loaded volume of the bounding boxes
        over the cargo space volume), ``error_codes`` (errors of the validator: must stay
        empty) and ``violation_codes`` (the validator's warnings and the violations the plan
        carries itself, sorted and unique), which :func:`compare` checks; ``unplaced`` and
        ``loaded_kg`` (upper mass band) are recorded for the review only.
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


def main(argv: Sequence[str] | None = None, directory: Path = SCENARIO_DIR) -> int:
    """Replay the golden scenarios; return 1 on any regression or a missing case."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--update", action="store_true", help="accept the current metrics")
    args = parser.parse_args(argv)
    actual = replay(directory)
    if args.update:
        print(f"Wrote {write_expected(actual, directory)} ({len(actual)} scenarios).")
        return 0
    expected_path = directory / EXPECTED_FILE
    expected: dict[str, dict[str, Any]] = (
        json.loads(expected_path.read_text(encoding="utf-8")) if expected_path.exists() else {}
    )
    failed = False
    for name in sorted(set(actual) | set(expected)):
        if name not in expected or name not in actual:
            print(f"{name}: no accepted metrics" if name in actual else f"{name}: file missing")
            failed = True
            continue
        regressions, improvements = compare(expected[name], actual[name])
        m = actual[name]
        print(f"{name}: fill {m['fill_rate']:.2%}, placed {m['placed']}, "
              f"unplaced {m['unplaced']}")  # fmt: skip
        for line in regressions:
            print(f"  REGRESSION {line}")
        for line in improvements:
            print(f"  improved {line} (accept with `make golden`)")
        failed = failed or bool(regressions)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
