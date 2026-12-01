"""Tests for tools/release/release.py.

Each test uses a throw-away clone of a throw-away bare repository, isolated from the user's git
configuration. GitHub CLI calls are intercepted and recorded, so no test touches GitHub.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release as rel

ROOT = Path(__file__).resolve().parents[3]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


class FakeGitHub:
    """Runner that executes git and git-cliff for real and records ``gh`` calls."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[str]) -> str:
        if args[0] == "gh":
            self.calls.append(list(args))
            return "https://github.com/example/repo/fake/1"
        return rel.run(args)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("[user]\n\tname = Owner\n\temail = owner@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    work = tmp_path / "work"
    _git(tmp_path, "clone", "--quiet", str(remote), str(work))
    _git(work, "switch", "--quiet", "--create", "main")
    shutil.copy(ROOT / "cliff.toml", work / "cliff.toml")
    _git(work, "add", "cliff.toml")
    _git(work, "commit", "--quiet", "-m", "chore: bootstrap")
    _git(work, "commit", "--quiet", "--allow-empty", "-m", "feat: compute axle loads (#7)")
    _git(work, "commit", "--quiet", "--allow-empty", "-m", "fix: reject empty load lists")
    _git(work, "push", "--quiet", "--set-upstream", "origin", "main")
    monkeypatch.chdir(work)
    return work


# --- pure helpers -------------------------------------------------------------------------------


@pytest.mark.parametrize(("raw", "expected"), [("0.1.0", "0.1.0"), ("v1.20.3", "1.20.3")])
def test_parse_version_accepts_semver(raw: str, expected: str) -> None:
    assert rel.parse_version(raw) == expected


@pytest.mark.parametrize("raw", ["1.2", "1.2.3-rc1", "01.2.3", "latest", ""])
def test_parse_version_rejects_other_strings(raw: str) -> None:
    with pytest.raises(rel.ReleaseError, match="version must look like"):
        rel.parse_version(raw)


def test_changelog_section_returns_the_body_of_one_version() -> None:
    text = "# Changelog\n\n## [0.2.0] - x\n\n- two\n\n## [0.1.0] - y\n\n- one\n"
    assert rel.changelog_section(text, "0.2.0") == "- two\n"
    assert rel.changelog_section(text, "0.1.0") == "- one\n"


@pytest.mark.parametrize("text", ["# Changelog\n", "## [0.1.0] - y\n\n## [0.0.9] - z\n- a\n"])
def test_changelog_section_missing_or_empty_is_refused(text: str) -> None:
    with pytest.raises(rel.ReleaseError, match=r"no entry for 0\.1\.0"):
        rel.changelog_section(text, "0.1.0")


def test_normalise_markdown_strips_trailing_whitespace_and_blank_lines() -> None:
    assert rel.normalise_markdown("# T  \n\n- a \n\n\n") == "# T\n\n- a\n"


# --- preconditions ------------------------------------------------------------------------------


def test_refuses_outside_main(repo: Path) -> None:
    _git(repo, "switch", "--quiet", "--create", "feature")
    with pytest.raises(rel.ReleaseError, match="from main"):
        rel.publish("0.1.0", FakeGitHub())


def test_refuses_a_dirty_tree(repo: Path) -> None:
    (repo / "untracked.txt").write_text("x", encoding="utf-8")
    with pytest.raises(rel.ReleaseError, match="not clean"):
        rel.prepare("0.1.0", FakeGitHub())


def test_refuses_when_main_is_not_pushed(repo: Path) -> None:
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "feat: local only")
    with pytest.raises(rel.ReleaseError, match="differs from origin/main"):
        rel.prepare("0.1.0", FakeGitHub())


def test_refuses_an_existing_local_tag(repo: Path) -> None:
    _git(repo, "tag", "v0.1.0")
    with pytest.raises(rel.ReleaseError, match="already exists locally"):
        rel.prepare("0.1.0", FakeGitHub())


def test_refuses_an_existing_remote_tag(repo: Path) -> None:
    _git(repo, "tag", "v0.1.0")
    _git(repo, "push", "--quiet", "origin", "v0.1.0")
    _git(repo, "tag", "--delete", "v0.1.0")
    with pytest.raises(rel.ReleaseError, match="already exists on origin"):
        rel.prepare("0.1.0", FakeGitHub())


def test_publish_refuses_without_changelog_entry(repo: Path) -> None:
    (repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    _git(repo, "add", "CHANGELOG.md")
    _git(repo, "commit", "--quiet", "-m", "docs: add changelog")
    _git(repo, "push", "--quiet")
    gh = FakeGitHub()
    with pytest.raises(rel.ReleaseError, match=r"no entry for 0\.1\.0"):
        rel.publish("0.1.0", gh)
    assert _git(repo, "tag", "--list") == ""
    assert gh.calls == []


def test_main_reports_a_refusal_with_exit_code_1(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(repo, "switch", "--quiet", "--create", "feature")
    assert rel.main(["publish", "0.1.0"]) == 1
    assert "Release refused" in capsys.readouterr().err


def test_main_rejects_an_invalid_version(repo: Path) -> None:
    assert rel.main(["dry-run", "one"]) == 1


# --- the three commands -------------------------------------------------------------------------


def test_dry_run_builds_the_changelog_from_conventional_commits(repo: Path) -> None:
    status_before = _git(repo, "status", "--porcelain")
    text = rel.dry_run("0.1.0", FakeGitHub())
    assert "## [0.1.0]" in text
    assert "### Features" in text
    assert "Compute axle loads ([#7](https://github.com/" in text
    assert "### Bug fixes" in text
    assert _git(repo, "status", "--porcelain") == status_before


def test_prepare_commits_the_changelog_on_a_release_branch(repo: Path) -> None:
    gh = FakeGitHub()
    url = rel.prepare("0.1.0", gh)
    assert url.startswith("https://")
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "chore/release-v0.1.0"
    assert _git(repo, "log", "-1", "--format=%s") == "chore(release): prepare v0.1.0"
    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [0.1.0]" in changelog
    assert changelog.endswith("\n")
    assert not changelog.endswith("\n\n")
    assert _git(repo, "ls-remote", "--heads", "origin", "chore/release-v0.1.0")
    assert gh.calls[0][:3] == ["gh", "pr", "create"]


def test_publish_tags_main_and_creates_the_release(repo: Path) -> None:
    rel.prepare("0.1.0", FakeGitHub())
    # Simulate the merged release pull request.
    _git(repo, "switch", "--quiet", "main")
    _git(repo, "merge", "--quiet", "--ff-only", "chore/release-v0.1.0")
    _git(repo, "push", "--quiet", "origin", "main")
    gh = FakeGitHub()
    rel.publish("0.1.0", gh)
    assert _git(repo, "cat-file", "-t", "v0.1.0") == "tag"  # annotated
    assert _git(repo, "ls-remote", "--tags", "origin", "refs/tags/v0.1.0")
    create = gh.calls[0]
    assert create[:4] == ["gh", "release", "create", "v0.1.0"]
    assert "--verify-tag" in create
    assert os.environ["GIT_CONFIG_NOSYSTEM"] == "1"
