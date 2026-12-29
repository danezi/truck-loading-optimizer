"""Tests for tools/scenarios/golden.py (plan step P1.20, QL-01)."""

from __future__ import annotations

import dataclasses
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import golden

ACCEPTED: dict[str, Any] = {
    "placed": 10, "unplaced": 2, "mandatory_unplaced": 1, "fill_rate": 0.5, "loaded_kg": 100.0,
    "error_codes": [], "violation_codes": ["void"],
}  # fmt: skip


@pytest.mark.req("QL-01")
@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"fill_rate": 0.4999}, "fill_rate: 0.5 -> 0.4999"),
        ({"placed": 9}, "placed: 10 -> 9"),
        ({"mandatory_unplaced": 2}, "mandatory_unplaced: 1 -> 2"),
        ({"error_codes": ["overlap"]}, "errors: overlap"),
        ({"violation_codes": ["void", "axle_overload"]}, "new violations: axle_overload"),
    ],
)
def test_a_regression_or_a_new_violation_is_reported(change: dict[str, Any], expected: str
                                                     ) -> None:  # fmt: skip
    regressions, _ = golden.compare(ACCEPTED, {**ACCEPTED, **change})
    assert regressions == [expected]


def test_an_improvement_is_reported_but_not_a_regression() -> None:
    better = {**ACCEPTED, "fill_rate": 0.6, "placed": 11, "mandatory_unplaced": 0,
              "violation_codes": []}  # fmt: skip
    regressions, improvements = golden.compare(ACCEPTED, better)
    assert regressions == []
    assert improvements == ["violations gone: void", "fill_rate: 0.5 -> 0.6",
                            "placed: 10 -> 11", "mandatory_unplaced: 1 -> 0"]  # fmt: skip


@pytest.fixture
def one_scenario(tmp_path: Path) -> Path:
    shutil.copy(golden.SCENARIO_DIR / "van-parcels.json", tmp_path / "van-parcels.json")
    return tmp_path


