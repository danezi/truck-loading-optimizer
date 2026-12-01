"""The threat model stays complete and traceable (plan step P0.15).

Acceptance criteria: every STRIDE category has at least one threat with a mitigation or an
accepted risk, and every mitigation references a requirement ID or a plan step. References are
checked against the requirements index and the plan, so they cannot point to nothing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "docs" / "threat-model.md").read_text(encoding="utf-8")
REQUIREMENT_IDS = {
    entry["id"]
    for entry in yaml.safe_load(
        (ROOT / "docs" / "requirements" / "requirements.yaml").read_text(encoding="utf-8")
    )["requirements"]
}
PLAN_STEPS = {
    step["id"]: step
    for step in yaml.safe_load((ROOT / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))[
        "steps"
    ]
}
ROW = re.compile(
    r"^\| (T\d{2}) \| ([STRIDE]) \| (.+?) \| (.+?) \| (.+?) \| (.+?) \| (\w[\w ]*) \|$"
)
ROWS = [match.groups() for match in map(ROW.match, TEXT.splitlines()) if match]


def test_threat_table_is_parsed() -> None:
    table_lines = [line for line in TEXT.splitlines() if re.match(r"^\| T\d{2} ", line)]
    assert len(ROWS) == len(table_lines) >= 6, "every threat row must have 7 cells"


def test_threat_ids_are_unique_and_consecutive() -> None:
    ids = [row[0] for row in ROWS]
    assert ids == [f"T{n:02d}" for n in range(1, len(ids) + 1)]


@pytest.mark.parametrize("category", list("STRIDE"))
def test_every_stride_category_is_covered(category: str) -> None:
    assert any(row[1] == category for row in ROWS)


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row[0])
def test_every_threat_has_a_mitigation_or_an_accepted_risk(row: tuple[str, ...]) -> None:
    _, _, element, threat, mitigation, _, status = row
    assert element.strip()
    assert threat.strip()
    assert mitigation.strip()
    assert status in {"in place", "planned", "accepted"}
    if status == "accepted":
        assert mitigation.startswith("Accepted"), "an accepted risk states why it is accepted"


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row[0])
def test_references_exist(row: tuple[str, ...]) -> None:
    refs = [ref.strip() for ref in row[5].split(",")]
    assert refs
    unknown = [ref for ref in refs if ref not in REQUIREMENT_IDS and ref not in PLAN_STEPS]
    assert not unknown, f"unknown references {unknown}"
    assert any(ref in PLAN_STEPS for ref in refs), "name the plan step that delivers it"


@pytest.mark.parametrize("row", [r for r in ROWS if r[6] == "in place"], ids=lambda r: r[0])
def test_in_place_mitigations_come_from_finished_phase_0_steps(row: tuple[str, ...]) -> None:
    steps = [ref.strip() for ref in row[5].split(",") if ref.strip() in PLAN_STEPS]
    assert all(PLAN_STEPS[step]["phase"] == 0 for step in steps)
    assert all(PLAN_STEPS[step]["status"] in {"done", "in_progress"} for step in steps)
