"""Engine benchmarks: computation times against the targets of the specification (P1.20).

Three cases, each built from a fixed recipe so that every run measures the same work:

- ``300 units`` on a semi-trailer (OP-01, target under 10 s);
- ``1000 units`` on a semi-trailer (OP-02, target under 60 s);
- ``minor change``: the 300-unit plan recalculated for the list with one unit less (OP-03,
  target under 3 s): the incremental recalculation (:mod:`tlo_engine.recompute`, ADR-0030)
  and the validator's re-check of the new plan, timed together as the user waits for both;
- ``1000 units, lashing mode``: the same list with the top-over lashing mode on and outer-rail
  lashing points every 20 cm (ADR-0079 section 8). Its placed count is a baseline that must not
  fall (:data:`LASHING_BASELINE_PLACED`), and the units left out are reported by reason, as
  the shortfall against the about 600 placed before the stack tipping fix.

Every plan is re-checked by the validator, and its fill rate and unit counts are reported next
to the time, so that a faster but worse engine shows. A validator error always fails.
``--require OP-01`` (repeatable) makes a missed target of that requirement fail, and
``--strict`` every missed target. CI requires OP-01, OP-02 and OP-03 (ADR-0048, ADR-0050).

Usage::

    uv run python tools/bench/benchmark.py [--json FILE] [--strict] [--require REQ] [--only NAME]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scenarios"))
import golden
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_engine.recompute import recompute

#: The vehicle and tractor of the benchmarks come from this golden scenario.
VEHICLE_SCENARIO = "semi-trailer-pallets"

#: Article mix: (length, width, height) in cm, mass in kg. Wooden crates carry load, so the
#: engine stacks them; several sizes keep it from only building walls. 300 units take about
#: 22 % of the semi-trailer's volume and all fit. 1000 units would take 73 % of the volume and
#: 11 t, but with at most four levels their footprints need more floor than the trailer has,
#: so about 600 fit: that case also measures refusing units, as real overloaded lists do.
MIX: tuple[tuple[tuple[float, float, float], float], ...] = (
    ((60.0, 40.0, 40.0), 15.0),
    ((40.0, 30.0, 30.0), 8.0),
    ((50.0, 40.0, 30.0), 10.0),
    ((60.0, 40.0, 30.0), 12.0),
    ((40.0, 40.0, 40.0), 10.0),
)


@dataclass(frozen=True)
class Case:
    """A benchmark case: a name, the requirement, the target and the number of units."""

    name: str
    requirement: str
    target_s: float
    units: int
    minor_change: bool = False
    lashing: bool = False


#: The longest case last, so that a job stopped by its timeout still reports the others.
CASES: tuple[Case, ...] = (
    Case("300 units", "OP-01", 10.0, 300),
    Case("minor change", "OP-03", 3.0, 300, minor_change=True),
    Case("1000 units", "OP-02", 60.0, 1000),
    Case("1000 units, lashing mode", "AR-05", 60.0, 1000, lashing=True),
)

#: Placed units of the lashing-mode case when it was introduced (P2.87): a regression fails.
LASHING_BASELINE_PLACED = 272

#: Placed units of the 1000-unit case before the stack tipping fix (PR #111), for the report.
PLACED_BEFORE_TIPPING_FIX = 600

#: Outer-rail lashing points of the lashing-mode case: spacing (cm) and capacity (N, EN 12640).
RAIL_STEP_CM = 20
RAIL_CAPACITY_N = 20_000.0


def load_list(units: int, name: str = "benchmark", lashing: bool = False) -> LoadList:
    """A load list of ``units`` crates, spread as evenly as possible over :data:`MIX`."""
    lines: list[dict[str, Any]] = []
    for i, ((length, width, height), mass) in enumerate(MIX):
        quantity = units // len(MIX) + (1 if i < units % len(MIX) else 0)
        if quantity == 0:
            continue
        lines.append({
            "id": f"L{i + 1}", "quantity": quantity,
            "article": {
                "reference": f"CRATE-{i + 1}",
                "designation": f"Crate {length:g}x{width:g}x{height:g}",
                "gross_mass_kg": mass, "packaging": {"type": "wooden_crate"},
                "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                                  "height_cm": height}},
                "contents": {"fragility": "low", "categories": ["general"]},
                # Declared by the shipper, as for real crates: without it the engine assumes
                # the conservative default of two levels (DM-03).
                "stacking": {"max_levels": 4, "max_load_on_top_kg": 250},
            },
        })  # fmt: skip
    securing = {"top_over_lashing": True} if lashing else None
    return LoadList.model_validate({"name": name, "lines": lines, "securing": securing})


def railed(scenario: golden.Scenario) -> golden.Scenario:
    """The scenario's vehicle with outer-rail lashing points on both sides (ADR-0079)."""
    data = scenario.vehicle.model_dump(mode="json")
    length, width = data["interior"]["length_cm"], data["interior"]["width_cm"]
    points = [{"position": {"x_cm": float(x), "y_cm": y, "z_cm": 0.0},
               "capacity_n": RAIL_CAPACITY_N}
              for x in range(RAIL_STEP_CM // 2, int(length), RAIL_STEP_CM)
              for y in (-5.0, width + 5.0)]  # fmt: skip
    data["equipment"] = {**data["equipment"], "lashing_points": points}
    vehicle = type(scenario.vehicle).model_validate(data)
    return golden.Scenario(
        name=scenario.name, description=scenario.description, seed=scenario.seed,
        parameters=scenario.parameters, rules=scenario.rules, vehicle=vehicle,
        tractor=scenario.tractor, load_list=scenario.load_list,
    )  # fmt: skip


#: Plans of the full cases, reused as the starting point of a minor change of the same size.
_PLANS: dict[int, LoadPlan] = {}


def measure(case: Case, clock: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """Run one case and return its time and plan metrics.

    For a minor change, the plan of the full list is built untimed (or taken from a case of
    the same size run before), then the recalculation for one unit less and its validation
    are timed.
    """
    base = golden.load_scenario(golden.SCENARIO_DIR / f"{VEHICLE_SCENARIO}.json")
    units = case.units - 1 if case.minor_change else case.units
    scenario = _with_list(base, load_list(units, lashing=case.lashing))
    if case.lashing:
        scenario = railed(scenario)
    if case.minor_change:
        first = _PLANS.get(case.units) or golden.run(_with_list(base, load_list(case.units)))
        start = clock()
        plan = recompute(first, scenario.load_list, scenario.rules, golden.COMPATIBILITY,
                         golden.ADR_TABLES)  # fmt: skip
        golden.validator_findings(plan, scenario.rules)
        seconds = clock() - start
    else:
        start = clock()
        plan = golden.run(scenario)
        seconds = clock() - start
        _PLANS[units] = plan
    result = golden.metrics(plan, scenario.rules)
    return {
        "case": case.name, "requirement": case.requirement, "units": units,
        "seconds": round(seconds, 2), "target_s": case.target_s,
        "met": seconds < case.target_s, "placed": result["placed"],
        "fill_rate": result["fill_rate"], "validator_errors": result["error_codes"],
        "straps": len(plan.straps), "left_out": _left_out(plan),
        # Strap slots of the lashing mode (ADR-0080): 0 without the mode.
        "slots": int({p.name: p.value for p in plan.provenance.parameters}
                     .get("lashing_slots", "0")),
    }  # fmt: skip


def _left_out(plan: LoadPlan) -> dict[str, int]:
    """The units left out, counted by reason (explainability, §2.4)."""
    counts: dict[str, int] = {}
    for unit in plan.unplaced:
        counts[unit.reason.value] = counts.get(unit.reason.value, 0) + 1
    return dict(sorted(counts.items()))


def _with_list(scenario: golden.Scenario, lines: LoadList) -> golden.Scenario:
    return golden.Scenario(
        name=lines.name, description=scenario.description, seed=scenario.seed,
        parameters=scenario.parameters, rules=scenario.rules, vehicle=scenario.vehicle,
        tractor=scenario.tractor, load_list=lines,
    )  # fmt: skip


HEADER = (
    "| Case | Requirement | Units | Time (s) | Target (s) | Met | Placed | Fill rate |"
    " Validator errors | Straps | Slots | Left out by reason |\n"
    "|---|---|---:|---:|---:|---|---:|---:|---|---:|---:|---|\n"
)


def row(result: dict[str, Any]) -> str:
    """One Markdown table row for a result."""
    r = result
    return (
        f"| {r['case']} | {r['requirement']} | {r['units']} | {r['seconds']:.2f} | "
        f"{r['target_s']:g} | {'yes' if r['met'] else 'no'} | {r['placed']} | "
        f"{r['fill_rate']:.2%} | {', '.join(r['validator_errors']) or 'none'} | "
        f"{r.get('straps', 0)} | {r.get('slots', 0)} | "
        f"{', '.join(f'{k} {v}' for k, v in r.get('left_out', {}).items()) or 'none'} |\n"
    )


def report(results: Sequence[dict[str, Any]]) -> str:
    """A Markdown table of the results."""
    return HEADER + "".join(row(r) for r in results)


def main(argv: Sequence[str] | None = None, cases: Sequence[Case] = CASES) -> int:
    """Run the benchmarks; return 1 on a validator error, or on a missed target that is required.

    Each row is printed, added to the CI job summary and saved as soon as its case is done, so
    that a job stopped by its timeout keeps the results of the cases before.
    """
    parser = argparse.ArgumentParser(description="Engine benchmarks (OP-01, OP-02, OP-03).")
    parser.add_argument("--json", type=Path, help="also write the results to this file")
    parser.add_argument("--strict", action="store_true", help="fail when a target is missed")
    parser.add_argument("--require", action="append", default=[], metavar="REQ",
                        help="fail when a case of this requirement misses its target")  # fmt: skip
    parser.add_argument("--only", choices=[c.name for c in cases], action="append",
                        help="run only this case (repeatable)")  # fmt: skip
    args = parser.parse_args(argv)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")

    def emit(text: str) -> None:
        print(text, end="", flush=True)
        if summary:
            with Path(summary).open("a", encoding="utf-8") as handle:
                handle.write(text)

    emit("## Engine benchmarks\n\n" + HEADER)
    results: list[dict[str, Any]] = []
    for case in cases:
        if args.only and case.name not in args.only:
            continue
        results.append(measure(case))
        emit(row(results[-1]))
        if args.json:
            args.json.write_bytes((json.dumps(results, indent=2) + "\n").encode("utf-8"))
    for r in results:
        if r["case"].endswith("lashing mode"):
            emit(f"\nLashing mode: {r['placed']} placed (baseline {LASHING_BASELINE_PLACED}), "
                 f"{PLACED_BEFORE_TIPPING_FIX - r['placed']} short of the "
                 f"{PLACED_BEFORE_TIPPING_FIX} placed before the stack tipping fix.\n")  # fmt: skip
    if any(r["validator_errors"] for r in results):
        return 1
    if any(r["case"].endswith("lashing mode") and r["placed"] < LASHING_BASELINE_PLACED
           for r in results):  # fmt: skip
        return 1
    missed = [r for r in results if not r["met"]]
    if args.strict and missed:
        return 1
    return 1 if any(r["requirement"] in args.require for r in missed) else 0


if __name__ == "__main__":
    sys.exit(main())
