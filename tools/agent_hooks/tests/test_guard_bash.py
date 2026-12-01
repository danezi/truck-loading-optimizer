"""Tests for tools/agent_hooks/guard_bash.py (plan step P0.18).

Acceptance criteria: the hook blocks ``rm -rf /``, ``git push --force`` to main and
``git reset --hard`` on main. Normal development commands must keep working.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guard_bash as guard


def on(branch: str | None) -> guard.BranchLookup:
    """Branch lookup that pretends ``branch`` is checked out."""
    return lambda _cwd: branch


def _payload(command: object, cwd: str | None = None) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf /",
        "rm -fr /*",
        "rm -r -f ~",
        "rm --recursive --force $HOME",
        "sudo rm -rf /",
        "cd /tmp && rm -rf /",
        "echo ok; rm -Rf ~/",
        "rm -rf C:/",
        "rm -rf --no-preserve-root /",
        "rm --no-preserve-root -r x",
    ],
)
def test_destructive_rm_is_blocked(command: str) -> None:
    assert guard.check_command(command, None, on("feat/x")) is not None


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin main",
        "git push -f origin main",
        "git push --force-with-lease origin main",
        "git push --force-with-lease=main:abc origin main",
        "git push origin +main",
        "git push -fu origin HEAD:main",
        "git push origin +HEAD:refs/heads/main",
        "git -C repo push --force origin main",
        "git push --force --all origin",
    ],
)
def test_force_push_to_main_is_blocked(command: str) -> None:
    assert guard.check_command(command, None, on("feat/x")) is not None


def test_force_push_without_ref_is_blocked_on_main_only() -> None:
    assert guard.check_command("git push --force", None, on("main")) is not None
    assert guard.check_command("git push --force", None, on("feat/x")) is None


def test_force_push_of_a_feature_branch_is_left_to_the_deny_rules() -> None:
    assert guard.check_command("git push --force origin feat/x", None, on("feat/x")) is None


@pytest.mark.parametrize(
    "command",
    ["git reset --hard", "git reset --hard origin/main", "git reset --hard HEAD~3"],
)
def test_reset_hard_on_main_is_blocked(command: str) -> None:
    assert guard.check_command(command, None, on("main")) is not None


def test_reset_hard_on_a_feature_branch_is_allowed() -> None:
    assert guard.check_command("git reset --hard HEAD~1", None, on("feat/x")) is None


def test_switching_to_main_in_the_same_command_counts() -> None:
    command = "git switch main && git reset --hard origin/main"
    assert guard.check_command(command, None, on("feat/x")) is not None


@pytest.mark.parametrize(
    "command",
    [
        "git commit --no-verify -m x",
        "git commit -nm x",
        "git push --no-verify origin feat/x",
        "git config user.email someone@example.com",
        "git config --global user.name Someone",
        "git branch -D main",
        "git push origin --delete main",
        "git push origin :main",
    ],
)
def test_policy_violations_are_blocked(command: str) -> None:
    assert guard.check_command(command, None, on("feat/x")) is not None


@pytest.mark.parametrize(
    "command",
    [
        "make check",
        "rm -rf build",
        "rm -rf apps/web/dist node_modules/.cache",
        "rm -f /tmp/x.log",
        "git push -u origin feat/x",
        "git push origin main",
        "git commit -m 'feat: add axle loads'",
        'git commit -m "it\'s fine"',
        "git reset --soft HEAD~1",
        "git config --get user.email",
        "git branch -d feat/old",
        "gh pr merge 12 --squash",
        "uv run pytest -q",
    ],
)
def test_normal_commands_are_allowed(command: str) -> None:
    assert guard.check_command(command, None, on("main")) is None


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "feat: x" -m "Blocks --no-verify; and rm -rf / in compound commands."',
        "git commit -m 'docs: explain git reset --hard | and && operators'",
        'git commit -m "first line\nsecond line mentions git push --force origin main"',
    ],
)
def test_dangerous_words_inside_quoted_text_are_not_commands(command: str) -> None:
    assert guard.check_command(command, None, on("main")) is None


def test_commands_on_separate_lines_are_checked() -> None:
    assert guard.check_command("make check\nrm -rf /", None, on("feat/x")) is not None


def test_heredoc_bodies_are_data_not_commands() -> None:
    command = "cat > notes.md <<'EOF'\nThe step's text says rm -rf / here.\nEOF\nmake docs"
    assert guard.check_command(command, None, on("main")) is None


def test_commands_after_a_heredoc_are_still_checked() -> None:
    command = "cat > a.txt <<EOF\nhello\nEOF\nrm -rf /"
    assert guard.check_command(command, None, on("feat/x")) is not None


def test_unbalanced_quotes_fall_back_to_a_whitespace_split() -> None:
    assert guard.check_command("echo it's && rm -rf /", None, on("feat/x")) is not None
    assert guard.check_command("echo it's fine", None, on("main")) is None


def test_main_blocks_with_exit_code_2_and_a_reason(capsys: pytest.CaptureFixture[str]) -> None:
    assert guard.main(_payload("rm -rf /"), on("main")) == 2
    assert "Blocked by the project command guard" in capsys.readouterr().err
    assert guard.main(_payload("make check"), on("main")) == 0


@pytest.mark.parametrize("stdin", ["not json", json.dumps({"tool_input": {"command": 3}}), "[]"])
def test_unreadable_input_fails_closed(stdin: str) -> None:
    assert guard.main(stdin, on("main")) == 2


def test_missing_command_is_allowed() -> None:
    assert guard.main(json.dumps({"tool_input": {}}), on("main")) == 0


def test_current_branch_reads_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = T\n\temail = t@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # Do not let git find a repository in a parent of the temporary folder.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path / "r")], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path / "r"), "commit", "-q", "--allow-empty", "-m", "x"], check=True
    )
    assert guard.current_branch(str(tmp_path / "r")) == "main"
    assert guard.current_branch(str(tmp_path)) is None
    assert guard.current_branch(str(tmp_path / "missing")) is None


def test_script_runs_as_a_hook(tmp_path: Path) -> None:
    script = Path(guard.__file__)
    blocked = subprocess.run(
        [sys.executable, str(script)], input=_payload("rm -rf /", str(tmp_path)),
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert blocked.returncode == 2
    allowed = subprocess.run(
        [sys.executable, str(script)], input=_payload("make check", str(tmp_path)),
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert allowed.returncode == 0
