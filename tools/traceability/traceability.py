"""Requirement traceability: which tests cover which requirement (plan step P0.16, QL-01).

The tool scans the test files of the repository for requirement markers, generates
``docs/traceability.md`` and fails when a must-have requirement that is due has no test.

Markers:
    Python      ``@pytest.mark.req("EM-03", "RE-01")`` on a test function or class, or
                ``pytestmark = pytest.mark.req("EM-03")`` for a whole module. Files are parsed
                with ``ast``, so IDs inside strings or comments are not counted.
    TypeScript  ``describe("[EM-03] ...")``, ``it("[EM-03, RE-01] ...")`` or ``test(...)``
                (also ``.each``, ``.skip`` and similar modifiers) in ``*.test.ts(x)`` and
                ``*.spec.ts(x)`` files.

When is a requirement due? Requirements come from ``docs/requirements/requirements.yaml``,
plan steps from ``docs/plan/plan.yaml``. The *current phase* is the lowest phase that still has
a step that is not done. A must-have (M) requirement is due when

- a done step of phase 1 or later references it (the step claims to deliver it), or
- its phase is lower than the current phase (its phase is finished).

At the gate of a phase every other step of the phase is done, so every must-have requirement of
the phase is due: CI fails if any of them has no test. Requiring all of them from the first day
of a phase would keep CI red for the whole phase.

Errors (exit code 1): a marker names an unknown requirement ID, or a due M requirement has no
test, or (with ``--check``) ``docs/traceability.md`` is out of date.

Usage:
    make traceability          # write docs/traceability.md
    make trace-check           # check only (what CI runs)

Exit codes: 0 ok, 1 traceability error or outdated page, 2 usage or I/O error.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeGuard

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INDEX = REPO_ROOT / "docs" / "requirements" / "requirements.yaml"
DEFAULT_PLAN = REPO_ROOT / "docs" / "plan" / "plan.yaml"
DEFAULT_OUT = REPO_ROOT / "docs" / "traceability.md"
# Folders that contain tests; fixtures of this tool and dependencies are never scanned.
SCAN_ROOTS = ("packages", "services", "apps", "tools", "tests")
EXCLUDED_PARTS = frozenset({"node_modules", ".venv", "fixtures", "dist", "build", "__pycache__"})

ID_PATTERN = re.compile(r"^[A-Z]{2}-\d{2}$")
_TS_TEST_FILE = re.compile(r"\.(test|spec)\.tsx?$")
# A title starts with one or more bracketed lists: "[EM-03] ..." , "[EM-03, EM-04] ..." or
# "[EM-03] [EM-04] ..."; every ID of every bracket counts.
_TS_MARKER = re.compile(
    r"\b(?:describe|it|test)(?:\.\w+)*(?:\([^()]*\))?\(\s*[`'\"]"
    r"((?:\[\s*[A-Z]{2}-\d{2}(?:\s*,\s*[A-Z]{2}-\d{2})*\s*\]\s*)+)"
)
_TS_ID = re.compile(r"[A-Z]{2}-\d{2}")


class TraceabilityError(Exception):
    """The sources cannot be read or are malformed."""


@dataclass(frozen=True, order=True)
class Marker:
    """One requirement ID found on one test.

    Attributes:
        requirement: Requirement ID, e.g. ``EM-03``.
        path: Test file, relative to the repository root, with forward slashes.
        line: Line of the marker.
        test: Name of the test function, class or suite (``<module>`` for module markers).
    """

    requirement: str
    path: str
    line: int
    test: str


@dataclass(frozen=True)
class Requirement:
    """The fields of a requirements index entry that traceability needs."""

    id: str
    title: str
    priority: str
    phase: int


@dataclass
class Report:
    """Result of a traceability analysis.

    Attributes:
        current_phase: Lowest phase that still has an unfinished step.
        coverage: Markers per requirement ID (every requirement of the index has an entry).
        due: IDs of the M requirements that must have a test now.
        unknown: Markers whose requirement ID is not in the index.
    """

    current_phase: int
    coverage: dict[str, list[Marker]]
    due: set[str]
    unknown: list[Marker] = field(default_factory=list)

    @property
    def missing(self) -> list[str]:
        """Due M requirements without any test, sorted."""
        return sorted(rid for rid in self.due if not self.coverage.get(rid))

    @property
    def errors(self) -> list[str]:
        """Human-readable errors; empty when the gate passes."""
        messages = [
            f"{m.path}:{m.line}: unknown requirement ID {m.requirement} in {m.test}"
            for m in self.unknown
        ]
        messages += [f"{rid}: must-have requirement is due but has no test" for rid in self.missing]
        return messages


# --- scanning -----------------------------------------------------------------------------------


def _is_req_marker(node: ast.expr) -> TypeGuard[ast.Call]:
    """True for ``pytest.mark.req(...)`` and ``mark.req(...)`` (``from pytest import mark``)."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    owner = node.func.value
    is_mark = (isinstance(owner, ast.Attribute) and owner.attr == "mark") or (
        isinstance(owner, ast.Name) and owner.id == "mark"
    )
    return node.func.attr == "req" and is_mark


