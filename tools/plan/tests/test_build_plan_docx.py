"""Tests for the project plan generator (CLAUDE.md section 5)."""

from __future__ import annotations

import copy
import io
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_plan_docx as bpd


def _minimal_plan() -> dict[str, Any]:
    step = {
        "id": "P0.01",
        "phase": 0,
        "title": "Bootstrap",
        "description": "Create the repository.",
        "deliverables": ["README.md"],
        "acceptance_criteria": ["It exists"],
        "requirement_ids": ["OP-05"],
        "depends_on": [],
        "status": "done",
        "completed_on": "2026-12-01",
        "pr": 1,
    }
    step2 = {
        **step,
        "id": "P0.02",
        "depends_on": ["P0.01"],
        "status": "todo",
        "completed_on": None,
        "pr": None,
    }
    return {
        "meta": {"title": "T", "subtitle": "S", "version": "1", "last_updated": "2026-12-01"},
        "phases": [{"id": 0, "name": "Phase 0", "goal": "Foundation"}],
        "steps": [step, step2],
    }


def test_real_plan_is_valid() -> None:
    plan = bpd.load_plan(bpd.DEFAULT_PLAN)
    assert plan.steps, "the project plan must contain steps"
    assert {p.id for p in plan.phases} == {0, 1, 2, 3}


def test_render_is_byte_identical() -> None:
    plan = bpd.load_plan(bpd.DEFAULT_PLAN)
    assert bpd.render_plan(plan) == bpd.render_plan(plan)


def test_render_is_a_valid_docx_with_fixed_timestamps() -> None:
    data = bpd.render_plan(bpd.parse_plan(_minimal_plan()))
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert "word/document.xml" in archive.namelist()
        assert {i.date_time for i in archive.infolist()} == {bpd.FIXED_TIMESTAMP}
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "w:tblHeader" in xml  # header row repeated on each page
    assert 'w:orient="landscape"' in xml
    assert "☑" in xml
    assert "☐" in xml


def test_committed_docx_is_up_to_date() -> None:
    if not bpd.DEFAULT_OUT.exists():
        pytest.skip("PROJECT_PLAN.docx not generated yet")
    expected = bpd.render_plan(bpd.load_plan(bpd.DEFAULT_PLAN))
    assert bpd.DEFAULT_OUT.read_bytes() == expected, "run `make plan` and commit the result"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda p: p["steps"][1].update(status="blocked"), "status must be one of"),
        (lambda p: p["steps"][1].pop("title"), "missing field"),
        (lambda p: p["steps"][1].update(depends_on=["P0.99"]), "unknown dependency"),
        (lambda p: p["steps"][0].update(depends_on=["P0.02"]), "unfinished"),
        (lambda p: p["steps"][1].update(id="P0.01"), "duplicate step id"),
        (lambda p: p["steps"][1].update(id="P1.02"), "unknown phase|does not match"),
        (lambda p: p["steps"][0].update(pr=None), "needs completed_on and pr"),
        (lambda p: p["steps"][1].update(completed_on="2026-12-01"), "only allowed on done"),
        (lambda p: p["steps"][1].update(requirement_ids=["bad"]), "invalid requirement"),
        (lambda p: p["steps"][0].update(completed_on="01.12.2026"), "invalid date"),
    ],
)
def test_invalid_plans_are_rejected(mutate: Any, message: str) -> None:
    data = copy.deepcopy(_minimal_plan())
    mutate(data)
    with pytest.raises(bpd.PlanError, match=message):
        bpd.parse_plan(data)


def test_dependency_cycle_is_rejected() -> None:
    data = _minimal_plan()
    for step in data["steps"]:
        step.update(status="todo", completed_on=None, pr=None)
    data["steps"][0]["depends_on"] = ["P0.02"]
    with pytest.raises(bpd.PlanError, match="cycle"):
        bpd.parse_plan(data)


def test_main_returns_1_on_invalid_plan(tmp_path: Path) -> None:
    bad = tmp_path / "plan.yaml"
    bad.write_text(yaml.safe_dump({"meta": {}}), encoding="utf-8")
    assert bpd.main(["--plan", str(bad), "--out", str(tmp_path / "out.docx")]) == 1


def test_main_writes_output(tmp_path: Path) -> None:
    src = tmp_path / "plan.yaml"
    src.write_text(yaml.safe_dump(_minimal_plan()), encoding="utf-8")
    out = tmp_path / "out.docx"
    assert bpd.main(["--plan", str(src), "--out", str(out)]) == 0
    assert out.read_bytes() == bpd.render_plan(bpd.parse_plan(_minimal_plan()))
