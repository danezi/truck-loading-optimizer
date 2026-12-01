"""Documentation site configuration (plan step P0.12, CLAUDE.md sections 7 and 8b).

The build itself runs in ``make docs`` (strict mode). These tests guard the decisions that a
build would not catch: strict mode stays on, the pages required by CLAUDE.md exist and are in
the navigation, the site stays free of third-party requests, and publishing needs the owner's
opt-in.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
REQUIRED_PAGES = [
    "index.md",
    "architecture.md",
    "domain-model.md",
    "algorithms.md",
    "api.md",
    "development.md",
    "testing.md",
    "security.md",
    "privacy.md",
    "threat-model.md",
    "glossary.md",
    "requirements.md",
    "traceability.md",
    "user-guide/en.md",
    "user-guide/fr.md",
    "user-guide/de.md",
]


class _Loader(yaml.SafeLoader):
    """Safe loader that reads ``!!python/name:`` tags of mkdocs.yml as plain strings."""


_Loader.add_multi_constructor(
    "tag:yaml.org,2002:python/",
    lambda loader, suffix, node: f"python/{suffix}",
)


def _mkdocs() -> dict[str, Any]:
    data = yaml.load((ROOT / "mkdocs.yml").read_text(encoding="utf-8"), Loader=_Loader)  # noqa: S506
    assert isinstance(data, dict)
    return data


def _nav_pages(nav: Any) -> set[str]:
    if isinstance(nav, str):
        return {nav}
    if isinstance(nav, list):
        return set().union(*(_nav_pages(item) for item in nav))
    if isinstance(nav, dict):
        return set().union(*(_nav_pages(value) for value in nav.values()))
    return set()


def test_build_is_strict() -> None:
    config = _mkdocs()
    assert config["strict"] is True
    assert config["validation"]["links"]["not_found"] == "warn"  # warnings abort in strict mode


@pytest.mark.parametrize("page", REQUIRED_PAGES)
def test_required_page_exists_and_is_in_the_navigation(page: str) -> None:
    assert (DOCS / page).read_text(encoding="utf-8").startswith("# ")
    assert page in _nav_pages(_mkdocs()["nav"])


def test_architecture_page_has_c4_context_and_container_diagrams() -> None:
    text = (DOCS / "architecture.md").read_text(encoding="utf-8")
    assert "## System context" in text
    assert "## Containers" in text
    assert text.count("```mermaid") >= 2


def test_site_makes_no_third_party_font_or_script_requests() -> None:
    config = _mkdocs()
    assert config["theme"]["font"] is False
    assert "privacy" in config["plugins"]


def test_pages_publication_needs_the_owner_opt_in() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/docs.yml").read_text(encoding="utf-8"))
    deploy = workflow["jobs"]["deploy"]
    assert "vars.DOCS_PAGES == 'true'" in deploy["if"]
    assert "refs/heads/main" in deploy["if"]
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    assert workflow["permissions"] == {"contents": "read"}
    assert "make docs" in [step.get("run") for step in workflow["jobs"]["build"]["steps"]]
