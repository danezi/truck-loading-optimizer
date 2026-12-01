"""Post-edit hook: format and lint a file right after the coding agent edited it.

Registered in ``.claude/settings.json`` as a ``PostToolUse`` hook for ``Edit``, ``Write`` and
``MultiEdit`` (plan step P0.18). It applies the same tools as ``make format`` to the one file
that changed, so style never drifts between edits:

- Python files: ``ruff format`` then ``ruff check --fix`` from the project's virtual environment;
- web files under ``apps/web`` (ts, tsx, js, json, css, html): ``prettier --write``, and for
  TypeScript also ``eslint --fix``.

Lint problems that cannot be fixed automatically are printed on stderr with exit code 2, which
reports them back to the agent so it fixes them; nothing is blocked. Missing tools (``make
setup`` not run yet) are reported the same way instead of being skipped silently.

Exit codes: 0 clean, 2 remaining problems or missing tool (fed back to the agent).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REPORT = 2
OK = 0
WEB_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".json", ".css", ".html"}
LINTED_WEB_SUFFIXES = {".ts", ".tsx"}

Runner = Callable[[Sequence[str], Path], tuple[int, str]]


def run(args: Sequence[str], cwd: Path) -> tuple[int, str]:
    """Run a tool without a shell and return its exit code and combined output."""
    try:
        result = subprocess.run(
            list(args), cwd=cwd, capture_output=True, text=True, timeout=110, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)
    return result.returncode, (result.stdout + result.stderr).strip()


def find_tool(root: Path, candidates: Sequence[str]) -> Path | None:
    """Return the first existing executable among ``candidates`` (relative to ``root``)."""
    for candidate in candidates:
        path = root / candidate
        if path.is_file():
            return path
    return None


def python_commands(root: Path, file: Path) -> list[list[str]] | str:
    """Commands for a Python file, or an explanation when ruff is not installed."""
    ruff = find_tool(root, [".venv/bin/ruff", ".venv/Scripts/ruff.exe"])
    if ruff is None:
        return "ruff not found in .venv; run `make setup`"
    return [[str(ruff), "format", str(file)], [str(ruff), "check", "--fix", str(file)]]


def web_commands(root: Path, file: Path) -> list[list[str]] | str:
    """Commands for a web file, or an explanation when the node tools are not installed."""
    windows = os.name == "nt"
    prettier = find_tool(
        root, ["node_modules/.bin/prettier.cmd" if windows else "node_modules/.bin/prettier"]
    )
    if prettier is None:
        return "prettier not found in node_modules; run `make setup`"
    commands = [[str(prettier), "--write", "--ignore-unknown", str(file)]]
    if file.suffix in LINTED_WEB_SUFFIXES:
        eslint = find_tool(
            root,
            [
                "apps/web/node_modules/.bin/eslint.cmd"
                if windows
                else "apps/web/node_modules/.bin/eslint"
            ],
        )
        if eslint is None:
            return "eslint not found in apps/web/node_modules; run `make setup`"
        commands.append([str(eslint), "--fix", str(file)])
    return commands


def commands_for(root: Path, file: Path) -> list[list[str]] | str | None:
    """Return the commands for ``file``, an explanation if a tool is missing, or ``None``."""
    try:
        relative = file.resolve().relative_to(root.resolve())
    except ValueError:
        return None  # outside the project: not ours to format
    if file.suffix == ".py":
        return python_commands(root, file)
    if relative.parts[:2] == ("apps", "web") and file.suffix in WEB_SUFFIXES:
        return None if "node_modules" in relative.parts else web_commands(root, file)
    return None


def main(stdin_text: str, root: Path, runner: Runner = run) -> int:
    """Format and lint the edited file named in the hook payload."""
    try:
        payload = json.loads(stdin_text)
        file_path = (payload.get("tool_input") or {}).get("file_path")
    except (ValueError, AttributeError):
        return OK  # nothing to format; the edit itself already happened
    if not isinstance(file_path, str) or not Path(file_path).is_file():
        return OK
    file = Path(file_path)
    planned = commands_for(root, file)
    if planned is None:
        return OK
    if isinstance(planned, str):
        print(f"Format hook: {planned}.", file=sys.stderr)
        return REPORT
    cwd = root / "apps" / "web" if file.suffix in WEB_SUFFIXES and file.suffix != ".py" else root
    problems = []
    for command in planned:
        code, output = runner(command, cwd)
        if code != 0:
            problems.append(f"$ {Path(command[0]).name} {' '.join(command[1:])}\n{output}")
    if problems:
        print("Format hook: please fix these problems:\n" + "\n\n".join(problems), file=sys.stderr)
        return REPORT
    return OK


if __name__ == "__main__":
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    sys.exit(main(sys.stdin.read(), project))