def _marker_ids(call: ast.Call) -> list[str]:
    return [
        arg.value
        for arg in call.args
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
    ]


def _marker_calls(node: ast.expr) -> Iterator[ast.Call]:
    """Yield the req marker calls of a decorator or of a ``pytestmark`` value (list or single)."""
    items = node.elts if isinstance(node, (ast.List, ast.Tuple)) else [node]
    for item in items:
        if _is_req_marker(item):
            yield item


def scan_python(source: str, path: str) -> list[Marker]:
    """Return the requirement markers of a Python test file.

    Raises:
        TraceabilityError: If the file is not valid Python.
    """
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise TraceabilityError(f"{path}: cannot parse ({exc.msg})") from exc
    markers: list[Marker] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                for call in _marker_calls(decorator):
                    markers += [
                        Marker(rid, path, call.lineno, node.name) for rid in _marker_ids(call)
                    ]
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "pytestmark"
            for target in statement.targets
        ):
            for call in _marker_calls(statement.value):
                markers += [Marker(rid, path, call.lineno, "<module>") for rid in _marker_ids(call)]
    return markers


def scan_typescript(source: str, path: str) -> list[Marker]:
    """Return the requirement markers of a TypeScript test file (``[XX-NN]`` title prefixes)."""
    markers: list[Marker] = []
    for match in _TS_MARKER.finditer(source):
        line = source.count("\n", 0, match.start()) + 1
        title_start = match.end()
        title_end = min(
            (i for i in (source.find(q, title_start) for q in "\"'`") if i != -1),
            default=title_start,
        )
        name = source[title_start:title_end].strip() or "<suite>"
        markers += [Marker(rid, path, line, name) for rid in _TS_ID.findall(match.group(1))]
    return markers


def find_test_files(root: Path, scan_roots: Iterable[str] = SCAN_ROOTS) -> list[Path]:
    """List the Python and TypeScript test files under the scan roots, sorted."""
    found: list[Path] = []
    for name in scan_roots:
        base = root / name
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or EXCLUDED_PARTS & set(path.relative_to(root).parts):
                continue
            python_test = path.suffix == ".py" and (
                path.name.startswith("test_") or path.name.endswith("_test.py")
            )
            if python_test or _TS_TEST_FILE.search(path.name):
                found.append(path)
    return sorted(found)


def scan(root: Path, files: Iterable[Path]) -> list[Marker]:
    """Collect the markers of all given test files, sorted for deterministic output."""
    markers: list[Marker] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        markers += (
            scan_python(source, relative)
            if path.suffix == ".py"
            else scan_typescript(source, relative)
        )
    return sorted(markers)


# --- analysis -----------------------------------------------------------------------------------


