"""Tests for the CI authorship check (CLAUDE.md section 6.0).

Each test builds a throw-away git repository with commits made under chosen identities, then
runs the check on the commit range, exactly as CI does.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_authorship as ca

OWNER = "12345678+owner@users.noreply.github.com"
GITHUB = "noreply@github.com"


class Repo:
    """A temporary git repository isolated from the user's and the system's git config."""

    def __init__(self, path: Path) -> None:
        self.path = path
        empty_config = path.parent / "empty.gitconfig"
        empty_config.write_text("", encoding="utf-8")
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(empty_config),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")
        config = {"allowed_emails": [OWNER], "allowed_committer_emails": [GITHUB]}
        (path / ".github").mkdir()
        (path / ".github" / "authorship.json").write_text(json.dumps(config), encoding="utf-8")
        self.commit("chore: base", OWNER)
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args: str, env: dict[str, str] | None = None) -> str:
        """Run git in the repository and return its stripped stdout."""
        result = subprocess.run(
            ["git", *args],
            cwd=self.path,
            env=env or self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def commit(self, message: str, author: str, committer: str | None = None) -> None:
        """Create an empty commit with the given author and committer emails."""
        env = {
            **self.env,
            "GIT_AUTHOR_NAME": "A",
            "GIT_AUTHOR_EMAIL": author,
            "GIT_COMMITTER_NAME": "C",
            "GIT_COMMITTER_EMAIL": committer or author,
        }
        self.git("commit", "-q", "--allow-empty", "-m", message, env=env)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    work = tmp_path / "repo"
    work.mkdir()
    created = Repo(work)
    # The check reads .github/authorship.json and runs git relative to the working directory.
    monkeypatch.chdir(work)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", created.env["GIT_CONFIG_GLOBAL"])
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return created


def _check(repo: Repo) -> int:
    return ca.main(["check_authorship.py", repo.base, "HEAD"])


def test_owner_commits_pass(repo: Repo) -> None:
    repo.commit("feat: one", OWNER)
    repo.commit("fix: two", OWNER.upper())  # emails compare case-insensitively
    assert _check(repo) == 0


def test_github_squash_merge_committer_is_allowed(repo: Repo) -> None:
    repo.commit("feat: merged (#1)", OWNER, committer=GITHUB)
    assert _check(repo) == 0


def test_foreign_author_fails(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: one", "someone@example.com")
    assert _check(repo) == 1
    assert "author email 'someone@example.com' is not allowed" in capsys.readouterr().err


def test_github_noreply_is_not_an_allowed_author(repo: Repo) -> None:
    repo.commit("feat: one", GITHUB)
    assert _check(repo) == 1


def test_foreign_committer_fails(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: one", OWNER, committer="bot@example.com")
    assert _check(repo) == 1
    assert "committer email" in capsys.readouterr().err


def test_ai_trailer_fails(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: one\n\nCo-authored-by: Bot <bot@example.com>", OWNER)
    assert _check(repo) == 1
    assert "Co-authored-by trailer" in capsys.readouterr().err


def test_only_the_given_range_is_checked(repo: Repo) -> None:
    repo.commit("feat: old", "someone@example.com")
    new_base = repo.git("rev-parse", "HEAD")
    repo.commit("feat: new", OWNER)
    assert ca.main(["check_authorship.py", new_base, "HEAD"]) == 0


def test_missing_config_is_a_configuration_error(repo: Repo) -> None:
    (repo.path / ".github" / "authorship.json").unlink()
    assert _check(repo) == 2


def test_invalid_config_is_a_configuration_error(repo: Repo) -> None:
    (repo.path / ".github" / "authorship.json").write_text('{"emails": []}', encoding="utf-8")
    assert _check(repo) == 2


def test_wrong_usage() -> None:
    assert ca.main(["check_authorship.py", "only-one-ref"]) == 2
