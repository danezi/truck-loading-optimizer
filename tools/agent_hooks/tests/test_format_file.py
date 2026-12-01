"""Tests for tools/agent_hooks/format_file.py (plan step P0.18)."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import format_file as fmt

REPO = Path(__file__).resolve().parents[3]


class Recorder:
    """Runner that records commands and returns a fixed result."""

    def __init__(self, code: int = 0, output: str = "") -> None:
        self.calls: list[tuple[list[str], Path]] = []
        self.code, self.output = code, output

    def __call__(self, args: Sequence[str], cwd: Path) -> tuple[int, str]:
        self.calls.append((list(args), cwd))
        return self.code, self.output


def _project(tmp_path: Path, *, python: bool = True, web: bool = True) -> Path:
    if python:
        for name in (".venv/bin/ruff", ".venv/Scripts/ruff.exe"):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text("", encoding="utf-8")
    if web:
        for name in ("node_modules/.bin/prettier", "node_modules/.bin/prettier.cmd"):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text("", encoding="utf-8")
        for name in ("apps/web/node_modules/.bin/eslint", "apps/web/node_modules/.bin/eslint.cmd"):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text("", encoding="utf-8")
    return tmp_path


def _file(root: Path, relative: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x = 1\n", encoding="utf-8")
    return path


def _payload(path: Path | str) -> str:
    return json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(path)}})


def test_python_file_is_formatted_then_linted(tmp_path: Path) -> None:
    root = _project(tmp_path)
    runner = Recorder()
    assert fmt.main(_payload(_file(root, "packages/x/a.py")), root, runner) == 0
    assert [call[0][1:3] for call in runner.calls] == [
        ["format", str(root / "packages/x/a.py")],
        ["check", "--fix"],
    ]
    assert all(cwd == root for _, cwd in runner.calls)


def test_typescript_file_gets_prettier_and_eslint(tmp_path: Path) -> None:
    root = _project(tmp_path)
    runner = Recorder()
    assert fmt.main(_payload(_file(root, "apps/web/src/App.tsx")), root, runner) == 0
    tools = [Path(call[0][0]).stem for call in runner.calls]
    assert tools == ["prettier", "eslint"]
    assert all(cwd == root / "apps" / "web" for _, cwd in runner.calls)


def test_json_web_file_gets_prettier_only(tmp_path: Path) -> None:
    root = _project(tmp_path)
    runner = Recorder()
    assert fmt.main(_payload(_file(root, "apps/web/package.json")), root, runner) == 0
    assert [Path(call[0][0]).stem for call in runner.calls] == ["prettier"]


@pytest.mark.parametrize(
    "relative", ["docs/index.md", "apps/web/node_modules/x/a.ts", "Makefile", "apps/web/README.md"]
)
def test_other_files_are_ignored(tmp_path: Path, relative: str) -> None:
    root = _project(tmp_path)
    runner = Recorder()
    assert fmt.main(_payload(_file(root, relative)), root, runner) == 0
    assert runner.calls == []


def test_files_outside_the_project_are_ignored(tmp_path: Path) -> None:
    root = _project(tmp_path / "project")
    outside = _file(tmp_path, "elsewhere/a.py")
    runner = Recorder()
    assert fmt.main(_payload(outside), root, runner) == 0
    assert runner.calls == []


def test_remaining_problems_are_reported_to_the_agent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _project(tmp_path)
    runner = Recorder(code=1, output="F821 undefined name 'y'")
    assert fmt.main(_payload(_file(root, "tools/a.py")), root, runner) == 2
    assert "F821 undefined name" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("relative", "python", "web", "message"),
    [
        ("tools/a.py", False, True, "ruff not found"),
        ("apps/web/src/a.ts", True, False, "prettier not found"),
    ],
)
def test_missing_tools_are_reported_not_skipped(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    relative: str,
    python: bool,
    web: bool,
    message: str,
) -> None:
    root = _project(tmp_path, python=python, web=web)
    assert fmt.main(_payload(_file(root, relative)), root, Recorder()) == 2
    assert message in capsys.readouterr().err


def test_missing_eslint_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    for name in ("eslint", "eslint.cmd"):
        (root / "apps/web/node_modules/.bin" / name).unlink()
    assert fmt.main(_payload(_file(root, "apps/web/src/a.ts")), root, Recorder()) == 2
    assert "eslint not found" in capsys.readouterr().err


@pytest.mark.parametrize("stdin", ["not json", "[]", json.dumps({"tool_input": {}})])
def test_unusable_payload_is_ignored(tmp_path: Path, stdin: str) -> None:
    assert fmt.main(stdin, tmp_path, Recorder()) == 0


def test_deleted_file_is_ignored(tmp_path: Path) -> None:
    assert fmt.main(_payload(tmp_path / "gone.py"), tmp_path, Recorder()) == 0


def test_real_runner_formats_with_the_project_ruff(tmp_path: Path) -> None:
    ruff = fmt.find_tool(REPO, [".venv/bin/ruff", ".venv/Scripts/ruff.exe"])
    if ruff is None:
        pytest.skip("ruff is not installed in .venv")
    target = REPO / "tools" / "agent_hooks" / "tests" / "_scratch_format_target.py"
    target.write_text("x=( 1,\n 2 )\n", encoding="utf-8")
    try:
        assert fmt.main(_payload(target), REPO) == 0
        assert target.read_text(encoding="utf-8") == "x = (1, 2)\n"
    finally:
        target.unlink()


def test_runner_reports_a_missing_executable(tmp_path: Path) -> None:
    code, output = fmt.run([str(tmp_path / "no-such-tool")], tmp_path)
    assert code == 127
    assert output
