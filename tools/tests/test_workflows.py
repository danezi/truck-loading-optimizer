"""Supply-chain rules for GitHub Actions workflows (CLAUDE.md section 6, plan step P0.07).

Every third-party action must be pinned to a full commit SHA (a tag can be moved to malicious
code), and every workflow must declare an explicit, minimal ``permissions`` block.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.yml"))
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _uses(workflow: dict[str, Any]) -> list[str]:
    return [
        step["uses"]
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "uses" in step
    ]


def test_workflows_exist() -> None:
    assert WORKFLOWS, "expected at least one workflow in .github/workflows"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_actions_are_pinned_to_a_commit_sha(path: Path) -> None:
    unpinned = [u for u in _uses(_load(path)) if not u.startswith("./") and not PINNED.match(u)]
    assert unpinned == [], f"{path.name}: pin these actions to a full commit SHA"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_declares_permissions(path: Path) -> None:
    assert "permissions" in _load(path), f"{path.name}: declare a top-level permissions block"


def test_ci_has_the_required_jobs() -> None:
    ci = _load(WORKFLOWS[0].parent / "ci.yml")
    assert {"python", "web", "docker", "authorship"} <= ci["jobs"].keys()
    assert ci["permissions"] == {"contents": "read"}