def test_update_then_replay_passes_and_a_worse_accepted_run_fails(
    one_scenario: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert golden.main(["--update"], one_scenario) == 0
    assert golden.main([], one_scenario) == 0
    expected_path = one_scenario / golden.EXPECTED_FILE
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    expected["van-parcels"]["fill_rate"] += 0.01
    expected_path.write_text(json.dumps(expected), encoding="utf-8")
    assert golden.main([], one_scenario) == 1
    assert "REGRESSION fill_rate" in capsys.readouterr().out


def test_an_improvement_passes_and_asks_to_accept_it(
    one_scenario: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden.main(["--update"], one_scenario)
    expected_path = one_scenario / golden.EXPECTED_FILE
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    expected["van-parcels"]["placed"] -= 1
    expected_path.write_text(json.dumps(expected), encoding="utf-8")
    assert golden.main([], one_scenario) == 0
    assert "make golden" in capsys.readouterr().out


def test_a_scenario_without_accepted_metrics_or_a_missing_file_fails(
    one_scenario: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert golden.main([], one_scenario) == 1
    golden.main(["--update"], one_scenario)
    (one_scenario / "van-parcels.json").unlink()
    shutil.copy(golden.SCENARIO_DIR / "removal.json", one_scenario / "removal.json")
    assert golden.main([], one_scenario) == 1
    out = capsys.readouterr().out
    assert "removal: no accepted metrics" in out
    assert "van-parcels: file missing" in out


def test_the_accepted_metrics_are_written_sorted_with_lf(one_scenario: Path) -> None:
    golden.main(["--update"], one_scenario)
    raw = (one_scenario / golden.EXPECTED_FILE).read_bytes()
    assert b"\r\n" not in raw
    assert list(json.loads(raw)["van-parcels"]) == sorted(json.loads(raw)["van-parcels"])


def test_a_scenario_name_must_match_its_file(tmp_path: Path) -> None:
    data = json.loads((golden.SCENARIO_DIR / "van-parcels.json").read_text(encoding="utf-8"))
    (tmp_path / "renamed.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(golden.ScenarioError, match="name must be 'renamed'"):
        golden.load_scenario(tmp_path / "renamed.json")


def test_an_unknown_rule_set_is_refused(tmp_path: Path) -> None:
    data = json.loads((golden.SCENARIO_DIR / "van-parcels.json").read_text(encoding="utf-8"))
    data["rule_sets"] = ["NO-SUCH-SET"]
    (tmp_path / "van-parcels.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(golden.ScenarioError, match="unknown rule sets"):
        golden.load_scenario(tmp_path / "van-parcels.json")


def test_the_golden_scenarios_carry_no_time_budget() -> None:
    # A clock would make a replay depend on the machine (OP-05).
    for path in golden.scenario_paths():
        assert golden.load_scenario(path).parameters.time_budget_s is None


# -- fleet mode (plan step P2.26; CA-03, ADR-0057) ---------------------------------------------

FLEET_ACCEPTED: dict[str, Any] = {
    "vehicles": 2, "vehicle_ids": ["a#1", "b#1"], "total_cost": 300.0, "placed": 40,
    "unassigned": 1, "mandatory_unassigned": 0, "splits": 0, "error_codes": [],
    "violation_codes": ["void"],
}  # fmt: skip


@pytest.mark.req("CA-03", "QL-01")
@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"vehicles": 3}, "vehicles: 2 -> 3"),
        ({"total_cost": 310.0}, "total_cost: 300.0 -> 310.0"),
        ({"total_cost": None}, "total_cost: 300.0 -> None"),
        ({"placed": 39}, "placed: 40 -> 39"),
        ({"mandatory_unassigned": 1}, "mandatory_unassigned: 0 -> 1"),
        ({"splits": 1}, "splits: 0 -> 1"),
        ({"error_codes": ["unit_partition"]}, "errors: unit_partition"),
        ({"violation_codes": ["void", "payload"]}, "new violations: payload"),
    ],
)
def test_a_fleet_regression_is_reported(change: dict[str, Any], expected: str) -> None:
    regressions, _ = golden.compare_fleet(FLEET_ACCEPTED, {**FLEET_ACCEPTED, **change})
    assert regressions == [expected]


def test_a_fleet_improvement_is_reported_but_not_a_regression() -> None:
    better = {**FLEET_ACCEPTED, "vehicles": 1, "total_cost": 150.0, "violation_codes": []}
    regressions, improvements = golden.compare_fleet(FLEET_ACCEPTED, better)
    assert regressions == []
    assert improvements == ["violations gone: void", "vehicles: 2 -> 1",
                            "total_cost: 300.0 -> 150.0"]  # fmt: skip


@pytest.mark.req("CA-03")
def test_the_partition_check_finds_a_lost_doubled_or_mixed_up_unit() -> None:
    scenario = golden.load_fleet_scenario(golden.FLEET_DIR / "fleet-distribution.json")
    split = golden.run_fleet(scenario)
    assert golden.partition_errors(scenario.load_list, split) == []
    first = split.loads[0]
    doubled = dataclasses.replace(split, loads=(first, first))
    found = golden.partition_errors(scenario.load_list, doubled)
    assert found == ["unit_partition", "vehicle_used_twice"]
    shifted = dataclasses.replace(first, source_unit_ids=first.source_unit_ids[1:])
    lost = dataclasses.replace(split, loads=(shifted, *split.loads[1:]))
    found = golden.partition_errors(scenario.load_list, lost)
    assert found == ["unit_identity", "unit_partition", "vehicle_plan_incomplete"]
    swapped = dataclasses.replace(first, source_unit_ids=tuple(reversed(first.source_unit_ids)))
    mixed = dataclasses.replace(split, loads=(swapped, *split.loads[1:]))
    assert golden.partition_errors(scenario.load_list, mixed) == ["unit_identity"]
    stopped = dataclasses.replace(split, budget_reached=True)
    assert golden.partition_errors(scenario.load_list, stopped) == ["budget_reached"]


def test_fleet_scenarios_are_replayed_from_the_fleet_folder(
    one_scenario: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fleet = one_scenario / "fleet"
    fleet.mkdir()
    shutil.copy(golden.FLEET_DIR / "fleet-parcels-cost.json", fleet / "fleet-parcels-cost.json")
    assert golden.main(["--update"], one_scenario) == 0
    assert golden.main([], one_scenario) == 0
    assert "fleet-parcels-cost: 1 vehicle(s)" in capsys.readouterr().out
    path = fleet / golden.EXPECTED_FILE
    accepted = json.loads(path.read_text(encoding="utf-8"))
    accepted["fleet-parcels-cost"]["vehicles"] = 0
    path.write_text(json.dumps(accepted), encoding="utf-8")
    assert golden.main([], one_scenario) == 1


def test_a_fleet_scenario_name_and_rule_sets_are_checked(tmp_path: Path) -> None:
    data = json.loads((golden.FLEET_DIR / "fleet-parcels-cost.json").read_text(encoding="utf-8"))
    (tmp_path / "other.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(golden.ScenarioError, match="name"):
        golden.load_fleet_scenario(tmp_path / "other.json")
    data["name"], data["rule_sets"] = "other", ["NOPE"]
    (tmp_path / "other.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(golden.ScenarioError, match="unknown rule sets"):
        golden.load_fleet_scenario(tmp_path / "other.json")


@pytest.mark.req("TE-02", "TE-03", "TE-01")
def test_declaring_the_cooling_removes_its_warnings_in_the_reefer_scenarios() -> None:
    """P2.75 (ADR-0069): each assumption's warning goes once its data are declared."""
    from tlo_validator import check_cargo, check_geometry

    def warnings(name: str) -> list[str]:
        scenario = golden.load_scenario(golden.SCENARIO_DIR / f"{name}.json")
        plan = golden.run(scenario)
        found = [
            *check_geometry(plan),
            *check_cargo(plan, golden.COMPATIBILITY, golden.ADR_TABLES, scenario.rules),
        ]
        return [v.message for v in found if v.code == "estimated_data"]  # fmt: skip

    def having(found: list[str], text: str) -> list[str]:
        return [message for message in found if text in message]

    assumed, declared = warnings("multi-temperature"), warnings("multi-temperature-declared")
    assert len(having(assumed, "cooling of each compartment is not verified")) == 1
    assert len(having(assumed, "no ATP class applies to compartment chilled")) == 1
    assert having(assumed, "check the certificate") == []
    assert having(declared, "cooling of each compartment") == []
    assert having(declared, "no ATP class") == []
    assert len(having(declared, "check the certificate")) == 1
    assert len(having(declared, "set bulkhead B1")) == 1