def load_requirements(data: Any) -> list[Requirement]:
    """Read the requirements index (validated by tools/requirements, re-checked lightly here).

    Raises:
        TraceabilityError: If an entry lacks a field the analysis needs.
    """
    try:
        return [
            Requirement(str(e["id"]), str(e["title"]), str(e["priority"]), int(e["phase"]))
            for e in data["requirements"]
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise TraceabilityError(f"malformed requirements index: {exc!r}") from exc


def current_phase(plan: Any) -> int:
    """Return the lowest phase that still has a step that is not done (or the last phase)."""
    steps = plan["steps"]
    open_phases = [int(s["phase"]) for s in steps if s["status"] != "done"]
    return min(open_phases) if open_phases else max(int(s["phase"]) for s in steps)


def due_requirements(requirements: Iterable[Requirement], plan: Any) -> set[str]:
    """Return the IDs of the M requirements that must have a test now (see module docstring)."""
    phase_now = current_phase(plan)
    delivered = {
        rid
        for step in plan["steps"]
        if step["status"] == "done" and int(step["phase"]) >= 1
        for rid in step.get("requirement_ids") or []
    }
    return {
        req.id
        for req in requirements
        if req.priority == "M" and (req.id in delivered or req.phase < phase_now)
    }


def analyse(requirements: Sequence[Requirement], plan: Any, markers: Iterable[Marker]) -> Report:
    """Map markers to requirements and decide which due requirements lack a test."""
    known = {req.id for req in requirements}
    coverage: dict[str, list[Marker]] = {req.id: [] for req in requirements}
    unknown: list[Marker] = []
    for marker in markers:
        if marker.requirement in known:
            coverage[marker.requirement].append(marker)
        else:
            unknown.append(marker)
    return Report(current_phase(plan), coverage, due_requirements(requirements, plan), unknown)


# --- rendering ----------------------------------------------------------------------------------


def _tests_cell(markers: Sequence[Marker]) -> str:
    unique = sorted({(m.path, m.test) for m in markers})
    return "<br>".join(f"`{path}` {test}" for path, test in unique) or "-"


def render_markdown(requirements: Sequence[Requirement], report: Report) -> str:
    """Render the traceability matrix as ``docs/traceability.md``."""
    covered = [req for req in requirements if report.coverage[req.id]]
    must = [req for req in requirements if req.priority == "M"]
    must_covered = [req for req in must if report.coverage[req.id]]
    lines = [
        "# Traceability",
        "",
        "<!-- Generated by tools/traceability/traceability.py.",
        "     Do not edit; run `make traceability`. -->",
        "",
        "Which tests cover which requirement of the [requirements index](requirements.md). Tests",
        'carry the requirement ID: `@pytest.mark.req("EM-03")` in Python,',
        '`describe("[EM-03] ...")` in TypeScript. A must-have (M) requirement is **due** when a',
        "finished plan step delivers it or when its phase is over; CI fails when a due requirement",
        "has no test. See [testing](testing.md#requirement-traceability).",
        "",
        "## Summary",
        "",
        "| | Value |",
        "| --- | ---: |",
        f"| Current phase | {report.current_phase} |",
        f"| Requirements with at least one test | {len(covered)} of {len(requirements)} |",
        f"| Must-have requirements with a test | {len(must_covered)} of {len(must)} |",
        f"| Must-have requirements due now | {len(report.due)} |",
        f"| Due requirements without a test | {len(report.missing)} |",
        "",
        "## Matrix",
        "",
        "| ID | Requirement | Priority | Phase | Due | Tests |",
        "| --- | --- | :---: | :---: | :---: | --- |",
    ]
    for req in requirements:
        due = "yes" if req.id in report.due else ""
        title = req.title.replace("|", "\\|")
        lines.append(
            f"| {req.id} | {title} | {req.priority} | {req.phase} | {due} | "
            f"{_tests_cell(report.coverage[req.id])} |"
        )
    return "\n".join(lines) + "\n"


# --- command line -------------------------------------------------------------------------------


def _load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def run(root: Path, index: Path, plan_path: Path) -> tuple[list[Requirement], Report]:
    """Scan ``root`` and analyse it against the index and the plan.

    Raises:
        TraceabilityError: If a source is malformed.
    """
    requirements = load_requirements(_load_yaml(index))
    report = analyse(requirements, _load_yaml(plan_path), scan(root, find_test_files(root)))
    return requirements, report


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point used by ``make traceability`` and ``make trace-check``."""
    parser = argparse.ArgumentParser(description="Requirement traceability (see docstring).")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true", help="write nothing; fail if outdated")
    args = parser.parse_args(argv)
    try:
        requirements, report = run(args.root, args.index, args.plan)
    except TraceabilityError as exc:
        print(f"Traceability: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"I/O error: {exc}", file=sys.stderr)
        return 2
    page = render_markdown(requirements, report)
    status = 0
    for message in report.errors:
        print(f"Traceability: {message}", file=sys.stderr)
        status = 1
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if current != page:
            print(f"{args.out} is out of date; run `make traceability`.", file=sys.stderr)
            status = 1
    else:
        args.out.write_text(page, encoding="utf-8", newline="\n")
        print(f"Wrote {args.out}.")
    covered = sum(1 for markers in report.coverage.values() if markers)
    print(
        f"Phase {report.current_phase}: {covered} requirements with tests, "
        f"{len(report.due)} due, {len(report.missing)} due without test."
    )
    return status


if __name__ == "__main__":
    sys.exit(main())
