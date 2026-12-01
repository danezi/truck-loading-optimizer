"""Tests for tools/requirements/build_requirements.py (plan step P0.13).

The first group checks the real files: the acceptance criteria of P0.13 are that every ID of the
specification is in the index exactly once and that every entry has a priority M, S or C and a
phase 0 to 3. The other groups check that the validator really catches each kind of error.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_requirements as br

SPEC_TEXT = br.DEFAULT_SPEC.read_text(encoding="utf-8")
INDEX_DATA: dict[str, Any] = yaml.safe_load(br.DEFAULT_INDEX.read_text(encoding="utf-8"))
PLAN_DATA: dict[str, Any] = yaml.safe_load(br.DEFAULT_PLAN.read_text(encoding="utf-8"))


def _entry(**overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": "EM-03",
        "section": "4.2",
        "title": "Load transmitted to the supports",
        "priority": "M",
        "phase": 1,
    }
    entry.update(overrides)
    return entry


# --- the real index -----------------------------------------------------------------------------


def test_every_specification_id_is_in_the_index_exactly_once() -> None:
    index = br.parse_index(INDEX_DATA)
    ids = [req.id for req in index]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(br.parse_spec(SPEC_TEXT))
    assert set(br._ANY_ID.findall(SPEC_TEXT)) == set(ids)


def test_every_entry_has_a_priority_and_a_phase() -> None:
    for req in br.parse_index(INDEX_DATA):
        assert req.priority in {"M", "S", "C"}, req.id
        assert req.phase in {0, 1, 2, 3}, req.id


def test_index_agrees_with_the_specification_and_the_plan() -> None:
    index = br.parse_index(INDEX_DATA)
    spec = br.parse_spec(SPEC_TEXT)
    assert br.check_consistency(index, spec, br.delivery_phases(PLAN_DATA)) == []


def test_committed_page_is_up_to_date() -> None:
    expected = br.build(br.DEFAULT_INDEX, br.DEFAULT_SPEC, br.DEFAULT_PLAN)
    assert br.DEFAULT_OUT.read_text(encoding="utf-8") == expected, "run `make requirements`"


def test_rendering_is_deterministic() -> None:
    index = br.parse_index(INDEX_DATA)
    assert br.render_markdown(index) == br.render_markdown(list(index))


def test_spec_parser_reads_both_requirement_formats_and_targets() -> None:
    spec = br.parse_spec(SPEC_TEXT)
    assert spec["FL-01"] == br.SpecEntry(section="3.1", priority="M")  # table row
    assert spec["EM-04"] == br.SpecEntry(section="4.2", priority="S")  # bullet
    assert spec["OP-01"] == br.SpecEntry(section="6.4", priority=None)  # target table
    assert spec["IN-05"].priority == "S"  # four-column table


# --- schema validation --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (_entry(id="EM3"), "ID must look like"),
        (_entry(priority="W"), "priority must be one of"),
        (_entry(phase=4), "phase must be one of"),
        (_entry(phase=True), "phase must be one of"),
        (_entry(section="99"), "unknown section"),
        (_entry(title=" "), "title must be a non-empty string"),
        (_entry(owner="x"), "unknown fields"),
        (_entry(target="< 10 s"), "a target and its priority_basis go together"),
        ({"id": "EM-03"}, "missing fields"),
        ("EM-03", "must be a mapping"),
    ],
)
def test_parse_index_rejects_malformed_entries(entry: Any, message: str) -> None:
    with pytest.raises(br.RequirementsError, match=message):
        br.parse_index({"requirements": [entry]})


def test_parse_index_rejects_duplicates() -> None:
    with pytest.raises(br.RequirementsError, match="listed more than once"):
        br.parse_index({"requirements": [_entry(), _entry()]})


@pytest.mark.parametrize("data", [None, [], {"requirements": "x"}])
def test_parse_index_rejects_a_wrong_top_level(data: Any) -> None:
    with pytest.raises(br.RequirementsError, match="'requirements' list"):
        br.parse_index(data)


def test_parse_spec_rejects_a_duplicate_definition() -> None:
    text = "### 4.2 X\n\n- **EM-01 (M)** : a\n- **EM-01 (S)** : b\n"
    with pytest.raises(br.RequirementsError, match="defined twice"):
        br.parse_spec(text)


def test_parse_spec_rejects_a_reference_to_an_undefined_id() -> None:
    text = "### 9.6 X\n\n- **QL-02 (M)** : re-check (see OP-07).\n"
    with pytest.raises(br.RequirementsError, match="OP-07"):
        br.parse_spec(text)


# --- consistency with the specification and the plan --------------------------------------------


def _consistency(index: list[dict[str, Any]], spec: str, phases: dict[str, int]) -> list[str]:
    return br.check_consistency(
        br.parse_index({"requirements": index}), br.parse_spec(spec), phases
    )


SPEC = "### 4.2 Boxes\n\n- **EM-03 (M)** : load.\n"


def test_consistent_index_has_no_errors() -> None:
    assert _consistency([_entry()], SPEC, {"EM-03": 1}) == []


@pytest.mark.parametrize(
    ("index", "phases", "message"),
    [
        ([], {"EM-03": 1}, "in the specification but not in the index"),
        ([_entry(), _entry(id="EM-09")], {"EM-03": 1}, "in the index but not in the specification"),
        ([_entry(priority="S")], {"EM-03": 1}, "priority S but M in the specification"),
        ([_entry(section="4.3")], {"EM-03": 1}, "section 4.3 but 4.2"),
        ([_entry(phase=2)], {"EM-03": 1}, "the plan delivers it in phase 1"),
        ([_entry()], {}, "no step of the plan references it"),
        (
            [_entry(target="x", priority_basis="y")],
            {"EM-03": 1},
            "has a priority in the specification",
        ),
    ],
)
def test_inconsistencies_are_reported(
    index: list[dict[str, Any]], phases: dict[str, int], message: str
) -> None:
    errors = _consistency(index, SPEC, phases)
    assert any(message in error for error in errors), errors


def test_a_target_requirement_needs_a_target_in_the_index() -> None:
    spec = "### 6.4 Perf\n\n| OP-01 | Computation time | < 10 s |\n"
    entry = _entry(id="OP-01", section="6.4")
    assert any("needs one" in e for e in _consistency([entry], spec, {"OP-01": 1}))
    entry = _entry(id="OP-01", section="6.4", target="< 10 s", priority_basis="acceptance")
    assert _consistency([entry], spec, {"OP-01": 1}) == []


def test_delivery_phase_ignores_preparation_in_phase_0() -> None:
    plan = {
        "steps": [
            {"phase": 0, "requirement_ids": ["SE-01", "QL-01"]},
            {"phase": 2, "requirement_ids": ["SE-01"]},
            {"phase": 1, "requirement_ids": ["SE-01"]},
            {"phase": 1, "requirement_ids": None},
        ]
    }
    assert br.delivery_phases(plan) == {"SE-01": 1, "QL-01": 0}


# --- rendering and command line -----------------------------------------------------------------


def test_render_marks_derived_priorities_and_escapes_pipes() -> None:
    index = br.parse_index(
        {
            "requirements": [
                _entry(title="a | b"),
                _entry(id="OP-01", section="6.4", target="< 10 s", priority_basis="acceptance"),
            ]
        }
    )
    page = br.render_markdown(index)
    assert "| EM-03 | a \\| b | M | 1 |" in page
    assert "(target: < 10 s) | M* | 1 |" in page
    assert "## Derived priorities" in page
    assert "| **Total** | 0 | 2 | 0 | 0 | **2** |" in page


def _write_sources(tmp_path: Path, index: dict[str, Any]) -> list[str]:
    (tmp_path / "index.yaml").write_text(yaml.safe_dump(index), encoding="utf-8")
    (tmp_path / "spec.md").write_text(SPEC, encoding="utf-8")
    plan = {"steps": [{"phase": 1, "requirement_ids": ["EM-03"]}]}
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(plan), encoding="utf-8")
    return [
        "--index", str(tmp_path / "index.yaml"),
        "--spec", str(tmp_path / "spec.md"),
        "--plan", str(tmp_path / "plan.yaml"),
        "--out", str(tmp_path / "out.md"),
    ]  # fmt: skip


def test_main_writes_then_checks_the_page(tmp_path: Path) -> None:
    args = _write_sources(tmp_path, {"requirements": [_entry()]})
    assert br.main([*args, "--check"]) == 1  # page missing
    assert br.main(args) == 0
    assert "| EM-03 |" in (tmp_path / "out.md").read_text(encoding="utf-8")
    assert br.main([*args, "--check"]) == 0


def test_main_reports_an_inconsistent_index(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _write_sources(tmp_path, {"requirements": [_entry(priority="C")]})
    assert br.main(args) == 1
    assert "priority C but M" in capsys.readouterr().err
    assert not (tmp_path / "out.md").exists()


def test_main_reports_a_missing_file(tmp_path: Path) -> None:
    args = _write_sources(tmp_path, {"requirements": [_entry()]})
    (tmp_path / "spec.md").unlink()
    assert br.main(args) == 2


def test_real_index_is_not_mutated_by_parsing() -> None:
    before = copy.deepcopy(INDEX_DATA)
    br.parse_index(INDEX_DATA)
    assert before == INDEX_DATA
