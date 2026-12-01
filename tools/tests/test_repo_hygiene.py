"""Repository hygiene files (plan step P0.11, CLAUDE.md sections 6.1 and 8b).

These tests keep the acceptance criteria of P0.11 true over time: the quick start stays short,
the pull request checklist keeps its mandatory items and the issue forms stay valid.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GITHUB = ROOT / ".github"
ISSUE_FORMS = sorted((GITHUB / "ISSUE_TEMPLATE").glob("*.yml"))
REQUIRED_FILES = [
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CODE_OF_CONDUCT.md",
    "LICENSE",
    "CHANGELOG.md",
    ".github/CODEOWNERS",
    ".github/pull_request_template.md",
]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


@pytest.mark.parametrize("relative", REQUIRED_FILES)
def test_hygiene_file_exists_and_is_not_empty(relative: str) -> None:
    assert _read(relative).strip()


def test_readme_quick_start_has_at_most_five_commands() -> None:
    readme = _read("README.md")
    section = readme.split("## Quick start", 1)[1].split("\n## ", 1)[0]
    block = re.search(r"```sh\n(.*?)```", section, re.DOTALL)
    assert block, "the quick start needs a sh code block"
    commands = [line for line in block.group(1).splitlines() if line.strip()]
    assert 1 <= len(commands) <= 5
    assert commands[-1].startswith("make check")


def test_readme_has_architecture_diagram_badge_and_doc_links() -> None:
    readme = _read("README.md")
    assert "```mermaid" in readme
    assert "actions/workflows/ci.yml/badge.svg" in readme
    for link in ["CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "docs/development.md"]:
        assert f"]({link})" in readme, link


def test_readme_relative_links_resolve() -> None:
    readme = _read("README.md")
    targets = re.findall(r"\]\(((?!https?://|#)[^)]+)\)", readme)
    missing = [target for target in targets if not (ROOT / target).exists()]
    assert not missing


@pytest.mark.parametrize(
    "item", ["**Tests:**", "**Plan updated:**", "**Requirement IDs:**", "**Docs:**"]
)
def test_pull_request_checklist_has_mandatory_items(item: str) -> None:
    template = _read(".github/pull_request_template.md")
    assert f"- [ ] {item}" in template


def test_codeowners_names_the_owner_for_everything() -> None:
    rules = [
        line.split()
        for line in _read(".github/CODEOWNERS").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert ["*", "@danezi"] in rules


def test_issue_forms_exist_for_bug_feature_and_requirement() -> None:
    assert {path.stem for path in ISSUE_FORMS} >= {"bug", "feature", "requirement", "config"}


@pytest.mark.parametrize(
    "path", [p for p in ISSUE_FORMS if p.stem != "config"], ids=lambda p: p.name
)
def test_issue_form_is_valid(path: Path) -> None:
    form: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert {"name", "description", "body"} <= form.keys()
    ids = [element["id"] for element in form["body"] if "id" in element]
    assert len(ids) == len(set(ids)), "element ids must be unique"
    assert any(e.get("validations", {}).get("required") for e in form["body"])


def test_blank_issues_are_disabled_and_vulnerabilities_go_private() -> None:
    config: dict[str, Any] = yaml.safe_load(_read(".github/ISSUE_TEMPLATE/config.yml"))
    assert config["blank_issues_enabled"] is False
    assert any("security/advisories/new" in link["url"] for link in config["contact_links"])
