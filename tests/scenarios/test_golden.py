"""Golden scenarios replayed on every build (plan step P1.20; QL-01, OP-04).

Each reference case in this directory is planned again and compared with the metrics accepted
in ``expected.json``: a validator error, a new violation, a lower fill rate or fewer loaded
units fails the build. The fleet cases of ``fleet/`` (P2.26, CA-03) are split over their fleet:
a validator error in any vehicle plan, a lost unit, more vehicles or a higher cost fails the
build. Accept an improvement with ``make golden``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "scenarios"))
import golden

EXPECTED: dict[str, dict[str, Any]] = json.loads(
    (golden.SCENARIO_DIR / golden.EXPECTED_FILE).read_text(encoding="utf-8")
)
PATHS = golden.scenario_paths()

#: The kinds of loads the plan step asks for (P1.20 deliverables).
REQUIRED = {"van-parcels", "truck-7t5-mixed", "semi-trailer-pallets", "mixed-adr", "multi-stop",
            "removal"}  # fmt: skip


def test_every_required_kind_of_load_has_a_scenario_and_accepted_metrics() -> None:
    names = {p.stem for p in PATHS}
    assert names >= REQUIRED
    assert names == set(EXPECTED)


@pytest.mark.req("QL-01", "OP-04")
@pytest.mark.parametrize("path", PATHS, ids=[p.stem for p in PATHS])
def test_a_golden_scenario_does_not_regress(path: Path) -> None:
    scenario = golden.load_scenario(path)
    actual = golden.metrics(golden.run(scenario), scenario.rules)
    regressions, _ = golden.compare(EXPECTED[scenario.name], actual)
    assert regressions == [], f"{scenario.name}: {regressions}"


FLEET_EXPECTED: dict[str, dict[str, Any]] = json.loads(
    (golden.FLEET_DIR / golden.EXPECTED_FILE).read_text(encoding="utf-8")
)
FLEET_PATHS = golden.scenario_paths(golden.FLEET_DIR)


def test_every_fleet_scenario_has_accepted_metrics() -> None:
    assert len(FLEET_PATHS) >= 3
    assert {p.stem for p in FLEET_PATHS} == set(FLEET_EXPECTED)


@pytest.mark.req("CA-03", "CA-02", "QL-01")
@pytest.mark.parametrize("path", FLEET_PATHS, ids=[p.stem for p in FLEET_PATHS])
def test_a_golden_fleet_scenario_does_not_regress_and_every_plan_is_valid(path: Path) -> None:
    scenario = golden.load_fleet_scenario(path)
    split = golden.run_fleet(scenario)
    actual = golden.fleet_metrics(split, scenario.load_list, scenario.rules)
    assert actual["error_codes"] == []
    regressions, _ = golden.compare_fleet(FLEET_EXPECTED[scenario.name], actual)
    assert regressions == [], f"{scenario.name}: {regressions}"


@pytest.mark.req("OP-05", "CA-03")
def test_a_golden_fleet_split_is_byte_identical_when_run_again() -> None:
    scenario = golden.load_fleet_scenario(golden.FLEET_DIR / "fleet-distribution.json")
    first, second = golden.run_fleet(scenario), golden.run_fleet(scenario)
    assert [x.plan.model_dump_json() for x in first.loads] == [
        x.plan.model_dump_json() for x in second.loads
    ]
    assert first == second


@pytest.mark.req("ST-05")
def test_the_curtainsider_is_loaded_from_both_sides() -> None:
    """With the rear portal closed every pallet comes in through a side, and both are used."""
    from tlo_validator.cargo import ways_in

    scenario = golden.load_scenario(golden.SCENARIO_DIR / "curtainsider-side.json")
    plan = golden.run(scenario)
    assert len(plan.placements) == 33
    free = ways_in(plan, scenario.rules)
    assert all(free[p.unit_id] for p in plan.placements)
    assert all(set(ways) <= {"left", "right"} for ways in free.values())
    # The first way of each pallet is the one a loader takes: both sides take some.
    assert {ways[0] for ways in free.values()} == {"left", "right"}


@pytest.mark.req("TE-02", "FL-07", "TE-01")
def test_the_reefer_splits_its_floor_between_frozen_and_chilled() -> None:
    """Frozen pallets in front of the bulkhead, chilled behind, set before the first of them."""
    scenario = golden.load_scenario(golden.SCENARIO_DIR / "multi-temperature.json")
    plan = golden.run(scenario)
    assert plan.unplaced == ()
    (x,) = plan.bulkhead_positions_cm
    back = x + 6
    fronts = {p.unit_id: plan.placed_box(p).origin.x_cm for p in plan.placements}
    ends = {p.unit_id: plan.placed_box(p).max_corner_cm[0] for p in plan.placements}
    frozen = [u for u in fronts if u.startswith("F1/")]
    behind = [u for u in fronts if not u.startswith("F1/")]
    assert all(ends[u] <= x + 1e-4 for u in frozen)
    assert all(fronts[u] >= back - 1e-4 for u in behind)
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    assert max(ranks[u] for u in frozen) < min(ranks[u] for u in behind)
    # The dry cartons travel above 0 °C: no freezing warning.
    from tlo_validator import check_cargo

    found = check_cargo(plan, golden.COMPATIBILITY, golden.ADR_TABLES, scenario.rules)
    assert not [v for v in found if "below 0 °C" in v.message]
