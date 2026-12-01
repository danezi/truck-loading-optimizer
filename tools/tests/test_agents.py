"""Project agent definitions in .claude/agents (plan step P0.17, CLAUDE.md section 9).

Acceptance criterion: each agent has a name, a description, a tool list and a system prompt, and
the reviewers have no tool that can change files.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

AGENT_DIR = Path(__file__).resolve().parents[2] / ".claude" / "agents"
EXPECTED = {
    "architect",
    "domain-expert",
    "test-engineer",
    "code-reviewer",
    "security-reviewer",
    "docs-writer",
    "ui-designer",
}
REVIEWERS = {"code-reviewer", "security-reviewer", "domain-expert", "ui-designer"}
READ_ONLY_TOOLS = {"Read", "Grep", "Glob"}
KNOWN_TOOLS = READ_ONLY_TOOLS | {"Write", "Edit", "Bash"}
AGENTS = sorted(AGENT_DIR.glob("*.md"))


def _parse(path: Path) -> tuple[dict[str, Any], str]:
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", path.read_text(encoding="utf-8"), re.DOTALL)
    assert match, f"{path.name}: missing front matter"
    meta = yaml.safe_load(match.group(1))
    assert isinstance(meta, dict)
    return meta, match.group(2)


def _tools(meta: dict[str, Any]) -> set[str]:
    return {tool.strip() for tool in str(meta["tools"]).split(",") if tool.strip()}


def test_all_seven_agents_exist() -> None:
    assert {path.stem for path in AGENTS} == EXPECTED


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_agent_has_name_description_tools_and_prompt(path: Path) -> None:
    meta, body = _parse(path)
    assert meta["name"] == path.stem
    assert len(str(meta["description"])) >= 40
    tools = _tools(meta)
    assert tools
    assert tools <= KNOWN_TOOLS, f"unexpected tools {tools - KNOWN_TOOLS}"
    assert len(body.split()) >= 120, "the system prompt must say what to do and how to report"
    assert "## Output" in body


@pytest.mark.parametrize("name", sorted(REVIEWERS))
def test_reviewers_are_read_only(name: str) -> None:
    meta, body = _parse(AGENT_DIR / f"{name}.md")
    assert _tools(meta) <= READ_ONLY_TOOLS
    assert "Read-only" in body or "read-only" in body


def test_settings_keep_empty_attribution() -> None:
    settings = (AGENT_DIR.parent / "settings.json").read_text(encoding="utf-8")
    assert re.search(r'"attribution":\s*\{\s*"commit":\s*"",\s*"pr":\s*""\s*\}', settings)
