"""Project agent settings and skills (plan step P0.18, CLAUDE.md sections 6.0 and 9).

Acceptance criterion: the attribution stays ``{"commit": "", "pr": ""}``. The tests also check
that the safety deny rules are kept, that both hooks are registered with existing scripts, and
that the project skills exist in the expected format.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SETTINGS: dict[str, Any] = json.loads((ROOT / ".claude" / "settings.json").read_text("utf-8"))
SKILLS = ("next-step", "update-plan", "phase-gate", "autopilot")


def test_attribution_stays_empty() -> None:
    assert SETTINGS["attribution"] == {"commit": "", "pr": ""}
    assert SETTINGS["includeCoAuthoredBy"] is False


@pytest.mark.parametrize(
    "rule",
    [
        "Read(./.env)",
        "Bash(git push --force:*)",
        "Bash(git commit --no-verify:*)",
        "Bash(git config user.name:*)",
        "Bash(git config user.email:*)",
    ],
)
def test_safety_deny_rules_are_kept(rule: str) -> None:
    assert rule in SETTINGS["permissions"]["deny"]


def test_releases_and_repository_settings_need_confirmation() -> None:
    ask = SETTINGS["permissions"]["ask"]
    assert {"Bash(make release:*)", "Bash(gh release:*)", "Bash(gh repo edit:*)"} <= set(ask)


def test_allow_and_deny_do_not_overlap() -> None:
    permissions = SETTINGS["permissions"]
    assert not set(permissions["allow"]) & (set(permissions["deny"]) | set(permissions["ask"]))


@pytest.mark.parametrize(
    ("event", "matcher", "script"),
    [
        ("PreToolUse", "Bash", "tools/agent_hooks/guard_bash.py"),
        ("PostToolUse", "Edit|Write|MultiEdit", "tools/agent_hooks/format_file.py"),
    ],
)
def test_hooks_are_registered_with_existing_scripts(event: str, matcher: str, script: str) -> None:
    entries = [e for e in SETTINGS["hooks"][event] if e["matcher"] == matcher]
    assert entries
    commands = [hook["command"] for entry in entries for hook in entry["hooks"]]
    assert any(script in command for command in commands)
    assert (ROOT / script).is_file()


@pytest.mark.parametrize("name", SKILLS)
def test_skill_has_name_description_and_instructions(name: str) -> None:
    text = (ROOT / ".claude" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match
    meta = yaml.safe_load(match.group(1))
    assert meta["name"] == name
    assert len(meta["description"]) >= 60
    assert len(match.group(2).split()) >= 150


def test_skills_mention_bypasses_only_as_prohibitions() -> None:
    for name in SKILLS:
        text = (ROOT / ".claude" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        allowed_from = text.find("## Never")
        for word in ("--no-verify", "Co-Authored-By", "--force"):
            position = text.find(word)
            if position != -1:
                assert 0 <= allowed_from < position, f"{name}: {word} outside the Never section"


def test_autopilot_keeps_its_hard_stops() -> None:
    """The orchestrator may never lose its stops in a later edit (CLAUDE.md 6.1)."""
    text = (ROOT / ".claude" / "skills" / "autopilot" / "SKILL.md").read_text(encoding="utf-8")
    stops = text.split("## Hard stops", 1)[1].split("\n## ", 1)[0].lower()
    for word in ("phase gate", "release", "paid", "credentials", "deleting data", "history"):
        assert word in stops, word
    assert "only while that instruction is in force" in text
