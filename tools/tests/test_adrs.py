"""Architecture Decision Records follow the rules of ADR-0001 (plan step P0.14).

File names are numbered consecutively, each ADR has MADR front matter and the mandatory sections,
and every ADR is in the documentation navigation and in the ADR index.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ADR_DIR = ROOT / "docs" / "adr"
ADRS = sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md"))
NAME = re.compile(r"^(\d{4})-[a-z0-9]+(-[a-z0-9]+)*\.md$")
STATUSES = {"proposed", "accepted", "deprecated", "superseded"}
MANDATORY = ["## Context and Problem Statement", "## Considered Options", "## Decision Outcome"]


def _front_matter(text: str) -> dict[str, object]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "missing front matter"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict)
    return data


def test_founding_adrs_exist() -> None:
    assert len(ADRS) >= 7
    assert ADRS[0].name == "0001-record-architecture-decisions.md"


def test_adrs_are_numbered_consecutively() -> None:
    numbers = [int(path.name[:4]) for path in ADRS]
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.name)
def test_adr_follows_madr(path: Path) -> None:
    assert NAME.match(path.name), "file name must be NNNN-kebab-case.md"
    text = path.read_text(encoding="utf-8")
    meta = _front_matter(text)
    assert meta.get("status") in STATUSES
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(meta.get("date")))
    assert re.search(rf"^# {path.name[:4]} \S", text, re.MULTILINE), "title must start with NNNN"
    for section in MANDATORY:
        assert f"\n{section}\n" in text, section
    assert 'Chosen option: "' in text


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.name)
def test_adr_is_in_the_navigation_and_the_index(path: Path) -> None:
    assert f"adr/{path.name}" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert f"]({path.name})" in (ADR_DIR / "index.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.name)
def test_superseded_adr_links_its_successor(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if _front_matter(text)["status"] == "superseded":
        assert re.search(r"Superseded by \[ADR-\d{4}\]", text)
