"""Tests for tools/plan/set_status.py (plan step P0.18, used by the plan skills)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import set_status as ss

PLAN = """\
# comment that must survive
steps:
  - id: P1.01
    phase: 1
    title: First
    status: todo
    completed_on: null
    pr: null

  - id: P1.02
    phase: 1
    title: Second  # inline comment
    status: done
    completed_on: 2026-12-01
    pr: 7
"""


def _step(text: str, step_id: str) -> dict[str, object]:
    steps = yaml.safe_load(text)["steps"]
    return next(s for s in steps if s["id"] == step_id)


def test_start_a_step() -> None:
    text = ss.set_status(PLAN, "P1.01", "in_progress")
    assert _step(text, "P1.01")["status"] == "in_progress"
    assert _step(text, "P1.02")["status"] == "done"  # other steps untouched
    assert text.startswith("# comment that must survive")


def test_finish_a_step_with_pr_and_date() -> None:
    text = ss.set_status(PLAN, "P1.01", "done", pr=42, date=dt.date(2027, 1, 15))
    step = _step(text, "P1.01")
    assert (step["status"], step["completed_on"], step["pr"]) == ("done", dt.date(2027, 1, 15), 42)


def test_done_defaults_to_today() -> None:
    text = ss.set_status(PLAN, "P1.01", "done", pr=1)
    assert _step(text, "P1.01")["completed_on"] == dt.date.today()


def test_reopening_clears_date_and_pr() -> None:
    text = ss.set_status(PLAN, "P1.02", "todo")
    step = _step(text, "P1.02")
    assert (step["status"], step["completed_on"], step["pr"]) == ("todo", None, None)
    assert "title: Second  # inline comment" in text


def test_only_the_three_fields_change() -> None:
    text = ss.set_status(PLAN, "P1.02", "in_progress")
    changed = [(a, b) for a, b in zip(PLAN.splitlines(), text.splitlines(), strict=True) if a != b]
    assert len(changed) == 3


@pytest.mark.parametrize(
    ("step", "status", "pr", "message"),
    [
        ("P1.09", "todo", None, "not found"),
        ("X", "todo", None, "must look like"),
        ("P1.01", "blocked", None, "status must be one of"),
        ("P1.01", "done", None, "needs its pull request"),
        ("P1.01", "done", 0, "needs its pull request"),
    ],
)
def test_invalid_requests_are_refused(step: str, status: str, pr: int | None, message: str) -> None:
    with pytest.raises(ss.PlanEditError, match=message):
        ss.set_status(PLAN, step, status, pr)


def test_missing_field_is_refused() -> None:
    with pytest.raises(ss.PlanEditError, match="field 'pr' missing"):
        ss.set_status(
            "steps:\n  - id: P1.01\n    status: todo\n    completed_on: null\n", "P1.01", "todo"
        )


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    plan = tmp_path / "plan.yaml"
    plan.write_text(PLAN, encoding="utf-8")
    assert ss.main(["P1.01", "done", "--pr", "5", "--date", "2027-02-01", "--plan", str(plan)]) == 0
    assert _step(plan.read_text(encoding="utf-8"), "P1.01")["pr"] == 5
    assert ss.main(["P1.01", "done", "--plan", str(plan)]) == 1
    assert "Plan not changed" in capsys.readouterr().err
    assert ss.main(["P1.01", "todo", "--plan", str(tmp_path / "missing.yaml")]) == 2


def test_works_on_the_real_plan() -> None:
    text = ss.DEFAULT_PLAN.read_text(encoding="utf-8")
    updated = ss.set_status(text, "P1.01", "in_progress")
    assert _step(updated, "P1.01")["status"] == "in_progress"
    assert len(yaml.safe_load(updated)["steps"]) == len(yaml.safe_load(text)["steps"])
