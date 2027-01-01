"""Tests for tools/bench/benchmark.py (plan step P1.20; OP-01, OP-02, OP-03).

The full cases run in the CI benchmark job (300 and 1000 units take minutes); these tests run
the same code on small lists and check what the report says about each target.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark as bench

TINY = (
    bench.Case("300 units", "OP-01", 10.0, 12),
    bench.Case("minor change", "OP-03", 3.0, 12, minor_change=True),
)


def ticking(step: float = 0.5) -> Callable[[], float]:
    ticks = iter(range(1000))
    return lambda: next(ticks) * step


@pytest.mark.req("OP-01", "OP-02")
def test_the_cases_are_300_and_1000_units_and_a_minor_change_with_their_targets() -> None:
    cases = {c.requirement: (c.units, c.target_s, c.minor_change) for c in bench.CASES}
    assert cases == {"OP-01": (300, 10.0, False), "OP-02": (1000, 60.0, False),
                     "OP-03": (300, 3.0, True), "AR-05": (1000, 60.0, False)}  # fmt: skip
    assert [c.lashing for c in bench.CASES] == [False, False, False, True]


@pytest.mark.req("AR-05")
def test_the_lashing_case_reports_straps_and_the_units_left_out_by_reason(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # ADR-0079 section 8: a mode-on case with rails, no validator error, a placed baseline and
    # the shortfall by reason.
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    case = bench.Case("12 units, lashing mode", "AR-05", 60.0, 12, lashing=True)
    result = bench.measure(case, clock=ticking(1.0))
    assert result["validator_errors"] == []
    assert result["placed"] + sum(result["left_out"].values()) == 12
    assert isinstance(result["slots"], int)  # strap slots of ADR-0080, in their own column
    assert "| Slots |" in bench.HEADER
    assert bench.load_list(12, lashing=True).lashing_mode()
    monkeypatch.setattr(bench, "LASHING_BASELINE_PLACED", 13)
    assert bench.main([], cases=(case,)) == 1  # below the baseline
    assert "short of the 600 placed before the stack tipping fix" in capsys.readouterr().out
    monkeypatch.setattr(bench, "LASHING_BASELINE_PLACED", 0)
    assert bench.main([], cases=(case,)) == 0


def test_the_load_list_spreads_the_units_over_the_mix() -> None:
    lines = bench.load_list(13).lines
    assert [line.quantity for line in lines] == [3, 3, 3, 2, 2]
    assert sum(line.quantity for line in bench.load_list(1000).lines) == 1000
    assert len(bench.load_list(2).lines) == 2


@pytest.mark.req("OP-01")
def test_a_case_reports_its_time_against_the_target_and_the_plan_quality() -> None:
    result = bench.measure(TINY[0], clock=ticking(4.0))
    assert (result["seconds"], result["target_s"], result["met"]) == (4.0, 10.0, True)
    assert result["units"] == 12
    assert result["placed"] == 12
    assert 0 < result["fill_rate"] < 1
    assert result["validator_errors"] == []


@pytest.mark.req("OP-03")
def test_a_minor_change_recalculates_the_plan_for_one_unit_less() -> None:
    result = bench.measure(TINY[1], clock=ticking(4.0))
    assert result["units"] == 11
    assert result["placed"] == 11
    assert result["validator_errors"] == []
    assert result["met"] is False


def test_the_report_is_a_markdown_table_and_lands_in_the_job_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    out = tmp_path / "bench.json"
    assert bench.main(["--json", str(out), "--only", "300 units"], cases=TINY) == 0
    results = json.loads(out.read_text(encoding="utf-8"))
    assert [r["case"] for r in results] == ["300 units"]
    table = capsys.readouterr().out
    assert table.startswith("## Engine benchmarks\n\n| Case | Requirement |")
    assert "| 300 units | OP-01 | 12 |" in table
    assert summary.read_text(encoding="utf-8").startswith("## Engine benchmarks")


def test_strict_mode_fails_on_a_missed_target(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    impossible = (bench.Case("300 units", "OP-01", 1e-9, 6),)
    assert bench.main([], cases=impossible) == 0
    assert bench.main(["--strict"], cases=impossible) == 1


def test_a_required_target_fails_only_for_its_requirement(monkeypatch: pytest.MonkeyPatch) -> None:
    # ADR-0048: OP-03 is blocking after the Phase 1 gate, OP-01 and OP-02 stay informative.
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    impossible = (bench.Case("300 units", "OP-01", 1e-9, 6),)
    assert bench.main(["--require", "OP-03"], cases=impossible) == 0
    assert bench.main(["--require", "OP-01"], cases=impossible) == 1


def test_a_validator_error_always_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    original = bench.measure

    def broken(case: bench.Case) -> dict[str, object]:
        return {**original(case), "validator_errors": ["overlap"]}

    monkeypatch.setattr(bench, "measure", broken)
    assert bench.main([], cases=TINY[:1]) == 1


def test_the_report_counts_every_case_once() -> None:
    rows = bench.report([{"case": "a", "requirement": "OP-01", "units": 1, "seconds": 1.0,
                          "target_s": 10.0, "met": True, "placed": 1, "fill_rate": 0.1,
                          "validator_errors": []}])  # fmt: skip
    assert Counter(line.split("|")[1].strip() for line in rows.splitlines()[2:]) == {"a": 1}
