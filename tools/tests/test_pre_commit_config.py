"""Guard the security-relevant parts of .pre-commit-config.yaml against accidental removal."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

CONFIG = Path(__file__).resolve().parents[2] / ".pre-commit-config.yaml"
SHA = re.compile(r"^[0-9a-f]{40}$")


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _hooks(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {hook["id"]: hook for repo in config["repos"] for hook in repo["hooks"]}


def test_commit_msg_hook_type_is_installed(config: dict[str, Any]) -> None:
    assert "commit-msg" in config["default_install_hook_types"]


def test_authorship_hook_runs_on_commit_messages(config: dict[str, Any]) -> None:
    hook = _hooks(config)["check-commit-msg"]
    assert hook["stages"] == ["commit-msg"]
    assert "tools/git/check_commit_msg.py" in hook["entry"]


@pytest.mark.parametrize("hook_id", ["gitleaks", "detect-private-key"])
def test_secret_scanning_hooks_are_present(config: dict[str, Any], hook_id: str) -> None:
    assert hook_id in _hooks(config)


def test_remote_repositories_are_pinned_to_a_commit_sha(config: dict[str, Any]) -> None:
    remote = [repo for repo in config["repos"] if repo["repo"] not in ("local", "meta")]
    assert remote
    for repo in remote:
        assert SHA.match(repo["rev"]), f"{repo['repo']} must be pinned to a full commit SHA"
