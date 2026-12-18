"""Tests for tools/traceability/traceability.py (plan step P0.16, QL-01).

Acceptance criteria covered here:

- the tool finds markers in Python and TypeScript test files (fixtures built in ``tmp_path``);
- CI fails when a due must-have requirement has no test (fixture plan with a finished step);
- unknown requirement IDs in markers are reported as errors.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import traceability as tr

PY_TEST = """\
import pytest
from pytest import mark

pytestmark = [pytest.mark.req("EM-03"), pytest.mark.slow]


@pytest.mark.req("RE-01", "RE-02")
def test_axle_loads():
    # @pytest.mark.req("XX-99") in a comment is not a marker
    text = '@pytest.mark.req("YY-98")'


@mark.req("EM-01")
class TestBoxes:
    async def test_inner(self):
        pass


@pytest.mark.parametrize("x", [1])
def test_without_marker(x):
    pass
"""

TS_TEST = """\
import { describe, it, expect } from "vitest";

describe("[EM-03] load propagation", () => {
  it("[RE-01, RE-02] axle loads stay below limits", () => {
    expect(1).toBe(1);
  });
  it.each([1, 2])("[CA-06] reason %i", () => {});
  test("no marker here", () => {});
  it(`[AD-01] template literal title`, () => {});
  it("[RE-02] [CA-06, EM-03] several brackets", () => {});
});
"""

INDEX = {
    "requirements": [
        {"id": "EM-01", "title": "Box strength data", "priority": "M", "phase": 1},
        {"id": "EM-03", "title": "Load propagation", "priority": "M", "phase": 1},
        {"id": "RE-01", "title": "Axle loads", "priority": "M", "phase": 1},
        {"id": "RE-02", "title": "Centre | of gravity", "priority": "M", "phase": 1},
        {"id": "CA-06", "title": "Unplaced reasons", "priority": "M", "phase": 1},
        {"id": "AD-01", "title": "ADR matrix", "priority": "M", "phase": 1},
        {"id": "FL-01", "title": "Vehicle records", "priority": "M", "phase": 1},
        {"id": "FL-09", "title": "Availability", "priority": "C", "phase": 2},
        {"id": "SE-01", "title": "TLS", "priority": "M", "phase": 2},
    ]
}


def _plan(*steps: tuple[str, int, str, list[str]]) -> dict[str, Any]:
    return {
        "steps": [
            {"id": sid, "phase": phase, "status": status, "requirement_ids": reqs}
            for sid, phase, status, reqs in steps
        ]
    }


PLAN_PHASE_0 = _plan(
    ("P0.01", 0, "done", ["FL-01"]),
    ("P0.02", 0, "in_progress", []),
    ("P1.01", 1, "todo", ["FL-01"]),
)


def _repo(tmp_path: Path, plan: dict[str, Any], extra: dict[str, str] | None = None) -> Path:
    files = {
        "packages/engine/tests/test_physics.py": PY_TEST,
        "apps/web/src/physics.test.ts": TS_TEST,
        "apps/web/src/physics.ts": 'describe("[FL-01] not a test file")',
        "apps/web/node_modules/lib/x.test.ts": 'describe("[ZZ-01] dependency")',
        "tools/traceability/tests/fixtures/test_fixture.py": (
            '@pytest.mark.req("ZZ-02")\ndef test_x(): ...'
        ),
        "docs/requirements/requirements.yaml": yaml.safe_dump(INDEX),
        "docs/plan/plan.yaml": yaml.safe_dump(plan),
    }
    files.update(extra or {})
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return tmp_path


def _args(root: Path, *extra: str) -> list[str]:
    return [
        "--root", str(root),
        "--index", str(root / "docs/requirements/requirements.yaml"),
        "--plan", str(root / "docs/plan/plan.yaml"),
        "--out", str(root / "docs/traceability.md"),
        *extra,
    ]  # fmt: skip


# --- scanning -----------------------------------------------------------------------------------


def test_python_markers_on_functions_classes_and_modules() -> None:
    markers = tr.scan_python(PY_TEST, "t.py")
    found = {(m.requirement, m.test) for m in markers}
    assert found == {
        ("EM-03", "<module>"),
        ("RE-01", "test_axle_loads"),
        ("RE-02", "test_axle_loads"),
        ("EM-01", "TestBoxes"),
    }


def test_python_ids_in_strings_and_comments_are_ignored() -> None:
    ids = {m.requirement for m in tr.scan_python(PY_TEST, "t.py")}
    assert "XX-99" not in ids
    assert "YY-98" not in ids


def test_python_single_module_marker() -> None:
    markers = tr.scan_python('import pytest\npytestmark = pytest.mark.req("FL-01")\n', "t.py")
    assert markers == [tr.Marker("FL-01", "t.py", 2, "<module>")]


def test_python_syntax_error_is_reported() -> None:
    with pytest.raises(tr.TraceabilityError, match="cannot parse"):
        tr.scan_python("def broken(:\n", "bad.py")


def test_typescript_markers_in_describe_it_and_test() -> None:
    markers = tr.scan_typescript(TS_TEST, "a.test.ts")
    found = {(m.requirement, m.line) for m in markers}
    assert found == {
        ("EM-03", 3),
        ("RE-01", 4),
        ("RE-02", 4),
        ("CA-06", 7),
        ("AD-01", 9),
        ("RE-02", 10),
        ("CA-06", 10),
        ("EM-03", 10),
    }
    suite = next(m for m in markers if m.requirement == "EM-03")
    assert suite.test == "load propagation"


def test_only_test_files_outside_dependencies_and_fixtures_are_scanned(tmp_path: Path) -> None:
    root = _repo(tmp_path, PLAN_PHASE_0)
    files = [p.relative_to(root).as_posix() for p in tr.find_test_files(root)]
    assert files == ["apps/web/src/physics.test.ts", "packages/engine/tests/test_physics.py"]


# --- due requirements and the gate --------------------------------------------------------------


def test_current_phase_is_the_lowest_phase_with_open_steps() -> None:
    assert tr.current_phase(PLAN_PHASE_0) == 0
    assert tr.current_phase(_plan(("P0.01", 0, "done", []), ("P1.01", 1, "todo", []))) == 1
    assert tr.current_phase(_plan(("P0.01", 0, "done", []), ("P1.01", 1, "done", []))) == 1


def test_nothing_is_due_at_the_start_of_a_phase() -> None:
    reqs = tr.load_requirements(INDEX)
    plan = _plan(("P0.01", 0, "done", ["FL-01"]), ("P1.01", 1, "todo", ["FL-01"]))
    assert tr.due_requirements(reqs, plan) == set()


def test_a_finished_step_makes_its_must_requirements_due() -> None:
    reqs = tr.load_requirements(INDEX)
    plan = _plan(("P1.01", 1, "done", ["FL-01", "FL-09"]), ("P1.02", 1, "todo", ["EM-03"]))
    assert tr.due_requirements(reqs, plan) == {"FL-01"}  # FL-09 is a could


def test_requirements_of_a_finished_phase_are_due() -> None:
    reqs = tr.load_requirements(INDEX)
    plan = _plan(("P1.01", 1, "done", []), ("P2.01", 2, "todo", ["SE-01"]))
    due = tr.due_requirements(reqs, plan)
    assert {"EM-01", "FL-01", "AD-01"} <= due
    assert "SE-01" not in due


def test_gate_fails_for_a_due_requirement_without_test(tmp_path: Path) -> None:
    plan = _plan(("P1.01", 1, "done", ["FL-01", "EM-03"]), ("P1.02", 1, "todo", []))
    root = _repo(tmp_path, plan)
    _, report = tr.run(
        root, root / "docs/requirements/requirements.yaml", root / "docs/plan/plan.yaml"
    )
    assert report.missing == ["FL-01"]  # EM-03 has tests
    assert tr.main(_args(root)) == 1


def test_gate_passes_when_due_requirements_have_tests(tmp_path: Path) -> None:
    plan = _plan(("P1.01", 1, "done", ["EM-03", "RE-01"]), ("P1.02", 1, "todo", ["FL-01"]))
    root = _repo(tmp_path, plan)
    assert tr.main(_args(root)) == 0
    assert tr.main(_args(root, "--check")) == 0


def test_unknown_ids_in_markers_are_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    extra = {"services/api/tests/test_api.py": '@pytest.mark.req("QQ-42")\ndef test_x(): ...\n'}
    root = _repo(tmp_path, PLAN_PHASE_0, extra)
    assert tr.main(_args(root)) == 1
    err = capsys.readouterr().err
    assert "services/api/tests/test_api.py:1: unknown requirement ID QQ-42 in test_x" in err


# --- report and command line --------------------------------------------------------------------


def test_matrix_lists_every_requirement_with_its_tests(tmp_path: Path) -> None:
    plan = _plan(("P1.01", 1, "done", ["EM-03"]), ("P1.02", 1, "todo", []))
    root = _repo(tmp_path, plan)
    assert tr.main(_args(root)) == 0
    page = (root / "docs/traceability.md").read_text(encoding="utf-8")
    assert "| Current phase | 1 |" in page
    assert "| EM-03 | Load propagation | M | 1 | yes | " in page
    assert "`apps/web/src/physics.test.ts` load propagation<br>" in page
    assert "`packages/engine/tests/test_physics.py` <module>" in page
    assert "| FL-01 | Vehicle records | M | 1 |  | - |" in page
    assert "Centre \\| of gravity" in page


def test_check_fails_when_the_page_is_out_of_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path, PLAN_PHASE_0)
    assert tr.main(_args(root, "--check")) == 1
    assert "out of date" in capsys.readouterr().err
    assert tr.main(_args(root)) == 0
    assert tr.main(_args(root, "--check")) == 0


def test_output_is_deterministic(tmp_path: Path) -> None:
    root = _repo(tmp_path, PLAN_PHASE_0)
    tr.main(_args(root))
    first = (root / "docs/traceability.md").read_bytes()
    tr.main(_args(root))
    assert (root / "docs/traceability.md").read_bytes() == first


def test_malformed_index_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path, PLAN_PHASE_0)
    (root / "docs/requirements/requirements.yaml").write_text("requirements: [{id: X}]\n")
    assert tr.main(_args(root)) == 1


def test_missing_file_is_an_io_error(tmp_path: Path) -> None:
    root = _repo(tmp_path, PLAN_PHASE_0)
    (root / "docs/plan/plan.yaml").unlink()
    assert tr.main(_args(root)) == 2


def test_the_repository_itself_passes_the_gate() -> None:
    _, report = tr.run(tr.REPO_ROOT, tr.DEFAULT_INDEX, tr.DEFAULT_PLAN)
    assert report.errors == []


def test_committed_page_is_up_to_date() -> None:
    requirements, report = tr.run(tr.REPO_ROOT, tr.DEFAULT_INDEX, tr.DEFAULT_PLAN)
    expected = tr.render_markdown(requirements, report)
    assert tr.DEFAULT_OUT.read_text(encoding="utf-8") == expected, "run `make traceability`"
