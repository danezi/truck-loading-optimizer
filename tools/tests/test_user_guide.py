"""The user guides stay in step with the app (plan step P1.48; ER-02, AR-07, IA-03).

A new user can only follow the guide to a first plan in under ten minutes (ER-02) when every
button and field it names exists with that exact text on the screen. The guides quote them in
bold; these tests check every bold text against the web app's translations of the same language.
They also check that each guide carries the decision-support notice (AR-07), explains estimated
values and the role of AI (IA-03), and that the usability test script exists.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "docs" / "user-guide"
LOCALES = ROOT / "apps" / "web" / "src" / "i18n" / "locales"
LANGUAGES = ("en", "de", "fr")

# Bold text in the guides that is not a label of the app: emphasis, the task card of the
# usability test, and the menu entries of the browser for installing the app.
NOT_LABELS = {
    "en": {
        "AI is off by default.",
        "Without a network.",
        "Anti-slip mats.",
        "Edge protectors.",
        "Locking bars.",
        "Install app",
        "Add to Home Screen",
    },
    "de": {
        "KI ist standardmäßig ausgeschaltet.",
        "Ohne Netz.",
        "Antirutschmatten.",
        "Kantenschutz.",
        "Sperrbalken.",
        "App installieren",
        "Zum Startbildschirm",
    },
    "fr": {
        "L'IA est désactivée par défaut.",
        "Sans réseau.",
        "Tapis antidérapants.",
        "Cornières.",
        "Barres de blocage.",
        "Installer l'application",
        "Sur l'écran d'accueil",
    },
}

# The quick start: five numbered steps from signing in to reading the result.
QUICK_START = {
    "en": "## Your first plan in ten minutes",
    "de": "## Ihr erster Plan in zehn Minuten",
    "fr": "## Votre premier plan en dix minutes",
}
DECISION_SUPPORT = {
    "en": ("Decision support", "trained person", "does not certify"),
    "de": ("Entscheidungshilfe", "geschulte", "zertifiziert keine"),
    "fr": ("Aide à la décision", "personne formée", "ne certifie pas"),
}
# Safety claims a guide must never make: TLO is decision support (AR-07).
OVERCLAIMS = {
    "en": ("is safe", "certified", "guarantees a safe"),
    "de": ("ist sicher", "zertifiziert ist", "garantiert eine sichere"),
    "fr": ("est sûr", "certifié", "garantit un chargement sûr"),
}
# Each picture of the guides is a copy of a visual snapshot, so that it shows the current screen.
PICTURES = {
    "sign-in.png": "sign-in-light.png",
    "catalogue.png": "catalogue-light.png",
    "load-list.png": "list-findings-light.png",
    "new-plan.png": "new-plan-light.png",
    "plan.png": "plan-desktop-light.png",
    "dock.png": "dock-landscape-light.png",
    "rental.png": "rental-answer-light.png",
}
SNAPSHOTS = ROOT / "apps" / "web" / "e2e" / "snapshots"
AI_TRANSPARENCY = {
    "en": ("AI is off by default", "labelled as AI", "never computes"),
    "de": ("KI ist standardmäßig ausgeschaltet", "als KI-Schätzung", "berechnet, ändert"),
    "fr": ("L'IA est désactivée par défaut", "estimations de l'IA", "ne calcule"),
}

_BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_PLACEHOLDER = re.compile(r"\{\{[^}]+\}\}")
_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
_NOTICE = re.compile(r'^!!! warning "[^"]*"\n((?: {4}.*\n?)+)', re.MULTILINE)


def _guide(language: str) -> str:
    return (GUIDES / f"{language}.md").read_text(encoding="utf-8")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    return []


def _labels(language: str) -> set[str]:
    """Every text of the app in ``language``, whole and split around its placeholders."""
    texts = _strings(json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8")))
    labels = set(texts)
    for text in texts:
        labels.update(part.strip(" :·") for part in _PLACEHOLDER.split(text))
    return {label for label in labels if label}


def _normalise(text: str) -> str:
    # French texts mix the typographic and the straight apostrophe.
    return " ".join(text.split()).replace("\u2019", "'")


@pytest.mark.req("ER-02")
@pytest.mark.parametrize("language", LANGUAGES)
def test_every_bold_label_in_the_guide_exists_in_the_app(language: str) -> None:
    labels = {_normalise(label) for label in _labels(language)}
    skipped = {_normalise(text) for text in NOT_LABELS[language]}
    bold = {_normalise(text) for text in _BOLD.findall(_guide(language))}
    unknown = sorted(text for text in bold - skipped if text not in labels)
    assert unknown == [], f"{language}.md names texts the app does not show: {unknown}"
    assert skipped <= bold, f"unused entries in NOT_LABELS[{language!r}]: {skipped - bold}"


@pytest.mark.req("ER-02")
@pytest.mark.parametrize("language", LANGUAGES)
def test_quick_start_has_five_steps_with_a_picture_each(language: str) -> None:
    text = _guide(language)
    start = text.index(QUICK_START[language])
    section = text[start : text.index("\n## ", start + 1)]
    steps = re.findall(r"^### (\d)\. ", section, re.MULTILINE)
    assert steps == ["1", "2", "3", "4", "5"]
    assert len(_IMAGE.findall(section)) == 5


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_picture_of_the_guide_exists(language: str) -> None:
    for target in _IMAGE.findall(_guide(language)):
        assert (GUIDES / target).is_file(), target


@pytest.mark.req("AR-07")
@pytest.mark.parametrize("language", LANGUAGES)
def test_guide_opens_and_closes_with_the_decision_support_notice(language: str) -> None:
    text = _guide(language)
    notices = list(_NOTICE.finditer(text))
    assert len(notices) >= 2
    for notice in (notices[0], notices[-1]):
        body = " ".join(notice.group(1).split())
        for phrase in DECISION_SUPPORT[language][1:]:
            assert phrase in body, phrase
    assert notices[0].start() < text.index("\n## ")
    assert notices[-1].start() > text.rindex("\n## ")


@pytest.mark.req("AR-07")
@pytest.mark.parametrize("language", LANGUAGES)
def test_guide_makes_no_safety_claim(language: str) -> None:
    text = " ".join(_guide(language).split())
    for claim in OVERCLAIMS[language]:
        assert claim not in text, claim


@pytest.mark.parametrize(("picture", "snapshot"), sorted(PICTURES.items()))
def test_every_picture_is_the_current_snapshot(picture: str, snapshot: str) -> None:
    assert (GUIDES / "img" / picture).read_bytes() == (SNAPSHOTS / snapshot).read_bytes()


def test_every_picture_has_its_snapshot() -> None:
    assert {path.name for path in (GUIDES / "img").glob("*.png")} == set(PICTURES)


@pytest.mark.req("IA-03")
@pytest.mark.parametrize("language", LANGUAGES)
def test_guide_explains_estimates_and_the_role_of_ai(language: str) -> None:
    text = " ".join(_guide(language).split())
    for phrase in AI_TRANSPARENCY[language]:
        assert phrase in text, phrase


@pytest.mark.req("ER-02")
def test_usability_script_measures_a_first_plan_in_under_ten_minutes() -> None:
    text = (GUIDES / "usability-test.md").read_text(encoding="utf-8")
    assert "ER-02" in text
    assert "under 10 minutes" in text
    for heading in ("## Participants", "## Task card", "## Success criteria", "## Results"):
        assert heading in text
    for language in LANGUAGES:
        assert f"({language}.md)" in text
