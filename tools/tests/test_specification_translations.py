"""The English and German translations of the specification match the French original.

The French specification (``docs/SPECIFICATION_FR.md``) is authoritative. The translations must
keep its structure and every requirement with the same priority, so that a reader of any
language sees the same requirements; a drifting translation fails this test.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[2] / "docs"
ORIGINAL = DOCS / "SPECIFICATION_FR.md"
TRANSLATIONS = {
    "en": (DOCS / "SPECIFICATION_EN.md", "**Translation.**"),
    "de": (DOCS / "SPECIFICATION_DE.md", "**Übersetzung.**"),
}

REQUIREMENT_ROW = re.compile(r"^\|\s*([A-Z]{2}-\d{2})\s*\|.*\|\s*([MSC]\*?)\s*\|\s*$")
INLINE_REQUIREMENT = re.compile(r"\*\*([A-Z]{2}-\d{2}) \(([MSC])\)\*\*")
HEADING = re.compile(r"^(#{1,6})\s+(\d+(?:\.\d+)*)?")
FORMULA = re.compile(r"```latex\n(.*?)```", re.DOTALL)
URL = re.compile(r"\]\((https?://[^)]+)\)")


def _requirements(text: str) -> list[tuple[str, str]]:
    rows = [m.groups() for line in text.splitlines() if (m := REQUIREMENT_ROW.match(line))]
    return rows + INLINE_REQUIREMENT.findall(text)


def _headings(text: str) -> list[tuple[int, str | None]]:
    """Heading levels and section numbers (the titles themselves are translated)."""
    result = []
    for line in text.splitlines():
        if match := HEADING.match(line):
            result.append((len(match.group(1)), match.group(2)))
    return result


def _table_shapes(text: str) -> list[int]:
    """Number of rows of every table, in order."""
    shapes: list[int] = []
    rows = 0
    for line in [*text.splitlines(), ""]:
        if line.startswith("|"):
            rows += 1
        elif rows:
            shapes.append(rows)
            rows = 0
    return shapes


@pytest.fixture(scope="module")
def original() -> str:
    return ORIGINAL.read_text(encoding="utf-8")


@pytest.fixture(scope="module", params=sorted(TRANSLATIONS))
def translation(request: pytest.FixtureRequest) -> tuple[str, str]:
    path, note = TRANSLATIONS[request.param]
    return path.read_text(encoding="utf-8"), note


def test_the_original_has_requirements(original: str) -> None:
    assert len(_requirements(original)) > 150


def test_translation_says_the_french_version_is_authoritative(translation: tuple[str, str]) -> None:
    text, note = translation
    assert note in "\n".join(text.splitlines()[:6])
    assert "SPECIFICATION_FR.md" in text


def test_same_requirements_with_the_same_priorities(
    original: str, translation: tuple[str, str]
) -> None:
    assert _requirements(translation[0]) == _requirements(original)


def test_same_section_structure(original: str, translation: tuple[str, str]) -> None:
    assert _headings(translation[0]) == _headings(original)


def test_same_tables(original: str, translation: tuple[str, str]) -> None:
    assert _table_shapes(translation[0]) == _table_shapes(original)


def test_same_formulas_and_sources(original: str, translation: tuple[str, str]) -> None:
    assert FORMULA.findall(translation[0]) == FORMULA.findall(original)
    assert URL.findall(translation[0]) == URL.findall(original)


def test_all_three_languages_are_in_the_navigation_in_order() -> None:
    nav = (DOCS.parent / "mkdocs.yml").read_text(encoding="utf-8")
    positions = [nav.index(f"SPECIFICATION_{lang}.md") for lang in ("EN", "DE", "FR")]
    assert positions == sorted(positions)
